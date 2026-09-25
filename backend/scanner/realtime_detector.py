"""
RealtimeLLMDetector — scripture detection via OpenAI's Realtime API.

Unlike LLMOnlyDetector (a fresh, stateless chat-completions call per chunk),
this keeps ONE persistent WebSocket per session. Each session's socket is a
running conversation: the model has "heard" the whole sermon so far, so a
later chunk is read with all the earlier context.

Two ways to use it:

  1. As scanner-v3's LLM tier (LLM_MODE=realtime) — the primary route.
     StreamingScriptureDetector.detect() calls
     detect_text(scan_text, session_id=...) when its fast layers are uncertain.

  2. Standalone primary detector (USE_LLM_SCANNER=true + LLM_SCANNER_KIND=realtime):
     the full ingest()/detect()/... interface, same shape as LLMOnlyDetector.

The WebSocket needs an asyncio event loop; that loop runs on a private daemon
thread owned by this object. Every public method is synchronous — it hands
work to the loop and blocks on the result — so callers (the Kafka consumer,
scanner v3) don't need to know any of that.
"""
import asyncio
import json
import logging
import threading
from typing import Any, Dict, List, Optional

import websockets

from backend.llm.reranker import LLMReranker

log = logging.getLogger("llm.realtime")

# Standing instructions for the model. Long/multi-line, so it lives here, not
# in .env. Edit freely.
_INSTRUCTIONS = """You detect Bible scripture from live Twi (Akan) sermon transcription.

The transcription is produced by an imperfect speech-to-text system: it garbles
words, splits or merges them, and drops sounds. Chunks arrive one at a time and
accumulate into a growing conversation — reason over EVERYTHING said so far, not
only the latest chunk.

When the accumulated speech quotes, paraphrases, or names a specific Bible verse,
reply with ONLY the normalized reference on a single line, using the FULL English
book name, e.g.:
Matthew 25:14

If nothing specific is identifiable yet, reply with exactly:
NONE

Never explain. Never quote scripture text. One line only."""


class _RealtimeSession:
    """One persistent Realtime WebSocket = one running conversation."""

    def __init__(self, api_key: str, model: str, instructions: str, response_timeout: float):
        self._api_key = api_key
        self._model = model
        self._instructions = instructions
        self._response_timeout = response_timeout
        self.ws = None
        self.turns = 0
        self._lock = asyncio.Lock()   # serialize overlapping ask() calls

    async def connect(self):
        url = f"wss://api.openai.com/v1/realtime?model={self._model}"
        self.ws = await websockets.connect(
            url,
            additional_headers={"Authorization": f"Bearer {self._api_key}"},
            max_size=None,
        )
        await self.ws.send(json.dumps({
            "type": "session.update",
            "session": {
                "type": "realtime",
                "output_modalities": ["text"],
                "instructions": self._instructions,
            },
        }))
        while True:  # wait for the session ack
            ev = json.loads(await asyncio.wait_for(self.ws.recv(), timeout=15))
            if ev.get("type") in ("session.updated", "session.created"):
                break
            if ev.get("type") == "error":
                raise RuntimeError(f"realtime session error: {ev}")
        self.turns = 0
        log.info("[realtime] session connected (model=%s)", self._model)

    async def ask(self, text: str) -> str:
        """Send `text` as the next user turn; return the model's reply text."""
        async with self._lock:
            await self.ws.send(json.dumps({
                "type": "conversation.item.create",
                "item": {
                    "type": "message", "role": "user",
                    "content": [{"type": "input_text", "text": text}],
                },
            }))
            await self.ws.send(json.dumps({"type": "response.create"}))

            buf: List[str] = []
            done_text: Optional[str] = None
            while True:
                msg = await asyncio.wait_for(self.ws.recv(), timeout=self._response_timeout)
                ev = json.loads(msg)
                t = ev.get("type", "")
                if t == "response.output_text.delta":
                    buf.append(ev.get("delta", ""))
                elif t == "response.output_text.done":
                    done_text = ev.get("text", "")
                elif t == "response.done":
                    if done_text is None:
                        try:
                            parts = ev["response"]["output"][0]["content"]
                            done_text = "".join(p.get("text", "") for p in parts)
                        except (KeyError, IndexError, TypeError):
                            done_text = "".join(buf)
                    self.turns += 1
                    return (done_text or "").strip()
                elif t == "error":
                    raise RuntimeError(f"realtime error: {json.dumps(ev.get('error', ev))}")

    async def close(self):
        if self.ws is not None:
            try:
                await self.ws.close()
            except Exception:
                pass
            self.ws = None


async def _close_quietly(sess: "_RealtimeSession") -> None:
    """Fire-and-forget close for a retired session — see the comment where
    this is scheduled in _get_session(). sess.close() already swallows its
    own errors, but wrapping it here too means a background asyncio.Task can
    never log an unretrieved-exception warning to stderr."""
    try:
        await sess.close()
    except Exception:
        pass


class RealtimeLLMDetector:
    """See module docstring. Sync interface; async WebSockets hidden inside."""

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-realtime-2.1",
        db_path: str = "data/twi_bible.db",
        instructions: str = _INSTRUCTIONS,
        reset_turns: int = 40,
        response_timeout: float = 15.0,
        lexical_floor: float = 0.0,
        dynamic_confidence: bool = True,
        prewarm_reconnect: bool = True,
        prewarm_margin_turns: int = 5,
    ):
        if not api_key or not api_key.startswith("sk-"):
            raise RuntimeError("RealtimeLLMDetector needs an OpenAI (sk-...) key in LLM_API_KEY")
        self._api_key = api_key
        self._model = model
        self._instructions = instructions
        self._reset_turns = reset_turns
        self._response_timeout = response_timeout
        self._lexical_floor = lexical_floor
        self._dynamic_confidence = dynamic_confidence
        # Investigated 2026-09-19: a live test showed one chunk's detection
        # pass take 5.12s instead of the usual ~1-3s, purely because the
        # reset_turns cap landed on it — closing the old socket and opening
        # + negotiating a brand new one with OpenAI cost ~4.4s, IN the
        # critical path, and the 2-3 chunks that arrived during that window
        # had to queue behind it too (the coalescing rule allows only one
        # detection pass at a time). prewarm_reconnect starts connecting the
        # NEXT socket in the background once a session is within
        # prewarm_margin_turns of the cap, so by the time the cap is
        # actually hit the replacement is usually already connected and the
        # swap is instant instead of blocking. Set false to revert to the
        # old behaviour (connect synchronously, in the critical path, right
        # when the cap is hit).
        self._prewarm_reconnect = prewarm_reconnect
        self._prewarm_margin_turns = prewarm_margin_turns
        # session_id -> asyncio.Task producing the next, pre-connected
        # _RealtimeSession. Only touched from the bg loop.
        self._next_session_tasks: Dict[str, "asyncio.Task"] = {}

        # reused only for its verse-reference parser + DB lookup (no API calls)
        self._ref = LLMReranker(provider="openai", api_key=api_key, model=model, db_path=db_path)

        # background asyncio loop on its own daemon thread
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, daemon=True,
                                        name="realtime-llm-loop")
        self._thread.start()

        # per-session state — read/written only from the bg loop, except _pending
        self._sessions: Dict[str, _RealtimeSession] = {}
        self._sent_text: Dict[str, str] = {}       # last full text handed to each session
        self._session_hits: Dict[str, List[Any]] = {}

        # standalone-mode ingest buffer — written from the caller's thread
        self._pending: Dict[str, List[str]] = {}
        self._pending_lock = threading.Lock()

        log.info(
            "RealtimeLLMDetector ready (model=%s, reset_turns=%d, lexical_floor=%.2f, "
            "dynamic_confidence=%s, prewarm_reconnect=%s, prewarm_margin_turns=%d)",
            model, reset_turns, lexical_floor, dynamic_confidence,
            prewarm_reconnect, prewarm_margin_turns,
        )

    # ── helper: run a coroutine on the bg loop, block for the result ─────────
    def _run(self, coro, timeout: float):
        return asyncio.run_coroutine_threadsafe(coro, self._loop).result(timeout=timeout)

    # ── scanner-v3 LLM-tier interface ──────────────────────────────────────
    def detect_text(self, current_text: str, session_id: Optional[str] = None) -> Optional[Any]:
        """
        Called by StreamingScriptureDetector.detect(). `current_text` is v3's
        rolling buffer; we send only the part not already in this session's
        conversation, then parse the model's reply into a hit.
        """
        sid = session_id or "default"
        text = (current_text or "").strip()
        if not text:
            return None
        try:
            raw = self._run(self._ask(sid, text), timeout=self._response_timeout + 10)
        except Exception as exc:
            log.warning("[realtime] call failed (%s: %s) — no hit", type(exc).__name__, exc)
            return None
        if raw is None:               # nothing new to send since last call
            return None
        hit = self._parse(raw, text)
        if hit is not None:
            self._session_hits.setdefault(sid, []).append(hit)
        return hit

    # ── standalone primary-detector interface (matches LLMOnlyDetector) ─────
    def ingest(self, session_id: str, text: str, chunk_id: str = "") -> None:
        with self._pending_lock:
            self._pending.setdefault(session_id, []).append(text)

    def detect(self, session_id: str, ts: Optional[float] = None) -> List[Any]:
        with self._pending_lock:
            parts = self._pending.pop(session_id, [])
        delta = " ".join(p.strip() for p in parts if p.strip())
        if not delta:
            return []
        hit = self.detect_text(delta, session_id=session_id)
        return [hit] if hit is not None else []

    def update(self, session_id: str, text: str, ts: Optional[float] = None) -> List[Any]:
        self.ingest(session_id, text)
        return self.detect(session_id, ts)

    def get_session_hits(self, session_id: str) -> List[Any]:
        return list(self._session_hits.get(session_id, []))

    def get_current_buffer(self, session_id: str) -> str:
        return self._sent_text.get(session_id, "")

    def reset_session(self, session_id: str) -> None:
        with self._pending_lock:
            self._pending.pop(session_id, None)
        self._sent_text.pop(session_id, None)
        self._session_hits.pop(session_id, None)
        sess = self._sessions.pop(session_id, None)
        if sess is not None:
            try:
                self._run(sess.close(), timeout=5)
            except Exception:
                pass
        # A prewarm may have been mid-flight for this session (see
        # prewarm_reconnect) — cancel it, or close its socket if it already
        # finished connecting, so resetting a session never leaks an open,
        # never-used WebSocket.
        try:
            self._run(self._cancel_prewarm(session_id), timeout=5)
        except Exception:
            pass

    async def _cancel_prewarm(self, session_id: str) -> None:
        task = self._next_session_tasks.pop(session_id, None)
        if task is None:
            return
        task.cancel()
        try:
            sess = await task
        except (asyncio.CancelledError, Exception):
            return
        if sess is not None:
            await sess.close()

    def close(self) -> None:
        """Shut every socket and stop the bg loop. Call from lifespan shutdown."""
        async def _shutdown():
            for s in list(self._sessions.values()):
                await s.close()
            for sid in list(self._next_session_tasks):
                await self._cancel_prewarm(sid)
        try:
            self._run(_shutdown(), timeout=10)
        except Exception:
            pass
        self._loop.call_soon_threadsafe(self._loop.stop)

    # ── bg-loop internals ─────────────────────────────────────────────────
    def _delta(self, session_id: str, full_text: str) -> str:
        """The part of `full_text` not already sent to this session — computed
        by finding the longest overlap between the previously-sent tail and the
        new head (v3 hands us an overlapping rolling window each call)."""
        prev = self._sent_text.get(session_id, "")
        if not prev:
            return full_text
        pw, fw = prev.split(), full_text.split()
        for k in range(min(len(pw), len(fw)), 0, -1):
            if pw[-k:] == fw[:k]:
                return " ".join(fw[k:])
        return full_text

    async def _connect_new_session(self) -> _RealtimeSession:
        sess = _RealtimeSession(self._api_key, self._model, self._instructions,
                                self._response_timeout)
        await sess.connect()
        return sess

    async def _get_session(self, session_id: str) -> _RealtimeSession:
        sess = self._sessions.get(session_id)
        if sess is not None and sess.ws is not None and sess.turns < self._reset_turns:
            # Still usable. If it's getting close to the reset cap, kick off
            # connecting its replacement now, in the background, so the swap
            # below is instant instead of blocking a real chunk's detection
            # pass on a ~4s WebSocket handshake — see prewarm_reconnect.
            if (
                self._prewarm_reconnect
                and session_id not in self._next_session_tasks
                and sess.turns >= max(0, self._reset_turns - self._prewarm_margin_turns)
            ):
                self._next_session_tasks[session_id] = asyncio.create_task(
                    self._connect_new_session(), name=f"realtime-prewarm-{session_id}"
                )
            return sess

        # Cap hit (or no session yet, or a dead socket). Prefer an
        # already-warming (ideally already-finished) replacement over
        # connecting synchronously here.
        task = self._next_session_tasks.pop(session_id, None)
        new_sess = None
        if task is not None:
            try:
                new_sess = await task
            except Exception as exc:
                log.warning("[realtime] pre-warmed reconnect failed (%s: %s) — "
                            "connecting synchronously instead", type(exc).__name__, exc)

        if sess is not None:                       # stale, or over the turn cap
            # Found live (2026-09-19): even with an already-connected
            # replacement in hand, awaiting the OLD socket's close handshake
            # here cost ~2.2s on its own — completely swallowing the win
            # from prewarming. The old socket doesn't need to be closed
            # before the new one can be used, so close it in the background.
            # Unlike prewarm_reconnect, this isn't gated behind a flag —
            # blocking on it was never doing anything useful, so there's no
            # old behaviour worth preserving as a fallback here. Setting
            # prewarm_reconnect=false reverts the prewarming; this fix stays
            # on regardless.
            # instead of blocking the swap on it.
            asyncio.create_task(_close_quietly(sess), name=f"realtime-close-{session_id}")
            self._sent_text.pop(session_id, None)   # fresh convo → resend context

        if new_sess is None:
            new_sess = await self._connect_new_session()

        self._sessions[session_id] = new_sess
        return new_sess

    async def _ask(self, session_id: str, full_text: str) -> Optional[str]:
        delta = self._delta(session_id, full_text)
        if not delta.strip():
            return None                            # buffer unchanged since last call
        sess = await self._get_session(session_id)
        try:
            reply = await sess.ask(delta)
        except Exception:
            # one reconnect attempt on a broken socket, then resend the whole window
            await sess.close()
            self._sessions.pop(session_id, None)
            self._sent_text.pop(session_id, None)
            sess = await self._get_session(session_id)
            reply = await sess.ask(full_text)
        self._sent_text[session_id] = full_text
        log.info("[realtime] session=%s turn=%d  sent=%r  reply=%r",
                 session_id, sess.turns, delta[:70], reply[:60])
        return reply

    # ── parsing (mirrors LLMOnlyDetector._parse, minus the mandatory floor) ──
    def _parse(self, raw: str, sent_text: str) -> Optional[Any]:
        lines = raw.strip().splitlines()
        first = lines[0].strip() if lines else ""
        if not first or first.upper().startswith("NONE"):
            return None
        hit = self._ref._parse_verse_reference(first)
        if hit is None:
            log.warning("[realtime] could not resolve reference: %r", first)
            return None
        reference = f"{hit.book} {hit.chapter}:{hit.verse}"
        if getattr(hit, "verse_end", None):
            reference += f"-{hit.verse_end}"

        # Computed unconditionally now — used for the optional reject-floor
        # below AND for the confidence itself (see dynamic_confidence).
        support = _lexical_support(sent_text, hit.bible_text or "")

        if self._lexical_floor > 0.0 and support < self._lexical_floor:
            log.warning("[realtime] rejected %s — lexical_support=%.3f (< %.2f)",
                        reference, support, self._lexical_floor)
            return None

        if self._dynamic_confidence:
            # Scale confidence with how much the guessed verse's real text
            # actually overlaps with what was heard, instead of stamping
            # every self-named answer with the same flat number regardless
            # of whether it's backed by a near-verbatim quote (support near
            # 1.0) or nothing at all (support near 0.0). Floored at 0.5 (an
            # LLM's own unsupported judgement still clears
            # SCANNER_EMIT_THRESHOLD=0.45 and is worth showing) and capped
            # at 0.95 (never claim the same certainty as a directly
            # gazetteer/fuzzy-confirmed hit).
            hit.confidence = round(min(0.95, max(0.5, 0.5 + 0.4 * support)), 4)
        else:
            # REALTIME_DYNAMIC_CONFIDENCE=false — the old behaviour. Kept
            # exactly as it was (not deleted) so this is a one-line revert
            # in .env if the dynamic version doesn't work well in practice.
            hit.confidence = 0.9
        hit.method = "realtime_llm"
        hit.original_phrase = sent_text
        hit.evidence = {"layer": "realtime_llm", "raw_response": raw[:200]}
        hit.reference = reference
        log.info("[realtime] HIT %s", reference)
        return hit


def _lexical_support(transcript: str, verse_text: str) -> float:
    from rapidfuzz import fuzz
    if not transcript or not verse_text:
        return 0.0
    return max(
        fuzz.token_set_ratio(transcript, verse_text),
        fuzz.partial_ratio(transcript, verse_text),
    ) / 100.0
