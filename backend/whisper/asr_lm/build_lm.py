"""Build the Twi n-gram LM for CTC decoding.

    python -m backend.whisper.asr_lm.build_lm [--order 4] [--min-count 2]

Corpus (all normalised with normalize_twi so it matches the ASR output space):
  - twi_bible.db verse text
  - training_data.csv  text_twi column
  - open_bible_asante_twi_contemporary_2020/readable_text/*.txt
  - verse_reference_patterns.txt   (spoken citation phrases — "gyenesis eti baako aba baako")
  - twi_bible TTS transcripts (real spoken Twi)

Output: data/asr_lm/twi_ngram.pkl
"""
import argparse
import collections
import csv
import glob
import os
import pickle
import re
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, _ROOT)

from backend.scanner.lexical_snap.normalize import normalize_twi

OUT = os.path.join(_ROOT, "data", "asr_lm", "twi_ngram.pkl")
_SENT_SPLIT = re.compile(r"[.!?;:\n]+")
_WORD_RE = re.compile(r"[a-zɛɔ'0-9]+")


def sentences():
    n = 0
    # 1. Bible DB
    import sqlite3
    con = sqlite3.connect(os.path.join(_ROOT, "data", "twi_bible.db"))
    for (t,) in con.execute("SELECT text FROM verses WHERE text IS NOT NULL"):
        for s in _SENT_SPLIT.split(t):
            yield s
            n += 1
    con.close()

    # 2. training_data.csv
    csv.field_size_limit(10 ** 7)
    p = os.path.join(_ROOT, "data", "training_data.csv")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            for row in csv.DictReader(f):
                for s in _SENT_SPLIT.split(row.get("text_twi", "")):
                    yield s

    # 3. open_bible readable_text
    for fp in glob.glob(os.path.join(
            _ROOT, "data", "open_bible_asante_twi_contemporary_2020", "readable_text", "*.txt")):
        for s in _SENT_SPLIT.split(open(fp, encoding="utf-8").read()):
            yield s

    # 4. spoken citation phrases
    p = os.path.join(_ROOT, "data", "verse_reference_patterns.txt")
    if os.path.exists(p):
        for line in open(p, encoding="utf-8"):
            yield line

    # 5. TTS transcripts (real spoken Twi)
    tts = os.path.join(_ROOT, "data", "twi_bible_tts", "worldboss___twi_bible_v2_tts",
                       "default", "0.0.0", "7f4ae09dc26c3468ea25a88a7301335af735a3a7")
    shards = sorted(glob.glob(f"{tts}/*.arrow"))
    if shards:
        try:
            from datasets import Dataset
            for sh in shards:
                ds = Dataset.from_file(sh)
                for i in range(len(ds)):
                    for s in _SENT_SPLIT.split(ds[i]["Transcript"]):
                        yield s
        except Exception as e:
            print(f"  (skipped TTS transcripts: {e})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--order", type=int, default=4)
    ap.add_argument("--min-count", type=int, default=2, help="prune n-grams (order>=3) below this")
    args = ap.parse_args()

    order = args.order
    counts = [collections.defaultdict(collections.Counter) for _ in range(order)]
    vocab = collections.Counter()
    n_sent = n_tok = 0

    for raw in sentences():
        toks = _WORD_RE.findall(normalize_twi(raw))
        if len(toks) < 2:
            continue
        n_sent += 1
        n_tok += len(toks)
        for w in toks:
            vocab[w] += 1
            counts[0][""][w] += 1
        for n in range(1, order):
            for i in range(n, len(toks)):
                ctx = " ".join(toks[i - n:i])
                counts[n][ctx][toks[i]] += 1
        if n_sent % 200000 == 0:
            print(f"  {n_sent:,} sentences, {n_tok:,} tokens ...")

    # prune
    pruned = [dict(counts[0])]
    for n in range(1, order):
        mc = args.min_count if n >= 2 else 1
        lvl = {}
        for ctx, tbl in counts[n].items():
            kept = {w: c for w, c in tbl.items() if c >= mc}
            if kept:
                lvl[ctx] = kept
        pruned.append(lvl)

    vocab_keep = {w for w, c in vocab.items() if c >= 1}
    prefixes = set()
    for w in vocab_keep:
        for i in range(1, len(w) + 1):
            prefixes.add(w[:i])

    model = {
        "order": order,
        "counts": pruned,
        "vocab": sorted(vocab_keep),
        "prefixes": prefixes,
        "unigram_total": sum(vocab.values()),
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "wb") as f:
        pickle.dump(model, f, protocol=pickle.HIGHEST_PROTOCOL)

    print(f"\nsentences {n_sent:,}  tokens {n_tok:,}  vocab {len(vocab_keep):,}")
    for n in range(order):
        print(f"  {n+1}-gram contexts: {len(pruned[n]):,}")
    print(f"saved -> {OUT}  ({os.path.getsize(OUT) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
