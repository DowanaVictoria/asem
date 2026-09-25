"""LexicalSnapper — the pluggable Twi-ASR → Bible corrector.

Two public methods:
  * snap(text)     -> text with every word replaced by its nearest Bible word
                      (top-1, or left as-is if nothing is close enough)
  * retrieve(text) -> [SnapHit] verse candidates, scored by idf-weighted word
                      overlap between the snapped words and each verse

Nothing about it is hard-coded per word. It only has:
  - the Bible's own vocabulary (dictionary.py)
  - a context-free character edit-cost table (edit_costs.py; uniform until learned)
  - a small phonetic fold (sound_key.py)
"""
import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from rapidfuzz import process
from rapidfuzz.distance import Levenshtein

from .dictionary import BibleDictionary
from .edit_costs import EditCosts
from .normalize import normalize_twi, tokenize
from .sound_key import sound_key


def _relax(dp: list, idx: int, score: float, path: list) -> None:
    if score > dp[idx][0]:
        dp[idx] = (score, path)


@dataclass
class SnapHit:
    """Duck-compatible with whisper_scanner_v3.ScriptureHit for the fields
    StreamingScriptureDetector.detect() actually reads."""
    book: str
    chapter: int
    verse: int
    verse_end: Optional[int]
    confidence: float
    original_phrase: str
    bible_text: str
    method: str = "lexical_snap"
    evidence: Dict[str, Any] = field(default_factory=dict)
    parsed_phrase: str = ""
    match_word_start: int = -1
    match_word_end: int = -1

    @property
    def reference(self) -> str:
        return f"{self.book} {self.chapter}:{self.verse}"


class LexicalSnapper:
    def __init__(
        self,
        dictionary: BibleDictionary,
        costs: Optional[EditCosts] = None,
        *,
        shortlist_n: int = 25,
        shortlist_cutoff: float = 0.55,
        snap_threshold: float = 0.62,
        prior_weight: float = 0.4,
        min_query_words: int = 2,
        min_verse_score: float = 0.12,
        bigram_bonus: float = 0.15,
        segment: bool = False,   # net-neutral for retrieval under top-1; see eval notes
        seg_penalty: float = 0.22,
        merge_penalty: float = 0.18,
        min_seg_sim: float = 0.80,
        max_piece_len: int = 16,
    ):
        self.dict = dictionary
        self.costs = costs or EditCosts(None)
        self.forms = dictionary.forms
        self.form_set = set(self.forms)
        self.shortlist_n = shortlist_n
        self.shortlist_cutoff = shortlist_cutoff
        self.snap_threshold = snap_threshold
        self.prior_weight = prior_weight   # noisy-channel: weight on log P(bible word)
        self.min_query_words = min_query_words
        self.min_verse_score = min_verse_score
        self.bigram_bonus = bigram_bonus
        # word-boundary handling — deliberately conservative: only try a
        # split/merge when the token has NO decent single-word match at all,
        # and only take it when the pieces snap clearly better.
        self.segment = segment
        self.seg_penalty = seg_penalty       # cost per extra piece when splitting
        self.merge_penalty = merge_penalty   # cost for gluing tokens together
        self.min_seg_sim = min_seg_sim       # mean piece similarity a split must reach
        self.max_piece_len = max_piece_len
        self._cache: Dict[str, tuple] = {}
        self._seg_cache: Dict[str, tuple] = {}

    # ── build helper ─────────────────────────────────────────────────────────
    @classmethod
    def from_paths(cls, dict_path: str, costs_path: Optional[str] = None, **kw) -> "LexicalSnapper":
        return cls(BibleDictionary.load(dict_path), EditCosts.load(costs_path), **kw)

    # ── word snap ────────────────────────────────────────────────────────────
    def _snap_word(self, w: str) -> tuple:
        """(bible_word | None, similarity 0..1)."""
        w = normalize_twi(w)
        if not w:
            return None, 0.0
        if w in self._cache:
            return self._cache[w]
        if w in self.form_set:
            self._cache[w] = (w, 1.0)
            return w, 1.0

        # fast shortlist by plain normalised Levenshtein similarity
        shortlist = process.extract(
            w, self.forms, scorer=Levenshtein.normalized_similarity,
            limit=self.shortlist_n, score_cutoff=self.shortlist_cutoff,
        )
        cands = {c for c, _s, _i in shortlist}
        cands.update(self.dict.by_sound.get(sound_key(w), [])[: self.shortlist_n])
        if not cands:
            self._cache[w] = (None, 0.0)
            return None, 0.0

        # noisy-channel pick:  argmax  -edit_cost(w|c) + prior_weight * log P(c)
        # channel cost from the (learned; uniform in v1) edit table; prior from
        # the word's Bible frequency, so a common form like `talente` beats a
        # rare one like `talent` even when the rare one is 1 edit closer.
        best, best_sim, best_score = None, 0.0, -1e18
        for c in cands:
            sim = self.costs.normalized_similarity(w, c)
            if sim < self.snap_threshold:
                continue
            dist = self.costs.distance(w, c)
            prior = math.log(self.dict.word_df.get(c, 0) + 1)
            score = -dist + self.prior_weight * prior
            if score > best_score:
                best, best_sim, best_score = c, sim, score

        result = (best, best_sim) if best is not None else (None, 0.0)
        self._cache[w] = result
        return result

    # ── word-boundary handling ──────────────────────────────────────────────
    def _segment_string(self, s: str, max_pieces: int = 3) -> tuple:
        """Best char-level segmentation of `s` into <= max_pieces Bible words.
        Returns (score, [(piece, bible_word|None, sim), ...]). Each piece pays a
        `seg_penalty` so it only splits when the pieces genuinely snap better."""
        if s in self._seg_cache:
            return self._seg_cache[s]
        n = len(s)
        if n < 2:
            self._seg_cache[s] = (0.0, [(s, None, 0.0)])
            return self._seg_cache[s]
        NEG = -1e18
        # dp[j] = (best_score, path, n_pieces) for s[:j]
        dp = [(NEG, None, 0)] * (n + 1)
        dp[0] = (0.0, [], 0)
        for j in range(2, n + 1):
            for i in range(max(0, j - self.max_piece_len), j - 1):
                base, path, npc = dp[i]
                if base == NEG or npc >= max_pieces:
                    continue
                piece = s[i:j]
                bw, sim = self._snap_word(piece)
                # a piece must be a STRONG match to a real word to count for
                # anything — a weak fuzzy hit is treated as garbage so the DP
                # won't shatter a token into near-miss fragments.
                if bw is not None and sim >= 0.82:
                    seg_score = sim - self.seg_penalty
                else:
                    seg_score = -0.4 - self.seg_penalty
                cand = base + seg_score
                if cand > dp[j][0]:
                    dp[j] = (cand, path + [(piece, bw, sim)], npc + 1)
        # add the penalties back for the 1-piece baseline so scores are comparable
        result = (dp[n][0] + self.seg_penalty, dp[n][1] or [(s, None, 0.0)])
        self._seg_cache[s] = result
        return result

    @staticmethod
    def _mean_piece_sim(pieces: list) -> float:
        real = [si for _p, b, si in pieces if b is not None]
        return sum(real) / len(pieces) if pieces else 0.0

    def snap_tokens(self, text: str) -> List[tuple]:
        """Snap with keep / merge / split decisions across ASR token boundaries.
        Returns [(surface, bible_word|None, sim), ...] — length may differ from
        the input token count."""
        toks = tokenize(text)
        if not toks:
            return []
        if not self.segment:
            return [(w, *self._snap_word(w)) for w in toks]

        N = len(toks)
        NEG = -1e18
        dp = [(NEG, None)] * (N + 1)
        dp[0] = (0.0, [])
        for k in range(N):
            base, path = dp[k]
            if base == NEG:
                continue
            w = toks[k]
            kb, ks = self._snap_word(w)
            keep_score = ks if kb is not None else 0.15

            # A) keep token k as one word (always available)
            _relax(dp, k + 1, base + keep_score, path + [(w, kb, ks)])

            # merge/split only when token k has NO decent single-word match —
            # a token that snaps to a real word is left alone (top-1 policy).
            if kb is not None:
                continue

            # B) merge tokens k..k+1 (and k..k+2), then re-segment the glued run.
            #    Covers a boundary the ASR put in the wrong place across tokens.
            for span in (2, 3):
                if k + span > N:
                    break
                glued = "".join(toks[k:k + span])
                if len(glued) > self.max_piece_len + 6:
                    continue
                sc, pieces = self._segment_string(glued, max_pieces=span + 1)
                if len(pieces) >= 2 and self._mean_piece_sim(pieces) >= self.min_seg_sim:
                    _relax(dp, k + span, base + sc - self.merge_penalty,
                           path + [(p, b, si) for p, b, si in pieces])

            # C) split token k into 2..3 words (ASR glued words together)
            if len(w) >= 5:
                sc, pieces = self._segment_string(w, max_pieces=3)
                if len(pieces) >= 2 and self._mean_piece_sim(pieces) >= self.min_seg_sim:
                    _relax(dp, k + 1, base + sc,
                           path + [(p, b, si) for p, b, si in pieces])

        return dp[N][1] or [(w, *self._snap_word(w)) for w in toks]

    # ── public: snap ────────────────────────────────────────────────────────
    def snap(self, text: str) -> str:
        return " ".join(b if b is not None else surf
                        for surf, b, _ in self.snap_tokens(text))

    def snap_detail(self, text: str) -> List[tuple]:
        """[(surface, snapped_or_None, similarity)] — for eval/inspection."""
        return [(surf, b, round(si, 3)) for surf, b, si in self.snap_tokens(text)]

    # ── public: retrieve ────────────────────────────────────────────────────
    def retrieve(self, text: str, top_k: int = 10) -> List[SnapHit]:
        segd = self.snap_tokens(text)
        if len(segd) < self.min_query_words:
            return []

        snapped_seq = [b for _s, b, _si in segd]
        n_query = len(segd)
        snapped_sim: Dict[str, float] = {}
        for _s, b, si in segd:
            if b is not None:
                snapped_sim[b] = max(snapped_sim.get(b, 0.0), si)
        eff = [(b, snapped_sim[b]) for b in dict.fromkeys(x for x in snapped_seq if x is not None)]
        if len(eff) < self.min_query_words:
            return []

        total_idf = sum(self.dict.idf(b) for b, _ in eff) or 1.0

        candidate_ids = set()
        for b, _ in eff:
            candidate_ids |= self.dict.postings.get(b, set())

        scored = []
        for vid in candidate_ids:
            v = self.dict.by_id[vid]
            vtok = v["tokens"]
            vset = set(vtok)
            s = sum(self.dict.idf(b) * sim for b, sim in eff if b in vset) / total_idf

            bonus = 0.0
            for i in range(len(snapped_seq) - 1):
                a, c = snapped_seq[i], snapped_seq[i + 1]
                if a and c and any(vtok[j] == a and vtok[j + 1] == c for j in range(len(vtok) - 1)):
                    bonus += self.bigram_bonus
            s = min(1.0, s + bonus)
            if s >= self.min_verse_score:
                matched = sum(1 for b, _ in eff if b in vset)
                scored.append((s, matched, v))

        scored.sort(key=lambda x: x[0], reverse=True)
        snapped_text = " ".join(b if b is not None else surf for surf, b, _ in segd)

        hits = []
        for s, matched, v in scored[:top_k]:
            hits.append(SnapHit(
                book=v["book"], chapter=v["chapter"], verse=v["verse"], verse_end=None,
                confidence=self._to_confidence(s, len(eff), n_query),
                original_phrase=snapped_text[:200],
                parsed_phrase=snapped_text[:200],
                bible_text=v["text"],
                evidence={
                    "layer": "lexical_snap",
                    "overlap_score": round(s, 4),
                    "words_matched": matched,
                    "words_effective": len(eff),
                    "snapped_words": [b for b, _ in eff],
                },
            ))
        return hits

    def _to_confidence(self, score: float, n_eff: int, n_query: int) -> float:
        coverage = n_eff / max(n_query, 1)
        c = (0.30 + 0.62 * score) * (0.6 + 0.4 * coverage)
        if n_query < 4:
            c *= 0.8
        return round(min(0.95, max(0.0, c)), 4)
