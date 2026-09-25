import asyncio
import re
import sqlite3

from fastapi import APIRouter, HTTPException, Query

from backend.config import settings

router = APIRouter(prefix="/api")


def _normalize_book(name: str) -> str:
    """
    Loose-match key for Twi book names. Spellings drift across this app's
    various sources of a `book` string — e.g. the DB stores Proverbs as
    "Mmebusɛm" but the scanner's own gazetteer (BOOK_VARIANTS in
    whisper_scanner_v3.py) uses "Mmɛbusɛm" as its canonical name for the same
    book — and the most common drift is ɛ/e and ɔ/o interchange. Folding both
    (plus case and whitespace) catches most real-world mismatches without
    risking a false match (verified no two distinct DB book names collide
    under this normalization).
    """
    n = name.strip().lower().replace("ɛ", "e").replace("ɔ", "o")
    return re.sub(r"\s+", " ", n)


def _resolve_db_book(conn: sqlite3.Connection, book: str) -> str | None:
    """
    Resolve `book` (as received from the caller — may come from the scanner's
    own canonical spelling, not the DB's) to the exact string stored in
    `verses.book`. Exact match first, then a normalized fallback. Returns
    None if no DB book matches even loosely.
    """
    row = conn.execute("SELECT 1 FROM verses WHERE book=? LIMIT 1", (book,)).fetchone()
    if row:
        return book
    target = _normalize_book(book)
    for r in conn.execute("SELECT DISTINCT book FROM verses"):
        if _normalize_book(r["book"]) == target:
            return r["book"]
    return None


def _book_rows_and_corruption(conn: sqlite3.Connection, book: str) -> tuple[list[sqlite3.Row], bool]:
    """
    Returns every row for `book` in id order, plus whether its `chapter`
    column is corrupted.

    Corrupted = every verse in the book shares one bogus chapter number,
    apparently leaked from the *previous* book's last real chapter during DB
    construction (e.g. Mmebusɛm/Proverbs immediately follows Nnwom/Psalms,
    which has 150 chapters — every Proverbs verse got stuck at chapter=150).
    Confirmed affected: Mmebusɛm, 1 Korintofoɔ, 2 Korintofoɔ,
    2 Tesalonikafoɔ, Asomafoɔ, Kolosefoɔ.

    Detected as: only one distinct chapter value stored, AND the `verse`
    column resets (drops) at least once in id order — i.e. it's provably a
    multi-chapter book. Genuinely single-chapter books (2/3 Yohane, Filemon,
    Obadia, Yuda) also store one distinct chapter value but verse never
    resets, so they're correctly left alone.
    """
    rows = conn.execute(
        "SELECT id, chapter, verse FROM verses WHERE book=? ORDER BY id", (book,)
    ).fetchall()
    distinct_chapters = {r["chapter"] for r in rows}
    resets = sum(1 for i in range(1, len(rows)) if rows[i]["verse"] < rows[i - 1]["verse"])
    corrupted = len(distinct_chapters) == 1 and resets > 0
    return rows, corrupted


def _real_chapter_map(rows: list[sqlite3.Row]) -> dict[int, int]:
    """id -> reconstructed real chapter, by counting verse-resets in id order."""
    mapping: dict[int, int] = {}
    real_chapter = 0
    prev_verse = None
    for row in rows:
        if prev_verse is None or row["verse"] < prev_verse:
            real_chapter += 1
        prev_verse = row["verse"]
        mapping[row["id"]] = real_chapter
    return mapping


def _find_anchor_id(conn: sqlite3.Connection, book: str, chapter: int, verse: int) -> int | None:
    """Resolve (book, chapter, verse) to a row id, using the real-chapter map if `book` is corrupted."""
    rows, corrupted = _book_rows_and_corruption(conn, book)
    if not corrupted:
        row = conn.execute(
            "SELECT id FROM verses WHERE book=? AND chapter=? AND verse=?",
            (book, chapter, verse),
        ).fetchone()
        return row["id"] if row else None

    chapter_map = _real_chapter_map(rows)
    for row in rows:
        if chapter_map[row["id"]] == chapter and row["verse"] == verse:
            return row["id"]
    return None


def _report_chapter(conn: sqlite3.Connection, book: str, row_id: int, stored_chapter: int) -> int:
    """
    The chapter to report back to the caller for a given row: the stored
    `chapter` column, unless `book` is corrupted (see
    _book_rows_and_corruption), in which case the reconstructed real chapter.
    Always used for outgoing responses so the frontend never round-trips the
    bogus stored value — that would make the *next* click resolve the wrong
    verse (chapter=150 direct-matches whichever real chapter's row happens to
    share that verse number first).
    """
    rows, corrupted = _book_rows_and_corruption(conn, book)
    if not corrupted:
        return stored_chapter
    return _real_chapter_map(rows).get(row_id, stored_chapter)


def _adjacent_verse(book: str, chapter: int, verse: int, direction: str) -> dict | None:
    """
    `verses.id` is assigned in canonical whole-Bible reading order (confirmed:
    grouping by book and taking MIN(id) reproduces Genesis..Revelation order),
    so "next/prev row by id" is "next/prev verse in reading order" and crosses
    chapter/book boundaries automatically. BUT id has gaps (e.g. 25478 -> 25480,
    some verse failed to parse when the DB was built) — id+1/-1 would silently
    miss a real verse whenever it lands on one, so this finds the nearest
    existing row on the correct side instead of assuming contiguity.
    """
    conn = sqlite3.connect(settings.bible_db_path)
    conn.row_factory = sqlite3.Row
    try:
        resolved_book = _resolve_db_book(conn, book)
        if resolved_book is None:
            return None
        anchor_id = _find_anchor_id(conn, resolved_book, chapter, verse)
        if anchor_id is None:
            return None

        if direction == "next":
            target = conn.execute(
                "SELECT * FROM verses WHERE id > ? ORDER BY id ASC LIMIT 1", (anchor_id,)
            ).fetchone()
        else:
            target = conn.execute(
                "SELECT * FROM verses WHERE id < ? ORDER BY id DESC LIMIT 1", (anchor_id,)
            ).fetchone()
        if target is None:
            return None

        result = dict(target)
        # Report the real chapter for the target's OWN book (it may differ
        # from `book` if this step just crossed a book boundary).
        result["chapter"] = _report_chapter(conn, target["book"], target["id"], target["chapter"])
        return result
    finally:
        conn.close()


@router.get("/verse/adjacent")
async def adjacent_verse(
    book: str = Query(...),
    chapter: int = Query(...),
    verse: int = Query(...),
    direction: str = Query(pattern="^(next|prev)$"),
):
    """
    Given a verse the operator currently has live, return the next/previous
    verse in reading order — for a manual "step to the next verse" control on
    the live screen. For a verse RANGE (e.g. currently showing 25:14-16), the
    frontend should pass verse_end as `verse` for direction=next (step past
    the whole range) and the range's start verse for direction=prev.
    """
    row = await asyncio.to_thread(_adjacent_verse, book, chapter, verse, direction)
    if row is None:
        raise HTTPException(
            status_code=404,
            detail="No adjacent verse (start/end of the Bible, or reference not found)",
        )
    return {
        "id": f"nav-{row['id']}",
        "book": row["book"],
        "chapter": row["chapter"],
        "verse": row["verse"],
        "reference": f"{row['book']} {row['chapter']}:{row['verse']}",
        "bible_text": row["text"],
        "confidence": 1.0,
        "method": "verse_nav",
        "original_phrase": None,
    }
