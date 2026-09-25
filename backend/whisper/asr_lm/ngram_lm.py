"""A small, dependency-free n-gram language model for CTC beam-search decoding.

Stupid-backoff scoring (Brants et al. 2007): fast, un-normalised, works well as
a decoder LM. Implements pyctcdecode's AbstractLanguageModel so it drops into
BeamSearchDecoderCTC in place of a KenLM model — no kenlm build required.
"""
import math
import pickle
from typing import Any, Dict, List, Tuple

from pyctcdecode.language_model import AbstractLanguageModel

_BACKOFF = math.log(0.4)
_OOV_LOGP = -14.0   # log-prob floor for a word the LM has never seen


class NgramState:
    """LM state = the last (order-1) real words seen."""
    __slots__ = ("words",)

    def __init__(self, words: Tuple[str, ...] = ()):
        self.words = words

    def __repr__(self):
        return f"NgramState{self.words}"


class PyNgramLM(AbstractLanguageModel):
    def __init__(self, model: Dict[str, Any], alpha: float = 0.5, beta: float = 1.5):
        self._order = model["order"]
        # counts[n] = {context_str -> {word -> count}}; counts[0] = {"" -> {word -> count}}
        self._counts: List[Dict[str, Dict[str, int]]] = model["counts"]
        self._totals: List[Dict[str, int]] = [
            {ctx: sum(tbl.values()) for ctx, tbl in level.items()}
            for level in self._counts
        ]
        self._unigram_total = self._totals[0].get("", 1)
        self._vocab: set = set(model["vocab"])
        self._prefixes: set = model.get("prefixes") or self._build_prefixes()
        self.alpha = alpha
        self.beta = beta

    def _build_prefixes(self) -> set:
        pref = set()
        for w in self._vocab:
            for i in range(1, len(w) + 1):
                pref.add(w[:i])
        return pref

    @classmethod
    def load(cls, path: str, alpha: float = 0.5, beta: float = 1.5) -> "PyNgramLM":
        with open(path, "rb") as f:
            return cls(pickle.load(f), alpha=alpha, beta=beta)

    # ── AbstractLanguageModel ───────────────────────────────────────────────
    @property
    def order(self) -> int:
        return self._order

    def get_start_state(self) -> NgramState:
        return NgramState(())

    def reset_params(self, alpha: float = None, beta: float = None, **_: Any) -> None:
        if alpha is not None:
            self.alpha = alpha
        if beta is not None:
            self.beta = beta

    def score_partial_token(self, partial_token: str) -> float:
        if not partial_token or partial_token in self._prefixes:
            return 0.0
        return -3.0   # impossible word prefix — prune this beam

    def score(self, prev_state: NgramState, word: str, is_last_word: bool = False):
        lp = self._stupid_backoff(prev_state.words, word)
        new_words = (prev_state.words + (word,))[-(self._order - 1):]
        return self.alpha * lp + self.beta, NgramState(new_words)

    # ── stupid backoff ─────────────────────────────────────────────────────
    def _stupid_backoff(self, context: Tuple[str, ...], word: str) -> float:
        if word not in self._vocab:
            return _OOV_LOGP
        L = min(len(context), self._order - 1)
        for n in range(L, 0, -1):
            ctx = " ".join(context[-n:])
            tbl = self._counts[n].get(ctx)
            if tbl and word in tbl:
                return math.log(tbl[word] / self._totals[n][ctx]) + (L - n) * _BACKOFF
        c = self._counts[0].get("", {}).get(word, 0)
        if c:
            return math.log(c / self._unigram_total) + L * _BACKOFF
        return _OOV_LOGP
