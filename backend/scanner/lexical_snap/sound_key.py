"""Context-free phonetic fold for Twi.

Maps a word to a canonical "sound key" by collapsing distinctions that ASR
output and Twi orthography disagree on but that do not change meaning. Used as
a SECONDARY index — the primary match is weighted edit distance. sound_key
catches pairs that are too far apart in raw edit distance but "sound the same"
once folded.

Deliberately keeps ɛ != e and ɔ != o (per the project constraint — no loose
vowel fold). Rules are v1 / tentative; refine against the confusion analysis
that learn_costs.py produces.
"""
import re

from .normalize import normalize_twi

# order matters — longer digraphs first
_DIGRAPH_RULES = [
    (re.compile(r"ky"), "c"),   # ky / tɕ  -> single class
    (re.compile(r"gy"), "j"),   # gy / dʑ
    (re.compile(r"tw"), "cw"),
    (re.compile(r"dw"), "jw"),
    (re.compile(r"hy"), "sh"),  # hy / ɕ
    (re.compile(r"hw"), "hw"),  # keep
    (re.compile(r"ny"), "N"),   # palatal nasal
    (re.compile(r"ph"), "f"),
    (re.compile(r"gh"), "g"),
]

_DOUBLE_RE = re.compile(r"(.)\1+")
_EDGE_WEAK_RE = re.compile(r"^['h]+|['h]+$")


def sound_key(word: str) -> str:
    w = normalize_twi(word)
    if not w:
        return ""
    for pat, repl in _DIGRAPH_RULES:
        w = pat.sub(repl, w)
    w = _DOUBLE_RE.sub(r"\1", w)          # talentee -> talente, wɔɔ -> wɔ
    w = _EDGE_WEAK_RE.sub("", w)          # tolerate a weak leading/trailing h or '
    return w
