"""Build the Bible word dictionary + verse postings from twi_bible.db.

    python -m backend.scanner.lexical_snap.build_dictionary \
        [--db data/twi_bible.db] [--out data/lexical_snap/bible_dict.json]

Run once (and again whenever twi_bible.db changes).
"""
import argparse
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, _ROOT)

from backend.scanner.lexical_snap.dictionary import BibleDictionary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.path.join(_ROOT, "data", "twi_bible.db"))
    ap.add_argument("--out", default=os.path.join(_ROOT, "data", "lexical_snap", "bible_dict.json"))
    args = ap.parse_args()

    print(f"building dictionary from {args.db} ...")
    d = BibleDictionary.build_from_sqlite(args.db)
    d.save(args.out)
    print(f"  {d.num_verses:,} verses")
    print(f"  {len(d.forms):,} unique word forms")
    print(f"  saved -> {args.out}  ({os.path.getsize(args.out) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
