"""
Standalone LLM-based scripture detector — a separate detection branch from
the FAISS/embedding-based ScriptureScanner (whisper_scanner_v2.py). Sends
the buffered transcript directly to an LLM and asks it to identify a Bible
verse citation or quote, with a self-reported confidence, instead of
running any of the 7 FAISS/fuzzy layers.

Reuses LLMReranker's provider-calling (_call) and verse-reference parsing
+ DB lookup (_parse_verse_reference / _lookup_verse) rather than duplicating
the book-name map and multi-provider API calls.
"""
import logging
import re
from typing import Any, Dict, List, Optional

from rapidfuzz import fuzz

from backend.llm.reranker import LLMReranker

log = logging.getLogger("llm.detector")

# Floor on how much the transcript has to lexically resemble the LLM's
# proposed verse before we trust it — not a strict verifier (preachers
# paraphrase, they don't quote verbatim, so a genuinely correct detection
# can still have low literal word-overlap with the DB text), just a net
# against a confidently-worded hallucination that shares ~nothing with
# what was actually said.
#
# Calibrated against real Twi text, not a guess: rapidfuzz's token/partial
# ratios run surprisingly high even for UNRELATED Twi verses (0.44-0.58),
# because Twi's small set of common short words (na, no, a, me, wɔn, ...)
# inflates character-level similarity regardless of topic. A real matching
# paraphrase scored 0.73 in testing. 0.55 sits between the two, but given
# that gap, this floor still can't reliably tell "wrong verse, same general
# vocabulary" from "right verse" — it only catches the clearer mismatches
# (unrelated topics, wrong language, near-empty overlap).
MIN_LEXICAL_SUPPORT = 0.55

_PROMPT = """\
You are assisting with real-time Bible verse detection during a church service in Ghana. \
The preacher is speaking in Twi (Akan language).

Transcribed speech (may contain Twi words, partial sentences, or speech recognition errors):
"{transcript}"

Does this text reference or quote a specific Bible verse? Respond in exactly this format, \
using the ENGLISH book name (e.g. "John", not "Yohane"):

If a specific verse is being referenced or quoted:
REFERENCE: <English Book Name> <Chapter>:<Verse>
CONFIDENCE: <a number from 0 to 100 indicating how sure you are>

If no clear Bible reference or quote is present in the text:
NONE
"""

_REFERENCE_RE = re.compile(r"REFERENCE:\s*(.+)", re.IGNORECASE)
_CONFIDENCE_RE = re.compile(r"CONFIDENCE:\s*(\d+(?:\.\d+)?)", re.IGNORECASE)


class LLMOnlyDetector:
    """
    A standalone scripture detector that asks an LLM directly instead of
    running FAISS/embedding search. Implements the same ingest()/detect()
    (+ update()/reset_session()/get_session_hits()) interface as
    StreamingScriptureDetector and MockStreamingDetector, so it's a drop-in
    alternative selectable via USE_LLM_SCANNER=true — no changes needed to
    kafka/consumer.py or the /api/type-scan endpoint.
    """

    def __init__(self, provider: str, api_key: str, model: str,
                 db_path: str = "data/twi_bible.db", buffer_words: int = 30):
        self._llm = LLMReranker(provider=provider, api_key=api_key, model=model, db_path=db_path)
        self.buffer_words = buffer_words
        self.session_buffers: Dict[str, list] = {}
        self.session_hits: Dict[str, list] = {}
        log.info("LLMOnlyDetector ready (provider=%s, model=%s)", provider, model)

    # ── Public interface (matches StreamingScriptureDetector) ────────────────

    def ingest(self, session_id: str, text: str, chunk_id: str = "") -> None:
        """Append new words to the session's rolling buffer. Cheap — no LLM call.
        `chunk_id` is accepted for interface parity with StreamingScriptureDetector
        but unused here (this detector has no provenance tracking)."""
        buf = self.session_buffers.setdefault(session_id, [])
        buf.extend(text.split())
        overflow = len(buf) - self.buffer_words
        if overflow > 0:
            del buf[:overflow]

    def detect(self, session_id: str, ts: Optional[float] = None) -> List[Any]:
        """Send the current buffer to the LLM and return at most one hit."""
        current_text = " ".join(self.session_buffers.get(session_id, []))
        hit = self.detect_text(current_text)
        if hit is None:
            return []

        self.session_hits.setdefault(session_id, []).append(hit)
        return [hit]

    def detect_text(self, current_text: str, session_id: Optional[str] = None) -> Optional[Any]:
        """
        `session_id` is accepted for interface parity with RealtimeLLMDetector
        (which needs it to pick the right WebSocket) and ignored here.

        Stateless variant of detect() — runs the LLM call + parse against
        whatever text is passed in, with no session buffer of its own.

        Used by StreamingScriptureDetector's LLM fallback, which already
        maintains its own buffer (tail-of-previous-chunk + current chunk,
        the same text the embedding layers scan) — reusing that instead of
        keeping a second, separately-synced buffer here.
        """
        if not current_text.strip():
            return None

        try:
            raw = self._llm._call(_PROMPT.format(transcript=current_text))
        except Exception as exc:
            log.warning("[llm-detect] call failed (%s: %s)", type(exc).__name__, exc)
            return None

        return self._parse(raw.strip(), current_text)

    def update(self, session_id: str, text: str, ts: Optional[float] = None) -> List[Any]:
        """Convenience wrapper: ingest() + detect() in one uncoalesced call."""
        self.ingest(session_id, text)
        return self.detect(session_id, ts)

    def get_session_hits(self, session_id: str) -> list:
        return list(self.session_hits.get(session_id, []))

    def reset_session(self, session_id: str) -> None:
        self.session_buffers.pop(session_id, None)
        self.session_hits.pop(session_id, None)

    # ── Internal ──────────────────────────────────────────────────────────

    def _parse(self, raw: str, current_text: str) -> Optional[Any]:
        if raw.upper().startswith("NONE"):
            return None

        ref_match = _REFERENCE_RE.search(raw)
        if not ref_match:
            log.warning("[llm-detect] unparseable response (no REFERENCE/NONE): %r", raw[:150])
            return None

        hit = self._llm._parse_verse_reference(ref_match.group(1))
        if hit is None:
            log.warning("[llm-detect] could not resolve reference: %r", ref_match.group(1))
            return None

        reference = f"{hit.book} {hit.chapter}:{hit.verse}"
        if getattr(hit, "verse_end", None):
            reference += f"-{hit.verse_end}"

        lexical_support = self._lexical_support(current_text, hit.bible_text or "")
        if lexical_support < MIN_LEXICAL_SUPPORT:
            log.warning(
                "[llm-detect] rejected %s — lexical_support=%.3f (< %.2f) for transcript %r",
                reference, lexical_support, MIN_LEXICAL_SUPPORT, current_text[:80],
            )
            return None

        conf_match = _CONFIDENCE_RE.search(raw)
        confidence = (float(conf_match.group(1)) / 100.0) if conf_match else 0.9
        hit.confidence = round(min(max(confidence, 0.0), 1.0), 4)
        hit.method = "llm_detect"
        hit.original_phrase = current_text
        hit.evidence = {
            "layer": "llm_detect",
            "raw_response": raw[:200],
            "lexical_support": round(lexical_support, 4),
        }
        hit.reference = reference

        log.info("[llm-detect] %s conf=%.2f lexical_support=%.3f", reference, hit.confidence, lexical_support)
        return hit

    @staticmethod
    def _lexical_support(current_text: str, bible_text: str) -> float:
        """
        How much the transcript resembles the LLM-proposed verse's actual DB
        text — same rapidfuzz combination _layer5_fuse() uses in
        whisper_scanner_v2.py, kept as a small local copy instead of
        importing that module (which would pull in faiss/sentence-transformers
        as a hard dependency of this otherwise lightweight HTTP-only file).
        """
        a = re.sub(r"\s+", " ", current_text.lower().strip())
        b = re.sub(r"\s+", " ", bible_text.lower().strip())
        if not a or not b:
            return 0.0

        token_score = fuzz.token_set_ratio(a, b) / 100.0
        partial_score = fuzz.partial_ratio(a, b) / 100.0

        a_tokens = set(a.split())
        b_tokens = set(b.split())
        overlap_score = len(a_tokens & b_tokens) / len(a_tokens) if a_tokens else 0.0

        return max(token_score, partial_score * 0.95, overlap_score * 0.9)
