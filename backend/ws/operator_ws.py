import asyncio
import json
import logging
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

log = logging.getLogger("ws.operator")
router = APIRouter()


@router.websocket("/ws/operator")
async def operator_websocket(ws: WebSocket):
    """
    WebSocket endpoint for the operator dashboard.

    Incoming control messages (client → server):
      {"type": "start_session", "session_id": "..."}
      {"type": "stop_session",  "session_id": "..."}

    Outgoing data messages (server → client):
      {"type": "transcript_chunk", "data": {...}}
      {"type": "scripture_hits",   "data": [...]}
      {"type": "session_status",   "data": {"is_live": bool}}
    """
    import backend.main as _main
    from backend.kafka.consumer import normalize_hit

    await _main.manager.connect(ws)

    try:
        # Send current live status and active model on connect
        is_live = _main.asr_worker._running if _main.asr_worker else False
        model_loading = _main.asr_worker is None and _main.current_model != "mock"
        await ws.send_json({"type": "session_status", "data": {"is_live": is_live}})
        await ws.send_json({"type": "model_status", "data": {"loading": model_loading, "model": _main.current_model}})

        # Replay any hits already detected in the current session so the client
        # is fully caught up even if it connected mid-session or after a refresh.
        if _main.asr_worker and _main.asr_worker._running:
            cached = _main.detector.get_session_hits(_main.current_session_id)
            if cached:
                await ws.send_json({
                    "type": "scripture_hits",
                    "data": [normalize_hit(h) for h in cached],
                })
                log.info("Replayed %d cached hit(s) to new client", len(cached))
    except WebSocketDisconnect:
        _main.manager.disconnect(ws)
        return

    try:
        while True:
            raw = await ws.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue

            msg_type = msg.get("type")
            session_id = msg.get("session_id", "demo-session-001")

            if msg_type == "preload_model":
                model   = msg.get("model", _main.current_model)
                api_url = msg.get("api_url", "")
                if model != _main.current_model or model == "api":
                    if _main.asr_worker and _main.asr_worker._running:
                        # Session active — can't swap the worker now; notify client
                        await ws.send_json({"type": "model_status", "data": {"loading": False, "model": model, "skipped": True}})
                    else:
                        log.info("Pre-loading model=%s on user selection", model)
                        await ws.send_json({"type": "model_status", "data": {"loading": True, "model": model}})
                        try:
                            await _main.switch_asr_worker(model, session_id, api_url)
                            if model == "api" and hasattr(_main.asr_worker, "warmup"):
                                asyncio.create_task(_main.asr_worker.warmup())
                            await ws.send_json({"type": "model_status", "data": {"loading": False, "model": model}})
                            log.info("Model pre-loaded: %s", model)
                        except Exception:
                            log.exception("Failed to pre-load model=%s", model)
                            await ws.send_json({"type": "model_status", "data": {"loading": False, "model": model, "error": True}})
                else:
                    # Already loaded — immediately ready
                    await ws.send_json({"type": "model_status", "data": {"loading": False, "model": model}})

            elif msg_type == "start_session":
                model   = msg.get("model", _main.current_model)
                api_url = msg.get("api_url", "")
                _main.current_session_id = session_id
                _main.detector.reset_session(session_id)
                if model != _main.current_model or model == "api":
                    # Model wasn't preloaded — load it now (session start will be delayed)
                    log.info("Model not preloaded, loading now: %s", model)
                    await ws.send_json({"type": "model_status", "data": {"loading": True, "model": model}})
                    await _main.switch_asr_worker(model, session_id, api_url)
                    await ws.send_json({"type": "model_status", "data": {"loading": False, "model": model}})
                if _main.asr_worker:
                    _main.asr_worker.start()
                await _main.manager.broadcast({"type": "session_status", "data": {"is_live": True}})
                log.info("Session started: %s (model=%s)", session_id, model)

            elif msg_type == "stop_session":
                if _main.asr_worker:
                    _main.asr_worker.stop()
                await _main.manager.broadcast({"type": "session_status", "data": {"is_live": False}})
                log.info("Session stopped: %s", session_id)

    except WebSocketDisconnect:
        _main.manager.disconnect(ws)
        if _main.manager.count == 0 and _main.asr_worker:
            _main.asr_worker.stop()
            log.info("All clients disconnected — session auto-stopped")
