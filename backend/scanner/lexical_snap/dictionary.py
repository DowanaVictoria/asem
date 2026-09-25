"""The Bible as a closed vocabulary: every normalised word form, its verse
postings, and its document frequency. Built once by build_dictionary.py from
twi_bible.db, then loaded read-only at runtime.
"""
import json
import math
import os
from collections import defaultdict

from .normalize import normalize_twi, tokenize
from .sound_key import sound_key


class BibleDictionary:
    def __init__(self, verses: list, word_df: dict, postings: dict):
        # verses: [{"id","book","chapter","verse","text","tokens":[...]}]
        self.verses = verses
        self.by_id = {v["id"]: v for v in verses}
        self.word_df = word_df                     # form -> num verses containing it
        self.postings = {w: set(ids) for w, ids in postings.items()}
        self.forms = list(word_df)
        self.num_verses = len(verses)

        # secondary index: sound_key -> [forms]
        self.by_sound = defaultdict(list)
        for w in self.forms:
            self.by_sound[sound_key(w)].append(w)

    def idf(self, word: str) -> float:
        df = self.word_df.get(word, 0)
        return math.log((self.num_verses + 1) / (df + 1)) + 1.0

    # ── persistence ──────────────────────────────────────────────────────────
    def save(self, path: str):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        payload = {
            "verses": self.verses,
            "word_df": self.word_df,
            "postings": {w: sorted(ids) for w, ids in self.postings.items()},
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)

    @classmethod
    def load(cls, path: str) -> "BibleDictionary":
        with open(path, encoding="utf-8") as f:
            p = json.load(f)
        return cls(p["verses"], p["word_df"], p["postings"])

    # ── build ────────────────────────────────────────────────────────────────
    @classmethod
    def build_from_sqlite(cls, db_path: str) -> "BibleDictionary":
        import sqlite3

        con = sqlite3.connect(db_path)
        rows = con.execute(
            "SELECT id, book, chapter, verse, text FROM verses WHERE text IS NOT NULL"
        ).fetchall()
        con.close()

        verses = []
        word_df = defaultdict(int)
        postings = defaultdict(set)
        for vid, book, chapter, verse, text in rows:
            toks = tokenize(text)
            verses.append({
                "id": vid, "book": book, "chapter": chapter, "verse": verse,
                "text": normalize_twi(text), "tokens": toks,
            })
            for w in set(toks):
                word_df[w] += 1
                postings[w].add(vid)
        return cls(verses, dict(word_df), {w: ids for w, ids in postings.items()})
