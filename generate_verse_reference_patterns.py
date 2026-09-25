"""
Generate spoken-Twi verse-reference phrasings for ASR/training text corpus.

For every verse in data/twi_bible.db, produces lines like:
    yohane titi mmiɛnsa aba dunsia
    yohane mmiɛnsa dunsia

across each known spelling of the book name, using spoken Twi number words
(not digits) for chapter/verse — with and without chapter/verse marker words.

Reuses the curated book-name variants (BOOK_VARIANTS), marker words
(CHAPTER_WORDS / VERSE_WORDS) already defined in whisper_scanner_v2.py, and
the digit-to-Twi-words converter in twi_number_converter/converter.py, rather
than duplicating that data.

Usage:
    python3 generate_verse_reference_patterns.py            # full run, all verses
    python3 generate_verse_reference_patterns.py --limit 50 # first 50 verses only
"""
import argparse
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from whisper_scanner_v2 import BOOK_VARIANTS, CHAPTER_WORDS, VERSE_WORDS
from twi_number_converter.converter import convert_digit_to_twi

DB_PATH = "data/twi_bible.db"
OUTPUT_PATH = "data/verse_reference_patterns.txt"

# DB book names that don't fuzzy-match any BOOK_VARIANTS entry closely enough
MANUAL_OVERRIDES = {
    "hiob": "Yob",
}

FUZZY_THRESHOLD = 80

# A handful of representative (chapter_word, verse_word) marker pairs —
# not the full CHAPTER_WORDS x VERSE_WORDS cartesian product (70 combos),
# which would balloon the file size for little added coverage.
MARKER_PAIRS = [
    ("eti", VERSE_WORDS[0]),
    ("ne ti", VERSE_WORDS[1]),
    (CHAPTER_WORDS[2], VERSE_WORDS[2]),
    (CHAPTER_WORDS[3], VERSE_WORDS[3]),
]


def _normalize(s: str) -> str:
    return s.lower().strip().replace("ɛ", "e").replace("ɔ", "o")


def _build_variant_lookup() -> dict:
    """normalized variant text -> canonical BOOK_VARIANTS key"""
    lookup = {}
    for canonical, variants in BOOK_VARIANTS.items():
        for v in [canonical] + variants:
            lookup[_normalize(v)] = canonical
    return lookup


def resolve_book_variants(db_book: str, variant_lookup: dict) -> tuple[list, str]:
    """
    Returns (spellings, match_info) where spellings is every known way to say
    this book (DB spelling + canonical + curated variants), and match_info
    describes how the match was made (for the sanity-check report).
    """
    norm = _normalize(db_book)

    canonical = variant_lookup.get(norm) or MANUAL_OVERRIDES.get(norm)
    match_info = "exact/override"

    if canonical is None:
        from rapidfuzz import process, fuzz
        match = process.extractOne(norm, variant_lookup.keys(), scorer=fuzz.ratio)
        if match and match[1] >= FUZZY_THRESHOLD:
            canonical = variant_lookup[match[0]]
            match_info = f"fuzzy({match[1]:.0f}, via {match[0]!r})"

    if canonical is None:
        return [db_book], "UNMAPPED — using DB spelling only"

    spellings = set([db_book, canonical] + BOOK_VARIANTS.get(canonical, []))
    return sorted(spellings), match_info


def generate_lines(book_variant: str, chapter_twi: str, verse_twi: str):
    yield f"{book_variant} {chapter_twi} {verse_twi}"
    for chapter_word, verse_word in MARKER_PAIRS:
        yield f"{book_variant} {chapter_word} {chapter_twi} {verse_word} {verse_twi}"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=None, help="only process the first N verse rows")
    parser.add_argument("--output", default=OUTPUT_PATH)
    args = parser.parse_args()

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT book, chapter, verse FROM verses ORDER BY id" + (f" LIMIT {args.limit}" if args.limit else ""))
    rows = cur.fetchall()
    conn.close()

    variant_lookup = _build_variant_lookup()

    # Sanity-check report: how each DB book name resolved
    seen_books = {}
    for book, _, _ in rows:
        if book not in seen_books:
            spellings, info = resolve_book_variants(book, variant_lookup)
            seen_books[book] = (spellings, info)

    print(f"{len(seen_books)} distinct book(s) in range — mapping report:")
    for book, (spellings, info) in seen_books.items():
        flag = " ⚠️" if "UNMAPPED" in info else ""
        print(f"  {book!r:22s} -> {len(spellings)} spelling(s) [{info}]{flag}")

    os.makedirs(os.path.dirname(args.output), exist_ok=True)
    count = 0
    with open(args.output, "w", encoding="utf-8") as f:
        for book, chapter, verse in rows:
            spellings, _ = seen_books[book]
            chapter_twi = convert_digit_to_twi(chapter)
            verse_twi = convert_digit_to_twi(verse)
            for book_variant in spellings:
                for line in generate_lines(book_variant, chapter_twi, verse_twi):
                    f.write(line.lower() + "\n")
                    count += 1

    print(f"\n{count} lines written to {args.output} (from {len(rows)} verses)")


if __name__ == "__main__":
    main()
