import asyncio
import logging
import time

log = logging.getLogger("mock.asr")

# Incremental chunks — each entry contains ONLY the new words since the last chunk.
# The StreamingScriptureDetector accumulates them in its rolling buffer.
# (Previously this was cumulative/growing sentences which caused duplicate words in the buffer.)
MOCK_TRANSCRIPT_STREAM = [
    "Yɛ kae sɛ Onyankopɔn",
    "dɔɔ wiase yi",
    "daa, ma wɔde n'Ababaawa baako",
    "a wɔwoo no, oo ne nyinaa sɛ obiara a ɔdi no dwom no anya nkwa.",
    "Na yɛhunu sɛ Onyankopɔn na ɔhyehyɛ biribiara ano ma wɔn a wɔdɔ no.",
    "Ɛno nti mommra me nkyɛn, mo a monim mfɛ.",
    "Awurade yɛ me hwɛfo, biribiara remhia me.",
    "Mɛtumi ayɛ biribiara wɔ Kristo a ɔma me ahoɔden no mu.",
]


class MockASRWorker:
    """
    Simulates a Whisper ASR model by replaying MOCK_TRANSCRIPT_STREAM
    at a configurable interval. Loops indefinitely while the session is live.

    SWAP: Replace this class with WhisperASRWorker (backend/whisper/asr_worker.py)
    once faster-whisper is set up.
    """

    def __init__(self, producer, session_id: str, interval_s: float = 2.2):
        self._producer = producer
        self._session_id = session_id
        self._interval = interval_s
        self._running = False
        self._task: asyncio.Task | None = None

    def start(self):
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._run(), name="mock-asr-worker")
        log.info("MockASRWorker started (session=%s, interval=%.1fs)", self._session_id, self._interval)

    def stop(self):
        self._running = False
        if self._task and not self._task.done():
            self._task.cancel()
        log.info("MockASRWorker stopped")

    async def process_audio(self, pcm_bytes: bytes, sample_rate: int = 16000):
        """No-op: mock worker ignores real audio and replays its fixed transcript."""
        pass

    async def _run(self):
        start_ts = time.time()
        index = 0
        try:
            while self._running:
                text = MOCK_TRANSCRIPT_STREAM[index % len(MOCK_TRANSCRIPT_STREAM)]
                is_final = (index % len(MOCK_TRANSCRIPT_STREAM)) == len(MOCK_TRANSCRIPT_STREAM) - 1

                chunk = {
                    "session_id": self._session_id,
                    "chunk_id": f"chunk-{index}",
                    "text": text,
                    "timestamp": time.time() - start_ts,
                    "is_final": is_final,
                }
                await self._producer.send_chunk(chunk)
                log.debug("ASR chunk %d: %s", index, text[:40])

                index += 1
                await asyncio.sleep(self._interval)
        except asyncio.CancelledError:
            pass
        except Exception:
            log.exception("MockASRWorker error")
