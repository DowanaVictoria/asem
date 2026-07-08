import asyncio
import re
import sqlite3

from fastapi import APIRouter, Query

from backend.config import settings

router = APIRouter(prefix="/api")


def _db_search(q: str, limit: int) -> list[dict]:
    conn = sqlite3.connect(settings.bible_db_path)
    conn.row_factory = sqlite3.Row
    try:
        results: list[dict] = []
        seen_ids: set[int] = set()

        # ── 1. Reference parse: "<book> <chapter>:<verse>" ─────────────────
        ref_match = re.search(r'\b(\d+):(\d+)$', q.strip())
        if ref_match:
            chapter = int(ref_match.group(1))
            verse = int(ref_match.group(2))
            book_part = q[: ref_match.start()].strip()
            rows = conn.execute(
                "SELECT * FROM verses WHERE book LIKE ? AND chapter=? AND verse=? LIMIT ?",
                (f"%{book_part}%", chapter, verse, limit),
            ).fetchall()
            for r in rows:
                d = dict(r)
                if d["id"] not in seen_ids:
                    results.append(d)
                    seen_ids.add(d["id"])

        # ── 2. Text / book LIKE search to fill remaining slots ──────────────
        remaining = limit - len(results)
        if remaining > 0:
            rows = conn.execute(
                "SELECT * FROM verses WHERE text LIKE ? OR book LIKE ? LIMIT ?",
                (f"%{q}%", f"%{q}%", remaining + 5),
            ).fetchall()
            for r in rows:
                d = dict(r)
                if d["id"] not in seen_ids:
                    results.append(d)
                    seen_ids.add(d["id"])
                    if len(results) >= limit:
                        break

        return results[:limit]
    finally:
        conn.close()


@router.get("/search")
async def search(
    q: str = Query(min_length=1, description="Book name, reference (e.g. Yohane 3:16), or Twi text"),
    limit: int = Query(default=20, le=50),
):
    rows = await asyncio.to_thread(_db_search, q, limit)
    return [
        {
            "id": f"search-{r['id']}",
            "book": r["book"],
            "chapter": r["chapter"],
            "verse": r["verse"],
            "reference": f"{r['book']} {r['chapter']}:{r['verse']}",
            "bible_text": r["text"],
            "confidence": 1.0,
            "method": "manual_search",
            "original_phrase": q,
        }
        for r in rows
    ]
