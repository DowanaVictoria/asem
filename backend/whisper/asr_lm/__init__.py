"""Twi n-gram LM beam-search decoding for the MMS/CTC ASR path.

Pluggable and removable: gated by the `ASR_LM_ENABLED` config flag (default
off). Nothing imports this package unless the flag is set. Delete the directory
and turn the flag off to fully remove it.

Build the LM once:  python -m backend.whisper.asr_lm.build_lm
Compare vs greedy:  python -m backend.whisper.asr_lm.eval
"""
from .ctc_lm_decoder import LMDecoder, labels_from_tokenizer
from .ngram_lm import PyNgramLM

__all__ = ["LMDecoder", "PyNgramLM", "labels_from_tokenizer"]
