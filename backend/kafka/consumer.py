import asyncio
import json
import logging
import time
from aiokafka import AIOKafkaConsumer, AIOKafkaProducer

log = logging.getLogger("kafka.consumer")

TOPIC_TRANSCRIPTION = "twi-transcription"
TOPIC_HITS = "scripture-hits"
COMPARISON_LOG_PATH = "scanner_comparison.txt"


def _describe_hit(hit) -> str:
    """One-line summary of a hit for the comparison log — 'none' if empty."""
    if not hit:
        return "none"
    h = hit[0] if isinstance(hit, list) else hit
    if isinstance(h, dict):
        ref = h.get("reference") or f"{h.get('book')} {h.get('chapter')}:{h.get('verse')}"
        conf = h.get("confidence")
    else:
        ref = getattr(h, "reference", None) or f"{h.book} {h.chapter}:{h.verse}"
        conf = getattr(h, "confidence", None)
    return f"{ref} (conf={conf:.2f})" if conf is not None else ref


def normalize_hit(hit, source_chunk_id: str = "") -> dict:
    """Convert a hit to a JSON-serializable dict the frontend expects.

    MockStreamingDetector returns plain dicts; the real StreamingScriptureDetector
    returns StableScriptureHit dataclass instances — this handles both.
    """
    if isinstance(hit, dict):
        return {**hit, "source_chunk_id": source_chunk_id}
    return {
        "id": f"hit-{hit.book}-{hit.chapter}-{hit.verse}",
        "book": hit.book,
        "chapter": hit.chapter,
        "verse": hit.verse,
        "verse_end": hit.verse_end,
        "reference": hit.reference,
        "bible_text": hit.bible_text or "",
        "confidence": hit.confidence,
        "method": hit.evidence.get("layer", "fused"),
        "original_phrase": hit.original_phrase,
        "context_snippet": getattr(hit, "context_snippet", ""),
        "phrase_start": getattr(hit, "phrase_start", 0),
        "phrase_end": getattr(hit, "phrase_end", 0),
        "provenance_spans": getattr(hit, "provenance_spans", []),
        "source_chunk_id": source_chunk_id,
    }


class KafkaScriptureConsumer:
    """
    Consumes transcript chunks from 'twi-transcription', runs them through
    the scripture detector, and publishes results to 'scripture-hits'.
    Also pushes transcript chunks directly to the WS broadcast queue so the
    frontend receives them without waiting for hit detection.
    """

    def __init__(self, bootstrap_servers: str, detector, ws_broadcast_queue, compare_detector=None):
        self._bootstrap = bootstrap_servers
        self._detector = detector
        self._compare_detector = compare_detector  # optional — see get_comparison_detector()
        self._queue = ws_broadcast_queue  # asyncio.Queue shared with WS bridge
        self._consumer: AIOKafkaConsumer | None = None
        self._producer: AIOKafkaProducer | None = None
        self._running = False

        # Serialises actual scanner execution — ScriptureScanner.scan() resets a
        # shared _encode_cache on every call, so two concurrent scans (even for
        # different sessions) would corrupt each other's cache. This guards
        # correctness, not scheduling — see _scanning/_pending below for that.
        self._scan_lock = asyncio.Lock()

        # Per-session coalescing: at most one detect() pass in flight per
        # session, plus at most one more coalesced pass queued behind it. A
        # chunk arriving while a pass is already running just updates
        # _pending instead of spawning another task — this is what prevents
        # chunks piling up when the scanner falls behind the ASR emit rate.
        self._scanning: set[str] = set()
        self._pending: dict[str, dict] = {}  # session_id -> {"chunk_id", "asr_sent_at"}

    async def start(self):
        self._consumer = AIOKafkaConsumer(
            TOPIC_TRANSCRIPTION,
            bootstrap_servers=self._bootstrap,
            group_id="scripture-consumer-group",
            value_deserializer=lambda v: json.loads(v.decode("utf-8")),
            auto_offset_reset="latest",
        )
        self._producer = AIOKafkaProducer(
            bootstrap_servers=self._bootstrap,
            value_serializer=lambda v: json.dumps(v).encode("utf-8"),
        )
        await self._consumer.start()
        await self._producer.start()
        self._running = True
        log.info("Scripture consumer started")

    async def stop(self):
        self._running = False
        if self._consumer:
            await self._consumer.stop()
        if self._producer:
            await self._producer.stop()
        log.info("Scripture consumer stopped")

    async def run(self):
        """Main consume loop — call as an asyncio task."""
        log.info("Scripture consumer run loop started")
        try:
            async for msg in self._consumer:
                if not self._running:
                    break

                chunk = msg.value
                session_id = chunk.get("session_id", "default")
                text = chunk.get("text", "")
                chunk_id = chunk.get("chunk_id", "")
                asr_sent_at = chunk.get("asr_sent_at", time.time())
                kafka_received_at = time.time()

                print(f"\n[DELAY] [{chunk_id}] ASR→Kafka lag: {kafka_received_at - asr_sent_at:.3f}s | text: {text[:60]!r}")

                # Forward transcript chunk to WebSocket clients immediately —
                # do NOT wait for the detector before doing this.
                await self._queue.put({
                    "type": "transcript_chunk",
                    "data": {
                        "id": chunk_id,
                        "text": text,
                        "timestamp": chunk.get("timestamp", 0),
                        "is_final": chunk.get("is_final", False),
                    },
                })

                # Cheap — just appends words to the session's buffer, no model
                # or FAISS calls. Safe to run synchronously on every chunk.
                self._detector.ingest(session_id, text, chunk_id=chunk_id)
                if self._compare_detector is not None:
                    # Keep both detectors' buffers in lockstep so a later
                    # side-by-side comparison is scanning the same text.
                    self._compare_detector.ingest(session_id, text, chunk_id=chunk_id)

                # Trigger (or coalesce into) this session's detection pass —
                # never spawns more than one extra task per session, no
                # matter how many chunks arrive while a pass is running.
                self._trigger_detection(session_id, chunk_id, asr_sent_at, text)
        except Exception:
            log.exception("Scripture consumer run loop crashed — no more transcripts will reach the UI")

    def _trigger_detection(self, session_id: str, chunk_id: str, asr_sent_at: float, text: str = ""):
        """
        Record the latest chunk for this session and ensure a detect loop is
        running for it. If one is already running, this just updates what it
        will pick up next — it does not spawn a second task.
        """
        self._pending[session_id] = {"chunk_id": chunk_id, "asr_sent_at": asr_sent_at, "text": text}
        if session_id in self._scanning:
            return
        self._scanning.add(session_id)
        asyncio.create_task(self._detect_loop(session_id), name=f"detect-{session_id}")

    async def _detect_loop(self, session_id: str):
        """
        Runs detect() for `session_id` against whatever is currently pending,
        then checks again — if more chunks arrived while that pass was
        running, runs exactly one more pass covering all of them, instead of
        one pass per chunk. Stops once nothing new is pending.
        """
        try:
            while True:
                pending = self._pending.pop(session_id, None)
                if pending is None:
                    break
                await self._run_detection(
                    session_id=session_id,
                    chunk_id=pending["chunk_id"],
                    asr_sent_at=pending["asr_sent_at"],
                    text=pending["text"],
                )
        finally:
            self._scanning.discard(session_id)

    async def _run_detection(self, session_id: str, chunk_id: str, asr_sent_at: float, text: str = ""):
        """One detect() pass against the session's current buffer, then broadcast any hit."""
        scanner_start = time.time()
        print(f"[DELAY] [{chunk_id}] Scanner start  | lag so far: {scanner_start - asr_sent_at:.3f}s")
        try:
            async with self._scan_lock:
                if time.time() - asr_sent_at > 10:
                    log.warning("[%s] chunk stale (%.1fs) — skipping", chunk_id, time.time() - asr_sent_at)
                    return
                # Captured before detect() runs — detect() may soft-reset the
                # buffer on a hit, so grabbing it after would show the
                # post-reset (trimmed) buffer instead of what was scanned.
                scanned_text = self._detector.get_current_buffer(session_id)
                hits = await asyncio.to_thread(self._detector.detect, session_id)
        except Exception:
            log.exception("Detector error on chunk %r — skipping", chunk_id)
            return
        scanner_end = time.time()
        print(f"[DELAY] [{chunk_id}] Scanner done   | scan took: {scanner_end - scanner_start:.3f}s | total lag: {scanner_end - asr_sent_at:.3f}s | hits: {len(hits)}")

        # Provenance trace: exactly what text went into the detector for this
        # pass, and — per hit — the sub-window each hit was matched from.
        if hits:
            for h in hits:
                spans = getattr(h, "provenance_spans", None) or []
                src = " | ".join(
                    f"{s.get('chunk_id', '?')}[{s.get('char_start')}:{s.get('char_end')}]"
                    f"{'~approx' if s.get('approximate') else ''} {s.get('text', '')!r}"
                    for s in spans
                ) or "(none)"
                log.info(
                    "[%s] HIT %s (%.1f%%) via %s\n"
                    "        scanned buffer : %r\n"
                    "        matched window : %r\n"
                    "        source span(s) : %s",
                    chunk_id, h.reference, h.confidence * 100,
                    h.evidence.get("methods_used", "?"),
                    scanned_text, getattr(h, "original_phrase", ""), src,
                )
        else:
            log.info("[%s] no hit | scanned buffer: %r", chunk_id, scanned_text)

        if hits:
            hits_data = [normalize_hit(h, source_chunk_id=chunk_id) for h in hits]
            hit_payload = {
                "session_id": session_id,
                "hits": hits_data,
                "timestamp": time.time(),
            }
            await self._queue.put({
                "type": "scripture_hits",
                "data": hits_data,
            })
            await self._producer.send_and_wait(TOPIC_HITS, hit_payload)
            broadcast_at = time.time()
            top_refs = [h.get('reference', '') if isinstance(h, dict) else h.reference for h in hits[:5]]
            print(f"[DELAY] [{chunk_id}] WS broadcast   | total lag: {broadcast_at - asr_sent_at:.3f}s | refs (top 5 of {len(hits)}): {top_refs}")
            log.info("Broadcast %d hit(s) for session %s", len(hits), session_id)

        if self._compare_detector is not None:
            # Runs after the primary broadcast so this never delays what the
            # UI sees — purely for offline side-by-side evaluation.
             asyncio.create_task(self._log_comparison(session_id, chunk_id, scanned_text, hits))

    async def _log_comparison(self, session_id: str, chunk_id: str, scanned_text: str, primary_hits):
        try:
            compare_hits = await asyncio.to_thread(self._compare_detector.detect, session_id)
        except Exception:
            log.exception("Comparison detector error on chunk %r", chunk_id)
            return

        primary_name = type(self._detector).__name__
        compare_name = type(self._compare_detector).__name__
        line = (
            f"[{chunk_id}] buffer scanned: {scanned_text!r}\n"
            f"  {primary_name}: {_describe_hit(primary_hits)}\n"
            f"  {compare_name}: {_describe_hit(compare_hits)}\n\n"
        )
        try:
            with open(COMPARISON_LOG_PATH, "a", encoding="utf-8") as f:
                f.write(line)
        except OSError:
            log.exception("Could not write to comparison log %s", COMPARISON_LOG_PATH)
