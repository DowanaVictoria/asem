"""
Strip digit characters out of the Asante-Twi dataset's transcript .txt files.

Structure (verified against the actual dataset):
    asante-twi/
      train/ | dev/ | test/
        <BOOK_CODE>/               e.g. 2CH, EXO, MAT
          <BOOK>_<CHAPTER>_Verse_<VERSE>.txt   <- transcript text (what this script edits)
          <BOOK>_<CHAPTER>_Verse_<VERSE>.flac  <- matching audio (untouched)

Some transcripts contain a spoken-out Twi number immediately followed by a
redundant digit form of the same number, e.g.:
    "ɔpedu ɔson 70 000 yɛ apaafoɔ"  ->  "ɔpedu ɔson yɛ apaafoɔ"
Nobody says "70 000" aloud in the audio — the digits are a leftover artifact
in the source text, not something the model should be trained to transcribe.

This script removes every digit character (0-9) from each .txt file, then
collapses the resulting extra whitespace. Only files that actually contain a
digit are touched. Each modified file's original content is preserved next
to it as <file>.txt.orig before being overwritten, so this is reversible.

Usage:
    python3 clean_digits_from_transcripts.py                  # do it
    python3 clean_digits_from_transcripts.py --dry-run         # preview only
    python3 clean_digits_from_transcripts.py --restore         # undo, from .orig backups
"""
import argparse
import re
from pathlib import Path

DATA_ROOT = Path("/Users/vdowana/Downloads/Project papers/asante-twi")

_DIGIT_RE = re.compile(r"\d")
_WHITESPACE_RE = re.compile(r"\s+")


def clean_text(text: str) -> str:
    stripped = _DIGIT_RE.sub("", text)
    return _WHITESPACE_RE.sub(" ", stripped).strip()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="show what would change, don't write anything")
    parser.add_argument("--restore", action="store_true", help="restore original content from .orig backups")
    args = parser.parse_args()

    if not DATA_ROOT.is_dir():
        raise RuntimeError(f"Dataset root not found: {DATA_ROOT}")

    if args.restore:
        restored = 0
        for backup in DATA_ROOT.rglob("*.txt.orig"):
            original = backup.with_suffix("")  # drop the trailing .orig
            original.write_text(backup.read_text(encoding="utf-8"), encoding="utf-8")
            backup.unlink()
            restored += 1
        print(f"Restored {restored} file(s) from .orig backups.")
        return

    txt_files = list(DATA_ROOT.rglob("*.txt"))
    print(f"Scanning {len(txt_files)} transcript files under {DATA_ROOT} ...")

    changed = 0
    for path in txt_files:
        original = path.read_text(encoding="utf-8")
        if not _DIGIT_RE.search(original):
            continue

        cleaned = clean_text(original)
        changed += 1
        print(f"  {path.relative_to(DATA_ROOT)}")
        print(f"    before: {original!r}")
        print(f"    after:  {cleaned!r}")

        if not args.dry_run:
            backup_path = path.with_suffix(".txt.orig")
            if not backup_path.exists():
                backup_path.write_text(original, encoding="utf-8")
            path.write_text(cleaned, encoding="utf-8")

    mode = "Would change" if args.dry_run else "Changed"
    print(f"\n{mode} {changed} of {len(txt_files)} file(s).")
    if not args.dry_run and changed:
        print("Original content backed up alongside each file as <name>.txt.orig")
        print("Run with --restore to undo.")


if __name__ == "__main__":
    main()
