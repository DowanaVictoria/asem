"""LocalAgreement-2 confirmation buffer — shared by all real ASR workers."""

from typing import List


def _lcp(a: List[str], b: List[str]) -> List[str]:
    """Return the longest common prefix of two word lists (case-insensitive)."""
    k = 0
    for x, y in zip(a, b):
        if x.lower() == y.lower():
            k += 1
        else:
            break
    return list(b[:k])


class LocalAgreementBuffer:
    """
    Implements LocalAgreement-2: a word is emitted only after two consecutive
    overlapping transcription passes agree on it.

    Usage per transcription step:
        new_words = buf.process(hypothesis_words)
        if new_words:
            emit(" ".join(new_words))

    Call reset() at session start/stop.
    Read context_prompt to get the Whisper initial_prompt string.
    """

    def __init__(self, min_words: int = 2, prompt_words: int = 10):
        self._min_words    = min_words
        self._prompt_words = prompt_words
        self._prev:    List[str] = []   # h_{n-1}
        self._emitted: List[str] = []   # phi_hat_{n-1}
        self._prompt:  str       = ""   # p_n

    # ── Public API ─────────────────────────────────────────────────────────────

    def process(self, words: List[str]) -> List[str]:
        """
        Given the current hypothesis word list, return newly confirmed words
        (those that should be emitted to Kafka). Returns [] if nothing is ready.
        """
        if not words:
            self._prev = []
            return []

        phi = _lcp(self._prev, words)
        new_words: List[str] = []

        if len(phi) >= self._min_words and len(phi) > len(self._emitted):
            new_words      = phi[len(self._emitted):]
            self._emitted  = phi

        self._prev   = words
        self._prompt = " ".join(self._emitted[-self._prompt_words:])
        return new_words

    def reset(self) -> None:
        self._prev    = []
        self._emitted = []
        self._prompt  = ""

    @property
    def context_prompt(self) -> str:
        return self._prompt
