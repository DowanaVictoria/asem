import logging
import time

log = logging.getLogger("mock.detector")

# Keyword → scripture hit dict (matches frontend ScriptureHit type shape)
# Keys are lowercase substrings to match against the incoming text
KEYWORD_HITS: dict[str, dict] = {
    "onyankopɔn dɔɔ wiase": {
        "id": "hit-jn316",
        "book": "Yohane",
        "chapter": 3,
        "verse": 16,
        "reference": "Yohane 3:16",
        "bible_text": "Onyankopɔn dɔɔ wiase yi daa, ma wɔde n'Ababaawa baako a wɔwoo no, oo ne nyinaa, sɛ obiara a ɔdi no dwom no anya ohnwa da, na wanya nkwa a ɛnnwuwu.",
        "confidence": 0.99,
        "method": "anchor",
        "original_phrase": "Onyankopɔn dɔɔ wiase yi",
    },
    "awurade yɛ me hwɛfo": {
        "id": "hit-ps231",
        "book": "Nnwom",
        "chapter": 23,
        "verse": 1,
        "reference": "Nnwom 23:1",
        "bible_text": "Awurade yɛ me hwɛfo; biribiara remhia me.",
        "confidence": 0.92,
        "method": "anchor",
        "original_phrase": "Awurade yɛ me hwɛfo",
    },
    "mɛtumi ayɛ biribiara": {
        "id": "hit-php413",
        "book": "Filipi",
        "chapter": 4,
        "verse": 13,
        "reference": "Filipi 4:13",
        "bible_text": "Mɛtumi ayɛ biribiara wɔ Kristo a ɔma me ahoɔden no mu.",
        "confidence": 0.95,
        "method": "anchor",
        "original_phrase": "Mɛtumi ayɛ biribiara",
    },
    "onyankopɔn na ɔhyehyɛ": {
        "id": "hit-rom828",
        "book": "Romafo",
        "chapter": 8,
        "verse": 28,
        "reference": "Romafo 8:28",
        "bible_text": "Na yɛhunu sɛ Onyankopɔn na ɔhyehyɛ biribiara ano ma wɔn a wɔdɔ no no na wɔafrɛ wɔn wɔ n'apɛde mu.",
        "confidence": 0.81,
        "method": "content_vector",
        "original_phrase": "Onyankopɔn na ɔhyehyɛ biribiara ano",
    },
    "mommra me nkyɛn": {
        "id": "hit-mt1128",
        "book": "Mateo",
        "chapter": 11,
        "verse": 28,
        "reference": "Mateo 11:28",
        "bible_text": "Mommra me nkyɛn, mo a monim mfɛ na mo a eho yɛ mo den, na mɛma mo ahome.",
        "confidence": 0.76,
        "method": "reference_vector",
        "original_phrase": "mommra me nkyɛn",
    },
    "nsuro na me ne wo": {
        "id": "hit-ys4110",
        "book": "Yesaia",
        "chapter": 41,
        "verse": 10,
        "reference": "Yesaia 41:10",
        "bible_text": "Nsuro, na me ne wo wɔ hɔ, mma w'akoma nntu, na mene wo Nyankopɔn. Mehyɛ wo den, nso meboa wo, nso mede me tenenee nifa mekura wo mu.",
        "confidence": 0.94,
        "method": "anchor",
        "original_phrase": "nsuro na me ne wo wɔ hɔ",
    },
    "awurade hyɛ me den": {
        "id": "hit-ps2811",
        "book": "Nnwom",
        "chapter": 28,
        "verse": 7,
        "reference": "Nnwom 28:7",
        "bible_text": "AWURADE yɛ me ahoɔden ne me kwɛn; m'akoma de no so gye to no mu. Na wɔaboa me, m'akoma sere anigyeɛ, na mede m'nnwom bɛda no ase.",
        "confidence": 0.83,
        "method": "content_vector",
        "original_phrase": "Awurade hyɛ me den",
    },
    "yesu bɔɔ n'ani su": {
        "id": "hit-jn1135",
        "book": "Yohane",
        "chapter": 11,
        "verse": 35,
        "reference": "Yohane 11:35",
        "bible_text": "Yesu bɔɔ n'ani asu.",
        "confidence": 0.97,
        "method": "anchor",
        "original_phrase": "Yesu bɔɔ n'ani asu",
    },
    "nhyira wɔ wɔn a": {
        "id": "hit-mt531",
        "book": "Mateo",
        "chapter": 5,
        "verse": 3,
        "reference": "Mateo 5:3",
        "bible_text": "Nhyira wɔ wɔn a wɔn honhom hia wɔn, efiri sɛ Onyankopɔn ahennie yɛ wɔn dea.",
        "confidence": 0.88,
        "method": "anchor",
        "original_phrase": "Nhyira wɔ wɔn a",
    },
}


class MockStreamingDetector:
    """
    Keyword-based scripture detector. Returns hits when input text contains
    known Twi phrases. Deduplicates within a session so each hit is only
    emitted once per session.

    SWAP: Replace with StreamingScriptureDetector from whisper_scanner.py
    once data files (twi_bible.db, *.faiss, *.json) are available.
    In backend/scanner/__init__.py, change get_detector() to return
    StreamingScriptureDetector(ScriptureScanner(...)) instead.
    """

    def __init__(self):
        # session_id → set of already-emitted hit IDs
        self._emitted: dict[str, set[str]] = {}
        # session_id → list of full hit dicts emitted so far (for WS replay)
        self._session_hits: dict[str, list[dict]] = {}
        # session_id → text chunks accumulated since the last detect() call
        self._pending_text: dict[str, list[str]] = {}

    def ingest(self, session_id: str, text: str, chunk_id: str = "") -> None:
        """Buffer text for this session — matches StreamingScriptureDetector's interface.
        `chunk_id` is accepted for parity but unused (mock has no provenance tracking)."""
        self._pending_text.setdefault(session_id, []).append(text)

    def detect(self, session_id: str) -> list[dict]:
        """Flush buffered text and run keyword matching against it."""
        pending = self._pending_text.pop(session_id, [])
        return self.update(session_id, " ".join(pending))

    def update(self, session_id: str, text: str) -> list[dict]:
        if session_id not in self._emitted:
            self._emitted[session_id] = set()
        if session_id not in self._session_hits:
            self._session_hits[session_id] = []

        text_lower = text.lower()
        new_hits = []

        for keyword, hit in KEYWORD_HITS.items():
            if keyword in text_lower and hit["id"] not in self._emitted[session_id]:
                self._emitted[session_id].add(hit["id"])
                self._session_hits[session_id].append(hit)
                new_hits.append(hit)
                log.info("Detected: %s (session=%s)", hit["reference"], session_id)

        return new_hits

    def get_session_hits(self, session_id: str) -> list[dict]:
        """Return all hits emitted so far for a session (for replay to new WS clients)."""
        return self._session_hits.get(session_id, [])

    def reset_session(self, session_id: str):
        self._emitted.pop(session_id, None)
        self._session_hits.pop(session_id, None)
