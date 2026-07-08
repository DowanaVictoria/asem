"""ASR worker — cloud API with LocalAgreement-2 + Silero VAD."""

import asyncio
import io
import logging
import time
import wave

import numpy as np

from backend.config import settings
from backend.whisper.local_agreement import LocalAgreementBuffer
from backend.whisper.vad import VoiceActivityDetector

log = logging.getLogger("asr.api")

SAMPLE_RATE       = 16000
CHUNK_SEC         = 3.0
OVERLAP_SEC       = 1.0
SILENCE_RMS       = 0.02
MAX_QUEUE_SECONDS = 30

MIN_CHUNK_SAMPLES = int(SAMPLE_RATE * CHUNK_SEC)
OVERLAP_SAMPLES   = int(SAMPLE_RATE * OVERLAP_SEC)
MAX_QUEUE_SAMPLES = int(SAMPLE_RATE * MAX_QUEUE_SECONDS)
PROMPT_WORDS      = 10


def _pcm_to_wav(audio: np.ndarray, sample_rate: int = SAMPLE_RATE) -> bytes:
    """Convert float32 PCM array to WAV bytes (16-bit mono)."""
    pcm16 = (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16.tobytes())
    return buf.getvalue()


class ApiASRWorker:
    """
    ASR worker that forwards audio to an external HTTP transcription API.

    When la_enabled=true in config, applies LocalAgreement-2: the transcript
    returned by the API is compared against the previous response and only
    confirmed words are emitted to Kafka.

    When vad_enabled=true, Silero VAD gates silent chunks before they are
    sent to the API (saves API calls and avoids hallucinations from silence).

    When both flags are false the worker behaves exactly as before: each
    chunk is sent to the API and the raw response is forwarded to Kafka.
    """

    def __init__(self, producer, session_id: str, api_url: str):
        self._producer      = producer
        self._session_id    = session_id
        self._api_url       = api_url
        self._buffer        = np.zeros(0, dtype=np.float32)
        self._buffer_lock   = asyncio.Lock()
        self._running       = False
        self._chunk_idx     = 0
        self._session_start = 0.0
        self._task: asyncio.Task | None = None

        self._la_enabled = settings.la_enabled
        self._vad = VoiceActivityDetector(
            enabled=settings.vad_enabled,
            threshold=settings.vad_threshold,
        )
        self._la = LocalAgreementBuffer(
            min_words=settings.la_min_words,
            prompt_words=PROMPT_WORDS,
        )
        log.info("ApiASRWorker initialised (url=%s, la=%s)", api_url, self._la_enabled)

    # ── Session control ────────────────────────────────────────────────────────

    def start(self):
        if self._running:
            return
        self._running       = True
        self._buffer        = np.zeros(0, dtype=np.float32)
        self._chunk_idx     = 0
        self._session_start = time.time()
        self._la.reset()
        self._task = asyncio.create_task(self._transcribe_loop(), name="api-asr-transcribe")
        log.info("ApiASRWorker started (session=%s)", self._session_id)

    def stop(self):
        self._running = False
        if self._task and not self._task.done():
            self._task.cancel()
        self._buffer = np.zeros(0, dtype=np.float32)
        self._la.reset()
        log.info("ApiASRWorker stopped")

    # ── Audio ingestion ────────────────────────────────────────────────────────

    async def process_audio(self, pcm_bytes: bytes, sample_rate: int = SAMPLE_RATE):
        if not self._running:
            return
        chunk = np.frombuffer(pcm_bytes, dtype=np.float32).copy()
        if len(chunk) == 0:
            return

        if not await asyncio.to_thread(self._vad.is_speech, chunk):
            return

        async with self._buffer_lock:
            self._buffer = np.concatenate([self._buffer, chunk])
            if len(self._buffer) > MAX_QUEUE_SAMPLES:
                dropped = len(self._buffer) - MAX_QUEUE_SAMPLES
                self._buffer = self._buffer[dropped:]
                log.warning("API ASR falling behind — dropped %.1fs of audio", dropped / SAMPLE_RATE)

    # ── Background transcription loop ─────────────────────────────────────────

    async def _transcribe_loop(self):
        try:
            import aiohttp
            async with aiohttp.ClientSession() as http:
                while self._running:
                    async with self._buffer_lock:
                        ready = len(self._buffer) >= MIN_CHUNK_SAMPLES
                        if ready:
                            audio = self._buffer[:MIN_CHUNK_SAMPLES].copy()
                            self._buffer = self._buffer[MIN_CHUNK_SAMPLES - OVERLAP_SAMPLES:]

                    if not ready:
                        await asyncio.sleep(0.1)
                        continue

                    rms = float(np.sqrt(np.mean(audio ** 2)))
                    if rms < 0.02:
                        log.debug("Skipping silent chunk (rms=%.4f)", rms)
                        continue

                    text = await self._call_api(http, audio)
                    text = text.strip()
                    if not text:
                        continue

                    if self._la_enabled:
                        words = self._la.process(text.split())
                        if not words:
                            continue
                        text = " ".join(words)
                        log.info("[LA] API emit #%d (%d words): %s",
                                 self._chunk_idx + 1, len(words), text[:80])
                    else:
                        log.info("API ASR chunk %d: %s", self._chunk_idx + 1, text[:80])

                    asr_sent_at = time.time()
                    print(f"\n[DELAY] [api-asr-{self._chunk_idx}] ASR output    | text: {text[:60]!r}")
                    await self._producer.send_chunk({
                        "session_id":  self._session_id,
                        "chunk_id":    f"api-asr-{self._chunk_idx}",
                        "text":        text,
                        "timestamp":   time.time() - self._session_start,
                        "asr_sent_at": asr_sent_at,
                        "is_final":    False,
                    })
                    self._chunk_idx += 1

        except asyncio.CancelledError:
            pass
        except Exception:
            log.exception("API ASR transcribe loop error")
        finally:
            self._running = False

    # ── Warm-up ────────────────────────────────────────────────────────────────

    async def warmup(self):
        """Send a silent 0.1s ping to wake up the Cloud Run service before recording starts."""
        import aiohttp
        silent = np.zeros(int(SAMPLE_RATE * 0.1), dtype=np.float32)
        wav_bytes = _pcm_to_wav(silent)
        log.info("API ASR warming up service at %s", self._api_url)
        try:
            async with aiohttp.ClientSession() as http:
                form = aiohttp.FormData()
                form.add_field("file", wav_bytes, filename="audio.wav", content_type="audio/wav")
                form.add_field("language", "akan")
                form.add_field("isImpaired", "false")
                async with http.post(
                    self._api_url,
                    data=form,
                    timeout=aiohttp.ClientTimeout(total=35),
                ) as resp:
                    log.info("API ASR warmup complete (HTTP %d)", resp.status)
        except Exception as exc:
            log.warning("API ASR warmup failed (%s: %s) — service may still be cold",
                        type(exc).__name__, exc)

    # ── Internal helpers ───────────────────────────────────────────────────────

    async def _call_api(self, session, audio: np.ndarray) -> str:
        import aiohttp
        wav_bytes = _pcm_to_wav(audio)
        timeout = 30 if self._chunk_idx == 0 else 10
        try:
            form = aiohttp.FormData()
            form.add_field("file", wav_bytes, filename="audio.wav", content_type="audio/wav")
            form.add_field("language", "akan")
            form.add_field("isImpaired", "false")
            async with session.post(
                self._api_url,
                data=form,
                timeout=aiohttp.ClientTimeout(total=timeout),
            ) as resp:
                raw = await resp.text()
                log.info("API ASR response [HTTP %d]: %s", resp.status, raw[:200])
                if resp.status != 200:
                    return ""
                try:
                    import json
                    result = json.loads(raw)
                    return result.get("transcription", result.get("text", ""))
                except Exception:
                    log.warning("API ASR could not parse JSON: %s", raw[:200])
                    return ""
        except Exception as exc:
            log.warning("API ASR call failed (%s: %s)", type(exc).__name__, exc)
            return ""
