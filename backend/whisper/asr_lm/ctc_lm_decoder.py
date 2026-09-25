"""CTC beam-search decoder driven by the Twi n-gram LM.

Drop-in for the MMS greedy decode path in asr_worker._transcribe(). Gated by
ASR_LM_ENABLED — when off, nothing here is imported.
"""
import os
from typing import List, Optional

import numpy as np

from pyctcdecode.alphabet import Alphabet
from pyctcdecode.decoder import BeamSearchDecoderCTC

from .ngram_lm import PyNgramLM

_DEFAULT_LM = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))),
    "data", "asr_lm", "twi_ngram.pkl",
)


_BOS_EOS = {"<s>": "\x01", "</s>": "\x02", "<pad>": ""}


def labels_from_tokenizer(tokenizer, n_labels: int) -> List[str]:
    """Ordered CTC label list for pyctcdecode, from the model's actual output
    width. The MMS adapter's lm_head is sized to len(tokenizer) (vocab + <s>/</s>),
    which is wider than vocab.json — read it from the tokenizer so the label
    count matches the logits."""
    labels = []
    for i in range(n_labels):
        tok = tokenizer.convert_ids_to_tokens(i)
        if tok is None:
            labels.append(f"\x03{i}")            # unused output slot
        elif tok in _BOS_EOS:
            labels.append(_BOS_EOS[tok])
        else:
            labels.append(tok)                    # "|", "[PAD]", "[UNK]" handled by pyctcdecode
    # de-dup any accidental collisions (e.g. two blanks) by making them unique
    seen = {}
    for i, lab in enumerate(labels):
        if lab in seen and lab not in ("", " "):
            labels[i] = f"{lab}\x04{i}"
        seen[lab] = i
    return labels


class LMDecoder:
    def __init__(
        self,
        labels: List[str],
        lm_path: str = _DEFAULT_LM,
        alpha: float = 0.5,
        beta: float = 1.5,
        beam_width: int = 100,
        beam_prune_logp: float = -10.0,
        token_min_logp: float = -5.0,
    ):
        self._alphabet = Alphabet.build_alphabet(list(labels))
        self._lm = PyNgramLM.load(lm_path, alpha=alpha, beta=beta)
        self._decoder = BeamSearchDecoderCTC(self._alphabet, self._lm)
        self.beam_width = beam_width
        self.beam_prune_logp = beam_prune_logp
        self.token_min_logp = token_min_logp

    def reset_params(self, alpha: Optional[float] = None, beta: Optional[float] = None) -> None:
        self._lm.reset_params(alpha=alpha, beta=beta)

    def decode(self, logits: np.ndarray) -> str:
        """logits: [T, vocab] (raw logits or log-probs, pyctcdecode handles both)."""
        return self._decoder.decode(
            logits.astype("float32"),
            beam_width=self.beam_width,
            beam_prune_logp=self.beam_prune_logp,
            token_min_logp=self.token_min_logp,
        ).strip()

    @classmethod
    def from_tokenizer(cls, tokenizer, n_labels: int, **kw) -> "LMDecoder":
        return cls(labels_from_tokenizer(tokenizer, n_labels), **kw)
