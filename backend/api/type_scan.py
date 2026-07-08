import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.kafka.consumer import normalize_hit

log = logging.getLogger("api.type_scan")

router = APIRouter(prefix="/api")

TYPING_SESSION_ID = "typing-session-001"
TOP_N = 3


class TypeScanRequest(BaseModel):
    session_id: str = TYPING_SESSION_ID
    text: str


class TypeScanResetRequest(BaseModel):
    session_id: str = TYPING_SESSION_ID


def _normalize_scan_hit(hit, query: str) -> dict:
    """Normalize a ScriptureHit (from scanner.scan()) to the frontend ScriptureHit shape."""
    return {
        "id": f"scan-{hit.book}-{hit.chapter}-{hit.verse}",
        "book": hit.book,
        "chapter": hit.chapter,
        "verse": hit.verse,
        "verse_end": hit.verse_end,
        "reference": hit.reference,
        "bible_text": hit.bible_text or "",
        "confidence": hit.confidence,
        "method": hit.method.value if hasattr(hit.method, "value") else str(hit.method),
        "original_phrase": hit.original_phrase or query,
    }


@router.post("/type-scan")
async def type_scan(req: TypeScanRequest):
    if not req.text.strip():
        raise HTTPException(status_code=400, detail="text must not be empty")

    from backend.main import detector

    # Real scanner: call scan() directly on the full text to get all candidates,
    # return top N sorted by confidence. This bypasses the streaming emit threshold.
    if hasattr(detector, "scanner"):
        raw_hits = detector.scanner.scan(req.text)
        raw_hits.sort(key=lambda h: h.confidence, reverse=True)
        hits = [_normalize_scan_hit(h, req.text) for h in raw_hits[:TOP_N]]
    else:
        # Mock detector: keyword matching via update()
        hits_raw = detector.update(req.session_id, req.text)
        hits = [normalize_hit(h) for h in hits_raw]

    log.info("type-scan: %d hit(s) for %r", len(hits), req.text[:50])
    return {"hits": hits}


@router.post("/type-scan/reset")
async def type_scan_reset(req: TypeScanResetRequest):
    from backend.main import detector

    detector.reset_session(req.session_id)
    log.info("type-scan: reset session=%s", req.session_id)
    return {"ok": True}
