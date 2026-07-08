import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

log = logging.getLogger("ws.audio")
router = APIRouter()


@router.websocket("/ws/audio")
async def audio_websocket(ws: WebSocket):
    """
    Receives raw PCM Float32 audio from the browser microphone.
    Forwards each binary chunk to the WhisperASRWorker for transcription.

    The frontend sends a plain Float32Array buffer (no framing headers).
    Sample rate is assumed to be 16 000 Hz; the worker resamples if needed.
    """
    import backend.main as _main

    await ws.accept()
    log.info("Audio WebSocket connected")

    if _main.asr_worker is None:
        log.warning("asr_worker not ready, closing audio WebSocket")
        await ws.close(code=1013, reason="Backend not ready")
        return

    try:
        while True:
            data = await ws.receive_bytes()
            # Always read from _main.asr_worker so model switches take effect immediately
            if _main.asr_worker is not None:
                await _main.asr_worker.process_audio(data)
    except WebSocketDisconnect:
        log.info("Audio WebSocket disconnected")
    except Exception:
        log.exception("Audio WebSocket error")
