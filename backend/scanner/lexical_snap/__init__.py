"""Pluggable Twi-ASR → Bible lexical corrector.

Removable: it is a self-contained package + one config flag
(`LEXICAL_SNAP_ENABLED`, default off). Nothing else imports it unless the flag
is set. Delete this directory and turn the flag off to fully remove it.
"""
from .dictionary import BibleDictionary
from .edit_costs import EditCosts
from .normalize import normalize_twi
from .snapper import LexicalSnapper, SnapHit
from .sound_key import sound_key

__all__ = ["LexicalSnapper", "SnapHit", "BibleDictionary", "EditCosts",
           "normalize_twi", "sound_key"]
