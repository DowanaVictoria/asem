"""ASR worker — on-device Whisper / MMS with LocalAgreement-2 + Silero VAD."""

import asyncio
import logging
import os
import time

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

import numpy as np

from backend.config import settings
from backend.whisper.local_agreement import LocalAgreementBuffer
from backend.whisper.vad import VoiceActivityDetector

log = logging.getLogger("asr")

SAMPLE_RATE = 16000

# Rolling window parameters
WINDOW_SEC      = 3.5
STEP_SEC        = 2.0
WINDOW_SAMPLES  = int(SAMPLE_RATE * WINDOW_SEC)    # 56 000
STEP_SAMPLES    = int(SAMPLE_RATE * STEP_SEC)      # 32 000

MAX_QUEUE_SAMPLES   = int(SAMPLE_RATE * 30)
MMS_TWI_LANG        = "aka"
NO_SPEECH_THRESHOLD = 0.6
REPETITION_PENALTY  = 1.3
NO_REPEAT_NGRAM     = 3
PROMPT_WORDS        = 10


def _strip_repetitions(text: str) -> str:
    """Collapse runs of 3+ identical consecutive words (hallucination loop signature)."""
    words = text.split()
    if not words:
        return text
    result = []
    i = 0
    while i < len(words):
        word = words[i]
        run = 1
        while i + run < len(words) and words[i + run].lower() == word.lower():
            run += 1
        if run >= 3:
            log.warning("[asr] repetition loop stripped: '%s' x%d", word, run)
            result.append(word)
        else:
            result.extend(words[i:i + run])
        i += run
    clean = " ".join(result)
    if len(result) < 2:
        log.warning("[asr] chunk discarded after strip — too short: '%s'", clean)
        return ""
    return clean


class WhisperASRWorker:
    """
    On-device ASR worker (MMS/Akan or any Whisper model).

    When la_enabled=true in config, applies LocalAgreement-2 over overlapping
    3.5s windows with 1.5s overlap — a word is emitted only after two passes
    agree on it, eliminating hallucinations and repetition artefacts.

    When vad_enabled=true, Silero VAD gates silent audio so Whisper never
    processes pure noise.

    When both flags are false, the worker behaves like the original: each
    3s chunk is transcribed and sent to Kafka immediately.
    """

    def __init__(self, producer, session_id: str, model_name: str):
        import torch
        from transformers import pipeline as hf_pipeline

        self._is_mms = "mms" in model_name.lower()

        # MMS (Wav2Vec2) has limited MPS op coverage — keep it on CPU with full threads.
        # Whisper uses MPS when available (3-5x faster than single-threaded CPU).
        if not self._is_mms and torch.backends.mps.is_available():
            device = "mps"
            infer_dtype = torch.float16
        else:
            device = "cpu"
            # MMS uses load_adapter() which spawns loky workers — keep threads=1
            # to avoid crashing on macOS. Whisper CPU fallback gets more threads.
            torch.set_num_threads(1 if self._is_mms else min(4, os.cpu_count() or 1))
            infer_dtype = torch.float32

        log.info("Loading ASR model '%s' on %s (dtype=%s) ...", model_name, device, infer_dtype)

        # if self._is_mms:
        #     from transformers import Wav2Vec2ForCTC, AutoProcessor
        #     processor = AutoProcessor.from_pretrained(model_name)
        #     model_obj = Wav2Vec2ForCTC.from_pretrained(model_name)
        #     # processor.tokenizer.set_target_lang(MMS_TWI_LANG)
        #     # model_obj.load_adapter(MMS_TWI_LANG)
        #     self._pipe = hf_pipeline(
        #         "automatic-speech-recognition",
        #         model=model_obj,
        #         tokenizer=processor.tokenizer,
        #         feature_extractor=processor.feature_extractor,
        #         device=device,
        #         dtype=infer_dtype,
        #     )
        if self._is_mms:
            import torch
            from torch import nn
            from transformers import Wav2Vec2ForCTC, AutoProcessor
            from safetensors.torch import load_file
            
            # 1. Load the massive base model
            base_model_id = "facebook/mms-1b-all" 
            
            # 2. Load YOUR custom tokenizer from your fine-tuned folder (this captures the 42 vocab size)
            processor = AutoProcessor.from_pretrained(model_name)
            model_obj = Wav2Vec2ForCTC.from_pretrained(base_model_id)
            
            # 3. The Magic Fix: Resize the model's output layer to match your custom vocabulary!
            new_vocab_size = len(processor.tokenizer)
            model_obj.lm_head = nn.Linear(model_obj.config.hidden_size, new_vocab_size)
            
            # 4. Inject your local fine-tuned weights
            adapter_path = os.path.join(model_name, "adapter.aka.safetensors")
            
            if os.path.exists(adapter_path):
                local_weights = load_file(adapter_path)
                # Load the weights into our newly resized model
                model_obj.load_state_dict(local_weights, strict=False)
                log.info("Successfully injected Twi adapter weights with custom vocab size: %d", new_vocab_size)
            else:
                log.error("Could not find adapter file at %s", adapter_path)

            self._pipe = hf_pipeline(
                "automatic-speech-recognition",
                model=model_obj,
                tokenizer=processor.tokenizer,
                feature_extractor=processor.feature_extractor,
                device=device,
                dtype=infer_dtype,
            )
        else:
            self._pipe = hf_pipeline(
                "automatic-speech-recognition",
                model=model_name,
                device=device,
                dtype=infer_dtype,
            )

        log.info("ASR model ready (%s).", "MMS/Akan" if self._is_mms else model_name)

        self._la_enabled = settings.la_enabled
        self._vad = VoiceActivityDetector(
            enabled=settings.vad_enabled,
            threshold=settings.vad_threshold,
        )
        self._la = LocalAgreementBuffer(
            min_words=settings.la_min_words,
            prompt_words=PROMPT_WORDS,
        )

        self._producer    = producer
        self._session_id  = session_id
        self._buffer_lock = asyncio.Lock()
        self._running     = False
        self._task: asyncio.Task | None = None

        self._buffer        = np.zeros(0, dtype=np.float32)
        self._chunk_idx     = 0
        self._session_start = 0.0

        log.info("Running warmup pass to trigger JIT compilation...")
        self._transcribe(np.zeros(SAMPLE_RATE * 2, dtype=np.float32))
        log.info("Warmup complete — first real chunk will not be slow.")

    # ── Session control ────────────────────────────────────────────────────────

    def start(self):
        if self._running:
            return
        self._running       = True
        self._buffer        = np.zeros(0, dtype=np.float32)
        self._chunk_idx     = 0
        self._session_start = time.time()
        self._la.reset()
        self._task = asyncio.create_task(self._transcribe_loop(), name="asr-transcribe")
        log.info("ASRWorker started (session=%s, la=%s)", self._session_id, self._la_enabled)

    def stop(self):
        self._running = False
        if self._task and not self._task.done():
            self._task.cancel()
        self._buffer = np.zeros(0, dtype=np.float32)
        self._la.reset()
        log.info("ASRWorker stopped")

    # ── Audio ingestion ────────────────────────────────────────────────────────

    async def process_audio(self, pcm_bytes: bytes, sample_rate: int = SAMPLE_RATE):
        if not self._running:
            log.info("Audio received but worker not started — auto-starting ASR")
            self.start()
        chunk = np.frombuffer(pcm_bytes, dtype=np.float32).copy()
        if len(chunk) == 0:
            return
        if sample_rate != SAMPLE_RATE:
            chunk = await asyncio.to_thread(self._resample, chunk, sample_rate)

        if not await asyncio.to_thread(self._vad.is_speech, chunk):
            return

        async with self._buffer_lock:
            self._buffer = np.concatenate([self._buffer, chunk])
            if len(self._buffer) > MAX_QUEUE_SAMPLES:
                dropped = len(self._buffer) - MAX_QUEUE_SAMPLES
                self._buffer = self._buffer[dropped:]
                log.warning("ASR falling behind — dropped %.1fs of audio", dropped / SAMPLE_RATE)

    # ── Background transcription loop ─────────────────────────────────────────

    async def _transcribe_loop(self):
        try:
            while self._running:
                if self._la_enabled:
                    await self._step_la()
                else:
                    await self._step_direct()
        except asyncio.CancelledError:
            pass
        except Exception:
            log.exception("ASR transcribe loop error")

    async def _step_la(self):
        """One LocalAgreement step: overlapping 3.5s window → confirm → emit."""
        window_samples = WINDOW_SAMPLES
        step_samples   = STEP_SAMPLES

        async with self._buffer_lock:
            ready = len(self._buffer) >= window_samples
            if ready:
                queued_s = len(self._buffer) / SAMPLE_RATE
                window = self._buffer[:window_samples:].copy()
                self._buffer = self._buffer[step_samples:]

        if not ready:
            await asyncio.sleep(0.1)
            return

        log.info("[LA] chunk pulled — buffer depth: %.2fs", queued_s)
        t0 = time.perf_counter()
        h_n = await asyncio.to_thread(self._transcribe, window)
        log.info("[LA] inference took %.3fs", time.perf_counter() - t0)
        log.info("[LA] hypothesis: %s", h_n)

        new_words = self._la.process(h_n)
        log.info("[LA] agreed words: %s", new_words)

        if new_words:
            text = " ".join(new_words)
            await self._emit(text)
            log.info("[LA] emit #%d (%d words): %s", self._chunk_idx, len(new_words), text[:80])

    async def _step_direct(self):
        """One direct step: 3s chunk → transcribe → emit immediately (legacy behaviour)."""
        chunk_samples   = int(SAMPLE_RATE * 0.3)
        overlap_samples = int(SAMPLE_RATE * 0.0)

        async with self._buffer_lock:
            ready = len(self._buffer) >= chunk_samples
            if ready:
                queued_s = len(self._buffer) / SAMPLE_RATE
                audio = self._buffer[:chunk_samples].copy()
                self._buffer = self._buffer[chunk_samples - overlap_samples:]

        if not ready:
            await asyncio.sleep(0.1)
            return

        rms = float(np.sqrt(np.mean(audio ** 2)))
        if rms < 0.02:
            log.debug("Skipping silent chunk (rms=%.4f)", rms)
            return

        log.info("[direct] chunk pulled — buffer depth: %.2fs", queued_s)
        t0 = time.perf_counter()
        words = await asyncio.to_thread(self._transcribe, audio)
        log.info("[direct] inference took %.3fs", time.perf_counter() - t0)

        if words:
            text = " ".join(words)
            await self._emit(text)
            log.info("ASR chunk #%d: %s", self._chunk_idx, text[:80])

    # ── Internal helpers ───────────────────────────────────────────────────────

    async def _emit(self, text: str):
        await self._producer.send_chunk({
            "session_id": self._session_id,
            "chunk_id":   f"asr-{self._chunk_idx}",
            "text":       text,
            "timestamp":  time.time() - self._session_start,
            "is_final":   False,
        })
        self._chunk_idx += 1

    def _resample(self, audio: np.ndarray, from_rate: int) -> np.ndarray:
        import torch, torchaudio
        tensor    = torch.from_numpy(audio).unsqueeze(0)
        resampled = torchaudio.functional.resample(tensor, from_rate, SAMPLE_RATE)
        return resampled.squeeze(0).numpy()

    def _transcribe(self, audio: np.ndarray) -> list:
        """Run inference; return a list of words."""
        if self._is_mms:
            result = self._pipe({"array": audio, "sampling_rate": SAMPLE_RATE})
            text = result.get("text", "").strip()
        else:
            generate_kwargs: dict = {
                "repetition_penalty":   REPETITION_PENALTY,
                "no_repeat_ngram_size": NO_REPEAT_NGRAM,
            }
            prompt = self._la.context_prompt
            if self._la_enabled and prompt:
                generate_kwargs["initial_prompt"] = prompt

            result = self._pipe(
                {"array": audio, "sampling_rate": SAMPLE_RATE},
                return_timestamps=True,
                generate_kwargs=generate_kwargs,
            )
            chunks = result.get("chunks") or []
            if chunks and all(
                c.get("no_speech_prob", 0.0) > NO_SPEECH_THRESHOLD for c in chunks
            ):
                log.warning("[asr] dropped — no_speech_prob high in all segments")
                return []
            text = result.get("text", "").strip()

        text = _strip_repetitions(text)
        return text.split() if text else []
