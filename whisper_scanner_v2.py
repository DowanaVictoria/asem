# # streaming_scripture_scanner.py

# import json
# import logging
# import re
# import sqlite3
# import time
# from collections import defaultdict, deque
# from dataclasses import dataclass, field, asdict
# from enum import Enum
# from typing import List, Optional, Dict, Tuple, Any

# import faiss
# from rapidfuzz import fuzz
# from sentence_transformers import SentenceTransformer

# from twi_number_converter.converter import TwiNumberConverter

# logging.basicConfig(level=logging.INFO)
# log = logging.getLogger("streaming-scanner")


# # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# # EMBEDDING MODEL REGISTRY
# # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

# EMBEDDING_MODELS = {
#     "minilm": {
#         "model_id": "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
#         "dim": 384,
#         "query_prefix": None,
#         "doc_prefix": None,
#     },
#     "me5-large": {
#         "model_id": "intfloat/multilingual-e5-large-instruct",
#         "dim": 1024,
#         "query_prefix": "Instruct: Retrieve Twi Bible verses relevant to this spoken phrase\nQuery: ",
#         "doc_prefix": None,  # instruct variant: no prefix needed for documents
#     },
#     "me5-base": {
#         "model_id": "intfloat/multilingual-e5-base",
#         "dim": 768,
#         "query_prefix": "query: ",
#         "doc_prefix": "passage: ",
#     },
# }


# # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# # HELPERS
# # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

# def clean_text_basic(text: str) -> str:
#     text = text.lower().strip()
#     text = text.replace("’", "'").replace("“", '"').replace("”", '"')
#     text = re.sub(r"\s+", " ", text)
#     return text.strip()


# def normalize_for_match(text: str) -> str:
#     text = clean_text_basic(text)
#     text = re.sub(r"[)\]\[{}]", "", text)

#     # orthographic normalization
#     text = text.replace("hwɛfoɔ", "hwɛfo")
#     text = text.replace("asomafoɔ", "asomafo")
#     text = text.replace("hebrifoɔ", "hebrifo")
#     text = text.replace("efesofoɔ", "efesofo")
#     text = text.replace("galatifoɔ", "galatifo")
#     text = text.replace("kolosefoɔ", "kolosefo")
#     text = text.replace("korintofoɔ", "korintofo")
#     text = text.replace("filipifoɔ", "filipifo")
#     text = text.replace("tesalonikafoɔ", "tesalonikafo")
#     text = text.replace("romanfoɔ", "romanfo")
#     text = text.replace("atemmufoɔ", "atemmufo")

#     # targeted normalization
#     text = text.replace("awurade ne me hwɛfo", "awurade yɛ me hwɛfo")

#     text = re.sub(r"\s+", " ", text).strip()
#     return text


# # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# # DATA STRUCTURES
# # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

# class DetectionMethod(str, Enum):
#     GAZETTEER = "gazetteer"
#     REFERENCE_VECTOR = "reference_vector"
#     CONTENT_VECTOR = "content_vector"
#     QUOTE_BOUNDARY = "quote_boundary"
#     DIRECT_FUZZY_DB = "direct_fuzzy_db"
#     ANCHOR = "anchor"
#     FUSED = "fused"


# @dataclass
# class ScriptureHit:
#     book: str
#     chapter: int
#     verse: int
#     verse_end: Optional[int] = None

#     original_phrase: str = ""
#     parsed_phrase: str = ""

#     char_start: int = 0
#     char_end: int = 0

#     confidence: float = 0.0
#     method: DetectionMethod = DetectionMethod.GAZETTEER

#     bible_text: Optional[str] = None
#     fuzzy_match_score: float = 0.0

#     evidence: Dict[str, Any] = field(default_factory=dict)

#     @property
#     def reference(self) -> str:
#         if self.verse_end and self.verse_end != self.verse:
#             return f"{self.book} {self.chapter}:{self.verse}-{self.verse_end}"
#         return f"{self.book} {self.chapter}:{self.verse}"

#     def to_dict(self):
#         d = asdict(self)
#         d["reference"] = self.reference
#         d["method"] = self.method.value
#         return d


# @dataclass
# class StableScriptureHit:
#     session_id: str
#     book: str
#     chapter: int
#     verse: int
#     verse_end: Optional[int]
#     confidence: float
#     occurrences: int
#     last_seen_ts: float
#     original_phrase: str = ""
#     bible_text: Optional[str] = None
#     evidence: Dict[str, Any] = field(default_factory=dict)
#     # Context fields for UI highlighting
#     context_snippet: str = ""   # ~12 words surrounding the matched phrase
#     phrase_start: int = 0       # char offset of match start within context_snippet
#     phrase_end: int = 0         # char offset of match end within context_snippet

#     @property
#     def reference(self) -> str:
#         if self.verse_end and self.verse_end != self.verse:
#             return f"{self.book} {self.chapter}:{self.verse}-{self.verse_end}"
#         return f"{self.book} {self.chapter}:{self.verse}"

#     def to_dict(self):
#         return asdict(self)


# # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# # BOOKS AND MARKERS
# # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

# BOOK_VARIANTS: Dict[str, List[str]] = {
#     "Gyenesis": ["genesis", "gyenesis", "jenesis", "mose nnwoma a edi kan"],
#     "Eksodɔs": ["eksodɔs", "eksodos", "mose nnwoma a ɛtɔ so mmienu"],
#     "Lewitikos": ["levitikos", "mose nnwoma a ɛtɔ so mmiɛnsa"],
#     "Numeri": ["numeri", "mose nnwoma a ɛtɔ so nan"],
#     "Deuteronomium": ["deuteronomium", "deuteronomi", "mose nnwoma a ɛtɔ so num"],
#     "Yosua": ["yosua", "josua"],
#     "Atemmufoɔ": ["atemmufoɔ", "atemmufo"],
#     "Rut": ["rut", "ruth"],
#     "1 Samuel": ["1 samuel", "odiyifo) samuel nnwoma a edi kan", "samuel nnwoma a edi kan"],
#     "2 Samuel": ["2 samuel", "odiyifo samuel nnwoma a ɛtɔ so mmienu", "samuel nnwoma a ɛtɔ so mmienu"],
#     "1 Ahemfo": ["1 ahemfo", "ahemfo nnwoma a edi kan"],
#     "2 Ahemfo": ["2 ahemfo", "ahemfo nnwoma a ɛtɔ so mmienu"],
#     "1 Berɛsosɛm": ["1 berɛsosɛm", "berɛsosɛm nnwoma a edi kan"],
#     "2 Berɛsosɛm": ["2 berɛsosɛm", "berɛsosɛm nnwoma a ɛtɔ so mmienu"],
#     "Ɛsra": ["ɛsra", "esra"],
#     "Nehemia": ["nehemia"],
#     "Ɛster": ["ɛster", "ester"],
#     "Yob": ["yob", "job"],
#     "Nnwom": ["nnwom", "dawid nnwom", "nnwom mu", "dwom", "nhwom", "dwom mu"],
#     "Mmɛbusɛm": ["mmɛbusɛm", "mmebusem"],
#     "Ɔsɛnkafo": ["ɔsɛnkafo", "osɛnkafo", "osenkafo"],
#     "Salomo Nnwom": ["salomo nnwom", "nnwom pa"],
#     "Yesaia": ["yesaia", "isaia", "odiyifo) isaia nnwoma"],
#     "Yeremia": ["yeremia", "jeremia"],
#     "Kwadwom": ["kwadwom"],
#     "Esekiel": ["esekiel", "ezekiel"],
#     "Daniel": ["daniel"],
#     "Hosea": ["hosea"],
#     "Yoel": ["yoel", "joel"],
#     "Amos": ["amos"],
#     "Obadia": ["obadia"],
#     "Yona": ["yona", "jona"],
#     "Mika": ["mika"],
#     "Nahum": ["nahum"],
#     "Habakuk": ["habakuk"],
#     "Sefania": ["sefania", "zefania"],
#     "Hagai": ["hagai"],
#     "Sakaria": ["sakaria", "zakaria"],
#     "Malaki": ["malaki"],
#     "Mateo": ["mattew", "mateo", "matthea", "mathew", "asempa no sɛdeɛ mateo twerɔ yɛ no", "mateo asempa"],
#     "Marko": ["marko", "marku", "mark", "asempa no sɛdeɛ marko twerɔ yɛ no", "marko asempa"],
#     "Luka": ["luka", "luke", "asempa no sɛdeɛ luk twerɔ yɛ no", "luka asempa"],
#     "Yohane": ["yohane asempa", "yohan", "yohane", "john", "asempa no yohane luk twerɔ yɛ no"],
#     "Asomafo": ["asomafoɔ", "asomafoɔ nnwoma", "asomafo nnwoma", "asomafo"],
#     "Romanfo": ["romanfoɔ nnwoma", "romafoɔ nnwoma", "romafo"],
#     "1 Korintofoɔ": ["1 korintofoɔ", "korintofoɔ nnwoma a edi kan"],
#     "2 Korintofoɔ": ["2 korintofoɔ", "korintofoɔ nnwoma a ɛtɔ so mmienu"],
#     "Galatifoɔ": ["galatifoɔ", "galatifo", "galatifoɔ nnwoma", "galatifo nnwoma"],
#     "Efesofoɔ": ["efesofoɔ", "efesofo", "efesofoɔ nnwoma", "efesofo nnwoma"],
#     "Filipi": ["filipi", "filipifo", "filipifoɔ nnwoma", "filipifo nnwoma"],
#     "Kolosefoɔ": ["kolosa", "kolosefo", "kolosefoɔ nnwoma", "kolosefo nnwoma"],
#     "1 Tesalonikafo": ["1 tesalonika", "tesalonikafoɔ nnwoma a edi kan"],
#     "2 Tesalonikafo": ["2 tesalonika", "tesalonikafoɔ nnwoma a ɛtɔ so mmienu"],
#     "1 Timoteo": ["1 timoteo", "timoteo nnwoma a edi kan"],
#     "2 Timoteo": ["2 timoteo", "timoteo nnwoma a ɛtɔ so mmienu"],
#     "Tito": ["tito"],
#     "Filemon": ["filemon"],
#     "Hebrifoɔ": ["hebrifoɔ", "hebrifo", "hebri", "hebrifoɔ nnwoma"],
#     "Yakobo": ["yakobo", "yakob", "yakobu", "yakobo asempa"],
#     "1 Petro": ["1 petro", "petro asempa a edi kan"],
#     "2 Petro": ["2 petro", "petro asempa a ɛtɔ so mmienu"],
#     "1 Yohane": ["1 yohane", "yohane asempa a edi kan"],
#     "2 Yohane": ["2 yohane", "yohane asempa a ɛtɔ so mmienu"],
#     "3 Yohane": ["3 yohane", "yohane asempa a ɛtɔ so mmiɛnsa"],
#     "Yuda": ["yuda", "juda"],
#     "Adiyisɛm": ["yohane adiyisɛm", "nnyinaso", "adiyisɛm"],
# }

# CHAPTER_WORDS = ["titsire", "titirim", "ti", "chapta", "kyapta", "etiri", "etire", "dwoodwoɔ", "eti", "ne ti"]
# VERSE_WORDS = ["aba", "nkyekyɛmu", "nkyekyemu", "nkyekye", "vɛse", "verse", "kasamu"]

# QUOTE_INTRO_WORDS = [
#     "sɛ", "ka sɛ", "twerɛ sɛ", "kyerɛ sɛ", "wɔ mu sɛ",
#     "kyerɛw sɛ", "ka kyerɛ yɛn sɛ", "yɛnkenkan", "nkenkan",
#     "wokenkan", "watwerɔ wɔ"
# ]

# QUOTE_END_WORDS = ["enti", "nti", "yi", "no", "nso", "wei", "deɛ"]

# BIBLE_KEYWORDS = [
#     "onyankopɔn", "awurade", "yesu", "kristo", "honhom kronkron",
#     "sunsum kronkron", "soro ahenni", "nkwa", "owu", "bɔne",
#     "adom", "gyidi", "ɔdɔ", "asomdwoe", "nkwagye", "asɛmpa"
# ]


# def _build_book_regex() -> re.Pattern:
#     all_variants = []
#     for canonical, variants in BOOK_VARIANTS.items():
#         all_variants.append(canonical)
#         all_variants.extend(variants)
#     all_variants = sorted(set(v.lower().strip() for v in all_variants), key=len, reverse=True)
#     pattern = "|".join(re.escape(v) for v in all_variants)
#     return re.compile(rf"\b({pattern})\b", re.IGNORECASE)


# def _variant_to_canonical(variant: str) -> str:
#     v = variant.lower().strip()
#     for canonical, variants in BOOK_VARIANTS.items():
#         if v == canonical.lower():
#             return canonical
#         if v in [x.lower().strip() for x in variants]:
#             return canonical
#     return variant.title()


# BOOK_RE = _build_book_regex()


# # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# # CORE SCANNER
# # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

# class ScriptureScanner:
#     def __init__(
#         self,
#         bible_db_path: str,
#         reference_index_path: str,
#         reference_metadata_path: str,
#         content_index_path: str,
#         content_metadata_path: str,
#         embedding_model: str = "me5-large",
#         reference_threshold: float = 0.72,
#         content_threshold: float = 0.72,
#         top_k: int = 5,
#         model=None,
#     ):
#         self.conn = sqlite3.connect(bible_db_path, check_same_thread=False)
#         self.conn.row_factory = sqlite3.Row

#         model_cfg = EMBEDDING_MODELS.get(embedding_model, EMBEDDING_MODELS["me5-large"])
#         self._query_prefix = model_cfg["query_prefix"]

#         if model is not None:
#             self.model = model
#             log.info("Using preloaded embedding model")
#         else:
#             model_id = model_cfg["model_id"]
#             log.info("Loading embedding model: %s (%s)", embedding_model, model_id)
#             self.model = SentenceTransformer(model_id)

#         self.reference_index = faiss.read_index(reference_index_path)
#         self.content_index = faiss.read_index(content_index_path)

#         with open(reference_metadata_path, "r", encoding="utf-8") as f:
#             self.reference_metadata = json.load(f)

#         with open(content_metadata_path, "r", encoding="utf-8") as f:
#             self.content_metadata = json.load(f)

#         self.reference_threshold = reference_threshold
#         self.content_threshold = content_threshold
#         self.top_k = top_k

#         self.twi_converter = TwiNumberConverter()

#         self._chapter_re = re.compile(r"\b(" + "|".join(re.escape(w) for w in CHAPTER_WORDS) + r")\b", re.IGNORECASE)
#         self._verse_re = re.compile(r"\b(" + "|".join(re.escape(w) for w in VERSE_WORDS) + r")\b", re.IGNORECASE)
#         self._quote_intro_re = re.compile(r"\b(" + "|".join(re.escape(w) for w in QUOTE_INTRO_WORDS) + r")\b", re.IGNORECASE)
#         self._quote_end_re = re.compile(r"\b(" + "|".join(re.escape(w) for w in QUOTE_END_WORDS) + r")\b", re.IGNORECASE)
#         self._keyword_re = re.compile(r"\b(" + "|".join(re.escape(w) for w in BIBLE_KEYWORDS) + r")\b", re.IGNORECASE)

#         self._encode_cache: Dict[str, Any] = {}

#     # ─────────────────────────────────────────────────────────
#     # NORMALIZATION
#     # ─────────────────────────────────────────────────────────

#     def normalize_numbers(self, text: str) -> str:
#         return self._replace_twi_numbers_with_digits(text)

#     def _replace_twi_numbers_with_digits(self, text: str) -> str:
#         # Hyphens in compound Twi numbers (e.g. "du-nsia" = 16) are not
#         # recognised by the converter without hyphens stripped.
#         result = text.replace("-", "")

#         # Words the converter wrongly identifies as numbers.
#         _FALSE_POSITIVES = {"ne", "a", "o", "e"}

#         extracted = self.twi_converter.extract_numbers(result)
#         lower_result = result.lower()
#         positions = []

#         for twi_text, digit_value in extracted:
#             core = twi_text.lower().strip()
#             if core in _FALSE_POSITIVES:
#                 continue

#             idx = lower_result.find(core)
#             if idx < 0:
#                 continue

#             # Detect repeated-word pattern: "baako baako", "mienu mienu", etc.
#             # These mean chapter N verse N (two separate 1s, 2s…), not a
#             # higher compound.  Split them into individual replacements.
#             words_in_span = core.split()
#             if (len(words_in_span) == 2
#                     and words_in_span[0] == words_in_span[1]
#                     and self.twi_converter.is_twi_number(words_in_span[0])):
#                 single_val = self.twi_converter.convert_to_digit(words_in_span[0])
#                 if single_val is not None:
#                     # First word
#                     positions.append((idx, idx + len(words_in_span[0]), str(single_val)))
#                     # Second word (skip the space between them)
#                     second_start = idx + len(words_in_span[0]) + 1
#                     positions.append((second_start, second_start + len(words_in_span[1]), str(single_val)))
#                 continue

#             positions.append((idx, idx + len(core), str(digit_value)))

#         # Apply replacements right-to-left so earlier offsets stay valid
#         for start, end, repl in sorted(positions, key=lambda x: x[0], reverse=True):
#             result = result[:start] + repl + result[end:]

#         return result

#     def _extract_digit_numbers(self, text: str) -> List[int]:
#         return [int(x) for x in re.findall(r"\b\d+\b", text)]

#     def _sliding_windows(self, text: str, window_words: int = 15, step_words: int = 5) -> List[Tuple[str, int]]:
#         words = text.split()
#         if not words:
#             return []
#         if len(words) <= window_words:
#             return [(text, 0)]
#         windows = []
#         for i in range(0, len(words) - window_words + 1, step_words):
#             windows.append((" ".join(words[i:i + window_words]), i))
#         return windows

#     def _stream_windows(self, text: str) -> List[Tuple[str, int]]:
#         """
#         Better for real-time ASR:
#         combine multiple short and medium overlapping windows.
#         """
#         windows = []
#         seen = set()

#         for size, step in [(3, 1), (4, 1), (5, 1), (6, 2), (8, 2), (12, 4), (30, 12)]:
#             for w, i in self._sliding_windows(text, size, step):
#                 key = (w, i)
#                 if key not in seen:
#                     seen.add(key)
#                     windows.append((w, i))
#         return windows

#     # ─────────────────────────────────────────────────────────
#     # PUBLIC SCAN
#     # ─────────────────────────────────────────────────────────

#     def scan(self, transcript: str) -> List[ScriptureHit]:
#         self._encode_cache = {}
#         scan_start = time.perf_counter()
#         normalized = self.normalize_numbers(transcript)
#         all_hits: List[ScriptureHit] = []
#         timings: Dict[str, float] = {}

#         t = time.perf_counter()
#         layer0 = self._layer_anchor_phrases(normalized, transcript)
#         timings["layer0_anchor"] = time.perf_counter() - t
#         all_hits.extend(layer0)

#         t = time.perf_counter()
#         layer1 = self._layer1_gazetteer(normalized, transcript)
#         timings["layer1_gazetteer"] = time.perf_counter() - t
#         all_hits.extend(layer1)

#         # Early-exit: explicit reference found (book + chapter + verse) — skip embedding layers
#         if any(h.confidence >= 0.85 for h in layer1):
#             t = time.perf_counter()
#             layer6 = self._layer_direct_fuzzy_db(normalized, transcript)
#             timings["layer6_fuzzy"] = time.perf_counter() - t
#             all_hits.extend(layer6)
#             total = time.perf_counter() - scan_start
#             timings["total"] = total
#             log.info("[scanner] early-exit (explicit ref) | words=%d | %s | total=%.3fs",
#                      len(normalized.split()),
#                      " ".join(f"{k}={v*1000:.1f}ms" for k, v in timings.items() if k != "total"),
#                      total)
#             return self._layer5_fuse(all_hits)

#         # Short-input gate: too few words for vector search to be meaningful
#         word_count = len(normalized.split())
#         if word_count >= 6:
#             t = time.perf_counter()
#             layer2 = self._layer2_reference_vector(normalized, transcript)
#             timings["layer2_ref_vec"] = time.perf_counter() - t
#             all_hits.extend(layer2)

#             t = time.perf_counter()
#             layer3 = self._layer3_content_vector(normalized, transcript)
#             timings["layer3_content_vec"] = time.perf_counter() - t
#             all_hits.extend(layer3)
#         else:
#             timings["layer2_ref_vec"] = 0.0
#             timings["layer3_content_vec"] = 0.0

#         t = time.perf_counter()
#         layer4 = self._layer4_quote_boundaries(normalized, transcript)
#         timings["layer4_quotes"] = time.perf_counter() - t
#         all_hits.extend(layer4)

#         t = time.perf_counter()
#         layer5 = self._layer_short_quote_fuzzy(normalized, transcript)
#         timings["layer5_short_fuzzy"] = time.perf_counter() - t
#         all_hits.extend(layer5)

#         t = time.perf_counter()
#         layer6 = self._layer_direct_fuzzy_db(normalized, transcript)
#         timings["layer6_fuzzy"] = time.perf_counter() - t
#         all_hits.extend(layer6)

#         final = self._layer5_fuse(all_hits)
#         total = time.perf_counter() - scan_start
#         timings["total"] = total
#         log.info("[scanner] words=%d hits=%d cache_hits=%d | %s | total=%.3fs",
#                  word_count,
#                  len(final),
#                  sum(1 for _ in self._encode_cache),
#                  " ".join(f"{k}={v*1000:.1f}ms" for k, v in timings.items() if k != "total"),
#                  total)
#         return final

#     # ─────────────────────────────────────────────────────────
#     # LAYER 0: ANCHOR PHRASES
#     # ─────────────────────────────────────────────────────────

#     def _layer_anchor_phrases(self, normalized_text: str, original_text: str) -> List[ScriptureHit]:
#         hits = []

#         anchors = {
#             "awurade yɛ me hwɛfo": ("Nnwom", 23, 1),
#             "awurade ne me hwɛfo": ("Nnwom", 23, 1),
#             "onyankopɔn dɔɔ wiase yi": ("Yohane", 3, 16),
#             # Alternative Twi rendering of John 3:16
#             "ɔdɔ a onyankopɔn wɔ ma wiase": ("Yohane", 3, 16),
#             "onyankopɔn wɔ ma wiase yi so": ("Yohane", 3, 16),
#             "mɛtumi ayɛ biribiara": ("Filipi", 4, 13),
#         }

#         text_norm = normalize_for_match(normalized_text)

#         for phrase, (book, chapter, verse) in anchors.items():
#             if phrase in text_norm:
#                 hits.append(
#                     ScriptureHit(
#                         book=book,
#                         chapter=chapter,
#                         verse=verse,
#                         original_phrase=original_text,
#                         parsed_phrase=normalized_text,
#                         confidence=0.99,
#                         method=DetectionMethod.ANCHOR,
#                         evidence={
#                             "layer": "anchor_phrase",
#                             "matched_anchor": phrase
#                         }
#                     )
#                 )
#         return hits

#     # ─────────────────────────────────────────────────────────
#     # LAYER 1: GAZETTEER
#     # ─────────────────────────────────────────────────────────

#     # def _layer1_gazetteer(self, normalized_text: str, original_text: str) -> List[ScriptureHit]:
#     #     hits = []

#     #     for match in BOOK_RE.finditer(normalized_text):
#     #         book_raw = match.group(1)
#     #         book = _variant_to_canonical(book_raw)

#     #         after_start = match.end()
#     #         after_end = min(len(normalized_text), after_start + 120)
#     #         after_text = normalized_text[after_start:after_end]

#     #         numbers = self._extract_digit_numbers(after_text)
#     #         has_chapter_word = bool(self._chapter_re.search(after_text[:80]))
#     #         has_verse_word = bool(self._verse_re.search(after_text[:80]))

#     #         chapter = 1
#     #         verse = 1
#     #         verse_end = None

#     #         range_match = re.search(r"(\d+)\s*[-]\s*(\d+)", after_text)
#     #         kosi_match = re.search(r"(\d+)\s+kɔsi\s+(\d+)", after_text)

#     #         if len(numbers) >= 2:
#     #             chapter = numbers[0]
#     #             verse = numbers[1]
#     #         elif len(numbers) == 1:
#     #             chapter = numbers[0]

#     #         if range_match:
#     #             verse = int(range_match.group(1))
#     #             verse_end = int(range_match.group(2))
#     #         elif kosi_match:
#     #             verse = int(kosi_match.group(1))
#     #             verse_end = int(kosi_match.group(2))

#     #         ref_end = min(len(original_text), match.end() + 80)
#     #         original_phrase = original_text[match.start():ref_end].strip()
#     #         parsed_phrase = normalized_text[match.start():min(len(normalized_text), match.end() + 80)].strip()

#     #         confidence = 0.55
#     #         if numbers:
#     #             confidence += 0.18
#     #         if len(numbers) >= 2:
#     #             confidence += 0.1
#     #         if has_chapter_word:
#     #             confidence += 0.07
#     #         if has_verse_word:
#     #             confidence += 0.07
#     #         if verse_end:
#     #             confidence += 0.05

#     #         hits.append(
#     #             ScriptureHit(
#     #                 book=book,
#     #                 chapter=chapter,
#     #                 verse=verse,
#     #                 verse_end=verse_end,
#     #                 original_phrase=original_phrase,
#     #                 parsed_phrase=parsed_phrase,
#     #                 confidence=min(confidence, 1.0),
#     #                 method=DetectionMethod.GAZETTEER,
#     #                 evidence={
#     #                     "book_raw": book_raw,
#     #                     "numbers": numbers,
#     #                     "has_chapter_word": has_chapter_word,
#     #                     "has_verse_word": has_verse_word,
#     #                 },
#     #             )
#     #         )

#     #     return hits
    
#     def _layer1_gazetteer(self, normalized_text: str, original_text: str) -> List[ScriptureHit]:
#         hits = []

#         for match in BOOK_RE.finditer(normalized_text):
#             book_raw = match.group(1)
#             book = _variant_to_canonical(book_raw)

#             # Look-ahead window to find Chapter/Verse digits
#             after_start = match.end()
#             after_end = min(len(normalized_text), after_start + 100)
#             after_text = normalized_text[after_start:after_end]

#             # Extract digits (Ensure TwiNumberConverter has already run in scan())
#             numbers = self._extract_digit_numbers(after_text)
#             has_chapter_word = bool(self._chapter_re.search(after_text[:40]))
#             has_verse_word = bool(self._verse_re.search(after_text[:80]))

#             chapter, verse, verse_end = None, None, None
#             confidence = 0.45  # Base confidence for just a book name

#             # Logic: Only assign numbers if they actually exist in this window
#             if len(numbers) >= 2:
#                 chapter = numbers[0]
#                 verse = numbers[1]
#                 confidence += 0.45  # Boost to ~0.85 (Triggers Fast Path)
                
#                 # Check for ranges (e.g., 23:1-5)
#                 range_match = re.search(r"(\d+)\s*[-]\s*(\d+)", after_text)
#                 if range_match:
#                     verse_end = int(range_match.group(2))
#                     confidence += 0.05
#             elif len(numbers) == 1:
#                 chapter = numbers[0]
#                 verse = 1  # Placeholder
#                 confidence += 0.15  # Total ~0.60 (Will wait for next chunk)
#             else:
#                 # If no numbers follow "Mateo", we don't emit a hit.
#                 # This prevents the "Matthew 1:1" overshoot.
#                 continue

#             # Twi structural boosts
#             if has_chapter_word: confidence += 0.05
#             if has_verse_word:   confidence += 0.05

#             ref_end = min(len(original_text), match.end() + 80)
#             hits.append(
#                 ScriptureHit(
#                     book=book,
#                     chapter=chapter,
#                     verse=verse,
#                     verse_end=verse_end,
#                     original_phrase=original_text[match.start():ref_end].strip(),
#                     parsed_phrase=normalized_text[match.start():match.end() + 80].strip(),
#                     char_start=match.start(),
#                     char_end=ref_end,
#                     confidence=round(min(confidence, 0.98), 4),
#                     method=DetectionMethod.GAZETTEER,
#                     evidence={
#                         "book_raw": book_raw,
#                         "numbers": numbers,
#                         "has_chapter_word": has_chapter_word,
#                         "has_verse_word": has_verse_word,
#                     }
#                 )
#             )
#         return hits
        
    

#     # ─────────────────────────────────────────────────────────
#     # LAYER 2: REFERENCE VECTOR
#     # ─────────────────────────────────────────────────────────

#     def _layer2_reference_vector(self, normalized_text: str, original_text: str) -> List[ScriptureHit]:
#         hits = []
#         seen = set()

#         # -- original per-window encode (kept for reference) --
#         # for window_text, _ in self._stream_windows(normalized_text):
#         #     if len(window_text.split()) <= 3:
#         #         continue
#         #     vec = self._encode_query(window_text)
#         #     scores, indices = self.reference_index.search(vec, max(self.top_k, 10))
#         #     for score, idx in zip(scores[0], indices[0]):
#         #         if idx < 0 or score < self.reference_threshold:
#         #             continue
#         #         meta = self.reference_metadata[idx]
#         #         key = (meta["canonical_book"], meta["chapter"], meta["verse"], meta.get("verse_end"))
#         #         if key in seen:
#         #             continue
#         #         seen.add(key)
#         #         hits.append(ScriptureHit(
#         #             book=meta["canonical_book"], chapter=meta["chapter"],
#         #             verse=meta["verse"], verse_end=meta.get("verse_end"),
#         #             original_phrase=window_text, parsed_phrase=window_text,
#         #             confidence=float(score), method=DetectionMethod.REFERENCE_VECTOR,
#         #             evidence={"reference_text": meta.get("reference_text"),
#         #                       "reference_format": meta.get("reference_format"),
#         #                       "faiss_score": round(float(score), 4)},
#         #         ))

#         all_windows = [
#             (w, i) for w, i in self._stream_windows(normalized_text)
#             if len(w.split()) > 3
#         ]
#         self._encode_batch([w for w, _ in all_windows])

#         for window_text, _ in all_windows:
#             vec = self._encode_query(window_text)
#             scores, indices = self.reference_index.search(vec, max(self.top_k, 10))

#             for score, idx in zip(scores[0], indices[0]):
#                 if idx < 0 or score < self.reference_threshold:
#                     continue

#                 meta = self.reference_metadata[idx]
#                 key = (
#                     meta["canonical_book"],
#                     meta["chapter"],
#                     meta["verse"],
#                     meta.get("verse_end"),
#                 )
#                 if key in seen:
#                     continue
#                 seen.add(key)

#                 hits.append(
#                     ScriptureHit(
#                         book=meta["canonical_book"],
#                         chapter=meta["chapter"],
#                         verse=meta["verse"],
#                         verse_end=meta.get("verse_end"),
#                         original_phrase=window_text,
#                         parsed_phrase=window_text,
#                         confidence=float(score),
#                         method=DetectionMethod.REFERENCE_VECTOR,
#                         evidence={
#                             "reference_text": meta.get("reference_text"),
#                             "reference_format": meta.get("reference_format"),
#                             "faiss_score": round(float(score), 4),
#                         },
#                     )
#                 )
#         return hits

#     # ─────────────────────────────────────────────────────────
#     # LAYER 3: CONTENT VECTOR
#     # ─────────────────────────────────────────────────────────

#     def _layer3_content_vector(self, normalized_text: str, original_text: str) -> List[ScriptureHit]:
#         hits = []
#         seen = set()

#         # -- original per-window encode (kept for reference) --
#         # for window_text, _ in self._stream_windows(normalized_text):
#         #     if len(window_text.split()) <= 3:
#         #         continue
#         #     vec = self._encode_query(window_text)
#         #     scores, indices = self.content_index.search(vec, max(self.top_k, 20))
#         #     for score, idx in zip(scores[0], indices[0]):
#         #         if idx < 0 or score < self.content_threshold:
#         #             continue
#         #         meta = self.content_metadata[idx]
#         #         verse = meta.get("verse", meta.get("verse_start"))
#         #         verse_end = meta.get("verse_end")
#         #         key = (meta["canonical_book"], meta["chapter"], verse, verse_end)
#         #         if key in seen:
#         #             continue
#         #         seen.add(key)
#         #         hits.append(ScriptureHit(
#         #             book=meta["canonical_book"], chapter=meta["chapter"],
#         #             verse=verse, verse_end=verse_end,
#         #             original_phrase=window_text, parsed_phrase=window_text,
#         #             confidence=float(score), method=DetectionMethod.CONTENT_VECTOR,
#         #             evidence={"faiss_score": round(float(score), 4), "content_text": meta.get("text", "")},
#         #         ))

#         all_windows = [
#             (w, i) for w, i in self._stream_windows(normalized_text)
#             if len(w.split()) > 3
#         ]
#         self._encode_batch([w for w, _ in all_windows])

#         for window_text, _ in all_windows:
#             vec = self._encode_query(window_text)
#             scores, indices = self.content_index.search(vec, max(self.top_k, 20))

#             for score, idx in zip(scores[0], indices[0]):
#                 if idx < 0 or score < self.content_threshold:
#                     continue

#                 meta = self.content_metadata[idx]
#                 verse = meta.get("verse", meta.get("verse_start"))
#                 verse_end = meta.get("verse_end")
#                 key = (meta["canonical_book"], meta["chapter"], verse, verse_end)

#                 if key in seen:
#                     continue
#                 seen.add(key)

#                 hits.append(
#                     ScriptureHit(
#                         book=meta["canonical_book"],
#                         chapter=meta["chapter"],
#                         verse=verse,
#                         verse_end=verse_end,
#                         original_phrase=window_text,
#                         parsed_phrase=window_text,
#                         confidence=float(score),
#                         method=DetectionMethod.CONTENT_VECTOR,
#                         evidence={
#                             "faiss_score": round(float(score), 4),
#                             "content_text": meta.get("text", ""),
#                         },
#                     )
#                 )
#         return hits

#     # ─────────────────────────────────────────────────────────
#     # LAYER 4: QUOTE BOUNDARY
#     # ─────────────────────────────────────────────────────────

#     def _layer4_quote_boundaries(self, normalized_text: str, original_text: str) -> List[ScriptureHit]:
#         hits = []
#         seen = set()

#         for intro_match in self._quote_intro_re.finditer(normalized_text):
#             quote_start = intro_match.end()
#             remaining = normalized_text[quote_start:]

#             end_match = self._quote_end_re.search(remaining)
#             quote_text = remaining[:end_match.start()].strip() if end_match else remaining[:120].strip()

#             if len(quote_text.split()) < 4:
#                 continue

#             keyword_count = len(self._keyword_re.findall(quote_text))

#             vec = self._encode_query(quote_text)
#             scores, indices = self.content_index.search(vec, 10)

#             for score, idx in zip(scores[0], indices[0]):
#                 if idx < 0:
#                     continue

#                 threshold = self.content_threshold + 0.05
#                 if keyword_count >= 2:
#                     threshold -= 0.03
#                 if score < threshold:
#                     continue

#                 meta = self.content_metadata[idx]
#                 verse = meta.get("verse", meta.get("verse_start"))
#                 verse_end = meta.get("verse_end")
#                 key = (meta["canonical_book"], meta["chapter"], verse, verse_end)

#                 if key in seen:
#                     continue
#                 seen.add(key)

#                 hits.append(
#                     ScriptureHit(
#                         book=meta["canonical_book"],
#                         chapter=meta["chapter"],
#                         verse=verse,
#                         verse_end=verse_end,
#                         original_phrase=quote_text[:150],
#                         parsed_phrase=quote_text[:150],
#                         confidence=min(float(score) * (1 + keyword_count * 0.05), 1.0),
#                         method=DetectionMethod.QUOTE_BOUNDARY,
#                         evidence={
#                             "intro_word": intro_match.group(1),
#                             "keyword_count": keyword_count,
#                             "faiss_score": round(float(score), 4),
#                         },
#                     )
#                 )
#         return hits

#     # ─────────────────────────────────────────────────────────
#     # LAYER 5: SHORT QUOTE FUZZY
#     # ─────────────────────────────────────────────────────────

#     def _layer_short_quote_fuzzy(self, normalized_text: str, original_text: str) -> List[ScriptureHit]:
#         hits = []
#         seen = set()

#         windows = self._sliding_windows(normalized_text, 3, 1)
#         windows += self._sliding_windows(normalized_text, 4, 1)
#         windows += self._sliding_windows(normalized_text, 5, 1)

#         # -- original per-window encode (kept for reference) --
#         # for window_text, _ in windows:
#         #     if len(window_text.split()) < 3:
#         #         continue
#         #     window_norm = normalize_for_match(window_text)
#         #     vec = self._encode_query(window_text)
#         #     scores, indices = self.content_index.search(vec, 20)

#         self._encode_batch([w for w, _ in windows if len(w.split()) >= 3])

#         for window_text, _ in windows:
#             if len(window_text.split()) < 3:
#                 continue

#             window_norm = normalize_for_match(window_text)

#             vec = self._encode_query(window_text)
#             scores, indices = self.content_index.search(vec, 20)

#             for score, idx in zip(scores[0], indices[0]):
#                 if idx < 0:
#                     continue

#                 meta = self.content_metadata[idx]
#                 key = (
#                     meta["canonical_book"],
#                     meta["chapter"],
#                     meta.get("verse", meta.get("verse_start")),
#                     meta.get("verse_end"),
#                 )
#                 if key in seen:
#                     continue

#                 verse_text = meta.get("text", "")
#                 verse_norm = normalize_for_match(verse_text)

#                 fuzzy_score = fuzz.token_set_ratio(window_norm, verse_norm) / 100.0

#                 if fuzzy_score >= 0.88:
#                     seen.add(key)
#                     verse = meta.get("verse", meta.get("verse_start"))
#                     verse_end = meta.get("verse_end")
#                     confidence = min(max(float(score), fuzzy_score) + 0.15, 1.0)

#                     hits.append(
#                         ScriptureHit(
#                             book=meta["canonical_book"],
#                             chapter=meta["chapter"],
#                             verse=verse,
#                             verse_end=verse_end,
#                             original_phrase=window_text,
#                             parsed_phrase=window_text,
#                             confidence=confidence,
#                             method=DetectionMethod.CONTENT_VECTOR,
#                             evidence={
#                                 "layer": "short_quote_fuzzy",
#                                 "faiss_score": round(float(score), 4),
#                                 "fuzzy_score": round(fuzzy_score, 4),
#                                 "matched_text": verse_text[:200],
#                             },
#                         )
#                     )
#         return hits

#     # ─────────────────────────────────────────────────────────
#     # LAYER 6: DIRECT FUZZY DB
#     # ─────────────────────────────────────────────────────────

#     def _layer_direct_fuzzy_db(self, normalized_text: str, original_text: str) -> List[ScriptureHit]:
#         hits = []
#         query_norm = normalize_for_match(normalized_text)
#         if len(query_norm.split()) < 3:
#             return hits

#         cur = self.conn.execute("SELECT book, chapter, verse, text FROM verses")
#         rows = cur.fetchall()

#         scored = []

#         for row in rows:
#             verse_text = row["text"]
#             verse_norm = normalize_for_match(verse_text)

#             # Skip very short verses — they trivially score high on partial_ratio
#             # against any long input (e.g. "Nni awu." = Deut 5:17, just 2 words)
#             if len(verse_norm.split()) < 5:
#                 continue

#             token_score = fuzz.token_set_ratio(query_norm, verse_norm) / 100.0
#             partial_score = fuzz.partial_ratio(query_norm, verse_norm) / 100.0
#             lexical_score = max(token_score, partial_score * 0.97)

#             if query_norm in verse_norm:
#                 lexical_score = min(1.0, lexical_score + 0.08)

#             if lexical_score >= 0.72:
#                 scored.append((lexical_score, row["book"], row["chapter"], row["verse"], verse_text))

#         scored.sort(reverse=True, key=lambda x: x[0])

#         for lexical_score, book, chapter, verse, verse_text in scored[:10]:
#             hits.append(
#                 ScriptureHit(
#                     book=book,
#                     chapter=chapter,
#                     verse=verse,
#                     original_phrase=original_text,
#                     parsed_phrase=normalized_text,
#                     confidence=float(lexical_score),
#                     method=DetectionMethod.DIRECT_FUZZY_DB,
#                     evidence={
#                         "layer": "direct_fuzzy_db",
#                         "lexical_score": round(float(lexical_score), 4),
#                         "matched_text": verse_text[:200],
#                     },
#                 )
#             )

#         return hits

#     # ─────────────────────────────────────────────────────────
#     # FUSION
#     # ─────────────────────────────────────────────────────────

#     def _layer5_fuse(self, all_hits: List[ScriptureHit]) -> List[ScriptureHit]:
#         METHOD_PRIORS = {
#             DetectionMethod.GAZETTEER: 0.80,
#             DetectionMethod.REFERENCE_VECTOR: 0.72,
#             DetectionMethod.CONTENT_VECTOR: 0.60,
#             DetectionMethod.QUOTE_BOUNDARY: 0.68,
#             DetectionMethod.DIRECT_FUZZY_DB: 0.82,
#             DetectionMethod.ANCHOR: 0.95,
#         }

#         groups: Dict[Tuple, List[ScriptureHit]] = {}
#         for hit in all_hits:
#             key = (hit.book, hit.chapter, hit.verse, hit.verse_end)
#             groups.setdefault(key, []).append(hit)

#         final_hits: List[ScriptureHit] = []

#         for (book, chapter, verse, verse_end), group in groups.items():
#             methods_used = set(h.method for h in group)
#             num_methods = len(methods_used)

#             best_hit = sorted(
#                 group,
#                 key=lambda h: (
#                     h.method == DetectionMethod.ANCHOR,
#                     h.method == DetectionMethod.GAZETTEER,
#                     h.method == DetectionMethod.DIRECT_FUZZY_DB,
#                     h.method == DetectionMethod.REFERENCE_VECTOR,
#                     h.confidence
#                 ),
#                 reverse=True,
#             )[0]

#             bible_text = self._lookup_verse_or_range(book, chapter, verse, verse_end)

#             fuzzy_score = 0.0
#             partial_score = 0.0
#             overlap_score = 0.0

#             if bible_text:
#                 spoken_norm = normalize_for_match(best_hit.original_phrase)
#                 verse_norm = normalize_for_match(bible_text)

#                 fuzzy_score = fuzz.token_set_ratio(spoken_norm, verse_norm) / 100.0
#                 partial_score = fuzz.partial_ratio(spoken_norm, verse_norm) / 100.0

#                 spoken_tokens = set(spoken_norm.split())
#                 verse_tokens = set(verse_norm.split())
#                 if spoken_tokens:
#                     overlap_score = len(spoken_tokens & verse_tokens) / len(spoken_tokens)

#             lexical_support = max(fuzzy_score, partial_score * 0.95, overlap_score * 0.9)

#             phrase = normalize_for_match(best_hit.parsed_phrase or best_hit.original_phrase)
#             structural_support = 0.0

#             has_book = False
#             for canonical, variants in BOOK_VARIANTS.items():
#                 candidates = [canonical] + variants
#                 if any(v.lower() in phrase for v in candidates):
#                     has_book = True
#                     break
#             if has_book:
#                 structural_support += 0.35

#             if self._chapter_re.search(phrase):
#                 structural_support += 0.20
#             if self._verse_re.search(phrase):
#                 structural_support += 0.20
#             if re.search(r"\b\d+\b", phrase):
#                 structural_support += 0.15
#             if re.search(r"\d+\s*[-]\s*\d+", phrase) or "kɔsi" in phrase or "firi" in phrase:
#                 structural_support += 0.10

#             structural_support = min(structural_support, 1.0)

#             max_method_score = max(h.confidence for h in group)
#             avg_method_score = sum(h.confidence for h in group) / len(group)
#             avg_prior = sum(METHOD_PRIORS.get(h.method, 0.55) for h in group) / len(group)

#             if num_methods >= 4:
#                 agreement_support = 1.0
#             elif num_methods == 3:
#                 agreement_support = 0.82
#             elif num_methods == 2:
#                 agreement_support = 0.62
#             else:
#                 agreement_support = 0.38

#             phrase_len = len(normalize_for_match(best_hit.original_phrase).split())

#             combined = (
#                 0.22 * max_method_score +
#                 0.13 * avg_method_score +
#                 0.18 * avg_prior +
#                 0.27 * lexical_support +
#                 0.10 * structural_support +
#                 0.10 * agreement_support
#             )

#             if num_methods >= 3:
#                 combined *= 1.10
#             elif num_methods == 2:
#                 combined *= 1.05

#             if lexical_support > 0.90:
#                 combined += 0.08
#             elif lexical_support > 0.75:
#                 combined += 0.04

#             if structural_support > 0.70:
#                 combined += 0.05

#             if lexical_support < 0.20:
#                 combined *= 0.35
#             elif lexical_support < 0.35:
#                 combined *= 0.50
#             elif lexical_support < 0.50:
#                 combined *= 0.70
#             elif lexical_support < 0.60:
#                 combined *= 0.82

#             if num_methods == 1:
#                 combined *= 0.88

#             if phrase_len <= 5 and structural_support < 0.30:
#                 combined *= 0.72

#             if methods_used == {DetectionMethod.CONTENT_VECTOR}:
#                 if lexical_support < 0.50:
#                     combined *= 0.70
#                 if phrase_len <= 5:
#                     combined *= 0.82

#             if methods_used == {DetectionMethod.QUOTE_BOUNDARY} and lexical_support < 0.55:
#                 combined *= 0.78

#             if methods_used == {DetectionMethod.GAZETTEER}:
#                 if structural_support >= 0.50:
#                     pass
#                 elif lexical_support < 0.35:
#                     combined *= 0.80

#             if DetectionMethod.ANCHOR in methods_used:
#                 combined = max(combined, 0.96)

#             # When the GAZETTEER extracted a full chapter+verse reference
#             # (confidence ≥ 0.85), the lexical support penalty is inappropriate:
#             # the speaker literally said "Book chapter X verse Y", which has no
#             # word overlap with the verse content.  Trust the explicit reference.
#             if DetectionMethod.GAZETTEER in methods_used:
#                 gaz_hits = [h for h in group if h.method == DetectionMethod.GAZETTEER]
#                 max_gaz_conf = max(h.confidence for h in gaz_hits)
#                 if max_gaz_conf >= 0.70:
#                     combined = max(combined, max_gaz_conf * 0.90)

#             # Penalise very short verses — they score artificially high on
#             # partial_ratio against long inputs (e.g. "Nni awu." = Deut 5:17)
#             if bible_text:
#                 verse_word_count = len(normalize_for_match(bible_text).split())
#                 if verse_word_count < 5:
#                     combined *= 0.40
#                 elif verse_word_count < 8:
#                     combined *= 0.70

#             combined = max(0.0, min(combined, 1.0))

#             final_hits.append(
#                 ScriptureHit(
#                     book=book,
#                     chapter=chapter,
#                     verse=verse,
#                     verse_end=verse_end,
#                     original_phrase=best_hit.original_phrase,
#                     parsed_phrase=best_hit.parsed_phrase,
#                     char_start=best_hit.char_start,
#                     char_end=best_hit.char_end,
#                     confidence=round(combined, 4),
#                     method=DetectionMethod.FUSED,
#                     bible_text=bible_text,
#                     fuzzy_match_score=round(lexical_support, 4),
#                     evidence={
#                         "methods_used": [m.value for m in methods_used],
#                         "num_methods": num_methods,
#                         "max_method_score": round(max_method_score, 4),
#                         "avg_method_score": round(avg_method_score, 4),
#                         "avg_prior": round(avg_prior, 4),
#                         "lexical_support": round(lexical_support, 4),
#                         "fuzzy_score": round(fuzzy_score, 4),
#                         "partial_score": round(partial_score, 4),
#                         "overlap_score": round(overlap_score, 4),
#                         "structural_support": round(structural_support, 4),
#                         "agreement_support": round(agreement_support, 4),
#                         "phrase_len": phrase_len,
#                         "individual_scores": {
#                             h.method.value: round(h.confidence, 4) for h in group
#                         },
#                     },
#                 )
#             )

#         final_hits.sort(key=lambda h: h.confidence, reverse=True)
#         return final_hits

#     # ─────────────────────────────────────────────────────────
#     # DB LOOKUP
#     # ─────────────────────────────────────────────────────────

#     def _lookup_verse_or_range(self, book: str, chapter: int, verse: int, verse_end: Optional[int]) -> Optional[str]:
#         if verse_end and verse_end != verse:
#             cur = self.conn.execute(
#                 """
#                 SELECT verse, text FROM verses
#                 WHERE book = ? AND chapter = ? AND verse BETWEEN ? AND ?
#                 ORDER BY verse
#                 """,
#                 (book, chapter, verse, verse_end),
#             )
#             rows = cur.fetchall()
#             if not rows:
#                 return None
#             return " ".join([row["text"] for row in rows])

#         cur = self.conn.execute(
#             "SELECT text FROM verses WHERE book = ? AND chapter = ? AND verse = ?",
#             (book, chapter, verse),
#         )
#         row = cur.fetchone()
#         return row["text"] if row else None

#     def close(self):
#         self.conn.close()

#     # ─────────────────────────────────────────────────────────
#     # EMBEDDING HELPER
#     # ─────────────────────────────────────────────────────────

#     def _encode_query(self, text: str):
#         if text in self._encode_cache:
#             return self._encode_cache[text]
#         prefixed = (self._query_prefix + text) if self._query_prefix else text
#         vec = self.model.encode([prefixed], normalize_embeddings=True, show_progress_bar=False).astype("float32")
#         self._encode_cache[text] = vec
#         return vec

#     def _encode_batch(self, texts: list) -> None:
#         """Encode all texts not already cached in one model call, then store results."""
#         uncached = [t for t in texts if t not in self._encode_cache]
#         if not uncached:
#             return
#         prefixed = [(self._query_prefix + t) if self._query_prefix else t for t in uncached]
#         vecs = self.model.encode(
#             prefixed, normalize_embeddings=True, show_progress_bar=False
#         ).astype("float32")
#         for t, vec in zip(uncached, vecs):
#             self._encode_cache[t] = vec.reshape(1, -1)


# # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# # STREAMING WRAPPER
# # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

# # class StreamingScriptureDetector:
# #     """
# #     Real-time wrapper around ScriptureScanner.

# #     Usage:
# #         detector = StreamingScriptureDetector(scanner)
# #         stable_hits = detector.update(session_id="sermon1", new_text="Awurade ne me hwɛfoɔ")
# #     """

# #     def __init__(
# #         self,
# #         scanner: ScriptureScanner,
# #         buffer_words: int = 60,
# #         emit_threshold: float = 0.78,
# #         min_occurrences: int = 2,
# #         max_history_updates: int = 8,
# #     ):
# #         self.scanner = scanner
# #         self.buffer_words = buffer_words
# #         self.emit_threshold = emit_threshold
# #         self.min_occurrences = min_occurrences
# #         self.max_history_updates = max_history_updates

# #         self.session_buffers: Dict[str, deque] = defaultdict(lambda: deque(maxlen=self.buffer_words))
# #         self.session_candidates: Dict[str, Dict[Tuple, Dict[str, Any]]] = defaultdict(dict)
# #         self.session_emitted: Dict[str, set] = defaultdict(set)

# #     def update(self, session_id: str, new_text: str, ts: Optional[float] = None) -> List[StableScriptureHit]:
# #         """
# #         Add new streaming transcript chunk and return stable scripture hits.
# #         """
# #         if ts is None:
# #             ts = time.time()

# #         words = new_text.split()
# #         for w in words:
# #             self.session_buffers[session_id].append(w)

# #         current_text = " ".join(self.session_buffers[session_id])
# #         results = self.scanner.scan(current_text)

# #         stable_hits = self._update_candidates(session_id, results, ts)
# #         return stable_hits

# #     def _update_candidates(
# #         self,
# #         session_id: str,
# #         results: List[ScriptureHit],
# #         ts: float
# #     ) -> List[StableScriptureHit]:
# #         candidates = self.session_candidates[session_id]
# #         stable_hits = []

# #         # decay older candidates slightly by age of updates
# #         for key in list(candidates.keys()):
# #             candidates[key]["age"] += 1
# #             if candidates[key]["age"] > self.max_history_updates:
# #                 del candidates[key]

# #         for hit in results:
# #             key = (hit.book, hit.chapter, hit.verse, hit.verse_end)

# #             if key not in candidates:
# #                 candidates[key] = {
# #                     "scores": [],
# #                     "count": 0,
# #                     "last_seen_ts": ts,
# #                     "last_phrase": hit.original_phrase,
# #                     "bible_text": hit.bible_text,
# #                     "evidence": hit.evidence,
# #                     "age": 0,
# #                 }

# #             candidates[key]["scores"].append(hit.confidence)
# #             candidates[key]["scores"] = candidates[key]["scores"][-self.max_history_updates:]
# #             candidates[key]["count"] += 1
# #             candidates[key]["last_seen_ts"] = ts
# #             candidates[key]["last_phrase"] = hit.original_phrase
# #             candidates[key]["bible_text"] = hit.bible_text
# #             candidates[key]["evidence"] = hit.evidence
# #             candidates[key]["age"] = 0

# #         # evaluate stability
# #         for key, state in candidates.items():
# #             book, chapter, verse, verse_end = key

# #             avg_score = sum(state["scores"]) / len(state["scores"])
# #             max_score = max(state["scores"])
# #             stability_bonus = min(0.12, 0.03 * state["count"])

# #             stable_conf = min(1.0, 0.55 * avg_score + 0.35 * max_score + stability_bonus)

# #             should_emit = (
# #                 stable_conf >= self.emit_threshold and
# #                 state["count"] >= self.min_occurrences and
# #                 key not in self.session_emitted[session_id]
# #             )

# #             if should_emit:
# #                 self.session_emitted[session_id].add(key)
# #                 stable_hits.append(
# #                     StableScriptureHit(
# #                         session_id=session_id,
# #                         book=book,
# #                         chapter=chapter,
# #                         verse=verse,
# #                         verse_end=verse_end,
# #                         confidence=round(stable_conf, 4),
# #                         occurrences=state["count"],
# #                         last_seen_ts=state["last_seen_ts"],
# #                         original_phrase=state["last_phrase"],
# #                         bible_text=state["bible_text"],
# #                         evidence=state["evidence"],
# #                     )
# #                 )

# #         stable_hits.sort(key=lambda x: x.confidence, reverse=True)
# #         return stable_hits

# #     def get_current_buffer(self, session_id: str) -> str:
# #         return " ".join(self.session_buffers[session_id])

# #     def reset_session(self, session_id: str):
# #         self.session_buffers.pop(session_id, None)
# #         self.session_candidates.pop(session_id, None)
# #         self.session_emitted.pop(session_id, None)

# # class StreamingScriptureDetector:
# #     """
# #     Real-time wrapper around ScriptureScanner with soft segment reset.

# #     Option 2 implementation:
# #     - when a stable scripture is detected, current segment is closed
# #     - next detection starts fresh
# #     - a small tail of words is preserved to avoid losing immediate continuity
# #     """

# #     def __init__(
# #         self,
# #         scanner: ScriptureScanner,
# #         buffer_words: int = 60,
# #         emit_threshold: float = 0.65,
# #         min_occurrences: int = 2,
# #         max_history_updates: int = 8,
# #         tail_words_after_emit: int = 5,
# #         explicit_emit_threshold: float = 0.72,
# #     ):
# #         self.scanner = scanner
# #         self.buffer_words = buffer_words
# #         self.emit_threshold = emit_threshold
# #         self.min_occurrences = min_occurrences
# #         self.max_history_updates = max_history_updates
# #         self.tail_words_after_emit = tail_words_after_emit
# #         self.explicit_emit_threshold = explicit_emit_threshold

# #         # Active segment buffer per session
# #         self.session_buffers: Dict[str, deque] = defaultdict(lambda: deque(maxlen=self.buffer_words))

# #         # Candidate memory per active segment
# #         self.session_candidates: Dict[str, Dict[Tuple, Dict[str, Any]]] = defaultdict(dict)

# #         # Already emitted hits per session
# #         self.session_emitted: Dict[str, set] = defaultdict(set)

# #         # Segment counter
# #         self.session_segment_id: Dict[str, int] = defaultdict(int)

# #     def update(self, session_id: str, new_text: str, ts: Optional[float] = None) -> List[StableScriptureHit]:
# #         """
# #         Add new streaming transcript chunk and return stable scripture hits.
# #         """
# #         if ts is None:
# #             ts = time.time()

# #         words = new_text.split()
# #         for w in words:
# #             self.session_buffers[session_id].append(w)

# #         current_text = " ".join(self.session_buffers[session_id])

# #         # Scan active segment buffer
# #         results = self.scanner.scan(current_text)

# #         stable_hits = self._update_candidates(session_id, results, ts)

# #         # Soft reset if we emitted stable hits
# #         if stable_hits:
# #             self._soft_reset_after_emit(session_id)

# #         return stable_hits

# #     # def _update_candidates(
# #     #     self,
# #     #     session_id: str,
# #     #     results: List[ScriptureHit],
# #     #     ts: float
# #     # ) -> List[StableScriptureHit]:
# #     #     candidates = self.session_candidates[session_id]
# #     #     stable_hits = []

# #     #     # age existing candidates
# #     #     for key in list(candidates.keys()):
# #     #         candidates[key]["age"] += 1
# #     #         if candidates[key]["age"] > self.max_history_updates:
# #     #             del candidates[key]

# #     #     for hit in results:
# #     #         key = (hit.book, hit.chapter, hit.verse, hit.verse_end)

# #     #         if key not in candidates:
# #     #             candidates[key] = {
# #     #                 "scores": [],
# #     #                 "count": 0,
# #     #                 "last_seen_ts": ts,
# #     #                 "last_phrase": hit.original_phrase,
# #     #                 "bible_text": hit.bible_text,
# #     #                 "evidence": hit.evidence,
# #     #                 "age": 0,
# #     #                 "methods": set(),
# #     #                 "best_conf": 0.0,
# #     #             }

# #     #         candidates[key]["scores"].append(hit.confidence)
# #     #         candidates[key]["scores"] = candidates[key]["scores"][-self.max_history_updates:]
# #     #         candidates[key]["count"] += 1
# #     #         candidates[key]["last_seen_ts"] = ts
# #     #         candidates[key]["last_phrase"] = hit.original_phrase
# #     #         candidates[key]["bible_text"] = hit.bible_text
# #     #         candidates[key]["evidence"] = hit.evidence
# #     #         candidates[key]["age"] = 0
# #     #         candidates[key]["methods"].add(hit.method.value)
# #     #         candidates[key]["best_conf"] = max(candidates[key]["best_conf"], hit.confidence)

# #     #     # evaluate stability
# #     #     for key, state in list(candidates.items()):
# #     #         book, chapter, verse, verse_end = key

# #     #         avg_score = sum(state["scores"]) / len(state["scores"])
# #     #         max_score = max(state["scores"])
# #     #         occurrences = state["count"]
# #     #         methods = state["methods"]

# #     #         stability_bonus = min(0.12, 0.03 * occurrences)
# #     #         stable_conf = min(1.0, 0.55 * avg_score + 0.35 * max_score + stability_bonus)

# #     #         # Explicit references should emit faster
# #     #         explicit_method_present = (
# #     #             "gazetteer" in methods or
# #     #             "reference_vector" in methods or
# #     #             "anchor" in methods
# #     #         )

# #     #         should_emit_explicit = (
# #     #             explicit_method_present and
# #     #             max_score >= self.explicit_emit_threshold and
# #     #             key not in self.session_emitted[session_id]
# #     #         )

# #     #         should_emit_stable = (
# #     #             stable_conf >= self.emit_threshold and
# #     #             occurrences >= self.min_occurrences and
# #     #             key not in self.session_emitted[session_id]
# #     #         )

# #     #         if should_emit_explicit or should_emit_stable:
# #     #             self.session_emitted[session_id].add(key)
# #     #             stable_hits.append(
# #     #                 StableScriptureHit(
# #     #                     session_id=session_id,
# #     #                     book=book,
# #     #                     chapter=chapter,
# #     #                     verse=verse,
# #     #                     verse_end=verse_end,
# #     #                     confidence=round(max(stable_conf, max_score if should_emit_explicit else stable_conf), 4),
# #     #                     occurrences=occurrences,
# #     #                     last_seen_ts=state["last_seen_ts"],
# #     #                     original_phrase=state["last_phrase"],
# #     #                     bible_text=state["bible_text"],
# #     #                     evidence={
# #     #                         **state["evidence"],
# #     #                         "segment_id": self.session_segment_id[session_id],
# #     #                         "methods": list(methods),
# #     #                         "avg_score": round(avg_score, 4),
# #     #                         "max_score": round(max_score, 4),
# #     #                         "stable_conf": round(stable_conf, 4),
# #     #                         "emit_type": "explicit_fast_path" if should_emit_explicit else "stable_segment"
# #     #                     },
# #     #                 )
# #     #             )

# #     #     stable_hits.sort(key=lambda x: x.confidence, reverse=True)
# #     #     return stable_hits
    
# #     # def _update_candidates(
# #     #     self,
# #     #     session_id: str,
# #     #     results: List[ScriptureHit],
# #     #     ts: float
# #     # ) -> List[StableScriptureHit]:
# #     #     candidates = self.session_candidates[session_id]
# #     #     stable_hits = []

# #     #     for key in list(candidates.keys()):
# #     #         candidates[key]["age"] += 1
# #     #         if candidates[key]["age"] > self.max_history_updates:
# #     #             del candidates[key]

# #     #     for hit in results:
# #     #         key = (hit.book, hit.chapter, hit.verse, hit.verse_end)

# #     #         if key not in candidates:
# #     #             candidates[key] = {
# #     #                 "scores": [],
# #     #                 "count": 0,
# #     #                 "last_seen_ts": ts,
# #     #                 "last_phrase": hit.original_phrase,
# #     #                 "bible_text": hit.bible_text,
# #     #                 "evidence": hit.evidence,
# #     #                 "age": 0,
# #     #                 "methods": set(),
# #     #                 "best_conf": 0.0,
# #     #                 "best_hit": hit,
# #     #             }

# #     #         candidates[key]["scores"].append(hit.confidence)
# #     #         candidates[key]["scores"] = candidates[key]["scores"][-self.max_history_updates:]
# #     #         candidates[key]["count"] += 1
# #     #         candidates[key]["last_seen_ts"] = ts
# #     #         candidates[key]["last_phrase"] = hit.original_phrase
# #     #         candidates[key]["bible_text"] = hit.bible_text
# #     #         candidates[key]["evidence"] = hit.evidence
# #     #         candidates[key]["age"] = 0
# #     #         candidates[key]["methods"].add(hit.method.value)

# #     #         if hit.confidence > candidates[key]["best_conf"]:
# #     #             candidates[key]["best_conf"] = hit.confidence
# #     #             candidates[key]["best_hit"] = hit

# #     #     for key, state in list(candidates.items()):
# #     #         book, chapter, verse, verse_end = key

# #     #         avg_score = sum(state["scores"]) / len(state["scores"])
# #     #         max_score = max(state["scores"])
# #     #         occurrences = state["count"]
# #     #         methods = state["methods"]
# #     #         best_hit = state["best_hit"]

# #     #         stability_bonus = min(0.12, 0.03 * occurrences)
# #     #         stable_conf = min(1.0, 0.55 * avg_score + 0.35 * max_score + stability_bonus)

# #     #         phrase_len = len(normalize_for_match(best_hit.original_phrase).split())
# #     #         evidence_layer = best_hit.evidence.get("layer", "")

# #     #         # ── Fast path 1: explicit references ─────────────────
# #     #         explicit_method_present = (
# #     #             "gazetteer" in methods or
# #     #             "reference_vector" in methods or
# #     #             "anchor" in methods
# #     #         )

# #     #         should_emit_explicit = (
# #     #             explicit_method_present and
# #     #             max_score >= self.explicit_emit_threshold and
# #     #             key not in self.session_emitted[session_id]
# #     #         )
            
            
            

# #     #         # ── Fast path 2: iconic short quotes ─────────────────
# #     #         strong_quote_method = (
# #     #             "anchor" in methods or
# #     #             "direct_fuzzy_db" in methods or
# #     #             evidence_layer == "short_quote_fuzzy"
# #     #         )

# #     #         should_emit_short_quote = (
# #     #             strong_quote_method and
# #     #             phrase_len <= 8 and
# #     #             max_score >= 0.84 and
# #     #             key not in self.session_emitted[session_id]
# #     #         )

# #     #         # ── Normal stable emission ───────────────────────────
# #     #         should_emit_stable = (
# #     #             stable_conf >= self.emit_threshold and
# #     #             occurrences >= self.min_occurrences and
# #     #             key not in self.session_emitted[session_id]
# #     #         )

# #     #         if should_emit_explicit or should_emit_short_quote or should_emit_stable:
# #     #             self.session_emitted[session_id].add(key)

# #     #             emit_conf = stable_conf
# #     #             emit_type = "stable_segment"

# #     #             if should_emit_explicit:
# #     #                 emit_conf = max(stable_conf, max_score)
# #     #                 emit_type = "explicit_fast_path"
# #     #             elif should_emit_short_quote:
# #     #                 emit_conf = max(stable_conf, max_score)
# #     #                 emit_type = "short_quote_fast_path"

# #     #             stable_hits.append(
# #     #                 StableScriptureHit(
# #     #                     session_id=session_id,
# #     #                     book=book,
# #     #                     chapter=chapter,
# #     #                     verse=verse,
# #     #                     verse_end=verse_end,
# #     #                     confidence=round(emit_conf, 4),
# #     #                     occurrences=occurrences,
# #     #                     last_seen_ts=state["last_seen_ts"],
# #     #                     original_phrase=state["last_phrase"],
# #     #                     bible_text=state["bible_text"],
# #     #                     evidence={
# #     #                         **state["evidence"],
# #     #                         "segment_id": self.session_segment_id[session_id],
# #     #                         "methods": list(methods),
# #     #                         "avg_score": round(avg_score, 4),
# #     #                         "max_score": round(max_score, 4),
# #     #                         "stable_conf": round(stable_conf, 4),
# #     #                         "emit_type": emit_type
# #     #                     },
# #     #                 )
# #     #             )

# #     #     stable_hits.sort(key=lambda x: x.confidence, reverse=True)
# #     #     return stable_hits
    
# #     def _update_candidates(
# #         self,
# #         session_id: str,
# #         results: List[ScriptureHit],
# #         ts: float
# #     ) -> List[StableScriptureHit]:
# #         candidates = self.session_candidates[session_id]
# #         stable_hits = []

# #         # 1. Decay/Age existing candidates to clear stale data
# #         for key in list(candidates.keys()):
# #             candidates[key]["age"] += 1
# #             if candidates[key]["age"] > self.max_history_updates:
# #                 del candidates[key]

# #         # 2. Process new scan results
# #         for hit in results:
# #             key = (hit.book, hit.chapter, hit.verse, hit.verse_end)

# #             if key not in candidates:
# #                 candidates[key] = {
# #                     "scores": [],
# #                     "count": 0,
# #                     "last_seen_ts": ts,
# #                     "last_phrase": hit.original_phrase,
# #                     "bible_text": hit.bible_text,
# #                     "evidence": hit.evidence,
# #                     "age": 0,
# #                     "methods": set(),
# #                     "best_conf": 0.0,
# #                     "best_hit": hit,
# #                 }

# #             candidates[key]["scores"].append(hit.confidence)
# #             # Keep only the most recent scores for averaging
# #             candidates[key]["scores"] = candidates[key]["scores"][-self.max_history_updates:]
# #             candidates[key]["count"] += 1
# #             candidates[key]["last_seen_ts"] = ts
# #             candidates[key]["last_phrase"] = hit.original_phrase
# #             candidates[key]["bible_text"] = hit.bible_text
# #             candidates[key]["evidence"] = hit.evidence
# #             candidates[key]["age"] = 0
# #             candidates[key]["methods"].add(hit.method.value)

# #             if hit.confidence > candidates[key]["best_conf"]:
# #                 candidates[key]["best_conf"] = hit.confidence
# #                 candidates[key]["best_hit"] = hit

# #         # 3. Evaluation for Emission (The "Fast Path" Logic)
# #         for key, state in list(candidates.items()):
# #             book, chapter, verse, verse_end = key

# #             avg_score = sum(state["scores"]) / len(state["scores"])
# #             max_score = max(state["scores"])
# #             occurrences = state["count"]
# #             methods = state["methods"]
# #             best_hit = state["best_hit"]

# #             # Calculate stability metrics
# #             stability_bonus = min(0.12, 0.03 * occurrences)
# #             stable_conf = min(1.0, 0.55 * avg_score + 0.35 * max_score + stability_bonus)

# #             phrase_len = len(normalize_for_match(best_hit.original_phrase).split())
# #             evidence_layer = best_hit.evidence.get("layer", "")

# #             # ── Fast Path 1: Explicit Citations (Mateo 23:1) ──────
# #             # If we see a book + numbers, we don't need to wait for repetition
# #             explicit_method_present = (
# #                 "gazetteer" in methods or
# #                 "reference_vector" in methods or
# #                 "anchor" in methods
# #             )
# #             should_emit_explicit = (
# #                 explicit_method_present and
# #                 max_score >= self.explicit_emit_threshold and
# #                 key not in self.session_emitted[session_id]
# #             )

# #             # ── Fast Path 2: Ultra High Confidence (Psalm 23:1) ───
# #             # If the confidence is near perfect (Anchor or Direct DB hit), emit NOW
# #             should_emit_instant = (
# #                 max_score >= 0.94 and 
# #                 key not in self.session_emitted[session_id]
# #             )

# #             # ── Fast Path 3: Short Iconic Quotes ──────────────────
# #             strong_quote_method = (
# #                 "anchor" in methods or
# #                 "direct_fuzzy_db" in methods or
# #                 evidence_layer == "short_quote_fuzzy"
# #             )
# #             should_emit_short_quote = (
# #                 strong_quote_method and
# #                 phrase_len <= 10 and # Increased slightly to catch the full Psalm 23:1
# #                 max_score >= 0.82 and
# #                 key not in self.session_emitted[session_id]
# #             )

# #             # ── Standard Path: Fuzzy/Content matching ─────────────
# #             # Requires at least 2 occurrences to ensure it wasn't a random hallucination
# #             should_emit_stable = (
# #                 stable_conf >= self.emit_threshold and
# #                 occurrences >= self.min_occurrences and
# #                 key not in self.session_emitted[session_id]
# #             )

# #             # Final decision
# #             if (should_emit_explicit or 
# #                 should_emit_instant or 
# #                 should_emit_short_quote or 
# #                 should_emit_stable):
                
# #                 self.session_emitted[session_id].add(key)

# #                 # Determine final confidence display
# #                 emit_conf = max(stable_conf, max_score)
                
# #                 # Label the emission type for debugging
# #                 if should_emit_instant: emit_type = "instant_high_conf"
# #                 elif should_emit_explicit: emit_type = "explicit_fast_path"
# #                 elif should_emit_short_quote: emit_type = "short_quote_fast_path"
# #                 else: emit_type = "stable_segment"

# #                 stable_hits.append(
# #                     StableScriptureHit(
# #                         session_id=session_id,
# #                         book=book,
# #                         chapter=chapter,
# #                         verse=verse,
# #                         verse_end=verse_end,
# #                         confidence=round(emit_conf, 4),
# #                         occurrences=occurrences,
# #                         last_seen_ts=state["last_seen_ts"],
# #                         original_phrase=state["last_phrase"],
# #                         bible_text=state["bible_text"],
# #                         evidence={
# #                             **state["evidence"],
# #                             "segment_id": self.session_segment_id[session_id],
# #                             "methods": list(methods),
# #                             "avg_score": round(avg_score, 4),
# #                             "max_score": round(max_score, 4),
# #                             "stable_conf": round(stable_conf, 4),
# #                             "emit_type": emit_type
# #                         },
# #                     )
# #                 )

# #         stable_hits.sort(key=lambda x: x.confidence, reverse=True)
# #         return stable_hits
    
# #     # #Third Fix
# #     # def _update_candidates(
# #     #     self,
# #     #     session_id: str,
# #     #     results: List[ScriptureHit],
# #     #     ts: float
# #     # ) -> List[StableScriptureHit]:
# #     #     candidates = self.session_candidates[session_id]
# #     #     stable_hits = []

# #     #     for hit in results:
# #     #         key = (hit.book, hit.chapter, hit.verse, hit.verse_end)

# #     #         if key not in candidates:
# #     #             candidates[key] = {
# #     #                 "scores": [],
# #     #                 "count": 0,
# #     #                 "last_seen_ts": ts,
# #     #                 "last_phrase": hit.original_phrase,
# #     #                 "bible_text": hit.bible_text,
# #     #                 "evidence": hit.evidence,
# #     #                 "age": 0,
# #     #                 "methods": set(),
# #     #             }

# #     #         candidates[key]["scores"].append(hit.confidence)
# #     #         candidates[key]["count"] += 1
# #     #         candidates[key]["last_seen_ts"] = ts
# #     #         candidates[key]["methods"].add(hit.method.value)

# #     #         # --- THE FIX: INSTANT EMISSION LOGIC ---
            
# #     #         # 1. Path A: Anchor/Explicit Hits (Psalm 23 or Mateo 23:1)
# #     #         # If the method is 'anchor' or 'gazetteer' and confidence is good, 
# #     #         # we DO NOT wait for occurrences >= 2.
# #     #         is_explicit = any(m in candidates[key]["methods"] for m in ["anchor", "gazetteer"])
            
# #     #         should_emit_instant = (
# #     #             is_explicit and 
# #     #             hit.confidence >= 0.70 and # Low enough to catch Matthew, high enough to be sure
# #     #             key not in self.session_emitted[session_id]
# #     #         )

# #     #         # 2. Path B: Normal Fuzzy Hits
# #     #         # These still require 2 occurrences to prevent hallucinations.
# #     #         avg_score = sum(candidates[key]["scores"]) / len(candidates[key]["scores"])
# #     #         should_emit_stable = (
# #     #             avg_score >= self.emit_threshold and
# #     #             candidates[key]["count"] >= self.min_occurrences and
# #     #             key not in self.session_emitted[session_id]
# #     #         )

# #     #         if should_emit_instant or should_emit_stable:
# #     #             self.session_emitted[session_id].add(key)
# #     #             stable_hits.append(
# #     #                 StableScriptureHit(
# #     #                     session_id=session_id,
# #     #                     book=hit.book,
# #     #                     chapter=hit.chapter,
# #     #                     verse=hit.verse,
# #     #                     verse_end=hit.verse_end,
# #     #                     confidence=hit.confidence,
# #     #                     occurrences=candidates[key]["count"],
# #     #                     last_seen_ts=ts,
# #     #                     original_phrase=hit.original_phrase,
# #     #                     bible_text=hit.bible_text,
# #     #                     evidence=hit.evidence
# #     #                 )
# #     #             )

# #     #     stable_hits.sort(key=lambda x: x.confidence, reverse=True)
# #     #     return stable_hits

# #     def _soft_reset_after_emit(self, session_id: str):
# #         """
# #         Soft boundary reset:
# #         - close current segment
# #         - keep only a small tail of recent words
# #         - clear active candidate memory
# #         - advance to next segment
# #         """
# #         old_buffer_words = list(self.session_buffers[session_id])

# #         # keep only a small recent tail
# #         tail = old_buffer_words[-self.tail_words_after_emit:] if old_buffer_words else []

# #         # new segment buffer
# #         new_buffer = deque(tail, maxlen=self.buffer_words)
# #         self.session_buffers[session_id] = new_buffer

# #         # clear active segment candidates
# #         self.session_candidates[session_id] = {}

# #         # move to next segment
# #         self.session_segment_id[session_id] += 1

# #         log.info(
# #             "Soft reset session=%s → new segment=%s (kept tail=%s words: %s)",
# #             session_id,
# #             self.session_segment_id[session_id],
# #             len(tail),
# #             " ".join(tail)
# #         )

# #     def get_current_buffer(self, session_id: str) -> str:
# #         return " ".join(self.session_buffers[session_id])

# #     def reset_session(self, session_id: str):
# #         self.session_buffers.pop(session_id, None)
# #         self.session_candidates.pop(session_id, None)
# #         self.session_emitted.pop(session_id, None)
# #         self.session_segment_id.pop(session_id, None)

# # class StreamingScriptureDetector:
# #     """
# #     Ultra-Reactive Wrapper: Outputs every detection from every chunk 
# #     immediately, bypassing all stability and confidence filters.
# #     """

# #     def __init__(
# #         self,
# #         scanner: ScriptureScanner,
# #         buffer_words: int = 60,
# #         tail_words_after_emit: int = 15,
# #         **kwargs  # Ignore other thresholds
# #     ):
# #         self.scanner = scanner
# #         self.buffer_words = buffer_words
# #         self.tail_words_after_emit = tail_words_after_emit
        
# #         # Active segment buffer per session
# #         self.session_buffers: Dict[str, deque] = defaultdict(lambda: deque(maxlen=self.buffer_words))
# #         self.session_segment_id: Dict[str, int] = defaultdict(int)

# #     def update(self, session_id: str, new_text: str, ts: Optional[float] = None) -> List[StableScriptureHit]:
# #         """
# #         Scan and return EVERY hit found in the current chunk immediately.
# #         """
# #         if ts is None:
# #             ts = time.time()

# #         # Add new words to buffer
# #         words = new_text.split()
# #         for w in words:
# #             self.session_buffers[session_id].append(w)

# #         current_text = " ".join(self.session_buffers[session_id])

# #         # Scan the current buffer
# #         results = self.scanner.scan(current_text)

# #         # Convert ALL results to hits immediately
# #         output_hits = []
# #         for hit in results:
# #             output_hits.append(
# #                 StableScriptureHit(
# #                     session_id=session_id,
# #                     book=hit.book,
# #                     chapter=hit.chapter,
# #                     verse=hit.verse,
# #                     verse_end=hit.verse_end,
# #                     confidence=hit.confidence,
# #                     occurrences=1,  # We don't care about count anymore
# #                     last_seen_ts=ts,
# #                     original_phrase=hit.original_phrase,
# #                     bible_text=hit.bible_text,
# #                     evidence={
# #                         **hit.evidence,
# #                         "segment_id": self.session_segment_id[session_id],
# #                         "instant_emit": True
# #                     },
# #                 )
# #             )

# #         # If we found hits, we still do a soft reset to keep the stream moving
# #         if output_hits:
# #             self._soft_reset_after_emit(session_id)

# #         return output_hits

# #     def _soft_reset_after_emit(self, session_id: str):
# #         """
# #         Resets the buffer but keeps a large tail so the next chunk 
# #         can still see the context (like book names).
# #         """
# #         old_buffer_words = list(self.session_buffers[session_id])
# #         tail = old_buffer_words[-self.tail_words_after_emit:] if old_buffer_words else []
        
# #         self.session_buffers[session_id] = deque(tail, maxlen=self.buffer_words)
# #         self.session_segment_id[session_id] += 1

# #     def get_current_buffer(self, session_id: str) -> str:
# #         return " ".join(self.session_buffers[session_id])

# #     def reset_session(self, session_id: str):
# #         self.session_buffers.pop(session_id, None)
# #         self.session_segment_id.pop(session_id, None)

# class StreamingScriptureDetector:
#     """
#     Winner-Takes-All Reactive Wrapper: 
#     Outputs only the single highest-confidence hit per chunk (min 50%).
#     """

#     def __init__(
#         self,
#         scanner: ScriptureScanner,
#         buffer_words: int = 60,
#         emit_threshold: float = 0.50,
#         tail_words_after_emit: int = 2,
#         reranker=None,
#         llm_direct_threshold: float = 0.80,
#         max_chunks_before_reset: int = 3,
#     ):
#         self.scanner = scanner
#         self.buffer_words = buffer_words
#         self.emit_threshold = emit_threshold
#         self.tail_words_after_emit = tail_words_after_emit
#         self.reranker = reranker
#         self._llm_direct_threshold = llm_direct_threshold
#         self.max_chunks_before_reset = max_chunks_before_reset

#         self.session_buffers = defaultdict(lambda: deque(maxlen=self.buffer_words))
#         self.session_emitted = defaultdict(set)
#         self.session_segment_id = defaultdict(int)
#         self.session_hits: Dict[str, List] = defaultdict(list)
#         self.session_chunk_counts: Dict[str, int] = defaultdict(int)

#     def update(self, session_id: str, new_text: str, ts: Optional[float] = None) -> List[StableScriptureHit]:
#         if ts is None:
#             ts = time.time()

#         # Update word buffer
#         words = new_text.split()
#         for w in words:
#             self.session_buffers[session_id].append(w)

#         current_text = " ".join(self.session_buffers[session_id])
#         results = self.scanner.scan(current_text)

#         # 1. Sort results by confidence (highest first)
#         results.sort(key=lambda x: x.confidence, reverse=True)

#         output_hits = []
#         best_hit = None
#         emit_type = None

#         # 2. Split results into above/below threshold
#         above_threshold = [h for h in results if h.confidence >= self.emit_threshold]

#         # 3. Pick best hit — directly if high confidence, via LLM if uncertain or no hit
#         if above_threshold and above_threshold[0].confidence >= self._llm_direct_threshold:
#             best_hit = above_threshold[0]
#             emit_type = "top_score_only"
#         elif self.reranker is not None:
#             candidates = above_threshold[:3] if above_threshold else []
#             best_hit = self.reranker.rerank(current_text, candidates)
#             emit_type = "llm_reranked"
#         elif above_threshold:
#             best_hit = above_threshold[0]
#             emit_type = "top_score_only"

#         # 4. Prevent double-emitting the same verse in the same segment
#         if best_hit is not None:
#             key = (best_hit.book, best_hit.chapter, best_hit.verse, best_hit.verse_end)

#             if key not in self.session_emitted[session_id]:
#                 self.session_emitted[session_id].add(key)

#                 context_snippet, phrase_start, phrase_end = self._extract_context(
#                     current_text, best_hit.original_phrase
#                 )

#                 output_hits.append(
#                     StableScriptureHit(
#                         session_id=session_id,
#                         book=best_hit.book,
#                         chapter=best_hit.chapter,
#                         verse=best_hit.verse,
#                         verse_end=best_hit.verse_end,
#                         confidence=round(best_hit.confidence, 4),
#                         occurrences=1,
#                         last_seen_ts=ts,
#                         original_phrase=best_hit.original_phrase,
#                         bible_text=best_hit.bible_text,
#                         evidence={**best_hit.evidence, "emit_type": emit_type},
#                         context_snippet=context_snippet,
#                         phrase_start=phrase_start,
#                         phrase_end=phrase_end,
#                     )
#                 )

#         # 5. Track consecutive no-hit chunks; full reset after max_chunks_before_reset
#         if output_hits:
#             self.session_hits[session_id].extend(output_hits)
#             self._soft_reset_after_emit(session_id)
#             self.session_chunk_counts[session_id] = 0
#         else:
#             self.session_chunk_counts[session_id] += 1
#             if self.session_chunk_counts[session_id] >= self.max_chunks_before_reset:
#                 self._full_reset(session_id)

#         return output_hits

#     def _extract_context(self, buffer_text: str, phrase: str, context_words: int = 6):
#         """
#         Finds `phrase` inside `buffer_text` and returns
#         (context_snippet, phrase_start, phrase_end) where phrase_start/end
#         are char offsets within the snippet.

#         Falls back to the full buffer with offsets covering the whole string
#         if the phrase isn't found.
#         """
#         lower_buf = buffer_text.lower()
#         lower_phrase = phrase.lower().strip()
#         pos = lower_buf.find(lower_phrase)

#         if pos == -1 or not lower_phrase:
#             return buffer_text, 0, len(buffer_text)

#         before = buffer_text[:pos]
#         after = buffer_text[pos + len(phrase):]

#         before_words = before.split()
#         after_words = after.split()

#         snippet_before = " ".join(before_words[-context_words:])
#         snippet_after = " ".join(after_words[:context_words])

#         matched_text = buffer_text[pos: pos + len(phrase)]
#         prefix = "..." if len(before_words) > context_words else ""
#         suffix = "..." if len(after_words) > context_words else ""

#         snippet = (
#             prefix
#             + snippet_before
#             + (" " if snippet_before else "")
#             + matched_text
#             + (" " if snippet_after else "")
#             + snippet_after
#             + suffix
#         )
#         phrase_start = len(prefix) + len(snippet_before) + (1 if snippet_before else 0)
#         phrase_end = phrase_start + len(matched_text)

#         return snippet, phrase_start, phrase_end

#     def _soft_reset_after_emit(self, session_id: str):
#         old_buffer_words = list(self.session_buffers[session_id])
#         tail = old_buffer_words[-self.tail_words_after_emit:] if old_buffer_words else []
#         self.session_buffers[session_id] = deque(tail, maxlen=self.buffer_words)
#         self.session_segment_id[session_id] += 1
#         self.session_emitted[session_id] = set()

#     def _full_reset(self, session_id: str):
#         self.session_buffers[session_id] = deque(maxlen=self.buffer_words)
#         self.session_chunk_counts[session_id] = 0
#         self.session_emitted[session_id] = set()
#         self.session_segment_id[session_id] += 1

#     def get_current_buffer(self, session_id: str) -> str:
#         return " ".join(self.session_buffers[session_id])

#     def get_session_hits(self, session_id: str) -> List:
#         return list(self.session_hits[session_id])

#     def reset_session(self, session_id: str):
#         self.session_buffers.pop(session_id, None)
#         self.session_emitted.pop(session_id, None)
#         self.session_segment_id.pop(session_id, None)
#         self.session_hits.pop(session_id, None)


# # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# # PRETTY PRINTERS
# # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

# def print_results(results: List[ScriptureHit], transcript: str):
#     print("\n" + "=" * 72)
#     print("SCRIPTURE SCANNER RESULTS")
#     print("=" * 72)
#     print(f"Transcript: {transcript}\n")

#     if not results:
#         print("No scripture references detected.\n")
#         return

#     for i, hit in enumerate(results, 1):
#         print(f"Result #{i}")
#         print(f"  Reference:    {hit.reference}")
#         print(f"  Original:     {hit.original_phrase}")
#         print(f"  Parsed:       {hit.parsed_phrase}")
#         print(f"  Confidence:   {hit.confidence:.2%}")
#         print(f"  Method:       {hit.method.value}")
#         print(f"  Fuzzy score:  {hit.fuzzy_match_score:.2%}")
#         if hit.bible_text:
#             print(f"  Bible text:   {hit.bible_text[:180]}...")
#         print(f"  Evidence:     {hit.evidence}")
#         print("-" * 72)




# streaming_scripture_scanner.py

import json
import logging
import re
import sqlite3
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import List, Optional, Dict, Tuple, Any

import faiss
import numpy as np
from rapidfuzz import fuzz
from sentence_transformers import SentenceTransformer

from twi_number_converter.converter import TwiNumberConverter

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("streaming-scanner")


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# EMBEDDING MODEL REGISTRY
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

EMBEDDING_MODELS = {
    "minilm": {
        "model_id": "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        "dim": 384,
        "query_prefix": None,
        "doc_prefix": None,
    },
    "me5-large": {
        "model_id": "intfloat/multilingual-e5-large-instruct",
        "dim": 1024,
        "query_prefix": "Instruct: Retrieve Twi Bible verses relevant to this spoken phrase\nQuery: ",
        "doc_prefix": None,
    },
    "me5-base": {
        "model_id": "intfloat/multilingual-e5-base",
        "dim": 768,
        "query_prefix": "query: ",
        "doc_prefix": "passage: ",
    },
    # --- New ABENA Asante Twi Model ---
    "abena": {
        "model_id": "Ghana-NLP/abena-base-asante-twi-uncased",
        "dim": 768,
        "query_prefix": None,
        "doc_prefix": None,
    },
}


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# HELPERS
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def clean_text_basic(text: str) -> str:
    text = text.lower().strip()
    text = text.replace("’", "'").replace("“", '"').replace("”", '"')
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def normalize_for_match(text: str) -> str:
    text = clean_text_basic(text)
    text = re.sub(r"[)\]\[{}]", "", text)

    # orthographic normalization
    text = text.replace("hwɛfoɔ", "hwɛfo")
    text = text.replace("asomafoɔ", "asomafo")
    text = text.replace("hebrifoɔ", "hebrifo")
    text = text.replace("efesofoɔ", "efesofo")
    text = text.replace("galatifoɔ", "galatifo")
    text = text.replace("kolosefoɔ", "kolosefo")
    text = text.replace("korintofoɔ", "korintofo")
    text = text.replace("filipifoɔ", "filipifo")
    text = text.replace("tesalonikafoɔ", "tesalonikafo")
    text = text.replace("romanfoɔ", "romanfo")
    text = text.replace("atemmufoɔ", "atemmufo")

    # targeted normalization
    text = text.replace("awurade ne me hwɛfo", "awurade yɛ me hwɛfo")

    text = re.sub(r"\s+", " ", text).strip()
    return text


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# DATA STRUCTURES
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

class DetectionMethod(str, Enum):
    GAZETTEER = "gazetteer"
    REFERENCE_VECTOR = "reference_vector"
    CONTENT_VECTOR = "content_vector"
    QUOTE_BOUNDARY = "quote_boundary"
    DIRECT_FUZZY_DB = "direct_fuzzy_db"
    ANCHOR = "anchor"
    FUSED = "fused"


@dataclass
class ScriptureHit:
    book: str
    chapter: int
    verse: int
    verse_end: Optional[int] = None

    original_phrase: str = ""
    parsed_phrase: str = ""

    char_start: int = 0
    char_end: int = 0

    confidence: float = 0.0
    method: DetectionMethod = DetectionMethod.GAZETTEER

    bible_text: Optional[str] = None
    fuzzy_match_score: float = 0.0

    evidence: Dict[str, Any] = field(default_factory=dict)

    @property
    def reference(self) -> str:
        if self.verse_end and self.verse_end != self.verse:
            return f"{self.book} {self.chapter}:{self.verse}-{self.verse_end}"
        return f"{self.book} {self.chapter}:{self.verse}"

    def to_dict(self):
        d = asdict(self)
        d["reference"] = self.reference
        d["method"] = self.method.value
        return d


@dataclass
class StableScriptureHit:
    session_id: str
    book: str
    chapter: int
    verse: int
    verse_end: Optional[int]
    confidence: float
    occurrences: int
    last_seen_ts: float
    original_phrase: str = ""
    bible_text: Optional[str] = None
    evidence: Dict[str, Any] = field(default_factory=dict)
    # Context fields for UI highlighting
    context_snippet: str = ""   # ~12 words surrounding the matched phrase
    phrase_start: int = 0       # char offset of match start within context_snippet
    phrase_end: int = 0         # char offset of match end within context_snippet

    @property
    def reference(self) -> str:
        if self.verse_end and self.verse_end != self.verse:
            return f"{self.book} {self.chapter}:{self.verse}-{self.verse_end}"
        return f"{self.book} {self.chapter}:{self.verse}"

    def to_dict(self):
        return asdict(self)


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# BOOKS AND MARKERS
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

BOOK_VARIANTS: Dict[str, List[str]] = {
    "Gyenesis": ["genesis", "gyenesis", "jenesis", "mose nnwoma a edi kan"],
    "Eksodɔs": ["eksodɔs", "eksodos", "mose nnwoma a ɛtɔ so mmienu"],
    "Lewitikos": ["levitikos", "mose nnwoma a ɛtɔ so mmiɛnsa"],
    "Numeri": ["numeri", "mose nnwoma a ɛtɔ so nan"],
    "Deuteronomium": ["deuteronomium", "deuteronomi", "mose nnwoma a ɛtɔ so num"],
    "Yosua": ["yosua", "josua"],
    "Atemmufoɔ": ["atemmufoɔ", "atemmufo"],
    "Rut": ["rut", "ruth"],
    "1 Samuel": ["1 samuel", "odiyifo) samuel nnwoma a edi kan", "samuel nnwoma a edi kan"],
    "2 Samuel": ["2 samuel", "odiyifo samuel nnwoma a ɛtɔ so mmienu", "samuel nnwoma a ɛtɔ so mmienu"],
    "1 Ahemfo": ["1 ahemfo", "ahemfo nnwoma a edi kan"],
    "2 Ahemfo": ["2 ahemfo", "ahemfo nnwoma a ɛtɔ so mmienu"],
    "1 Berɛsosɛm": ["1 berɛsosɛm", "berɛsosɛm nnwoma a edi kan"],
    "2 Berɛsosɛm": ["2 berɛsosɛm", "berɛsosɛm nnwoma a ɛtɔ so mmienu"],
    "Ɛsra": ["ɛsra", "esra"],
    "Nehemia": ["nehemia"],
    "Ɛster": ["ɛster", "ester"],
    "Yob": ["yob", "job"],
    "Nnwom": ["nnwom", "dawid nnwom", "nnwom mu", "dwom", "nhwom", "dwom mu", "nwom", "dawidi nwom", "david nwom"],
    "Mmɛbusɛm": ["mmɛbusɛm", "mmebusem"],
    "Ɔsɛnkafo": ["ɔsɛnkafo", "osɛnkafo", "osenkafo"],
    "Salomo Nnwom": ["salomo nnwom", "nnwom pa"],
    "Yesaia": ["yesaia", "isaia", "odiyifo) isaia nnwoma"],
    "Yeremia": ["yeremia", "jeremia"],
    "Kwadwom": ["kwadwom"],
    "Esekiel": ["esekiel", "ezekiel"],
    "Daniel": ["daniel"],
    "Hosea": ["hosea"],
    "Yoel": ["yoel", "joel"],
    "Amos": ["amos"],
    "Obadia": ["obadia"],
    "Yona": ["yona", "jona"],
    "Mika": ["mika"],
    "Nahum": ["nahum"],
    "Habakuk": ["habakuk"],
    "Sefania": ["sefania", "zefania"],
    "Hagai": ["hagai"],
    "Sakaria": ["sakaria", "zakaria"],
    "Malaki": ["malaki"],
    "Mateo": ["mattew", "mateo", "matthea", "mathew", "asempa no sɛdeɛ mateo twerɔ yɛ no", "mateo asempa"],
    "Marko": ["marko", "marku", "mark", "asempa no sɛdeɛ marko twerɔ yɛ no", "marko asempa"],
    "Luka": ["luka", "luke", "asempa no sɛdeɛ luk twerɔ yɛ no", "luka asempa"],
    "Yohane": ["yohane asempa", "yohan", "yohane", "john", "asempa no yohane luk twerɔ yɛ no"],
    "Asomafo": ["asomafoɔ", "asomafoɔ nnwoma", "asomafo nnwoma", "asomafo"],
    "Romanfo": ["romanfoɔ nnwoma", "romafoɔ nnwoma", "romafo"],
    "1 Korintofoɔ": ["1 korintofoɔ", "korintofoɔ nnwoma a edi kan"],
    "2 Korintofoɔ": ["2 korintofoɔ", "korintofoɔ nnwoma a ɛtɔ so mmienu"],
    "Galatifoɔ": ["galatifoɔ", "galatifo", "galatifoɔ nnwoma", "galatifo nnwoma"],
    "Efesofoɔ": ["efesofoɔ", "efesofo", "efesofoɔ nnwoma", "efesofo nnwoma"],
    "Filipi": ["filipi", "filipifo", "filipifoɔ nnwoma", "filipifo nnwoma"],
    "Kolosefoɔ": ["kolosa", "kolosefo", "kolosefoɔ nnwoma", "kolosefo nnwoma"],
    "1 Tesalonikafo": ["1 tesalonika", "tesalonikafoɔ nnwoma a edi kan"],
    "2 Tesalonikafo": ["2 tesalonika", "tesalonikafoɔ nnwoma a ɛtɔ so mmienu"],
    "1 Timoteo": ["1 timoteo", "timoteo nnwoma a edi kan"],
    "2 Timoteo": ["2 timoteo", "timoteo nnwoma a ɛtɔ so mmienu"],
    "Tito": ["tito"],
    "Filemon": ["filemon"],
    "Hebrifoɔ": ["hebrifoɔ", "hebrifo", "hebri", "hebrifoɔ nnwoma"],
    "Yakobo": ["yakobo", "yakob", "yakobu", "yakobo asempa"],
    "1 Petro": ["1 petro", "petro asempa a edi kan"],
    "2 Petro": ["2 petro", "petro asempa a ɛtɔ so mmienu"],
    "1 Yohane": ["1 yohane", "yohane asempa a edi kan"],
    "2 Yohane": ["2 yohane", "yohane asempa a ɛtɔ so mmienu"],
    "3 Yohane": ["3 yohane", "yohane asempa a ɛtɔ so mmiɛnsa"],
    "Yuda": ["yuda", "juda"],
    "Adiyisɛm": ["yohane adiyisɛm", "nnyinaso", "adiyisɛm"],
}

CHAPTER_WORDS = ["titsire", "titirim", "ti", "chapta", "kyapta", "etiri", "etire", "dwoodwoɔ", "eti", "ne ti"]
VERSE_WORDS = ["aba", "nkyekyɛmu", "nkyekyemu", "nkyekye", "vɛse", "verse", "kasamu"]

QUOTE_INTRO_WORDS = [
    "sɛ", "ka sɛ", "twerɛ sɛ", "kyerɛ sɛ", "wɔ mu sɛ",
    "kyerɛw sɛ", "ka kyerɛ yɛn sɛ", "yɛnkenkan", "nkenkan",
    "wokenkan", "watwerɔ wɔ"
]

QUOTE_END_WORDS = ["enti", "nti", "yi", "no", "nso", "wei", "deɛ"]

BIBLE_KEYWORDS = [
    "onyankopɔn", "awurade", "yesu", "kristo", "honhom kronkron",
    "sunsum kronkron", "soro ahenni", "nkwa", "owu", "bɔne",
    "adom", "gyidi", "ɔdɔ", "asomdwoe", "nkwagye", "asɛmpa"
]


def _build_book_regex() -> re.Pattern:
    all_variants = []
    for canonical, variants in BOOK_VARIANTS.items():
        all_variants.append(canonical)
        all_variants.extend(variants)
    all_variants = sorted(set(v.lower().strip() for v in all_variants), key=len, reverse=True)
    pattern = "|".join(re.escape(v) for v in all_variants)
    return re.compile(rf"\b({pattern})\b", re.IGNORECASE)


def _variant_to_canonical(variant: str) -> str:
    v = variant.lower().strip()
    for canonical, variants in BOOK_VARIANTS.items():
        if v == canonical.lower():
            return canonical
        if v in [x.lower().strip() for x in variants]:
            return canonical
    return variant.title()


BOOK_RE = _build_book_regex()


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# CORE SCANNER
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

class ScriptureScanner:
    def __init__(
        self,
        bible_db_path: str,
        reference_index_path: str,
        reference_metadata_path: str,
        content_index_path: str,
        content_metadata_path: str,
        embedding_model: str ="me5-large", # "abena"
        reference_threshold: float = 0.72,
        content_threshold: float = 0.72,
        top_k: int = 5,
        model=None,
        use_embedding_layers: bool = True,
    ):
        self.conn = sqlite3.connect(bible_db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row

        # --- OPTIMIZATION 1: Caching Bible Database in Memory ---
        log.info("Caching Bible database in memory...")
        cur = self.conn.execute("SELECT book, chapter, verse, text FROM verses")
        self._bible_cache = {}
        self._bible_texts_only = []

        for row in cur.fetchall():
            book = row["book"]
            chapter = row["chapter"]
            verse = row["verse"]
            text = row["text"]
            self._bible_cache[(book, chapter, verse)] = text
            self._bible_texts_only.append((book, chapter, verse, text))
        # --------------------------------------------------------

        model_cfg = EMBEDDING_MODELS.get(embedding_model, EMBEDDING_MODELS["me5-large"])
        self._query_prefix = model_cfg["query_prefix"]

        if model is not None:
            self.model = model
            log.info("Using preloaded embedding model")
        else:
            model_id = model_cfg["model_id"]
            log.info("Loading embedding model: %s (%s)", embedding_model, model_id)
            self.model = SentenceTransformer(model_id)

        self.reference_index = faiss.read_index(reference_index_path)
        self.content_index = faiss.read_index(content_index_path)

        with open(reference_metadata_path, "r", encoding="utf-8") as f:
            self.reference_metadata = json.load(f)

        with open(content_metadata_path, "r", encoding="utf-8") as f:
            self.content_metadata = json.load(f)

        self.reference_threshold = reference_threshold
        self.content_threshold = content_threshold
        self.top_k = top_k
        self.use_embedding_layers = use_embedding_layers

        self.twi_converter = TwiNumberConverter()

        self._chapter_re = re.compile(r"\b(" + "|".join(re.escape(w) for w in CHAPTER_WORDS) + r")\b", re.IGNORECASE)
        self._verse_re = re.compile(r"\b(" + "|".join(re.escape(w) for w in VERSE_WORDS) + r")\b", re.IGNORECASE)
        self._quote_intro_re = re.compile(r"\b(" + "|".join(re.escape(w) for w in QUOTE_INTRO_WORDS) + r")\b", re.IGNORECASE)
        self._quote_end_re = re.compile(r"\b(" + "|".join(re.escape(w) for w in QUOTE_END_WORDS) + r")\b", re.IGNORECASE)
        self._keyword_re = re.compile(r"\b(" + "|".join(re.escape(w) for w in BIBLE_KEYWORDS) + r")\b", re.IGNORECASE)

        # Semantic (typo/variant-tolerant) book-name matching — a small, brute-force
        # comparison against every known book name/variant, computed once here.
        # No FAISS index: at ~250-300 short strings, a direct dot product against
        # all of them is effectively free, and unlike a fixed citation-pattern
        # index it isn't limited to phrasings someone thought to pre-enumerate.
        self.book_semantic_threshold = 0.78
        self._book_variant_texts: List[str] = []
        self._book_variant_canonical: List[str] = []
        for canonical, variants in BOOK_VARIANTS.items():
            for variant in [canonical] + variants:
                self._book_variant_texts.append(variant.lower().strip())
                self._book_variant_canonical.append(canonical)
        variant_prefixed = (
            [self._query_prefix + t for t in self._book_variant_texts]
            if self._query_prefix else self._book_variant_texts
        )
        self._book_variant_matrix = self.model.encode(
            variant_prefixed, normalize_embeddings=True, show_progress_bar=False
        ).astype("float32")

        self._encode_cache: Dict[str, Any] = {}

    # ─────────────────────────────────────────────────────────
    # NORMALIZATION
    # ─────────────────────────────────────────────────────────

    def normalize_numbers(self, text: str) -> str:
        return self._replace_twi_numbers_with_digits(text)

    def _replace_twi_numbers_with_digits(self, text: str) -> str:
        result = text.replace("-", "")

        _FALSE_POSITIVES = {"ne", "a", "o", "e"}

        extracted = self.twi_converter.extract_numbers(result)
        lower_result = result.lower()
        positions = []

        for twi_text, digit_value in extracted:
            core = twi_text.lower().strip()
            if core in _FALSE_POSITIVES:
                continue

            idx = lower_result.find(core)
            if idx < 0:
                continue

            words_in_span = core.split()
            if (len(words_in_span) == 2
                    and words_in_span[0] == words_in_span[1]
                    and self.twi_converter.is_twi_number(words_in_span[0])):
                single_val = self.twi_converter.convert_to_digit(words_in_span[0])
                if single_val is not None:
                    positions.append((idx, idx + len(words_in_span[0]), str(single_val)))
                    second_start = idx + len(words_in_span[0]) + 1
                    positions.append((second_start, second_start + len(words_in_span[1]), str(single_val)))
                continue

            positions.append((idx, idx + len(core), str(digit_value)))

        for start, end, repl in sorted(positions, key=lambda x: x[0], reverse=True):
            result = result[:start] + repl + result[end:]

        return result

    def _extract_digit_numbers(self, text: str) -> List[int]:
        return [int(x) for x in re.findall(r"\b\d+\b", text)]

    def _sliding_windows(self, text: str, window_words: int = 15, step_words: int = 5) -> List[Tuple[str, int]]:
        words = text.split()
        if not words:
            return []
        if len(words) <= window_words:
            return [(text, 0)]
        windows = []
        for i in range(0, len(words) - window_words + 1, step_words):
            windows.append((" ".join(words[i:i + window_words]), i))
        return windows

    def _stream_windows(self, text: str) -> List[Tuple[str, int]]:
        windows = []
        seen = set()

        for size, step in [(3, 1), (4, 1), (5, 1), (6, 2), (8, 2), (12, 4), (30, 12)]:
            for w, i in self._sliding_windows(text, size, step):
                key = (w, i)
                if key not in seen:
                    seen.add(key)
                    windows.append((w, i))
        return windows

    # ─────────────────────────────────────────────────────────
    # PUBLIC SCAN
    # ─────────────────────────────────────────────────────────

    def scan(self, transcript: str) -> List[ScriptureHit]:
        self._encode_cache = {}
        scan_start = time.perf_counter()
        normalized = self.normalize_numbers(transcript)
        all_hits: List[ScriptureHit] = []
        timings: Dict[str, float] = {}

        t = time.perf_counter()
        layer0 = self._layer_anchor_phrases(normalized, transcript)
        timings["layer0_anchor"] = time.perf_counter() - t
        all_hits.extend(layer0)

        t = time.perf_counter()
        layer1 = self._layer1_gazetteer(normalized, transcript)
        timings["layer1_gazetteer"] = time.perf_counter() - t
        all_hits.extend(layer1)

        layer1b: List[ScriptureHit] = []
        if self.use_embedding_layers:
            t = time.perf_counter()
            layer1b = self._layer1b_semantic_gazetteer(normalized, transcript)
            timings["layer1b_semantic_gazetteer"] = time.perf_counter() - t
            all_hits.extend(layer1b)
        else:
            timings["layer1b_semantic_gazetteer"] = 0.0

        gazetteer_hits = layer1 + layer1b

        # Early-exit: explicit reference found (book + chapter + verse) — skip embedding layers
        if any(h.confidence >= 0.85 for h in gazetteer_hits):
            t = time.perf_counter()
            layer6 = self._layer_direct_fuzzy_db(normalized, transcript)
            timings["layer6_fuzzy"] = time.perf_counter() - t
            all_hits.extend(layer6)
            total = time.perf_counter() - scan_start
            timings["total"] = total
            log.info("[scanner] early-exit (explicit ref) | words=%d | %s | total=%.3fs",
                     len(normalized.split()),
                     " ".join(f"{k}={v*1000:.1f}ms" for k, v in timings.items() if k != "total"),
                     total)
            return self._layer5_fuse(all_hits)

        word_count = len(normalized.split())

        if not self.use_embedding_layers:
            # use_embedding_layers=False — only the regex/fuzzy layers above
            # (0/1/1b) plus Layer 6 below run; 2/3/4/5 all call the embedding
            # model and are skipped entirely. Weak/absent results here are
            # meant to fall through to the LLM reranker in
            # StreamingScriptureDetector.detect() instead.
            timings["layer2_ref_vec"] = 0.0
            timings["layer3_content_vec"] = 0.0
            timings["layer4_quotes"] = 0.0
            timings["layer5_short_fuzzy"] = 0.0
        else:
            # Short-input gate: too few words for vector search to be meaningful
            if word_count >= 6:
                # Layer 2 (reference vector) disabled — commented out, not deleted,
                # so it can be re-enabled later without rewriting it.
                # t = time.perf_counter()
                # layer2 = self._layer2_reference_vector(normalized, transcript)
                # timings["layer2_ref_vec"] = time.perf_counter() - t
                # all_hits.extend(layer2)
                timings["layer2_ref_vec"] = 0.0

                t = time.perf_counter()
                layer3 = self._layer3_content_vector(normalized, transcript)
                timings["layer3_content_vec"] = time.perf_counter() - t
                all_hits.extend(layer3)
            else:
                timings["layer2_ref_vec"] = 0.0
                timings["layer3_content_vec"] = 0.0

            t = time.perf_counter()
            layer4 = self._layer4_quote_boundaries(normalized, transcript)
            timings["layer4_quotes"] = time.perf_counter() - t
            all_hits.extend(layer4)

            t = time.perf_counter()
            layer5 = self._layer_short_quote_fuzzy(normalized, transcript)
            timings["layer5_short_fuzzy"] = time.perf_counter() - t
            all_hits.extend(layer5)

        t = time.perf_counter()
        layer6 = self._layer_direct_fuzzy_db(normalized, transcript)
        timings["layer6_fuzzy"] = time.perf_counter() - t
        all_hits.extend(layer6)

        final = self._layer5_fuse(all_hits)
        total = time.perf_counter() - scan_start
        timings["total"] = total
        log.info("[scanner] words=%d hits=%d cache_hits=%d | %s | total=%.3fs",
                 word_count,
                 len(final),
                 sum(1 for _ in self._encode_cache),
                 " ".join(f"{k}={v*1000:.1f}ms" for k, v in timings.items() if k != "total"),
                 total)
        return final

    # ─────────────────────────────────────────────────────────
    # LAYER 0: ANCHOR PHRASES
    # ─────────────────────────────────────────────────────────

    def _layer_anchor_phrases(self, normalized_text: str, original_text: str) -> List[ScriptureHit]:
        hits = []

        anchors = {
            "awurade yɛ me hwɛfo": ("Nnwom", 23, 1),
            "awurade ne me hwɛfo": ("Nnwom", 23, 1),
            "onyankopɔn dɔɔ wiase yi": ("Yohane", 3, 16),
            "ɔdɔ a onyankopɔn wɔ ma wiase": ("Yohane", 3, 16),
            "onyankopɔn wɔ ma wiase yi so": ("Yohane", 3, 16),
            "mɛtumi ayɛ biribiara": ("Filipi", 4, 13),
        }

        text_norm = normalize_for_match(normalized_text)

        for phrase, (book, chapter, verse) in anchors.items():
            if phrase in text_norm:
                hits.append(
                    ScriptureHit(
                        book=book,
                        chapter=chapter,
                        verse=verse,
                        original_phrase=original_text,
                        parsed_phrase=normalized_text,
                        confidence=0.99,
                        method=DetectionMethod.ANCHOR,
                        evidence={
                            "layer": "anchor_phrase",
                            "matched_anchor": phrase
                        }
                    )
                )
        return hits

    # ─────────────────────────────────────────────────────────
    # LAYER 1: GAZETTEER
    # ─────────────────────────────────────────────────────────

    def _build_hit_from_book_match(
        self,
        book: str,
        book_raw: str,
        match_start: int,
        match_end: int,
        normalized_text: str,
        original_text: str,
        base_confidence: float,
        method: "DetectionMethod",
        extra_evidence: Optional[dict] = None,
    ) -> Optional[ScriptureHit]:
        """
        Given a book name has been identified spanning [match_start, match_end)
        in normalized_text, extract chapter/verse from the text that follows and
        build a ScriptureHit. Shared by the exact-match gazetteer (Layer 1) and
        the semantic/typo-tolerant book matcher (Layer 1b) so the chapter/verse
        parsing and confidence scoring stay identical between the two.
        """
        after_end = min(len(normalized_text), match_end + 100)
        after_text = normalized_text[match_end:after_end]

        numbers = self._extract_digit_numbers(after_text)
        has_chapter_word = bool(self._chapter_re.search(after_text[:40]))
        has_verse_word = bool(self._verse_re.search(after_text[:80]))

        chapter, verse, verse_end = None, None, None
        confidence = base_confidence

        if len(numbers) >= 2:
            chapter = numbers[0]
            verse = numbers[1]
            confidence += 0.45

            range_match = re.search(r"(\d+)\s*[-]\s*(\d+)", after_text)
            if range_match:
                verse_end = int(range_match.group(2))
                confidence += 0.05
        elif len(numbers) == 1:
            chapter = numbers[0]
            verse = 1
            confidence += 0.15
        else:
            return None

        # No real Bible reference is ever chapter or verse 0 — a defensive
        # backstop against spurious zeros (e.g. common words that Twi number
        # normalization can misread as "0", such as bare conjunctions with no
        # actual digits attached) producing a nonsense hit like "Rut 0:0".
        if chapter == 0 or verse == 0:
            return None

        if has_chapter_word: confidence += 0.05
        if has_verse_word:   confidence += 0.05

        ref_end = min(len(original_text), match_end + 80)
        return ScriptureHit(
            book=book,
            chapter=chapter,
            verse=verse,
            verse_end=verse_end,
            original_phrase=original_text[match_start:ref_end].strip(),
            parsed_phrase=normalized_text[match_start:match_end + 80].strip(),
            char_start=match_start,
            char_end=ref_end,
            confidence=round(min(confidence, 0.98), 4),
            method=method,
            evidence={
                "book_raw": book_raw,
                "numbers": numbers,
                "has_chapter_word": has_chapter_word,
                "has_verse_word": has_verse_word,
                **(extra_evidence or {}),
            },
        )

    def _layer1_gazetteer(self, normalized_text: str, original_text: str) -> List[ScriptureHit]:
        hits = []

        for match in BOOK_RE.finditer(normalized_text):
            book_raw = match.group(1)
            book = _variant_to_canonical(book_raw)

            hit = self._build_hit_from_book_match(
                book, book_raw, match.start(), match.end(),
                normalized_text, original_text,
                base_confidence=0.45,
                method=DetectionMethod.GAZETTEER,
            )
            if hit:
                hits.append(hit)
        return hits

    # ─────────────────────────────────────────────────────────
    # LAYER 1b: SEMANTIC GAZETTEER (typo/variant-tolerant book matching)
    # ─────────────────────────────────────────────────────────

    def _layer1b_semantic_gazetteer(self, normalized_text: str, original_text: str) -> List[ScriptureHit]:
        """
        Fallback for when Layer 1's exact-string regex doesn't match — e.g. a
        misspelled/typo'd book name or variant not in BOOK_VARIANTS verbatim
        (like 'nwoma' instead of 'nnwoma'). Embeds a handful of short windows
        from the start of the text and compares them directly against every
        known book name/variant via cosine similarity — no FAISS index, since
        the candidate set (~250-300 short strings) is small enough that brute
        force is effectively free, and unlike a fixed index it isn't limited
        to phrasings someone thought to pre-enumerate.
        """
        hits = []
        words = normalized_text.split()
        if not words:
            return hits

        # Book names/variants appear at the start of a reference utterance in
        # practice — only scan the first 10 words to keep this cheap.
        lead_words = words[:10]

        candidate_windows = []  # (window_text, start_word_idx, end_word_idx)
        for size in range(2, 7):
            if size > len(lead_words):
                break
            for start in range(0, len(lead_words) - size + 1):
                span_words = lead_words[start:start + size]
                candidate_windows.append((" ".join(span_words), start, start + size))

        if not candidate_windows:
            return hits

        window_texts = [w for w, _, _ in candidate_windows]
        self._encode_batch(window_texts)
        query_matrix = np.vstack([self._encode_query(w) for w in window_texts])

        sim_matrix = query_matrix @ self._book_variant_matrix.T
        best_window_idx, best_variant_idx = np.unravel_index(np.argmax(sim_matrix), sim_matrix.shape)
        best_score = float(sim_matrix[best_window_idx, best_variant_idx])

        if best_score < self.book_semantic_threshold:
            return hits

        window_text, start_idx, _end_idx = candidate_windows[best_window_idx]
        book_raw = self._book_variant_texts[best_variant_idx]
        book = self._book_variant_canonical[best_variant_idx]

        # Map the matched window's word-range back to a character offset in
        # normalized_text so downstream chapter/verse extraction looks *after*
        # the matched book span, same as Layer 1 does with its regex match end.
        char_start = len(" ".join(words[:start_idx])) + (1 if start_idx > 0 else 0)
        char_end = char_start + len(window_text)

        hit = self._build_hit_from_book_match(
            book, book_raw, char_start, char_end,
            normalized_text, original_text,
            base_confidence=0.40,
            method=DetectionMethod.GAZETTEER,
            extra_evidence={"layer": "semantic_gazetteer", "semantic_score": round(best_score, 4)},
        )
        if hit:
            hits.append(hit)
        return hits

    # ─────────────────────────────────────────────────────────
    # LAYER 2: REFERENCE VECTOR (OPTIMIZED BATCHING)
    # ─────────────────────────────────────────────────────────

    def _layer2_reference_vector(self, normalized_text: str, original_text: str) -> List[ScriptureHit]:
        hits = []
        seen = set()

        all_windows = [
            (w, i) for w, i in self._stream_windows(normalized_text)
            if len(w.split()) > 3
        ]
        
        if not all_windows:
            return hits

        window_texts = [w for w, _ in all_windows]
        
        # Populate cache & build batch matrix
        self._encode_batch(window_texts)
        vector_matrix = np.vstack([self._encode_query(w) for w in window_texts])

        # Batch Search
        k_searches = max(self.top_k, 10)
        batch_scores, batch_indices = self.reference_index.search(vector_matrix, k_searches)

        for window_idx, (scores, indices) in enumerate(zip(batch_scores, batch_indices)):
            window_text = window_texts[window_idx]
            
            for score, idx in zip(scores, indices):
                if idx < 0 or score < self.reference_threshold:
                    continue

                meta = self.reference_metadata[idx]
                key = (
                    meta["canonical_book"],
                    meta["chapter"],
                    meta["verse"],
                    meta.get("verse_end"),
                )
                if key in seen:
                    continue
                seen.add(key)

                hits.append(
                    ScriptureHit(
                        book=meta["canonical_book"],
                        chapter=meta["chapter"],
                        verse=meta["verse"],
                        verse_end=meta.get("verse_end"),
                        original_phrase=window_text,
                        parsed_phrase=window_text,
                        confidence=float(score),
                        method=DetectionMethod.REFERENCE_VECTOR,
                        evidence={
                            "reference_text": meta.get("reference_text"),
                            "reference_format": meta.get("reference_format"),
                            "faiss_score": round(float(score), 4),
                        },
                    )
                )
        return hits

    # ─────────────────────────────────────────────────────────
    # LAYER 3: CONTENT VECTOR (OPTIMIZED BATCHING)
    # ─────────────────────────────────────────────────────────

    def _layer3_content_vector(self, normalized_text: str, original_text: str) -> List[ScriptureHit]:
        hits = []
        seen = set()

        all_windows = [
            (w, i) for w, i in self._stream_windows(normalized_text)
            if len(w.split()) > 3
        ]
        
        if not all_windows:
            return hits

        window_texts = [w for w, _ in all_windows]
        
        # Populate cache & build batch matrix
        self._encode_batch(window_texts)
        vector_matrix = np.vstack([self._encode_query(w) for w in window_texts])

        # Batch Search
        k_searches = max(self.top_k, 20)
        batch_scores, batch_indices = self.content_index.search(vector_matrix, k_searches)

        for window_idx, (scores, indices) in enumerate(zip(batch_scores, batch_indices)):
            window_text = window_texts[window_idx]
            
            for score, idx in zip(scores, indices):
                if idx < 0 or score < self.content_threshold:
                    continue

                meta = self.content_metadata[idx]
                verse = meta.get("verse", meta.get("verse_start"))
                verse_end = meta.get("verse_end")
                key = (meta["canonical_book"], meta["chapter"], verse, verse_end)

                if key in seen:
                    continue
                seen.add(key)

                hits.append(
                    ScriptureHit(
                        book=meta["canonical_book"],
                        chapter=meta["chapter"],
                        verse=verse,
                        verse_end=verse_end,
                        original_phrase=window_text,
                        parsed_phrase=window_text,
                        confidence=float(score),
                        method=DetectionMethod.CONTENT_VECTOR,
                        evidence={
                            "faiss_score": round(float(score), 4),
                            "content_text": meta.get("text", ""),
                        },
                    )
                )
        return hits

    # ─────────────────────────────────────────────────────────
    # LAYER 4: QUOTE BOUNDARY
    # ─────────────────────────────────────────────────────────

    def _layer4_quote_boundaries(self, normalized_text: str, original_text: str) -> List[ScriptureHit]:
        hits = []
        seen = set()
        
        quote_texts = []
        quote_metas = []

        for intro_match in self._quote_intro_re.finditer(normalized_text):
            quote_start = intro_match.end()
            remaining = normalized_text[quote_start:]

            end_match = self._quote_end_re.search(remaining)
            quote_text = remaining[:end_match.start()].strip() if end_match else remaining[:120].strip()

            if len(quote_text.split()) < 4:
                continue
                
            keyword_count = len(self._keyword_re.findall(quote_text))
            quote_texts.append(quote_text)
            quote_metas.append((quote_text, keyword_count, intro_match.group(1)))
            
        if not quote_texts:
            return hits
            
        # Batch Encode
        self._encode_batch(quote_texts)
        vector_matrix = np.vstack([self._encode_query(w) for w in quote_texts])
        
        # Batch Search
        batch_scores, batch_indices = self.content_index.search(vector_matrix, 10)
        
        for q_idx, (scores, indices) in enumerate(zip(batch_scores, batch_indices)):
            quote_text, keyword_count, intro_word = quote_metas[q_idx]

            for score, idx in zip(scores, indices):
                if idx < 0:
                    continue

                threshold = self.content_threshold + 0.05
                if keyword_count >= 2:
                    threshold -= 0.03
                if score < threshold:
                    continue

                meta = self.content_metadata[idx]
                verse = meta.get("verse", meta.get("verse_start"))
                verse_end = meta.get("verse_end")
                key = (meta["canonical_book"], meta["chapter"], verse, verse_end)

                if key in seen:
                    continue
                seen.add(key)

                hits.append(
                    ScriptureHit(
                        book=meta["canonical_book"],
                        chapter=meta["chapter"],
                        verse=verse,
                        verse_end=verse_end,
                        original_phrase=quote_text[:150],
                        parsed_phrase=quote_text[:150],
                        confidence=min(float(score) * (1 + keyword_count * 0.05), 1.0),
                        method=DetectionMethod.QUOTE_BOUNDARY,
                        evidence={
                            "intro_word": intro_word,
                            "keyword_count": keyword_count,
                            "faiss_score": round(float(score), 4),
                        },
                    )
                )
        return hits

    # ─────────────────────────────────────────────────────────
    # LAYER 5: SHORT QUOTE FUZZY (OPTIMIZED BATCHING)
    # ─────────────────────────────────────────────────────────

    def _layer_short_quote_fuzzy(self, normalized_text: str, original_text: str) -> List[ScriptureHit]:
        hits = []
        seen = set()

        windows = self._sliding_windows(normalized_text, 3, 1)
        windows += self._sliding_windows(normalized_text, 4, 1)
        windows += self._sliding_windows(normalized_text, 5, 1)

        valid_windows = [w for w, _ in windows if len(w.split()) >= 3]
        if not valid_windows:
            return hits

        # Populate cache & build batch matrix
        self._encode_batch(valid_windows)
        vector_matrix = np.vstack([self._encode_query(w) for w in valid_windows])

        # Batch Search
        batch_scores, batch_indices = self.content_index.search(vector_matrix, 20)

        for window_idx, (scores, indices) in enumerate(zip(batch_scores, batch_indices)):
            window_text = valid_windows[window_idx]
            window_norm = normalize_for_match(window_text)
            
            for score, idx in zip(scores, indices):
                if idx < 0:
                    continue

                meta = self.content_metadata[idx]
                key = (
                    meta["canonical_book"],
                    meta["chapter"],
                    meta.get("verse", meta.get("verse_start")),
                    meta.get("verse_end"),
                )
                if key in seen:
                    continue

                verse_text = meta.get("text", "")
                verse_norm = normalize_for_match(verse_text)

                fuzzy_score = fuzz.token_set_ratio(window_norm, verse_norm) / 100.0

                if fuzzy_score >= 0.88:
                    seen.add(key)
                    verse = meta.get("verse", meta.get("verse_start"))
                    verse_end = meta.get("verse_end")
                    confidence = min(max(float(score), fuzzy_score) + 0.15, 1.0)

                    hits.append(
                        ScriptureHit(
                            book=meta["canonical_book"],
                            chapter=meta["chapter"],
                            verse=verse,
                            verse_end=verse_end,
                            original_phrase=window_text,
                            parsed_phrase=window_text,
                            confidence=confidence,
                            method=DetectionMethod.CONTENT_VECTOR,
                            evidence={
                                "layer": "short_quote_fuzzy",
                                "faiss_score": round(float(score), 4),
                                "fuzzy_score": round(fuzzy_score, 4),
                                "matched_text": verse_text[:200],
                            },
                        )
                    )
        return hits

    # ─────────────────────────────────────────────────────────
    # LAYER 6: DIRECT FUZZY DB (OPTIMIZED CACHE & FILTER)
    # ─────────────────────────────────────────────────────────

    def _layer_direct_fuzzy_db(self, normalized_text: str, original_text: str) -> List[ScriptureHit]:
        hits = []
        query_norm = normalize_for_match(normalized_text)
        query_words = query_norm.split()
        query_len = len(query_words)
        
        # Increase constraint: don't fuzzy search unless we have a solid chunk of text
        if query_len < 5:
            return hits

        scored = []

        # Use the in-memory cache instead of querying SQLite
        for book, chapter, verse, verse_text in self._bible_texts_only:
            
            # Skip if lengths are drastically different to save CPU
            verse_len = len(verse_text.split())
            if abs(verse_len - query_len) > 12: 
                continue

            verse_norm = normalize_for_match(verse_text)

            # Do a fast token set ratio first
            token_score = fuzz.token_set_ratio(query_norm, verse_norm) / 100.0
            
            # Bail early before calculating the more expensive partial_ratio
            if token_score < 0.65:
                continue
                
            partial_score = fuzz.partial_ratio(query_norm, verse_norm) / 100.0
            lexical_score = max(token_score, partial_score * 0.97)

            if query_norm in verse_norm:
                lexical_score = min(1.0, lexical_score + 0.08)

            if lexical_score >= 0.72:
                scored.append((lexical_score, book, chapter, verse, verse_text))

        scored.sort(reverse=True, key=lambda x: x[0])

        for lexical_score, book, chapter, verse, verse_text in scored[:10]:
            hits.append(
                ScriptureHit(
                    book=book,
                    chapter=chapter,
                    verse=verse,
                    original_phrase=original_text,
                    parsed_phrase=normalized_text,
                    confidence=float(lexical_score),
                    method=DetectionMethod.DIRECT_FUZZY_DB,
                    evidence={
                        "layer": "direct_fuzzy_db",
                        "lexical_score": round(float(lexical_score), 4),
                        "matched_text": verse_text[:200],
                    },
                )
            )

        return hits

    # ─────────────────────────────────────────────────────────
    # FUSION
    # ─────────────────────────────────────────────────────────

    def _layer5_fuse(self, all_hits: List[ScriptureHit]) -> List[ScriptureHit]:
        METHOD_PRIORS = {
            DetectionMethod.GAZETTEER: 0.80,
            DetectionMethod.REFERENCE_VECTOR: 0.72,
            DetectionMethod.CONTENT_VECTOR: 0.60,
            DetectionMethod.QUOTE_BOUNDARY: 0.68,
            DetectionMethod.DIRECT_FUZZY_DB: 0.82,
            DetectionMethod.ANCHOR: 0.95,
        }

        groups: Dict[Tuple, List[ScriptureHit]] = {}
        for hit in all_hits:
            key = (hit.book, hit.chapter, hit.verse, hit.verse_end)
            groups.setdefault(key, []).append(hit)

        final_hits: List[ScriptureHit] = []

        for (book, chapter, verse, verse_end), group in groups.items():
            methods_used = set(h.method for h in group)
            num_methods = len(methods_used)

            best_hit = sorted(
                group,
                key=lambda h: (
                    h.method == DetectionMethod.ANCHOR,
                    h.method == DetectionMethod.GAZETTEER,
                    h.method == DetectionMethod.DIRECT_FUZZY_DB,
                    h.method == DetectionMethod.REFERENCE_VECTOR,
                    h.confidence
                ),
                reverse=True,
            )[0]

            bible_text = self._lookup_verse_or_range(book, chapter, verse, verse_end)

            fuzzy_score = 0.0
            partial_score = 0.0
            overlap_score = 0.0

            if bible_text:
                spoken_norm = normalize_for_match(best_hit.original_phrase)
                verse_norm = normalize_for_match(bible_text)

                fuzzy_score = fuzz.token_set_ratio(spoken_norm, verse_norm) / 100.0
                partial_score = fuzz.partial_ratio(spoken_norm, verse_norm) / 100.0

                spoken_tokens = set(spoken_norm.split())
                verse_tokens = set(verse_norm.split())
                if spoken_tokens:
                    overlap_score = len(spoken_tokens & verse_tokens) / len(spoken_tokens)

            lexical_support = max(fuzzy_score, partial_score * 0.95, overlap_score * 0.9)

            phrase = normalize_for_match(best_hit.parsed_phrase or best_hit.original_phrase)
            structural_support = 0.0

            has_book = False
            for canonical, variants in BOOK_VARIANTS.items():
                candidates = [canonical] + variants
                if any(v.lower() in phrase for v in candidates):
                    has_book = True
                    break
            if has_book:
                structural_support += 0.35

            if self._chapter_re.search(phrase):
                structural_support += 0.20
            if self._verse_re.search(phrase):
                structural_support += 0.20
            if re.search(r"\b\d+\b", phrase):
                structural_support += 0.15
            if re.search(r"\d+\s*[-]\s*\d+", phrase) or "kɔsi" in phrase or "firi" in phrase:
                structural_support += 0.10

            structural_support = min(structural_support, 1.0)

            max_method_score = max(h.confidence for h in group)
            avg_method_score = sum(h.confidence for h in group) / len(group)
            avg_prior = sum(METHOD_PRIORS.get(h.method, 0.55) for h in group) / len(group)

            if num_methods >= 4:
                agreement_support = 1.0
            elif num_methods == 3:
                agreement_support = 0.82
            elif num_methods == 2:
                agreement_support = 0.62
            else:
                agreement_support = 0.38

            phrase_len = len(normalize_for_match(best_hit.original_phrase).split())

            combined = (
                0.22 * max_method_score +
                0.13 * avg_method_score +
                0.18 * avg_prior +
                0.27 * lexical_support +
                0.10 * structural_support +
                0.10 * agreement_support
            )

            if num_methods >= 3:
                combined *= 1.10
            elif num_methods == 2:
                combined *= 1.05

            if lexical_support > 0.90:
                combined += 0.08
            elif lexical_support > 0.75:
                combined += 0.04

            if structural_support > 0.70:
                combined += 0.05

            if lexical_support < 0.20:
                combined *= 0.35
            elif lexical_support < 0.35:
                combined *= 0.50
            elif lexical_support < 0.50:
                combined *= 0.70
            elif lexical_support < 0.60:
                combined *= 0.82

            if num_methods == 1:
                combined *= 0.88

            if phrase_len <= 5 and structural_support < 0.30:
                combined *= 0.72

            if methods_used == {DetectionMethod.CONTENT_VECTOR}:
                if lexical_support < 0.50:
                    combined *= 0.70
                if phrase_len <= 5:
                    combined *= 0.82

            if methods_used == {DetectionMethod.QUOTE_BOUNDARY} and lexical_support < 0.55:
                combined *= 0.78

            if methods_used == {DetectionMethod.GAZETTEER}:
                if structural_support >= 0.50:
                    pass
                elif lexical_support < 0.35:
                    combined *= 0.80

            if DetectionMethod.ANCHOR in methods_used:
                combined = max(combined, 0.96)

            if DetectionMethod.GAZETTEER in methods_used:
                gaz_hits = [h for h in group if h.method == DetectionMethod.GAZETTEER]
                max_gaz_conf = max(h.confidence for h in gaz_hits)
                if max_gaz_conf >= 0.70:
                    combined = max(combined, max_gaz_conf * 0.90)

            if bible_text:
                verse_word_count = len(normalize_for_match(bible_text).split())
                if verse_word_count < 5:
                    combined *= 0.40
                elif verse_word_count < 8:
                    combined *= 0.70

            combined = max(0.0, min(combined, 1.0))

            final_hits.append(
                ScriptureHit(
                    book=book,
                    chapter=chapter,
                    verse=verse,
                    verse_end=verse_end,
                    original_phrase=best_hit.original_phrase,
                    parsed_phrase=best_hit.parsed_phrase,
                    char_start=best_hit.char_start,
                    char_end=best_hit.char_end,
                    confidence=round(combined, 4),
                    method=DetectionMethod.FUSED,
                    bible_text=bible_text,
                    fuzzy_match_score=round(lexical_support, 4),
                    evidence={
                        "methods_used": [m.value for m in methods_used],
                        "num_methods": num_methods,
                        "max_method_score": round(max_method_score, 4),
                        "avg_method_score": round(avg_method_score, 4),
                        "avg_prior": round(avg_prior, 4),
                        "lexical_support": round(lexical_support, 4),
                        "fuzzy_score": round(fuzzy_score, 4),
                        "partial_score": round(partial_score, 4),
                        "overlap_score": round(overlap_score, 4),
                        "structural_support": round(structural_support, 4),
                        "agreement_support": round(agreement_support, 4),
                        "phrase_len": phrase_len,
                        "individual_scores": {
                            h.method.value: round(h.confidence, 4) for h in group
                        },
                    },
                )
            )

        final_hits.sort(key=lambda h: h.confidence, reverse=True)
        return final_hits

    # ─────────────────────────────────────────────────────────
    # DB LOOKUP (OPTIMIZED CACHE)
    # ─────────────────────────────────────────────────────────

    def _lookup_verse_or_range(self, book: str, chapter: int, verse: int, verse_end: Optional[int]) -> Optional[str]:
        if verse_end and verse_end != verse:
            texts = []
            for v in range(verse, verse_end + 1):
                text = self._bible_cache.get((book, chapter, v))
                if text:
                    texts.append(text)
            return " ".join(texts) if texts else None

        # O(1) Instant lookup from memory
        return self._bible_cache.get((book, chapter, verse))

    def close(self):
        self.conn.close()

    # ─────────────────────────────────────────────────────────
    # EMBEDDING HELPER
    # ─────────────────────────────────────────────────────────

    def _encode_query(self, text: str):
        if text in self._encode_cache:
            return self._encode_cache[text]
        prefixed = (self._query_prefix + text) if self._query_prefix else text
        vec = self.model.encode([prefixed], normalize_embeddings=True, show_progress_bar=False).astype("float32")
        self._encode_cache[text] = vec
        return vec

    def _encode_batch(self, texts: list) -> None:
        """Encode all texts not already cached in one model call, then store results."""
        uncached = [t for t in texts if t not in self._encode_cache]
        if not uncached:
            return
        prefixed = [(self._query_prefix + t) if self._query_prefix else t for t in uncached]
        vecs = self.model.encode(
            prefixed, normalize_embeddings=True, show_progress_bar=False
        ).astype("float32")
        for t, vec in zip(uncached, vecs):
            self._encode_cache[t] = vec.reshape(1, -1)


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# STREAMING WRAPPER
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

class StreamingScriptureDetector:
    """
    Winner-Takes-All Reactive Wrapper: 
    Outputs only the single highest-confidence hit per chunk (min 50%).
    """

    def __init__(
        self,
        scanner: ScriptureScanner,
        buffer_words: int = 60,
        emit_threshold: float = 0.50,
        tail_words_after_emit: int = 2,
        llm_detector=None,
        llm_direct_threshold: float = 0.80,
        max_chunks_before_reset: int = 3,
    ):
        self.scanner = scanner
        self.buffer_words = buffer_words
        self.emit_threshold = emit_threshold
        self.tail_words_after_emit = tail_words_after_emit
        self.llm_detector = llm_detector
        self._llm_direct_threshold = llm_direct_threshold
        self.max_chunks_before_reset = max_chunks_before_reset

        self.session_buffers = defaultdict(lambda: deque(maxlen=self.buffer_words))
        self.session_emitted = defaultdict(set)
        self.session_segment_id = defaultdict(int)
        self.session_hits: Dict[str, List] = defaultdict(list)
        self.session_chunk_counts: Dict[str, int] = defaultdict(int)

    def ingest(self, session_id: str, new_text: str) -> None:
        """
        Append new words to the session's rolling buffer. Cheap — no model or
        FAISS calls — safe to call on every incoming chunk even while a
        detect() call for this session is still running in the background.
        """
        words = new_text.split()
        for w in words:
            self.session_buffers[session_id].append(w)

    def detect(self, session_id: str, ts: Optional[float] = None) -> List[StableScriptureHit]:
        """
        Scan the session's current buffer state and return at most one
        winning hit. This is the expensive step (embeddings + FAISS +
        optional LLM rerank) — callers driving a live stream should coalesce
        calls to this rather than firing one per ingest(); see
        KafkaScriptureConsumer's per-session coalescing in kafka/consumer.py.
        """
        if ts is None:
            ts = time.time()

        current_text = " ".join(self.session_buffers[session_id])
        results = self.scanner.scan(current_text)

        # 1. Sort results by confidence (highest first)
        results.sort(key=lambda x: x.confidence, reverse=True)

        # Debug visibility: log every candidate hit, regardless of emit_threshold.
        # This is purely observational — it does not affect what gets emitted to
        # the UI below, which still only ever considers above_threshold hits.
        if results:
            log.info("[detect] %d candidate(s) for session=%s:", len(results), session_id)
            for h in results:
                log.info(
                    "  %6.1f%%  %s %s:%s%s  method=%s",
                    h.confidence * 100,
                    h.book, h.chapter, h.verse,
                    f"-{h.verse_end}" if h.verse_end else "",
                    h.evidence.get("methods_used", h.method),
                )
        else:
            log.info("[detect] no candidates for session=%s", session_id)

        output_hits = []
        best_hit = None
        emit_type = None

        # 2. Split results into above/below threshold
        above_threshold = [h for h in results if h.confidence >= self.emit_threshold]

        # 3. Pick best hit — directly if high confidence, via LLM if uncertain or no hit
        if above_threshold and above_threshold[0].confidence >= self._llm_direct_threshold:
            best_hit = above_threshold[0]
            emit_type = "top_score_only"
        elif self.llm_detector is not None:
            llm_hit = self.llm_detector.detect_text(current_text)
            if llm_hit is not None:
                best_hit = llm_hit
                emit_type = "llm_detect"
            elif above_threshold:
                best_hit = above_threshold[0]
                emit_type = "top_score_only"
        elif above_threshold:
            best_hit = above_threshold[0]
            emit_type = "top_score_only"

        # 4. Prevent double-emitting the same verse in the same segment
        if best_hit is not None:
            key = (best_hit.book, best_hit.chapter, best_hit.verse, best_hit.verse_end)

            if key not in self.session_emitted[session_id]:
                self.session_emitted[session_id].add(key)

                context_snippet, phrase_start, phrase_end = self._extract_context(
                    current_text, best_hit.original_phrase
                )

                output_hits.append(
                    StableScriptureHit(
                        session_id=session_id,
                        book=best_hit.book,
                        chapter=best_hit.chapter,
                        verse=best_hit.verse,
                        verse_end=best_hit.verse_end,
                        confidence=round(best_hit.confidence, 4),
                        occurrences=1,
                        last_seen_ts=ts,
                        original_phrase=best_hit.original_phrase,
                        bible_text=best_hit.bible_text,
                        evidence={**best_hit.evidence, "emit_type": emit_type},
                        context_snippet=context_snippet,
                        phrase_start=phrase_start,
                        phrase_end=phrase_end,
                    )
                )

        # 5. Track consecutive no-hit chunks; full reset after max_chunks_before_reset
        if output_hits:
            self.session_hits[session_id].extend(output_hits)
            self._soft_reset_after_emit(session_id)
            self.session_chunk_counts[session_id] = 0
        else:
            self.session_chunk_counts[session_id] += 1
            if self.session_chunk_counts[session_id] >= self.max_chunks_before_reset:
                self._full_reset(session_id)

        return output_hits

    def update(self, session_id: str, new_text: str, ts: Optional[float] = None) -> List[StableScriptureHit]:
        """Convenience wrapper: ingest() + detect() in one uncoalesced call."""
        self.ingest(session_id, new_text)
        return self.detect(session_id, ts)

    def _extract_context(self, buffer_text: str, phrase: str, context_words: int = 6):
        """
        Finds `phrase` inside `buffer_text` and returns
        (context_snippet, phrase_start, phrase_end) where phrase_start/end
        are char offsets within the snippet.

        Falls back to the full buffer with offsets covering the whole string
        if the phrase isn't found.
        """
        lower_buf = buffer_text.lower()
        lower_phrase = phrase.lower().strip()
        pos = lower_buf.find(lower_phrase)

        if pos == -1 or not lower_phrase:
            return buffer_text, 0, len(buffer_text)

        before = buffer_text[:pos]
        after = buffer_text[pos + len(phrase):]

        before_words = before.split()
        after_words = after.split()

        snippet_before = " ".join(before_words[-context_words:])
        snippet_after = " ".join(after_words[:context_words])

        matched_text = buffer_text[pos: pos + len(phrase)]
        prefix = "..." if len(before_words) > context_words else ""
        suffix = "..." if len(after_words) > context_words else ""

        snippet = (
            prefix
            + snippet_before
            + (" " if snippet_before else "")
            + matched_text
            + (" " if snippet_after else "")
            + snippet_after
            + suffix
        )
        phrase_start = len(prefix) + len(snippet_before) + (1 if snippet_before else 0)
        phrase_end = phrase_start + len(matched_text)

        return snippet, phrase_start, phrase_end

    def _soft_reset_after_emit(self, session_id: str):
        old_buffer_words = list(self.session_buffers[session_id])
        tail = old_buffer_words[-self.tail_words_after_emit:] if old_buffer_words else []
        self.session_buffers[session_id] = deque(tail, maxlen=self.buffer_words)
        self.session_segment_id[session_id] += 1
        self.session_emitted[session_id] = set()

    def _full_reset(self, session_id: str):
        self.session_buffers[session_id] = deque(maxlen=self.buffer_words)
        self.session_chunk_counts[session_id] = 0
        self.session_emitted[session_id] = set()
        self.session_segment_id[session_id] += 1

    def get_current_buffer(self, session_id: str) -> str:
        return " ".join(self.session_buffers[session_id])

    def get_session_hits(self, session_id: str) -> List:
        return list(self.session_hits[session_id])

    def reset_session(self, session_id: str):
        self.session_buffers.pop(session_id, None)
        self.session_emitted.pop(session_id, None)
        self.session_segment_id.pop(session_id, None)
        self.session_hits.pop(session_id, None)


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# PRETTY PRINTERS
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def print_results(results: List[ScriptureHit], transcript: str):
    print("\n" + "=" * 72)
    print("SCRIPTURE SCANNER RESULTS")
    print("=" * 72)
    print(f"Transcript: {transcript}\n")

    if not results:
        print("No scripture references detected.\n")
        return

    for i, hit in enumerate(results, 1):
        print(f"Result #{i}")
        print(f"  Reference:    {hit.reference}")
        print(f"  Original:     {hit.original_phrase}")
        print(f"  Parsed:       {hit.parsed_phrase}")
        print(f"  Confidence:   {hit.confidence:.2%}")
        print(f"  Method:       {hit.method.value}")
        print(f"  Fuzzy score:  {hit.fuzzy_match_score:.2%}")
        if hit.bible_text:
            print(f"  Bible text:   {hit.bible_text[:180]}...")
        print(f"  Evidence:     {hit.evidence}")
        print("-" * 72)