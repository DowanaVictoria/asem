"""Build the me5-base fine-tuning corpus.

Pairs the same verse expressed two ways:
  anchor   = "query: "   + New Revised Asante Twi (twi_bible.db)      -- the retrieval query side
  positive = "passage: "  + Asante Twi Contemporary 2020 (open_bible)  -- stand-in for how a
                                                                         speaker paraphrases it

The two translations differ in ~65% of their words per verse while carrying the
same meaning (word-Jaccard median ~0.33) — that is the "same meaning, different
words" signal we want the embedding to learn.

    python -m backend.embeddings.build_pairs

Output: data/embeddings/me5base_twi_pairs/{train,dev,test}.jsonl
"""
import glob
import json
import os
import random
import re
import sqlite3
import sys
from collections import defaultdict

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, _ROOT)
from backend.scanner.lexical_snap.normalize import normalize_twi

OUT_DIR = os.path.join(_ROOT, "data", "embeddings", "me5base_twi_pairs")
CONT_DIR = os.path.join(_ROOT, "data", "open_bible_asante_twi_contemporary_2020", "readable_text")
DB_PATH = os.path.join(_ROOT, "data", "twi_bible.db")

Q_PREFIX, D_PREFIX = "query: ", "passage: "
MIN_WORDS = 4
MIN_JACCARD = 0.10      # below -> almost certainly a mis-alignment / boilerplate row
MAX_JACCARD = 0.85      # above -> the two renderings are basically identical, no signal
MAX_LEN_RATIO = 3.0

# trailing section headers sometimes get glued to the last verse of a passage
_HEADER_TAIL = re.compile(r"(?<=[.!?”\"])\s+([A-ZƐƆ][\wɛɔ’'-]*(?:\s+[A-ZƐƆ][\wɛɔ’'-]*){1,6})\s*$")


def toks(s: str):
    return normalize_twi(s).split()


def jaccard(a, b):
    sa, sb = set(a), set(b)
    return len(sa & sb) / max(len(sa | sb), 1)


def strip_header_tail(text: str) -> str:
    return _HEADER_TAIL.sub("", text).strip()


# ── Contemporary 2020 ────────────────────────────────────────────────────────
def load_contemporary():
    out = {}
    for fp in glob.glob(os.path.join(CONT_DIR, "*.txt")):
        book = chap = None
        for ln in open(fp, encoding="utf-8").read().splitlines():
            h = re.match(r"^([A-Za-zɛɔ ]+?) (\d+)$", ln.strip())
            if h:
                book, chap = h.group(1).strip(), int(h.group(2))
                continue
            v = re.match(r"^(\d+)\t(.+)$", ln)
            if v and book and chap:
                out[(book, chap, int(v.group(1)))] = strip_header_tail(v.group(2).strip())
    return out


# ── DB (dedup + de-contaminate against the paired text) ──────────────────────
def load_db():
    con = sqlite3.connect(DB_PATH)
    rows = con.execute("SELECT book,chapter,verse,text FROM verses WHERE text IS NOT NULL").fetchall()
    con.close()
    grouped = defaultdict(list)
    for b, c, v, t in rows:
        if t and t.strip():
            grouped[(b, c, v)].append(t.strip())
    return grouped


def main():
    random.seed(42)
    cont = load_contemporary()
    db = load_db()
    print(f"Contemporary 2020: {len(cont):,} verses   DB: {len(db):,} refs "
          f"({sum(len(v) for v in db.values()):,} rows)")

    shared = sorted(set(db) & set(cont))
    print(f"shared refs: {len(shared):,}")

    pairs = []
    drop_short = drop_jac_lo = drop_jac_hi = drop_ratio = 0
    for k in shared:
        c_txt = cont[k]
        c_tok = toks(c_txt)
        if len(c_tok) < MIN_WORDS:
            drop_short += 1
            continue
        # among duplicate DB rows for this ref, keep the one closest to the
        # Contemporary text (drops "(c) 2012 The Bible Society" boilerplate rows)
        cands = [(t, toks(t)) for t in db[k]]
        cands = [(t, tk) for t, tk in cands if len(tk) >= MIN_WORDS]
        if not cands:
            drop_short += 1
            continue
        d_txt, d_tok = max(cands, key=lambda x: jaccard(x[1], c_tok))
        j = jaccard(d_tok, c_tok)
        if j < MIN_JACCARD:
            drop_jac_lo += 1
            continue
        if j > MAX_JACCARD:
            drop_jac_hi += 1
            continue
        r = len(d_tok) / max(len(c_tok), 1)
        if r > MAX_LEN_RATIO or r < 1 / MAX_LEN_RATIO:
            drop_ratio += 1
            continue
        book, chap, vs = k
        pairs.append({
            "anchor": Q_PREFIX + normalize_twi(d_txt),
            "positive": D_PREFIX + normalize_twi(c_txt),
            "ref": f"{book} {chap}:{vs}",
            "jaccard": round(j, 3),
        })

    random.shuffle(pairs)
    print(f"\nkept {len(pairs):,} pairs   "
          f"(dropped: short {drop_short}, jaccard<{MIN_JACCARD} {drop_jac_lo}, "
          f"jaccard>{MAX_JACCARD} {drop_jac_hi}, len-ratio {drop_ratio})")
    js = [p["jaccard"] for p in pairs]
    print(f"jaccard: min {min(js):.2f}  mean {sum(js)/len(js):.2f}  max {max(js):.2f}")

    n = len(pairs)
    n_test = n_dev = max(200, n // 40)
    splits = {"test": pairs[:n_test], "dev": pairs[n_test:n_test + n_dev], "train": pairs[n_test + n_dev:]}
    os.makedirs(OUT_DIR, exist_ok=True)
    for name, rows in splits.items():
        with open(os.path.join(OUT_DIR, f"{name}.jsonl"), "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(f"  {name}: {len(rows):,}")
    print(f"\nsaved -> {OUT_DIR}")
    print("\nsample pairs:")
    for p in splits["train"][:4]:
        print(f"  [{p['ref']}]  J={p['jaccard']}")
        print(f"    A: {p['anchor']}")
        print(f"    P: {p['positive']}")


if __name__ == "__main__":
    main()
