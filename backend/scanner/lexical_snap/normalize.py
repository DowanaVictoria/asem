"""Safe Twi text canonicalisation — the ONLY normalisation this module does.

Deliberately conservative. It NEVER collapses ɛ/e or ɔ/o (they are distinct
letters with minimal pairs). It only fixes things that are genuinely the same:
Unicode form, the several apostrophe/elision code points, the nasal tilde
(which the Bible DB does not mark), case, and whitespace.

See the audit (2026-08-28): all four sources already agree on ɛ (U+025B) and
ɔ (U+0254); the real mismatches are the apostrophe (model emits U+02BC, DB
stores U+2019) and the nasal tilde (transcripts mark ã/õ, DB does not).
"""
import re
import unicodedata

# every apostrophe-like code point seen across model vocab / DB / transcripts
_APOSTROPHES = "'’‘ʼ`´′"
_APOS_MAP = {ord(c): "'" for c in _APOSTROPHES}
_NASAL_MAP = {ord("ã"): "a", ord("õ"): "o", ord("ẽ"): "e", ord("ĩ"): "i", ord("ũ"): "u"}
_WS_RE = re.compile(r"\s+")


def normalize_twi(text: str) -> str:
    if not text:
        return ""
    text = unicodedata.normalize("NFC", text).lower()
    text = text.translate(_APOS_MAP)
    text = text.translate(_NASAL_MAP)
    text = _WS_RE.sub(" ", text)
    return text.strip()


# words we tokenise on: Twi letters + the canonical apostrophe
_WORD_RE = re.compile(r"[a-zɛɔ']+")


def tokenize(text: str) -> list:
    return _WORD_RE.findall(normalize_twi(text))
