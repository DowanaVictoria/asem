import os

# faiss and torch each bundle their own libomp.dylib on macOS; loading both
# (scanner init below pulls in both) races their OpenMP runtimes and can
# segfault. Must be set before those libraries are imported anywhere.
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
os.environ.setdefault("OMP_NUM_THREADS", "1")

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.config import settings
from backend.kafka.producer import KafkaTranscriptionProducer
from backend.kafka.consumer import KafkaScriptureConsumer
from backend.whisper.mock_asr import MockASRWorker
from backend.scanner import get_detector, get_comparison_detector
from backend.ws.connection_manager import ConnectionManager
from backend.ws.operator_ws import router as ws_router
from backend.ws.audio_ws import router as audio_router
from backend.api.search import router as search_router
from backend.api.type_scan import router as type_scan_router
from backend.api.verse_nav import router as verse_nav_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("main")

# ─── Shared singletons ────────────────────────────────────────────────────────
# Accessed by operator_ws.py via `from backend.main import ...`
manager = ConnectionManager()
detector = get_detector()
comparison_detector = get_comparison_detector()  # None unless COMPARE_SCANNERS=true
producer: KafkaTranscriptionProducer | None = None
asr_worker: MockASRWorker | None = None
scripture_consumer: KafkaScriptureConsumer | None = None
current_session_id: str = settings.session_id  # tracks the active session for WS replay
current_model: str = "mock"  # tracks which ASR model is active

# asyncio.Queue bridges the Kafka consumer thread → WS broadcast
ws_queue: asyncio.Queue = asyncio.Queue(maxsize=200)

# Tracks the background ASR model load task so switch_asr_worker can wait for it
_asr_load_task: asyncio.Task | None = None


async def switch_asr_worker(model: str, session_id: str, api_url: str = "") -> None:
    """
    Stop the current ASR worker and replace it with a new one for `model`.

    model values:
      "mms"     → facebook/mms-1b-all  (on-device)
      "whisper" → jackiejoe45/twi_trained_whisper  (on-device)
      "api"     → external HTTP API at api_url
      "mock"    → MockASRWorker (no real inference)
    """
    global asr_worker, current_model, _asr_load_task

    # If the startup background load is still running, wait for it to finish
    # before loading a new model — prevents two large models in memory at once.
    if _asr_load_task and not _asr_load_task.done():
        log.info("Waiting for background model load to finish before switching...")
        await _asr_load_task

    if asr_worker and asr_worker._running:
        asr_worker.stop()

    if model == "mms":
        from backend.whisper.asr_worker import WhisperASRWorker
        asr_worker = await asyncio.to_thread(
            WhisperASRWorker,
            producer=producer,
            session_id=session_id,
            model_name="facebook/mms-1b-all",
        )
    elif model == "whisper":
        from backend.whisper.asr_worker import WhisperASRWorker
        asr_worker = await asyncio.to_thread(
            WhisperASRWorker,
            producer=producer,
            session_id=session_id,
            model_name="jackiejoe45/twi_trained_whisper",
        )
    elif model == "api":
        from backend.whisper.api_asr_worker import ApiASRWorker
        asr_worker = ApiASRWorker(
            producer=producer,
            session_id=session_id,
            api_url=api_url or settings.asr_api_url,
        )
    else:
        asr_worker = MockASRWorker(
            producer=producer,
            session_id=session_id,
            interval_s=settings.asr_interval_s,
        )

    current_model = model
    log.info("Switched ASR worker to model=%s", model)


async def _ws_broadcast_loop():
    """Drains ws_queue and broadcasts each message to all connected WS clients."""
    while True:
        msg = await ws_queue.get()
        await manager.broadcast(msg)
        ws_queue.task_done()


@asynccontextmanager
async def lifespan(app: FastAPI):
    global producer, asr_worker, scripture_consumer, current_model

    log.info("Starting Asem System backend...")

    # Start Kafka producer
    producer = KafkaTranscriptionProducer(settings.kafka_bootstrap)
    await producer.start()

    # Set up ASR worker (does NOT auto-start; waits for start_session WS message)
    if settings.use_real_asr:
        from backend.whisper.asr_worker import WhisperASRWorker
        current_model = "mms" if "mms" in settings.whisper_model.lower() else "whisper"

        if current_model == "mms":
            # MMS uses load_adapter() which forks processes internally.
            # Forking from a thread pool (asyncio.to_thread) crashes on macOS —
            # must run in the main thread even though it blocks startup briefly.
            log.info("Loading MMS model (blocking startup)...")
            asr_worker = WhisperASRWorker(
                producer=producer,
                session_id=settings.session_id,
                model_name=settings.whisper_model,
            )
            log.info("MMS model ready.")
        else:
            async def _load_asr_model():
                global asr_worker
                log.info("Loading Whisper model in background — server ready for connections...")
                asr_worker = await asyncio.to_thread(
                    WhisperASRWorker,
                    producer=producer,
                    session_id=settings.session_id,
                    model_name=settings.whisper_model,
                )
                log.info("ASR model ready.")

            _asr_load_task = asyncio.create_task(_load_asr_model())
    else:
        asr_worker = MockASRWorker(
            producer=producer,
            session_id=settings.session_id,
            interval_s=settings.asr_interval_s,
        )
        current_model = "mock"

    # Start scripture consumer (reads twi-transcription, runs detector, publishes hits)
    scripture_consumer = KafkaScriptureConsumer(
        bootstrap_servers=settings.kafka_bootstrap,
        detector=detector,
        ws_broadcast_queue=ws_queue,
        compare_detector=comparison_detector,
    )
    await scripture_consumer.start()

    # Background tasks
    tasks = [
        asyncio.create_task(scripture_consumer.run(), name="scripture-consumer"),
        asyncio.create_task(_ws_broadcast_loop(), name="ws-broadcast"),
    ]

    log.info("Asem System backend ready. Kafka: %s", settings.kafka_bootstrap)

    yield  # ← app runs here

    # Graceful shutdown
    log.info("Shutting down...")
    if _asr_load_task and not _asr_load_task.done():
        _asr_load_task.cancel()
    if asr_worker:
        asr_worker.stop()
    for t in tasks:
        t.cancel()
    await scripture_consumer.stop()
    await producer.stop()
    # close anything holding background resources (RealtimeLLMDetector's
    # WebSocket loop thread) — the primary detector, its nested LLM tier, and
    # the comparison detector. Harmless no-op for the rest.
    for d in (detector, getattr(detector, "llm_detector", None), comparison_detector):
        if d is not None and hasattr(d, "close"):
            try:
                d.close()
            except Exception:
                log.exception("detector.close() failed")
    log.info("Shutdown complete.")


# ─── App ──────────────────────────────────────────────────────────────────────
app = FastAPI(title="Asem System API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(ws_router)
app.include_router(audio_router)
app.include_router(search_router)
app.include_router(type_scan_router)
app.include_router(verse_nav_router)


@app.get("/healthz")
async def healthz():
    return {
        "status": "ok",
        "kafka": settings.kafka_bootstrap,
        "ws_clients": manager.count,
        "asr_live": asr_worker._running if asr_worker else False,
    }
