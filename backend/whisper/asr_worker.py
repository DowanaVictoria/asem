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
WINDOW_SEC      = 4.0
STEP_SEC        = 2.0
WINDOW_SAMPLES  = int(SAMPLE_RATE * WINDOW_SEC)    # 56 000
STEP_SAMPLES    = int(SAMPLE_RATE * STEP_SEC)      # 32 000

MAX_QUEUE_SAMPLES   = int(SAMPLE_RATE * 30)
LA_MAX_SEGMENT_SEC  = 12.0  # force a commit+reset if a segment grows past this with no pause
MMS_BASE_MODEL      = "facebook/mms-1b-all"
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

        # MMS (Wav2Vec2) on MPS is gated behind settings.mms_use_mps (default
        # off — see backend/config.py for the soak-test numbers backing this).
        # Whisper always uses MPS when available (3-5x faster than CPU, and
        # never carried the same "limited op coverage" concern).
        use_mps = torch.backends.mps.is_available() and (
            settings.mms_use_mps if self._is_mms else True
        )
        if use_mps:
            device = "mps"
            infer_dtype = torch.float16
            target_cpu_threads = None  # not applicable on MPS
        else:
            device = "cpu"
            if self._is_mms:
                # load_adapter() below spawns loky worker processes — keep
                # threads=1 only for that one-time call, to avoid a known
                # macOS crash. Raised back up near the end of __init__ (see
                # target_cpu_threads below): normal inference never touches
                # loky, and running single-threaded the whole session was
                # needlessly slow — benchmarked ~7s/4s-chunk at 1 thread vs
                # ~0.7s/4s-chunk at 8.
                torch.set_num_threads(1)
                target_cpu_threads = min(8, os.cpu_count() or 1)
            else:
                # Whisper CPU fallback gets more threads (no loky involved).
                target_cpu_threads = min(4, os.cpu_count() or 1)
                torch.set_num_threads(target_cpu_threads)
            infer_dtype = torch.float32

        log.info("Loading ASR model '%s' on %s (dtype=%s) ...", model_name, device, infer_dtype)

        if self._is_mms:
            from transformers import Wav2Vec2ForCTC, AutoProcessor

            adapter_file = os.path.join(model_name, f"adapter.{MMS_TWI_LANG}.safetensors")
            processor = None
            model_obj = None

            if os.path.isdir(model_name) and os.path.exists(adapter_file):
                try:
                    log.info(
                        "Loading fine-tuned Twi adapter from '%s' on base %s ...",
                        model_name, MMS_BASE_MODEL,
                    )
                    processor = AutoProcessor.from_pretrained(model_name)
                    model_obj = Wav2Vec2ForCTC.from_pretrained(MMS_BASE_MODEL)
                    # load_adapter() resolves "adapter.<lang>.safetensors" relative to
                    # config._name_or_path — point it at the local fine-tuned dir instead
                    # of the base model's own hub repo, and let it auto-resize lm_head
                    # to match the fine-tuned vocab.
                    model_obj.config._name_or_path = model_name
                except Exception:
                    log.exception(
                        "Failed to load fine-tuned adapter from '%s' — falling back to base %s",
                        model_name, MMS_BASE_MODEL,
                    )
                    processor = None
                    model_obj = None
            else:
                log.warning(
                    "No fine-tuned adapter found at '%s' (expected %s) — falling back to base %s",
                    model_name, adapter_file, MMS_BASE_MODEL,
                )

            if model_obj is None:
                processor = AutoProcessor.from_pretrained(MMS_BASE_MODEL)
                model_obj = Wav2Vec2ForCTC.from_pretrained(MMS_BASE_MODEL)

            processor.tokenizer.set_target_lang(MMS_TWI_LANG)
            model_obj.load_adapter(MMS_TWI_LANG)
            # The loky-crash risk was specific to load_adapter() just above —
            # it's returned now, so this thread count is safe to raise. (It
            # gets clobbered back down by Silero VAD's torch.hub.load() a bit
            # further below regardless, which is why it's reapplied again at
            # the very end of __init__, right before warmup — this earlier
            # bump only matters if VAD is disabled and skips that call.
            # None on MPS — thread count is a CPU-only concept.)
            if target_cpu_threads is not None:
                torch.set_num_threads(target_cpu_threads)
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

        # Optional n-gram-LM beam-search decoder for the MMS/CTC path.
        self._lm_decoder = None
        if self._is_mms and settings.asr_lm_enabled:
            try:
                import torch as _torch
                from backend.whisper.asr_lm.ctc_lm_decoder import LMDecoder
                lm_path = settings.asr_lm_path
                if not os.path.isabs(lm_path):
                    lm_path = os.path.join(
                        os.path.dirname(os.path.dirname(os.path.dirname(__file__))), lm_path)
                self._lm_decoder = LMDecoder.from_tokenizer(
                    self._pipe.tokenizer, self._pipe.model.lm_head.out_features,
                    lm_path=lm_path, alpha=settings.asr_lm_alpha,
                    beta=settings.asr_lm_beta, beam_width=settings.asr_lm_beam_width,
                )
                self._lm_torch = _torch
                log.info("MMS n-gram LM decoder enabled (alpha=%.2f beta=%.2f beam=%d, lm=%s)",
                         settings.asr_lm_alpha, settings.asr_lm_beta,
                         settings.asr_lm_beam_width, lm_path)
            except Exception:
                log.exception("Failed to build LM decoder — falling back to greedy CTC")
                self._lm_decoder = None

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

        self._buffer          = np.zeros(0, dtype=np.float32)
        self._chunk_idx       = 0
        self._session_start   = 0.0
        self._la_last_samples = 0  # buffer size (samples) as of the last LA pass

        if device == "cpu" and target_cpu_threads is not None:
            # Silero VAD's torch.hub.load() just above silently resets
            # torch's thread count to 1 as a side effect of loading its
            # model — reapply ours now that everything that could clobber it
            # (load_adapter's loky workers, VAD) has already run, so both
            # this warmup pass and every live inference call for the rest of
            # the session actually get the intended thread count.
            torch.set_num_threads(target_cpu_threads)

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
        self._la_last_samples = 0
        self._la.reset()
        self._task = asyncio.create_task(self._transcribe_loop(), name="asr-transcribe")
        log.info("ASRWorker started (session=%s, la=%s)", self._session_id, self._la_enabled)

    def stop(self):
        self._running = False
        if self._task and not self._task.done():
            self._task.cancel()
        self._buffer = np.zeros(0, dtype=np.float32)
        self._la_last_samples = 0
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
        """
        One LocalAgreement step over a GROWING segment buffer.

        LocalAgreement-2 only makes sense when consecutive hypotheses share the
        same starting point in time — that's what lets "did the two passes
        agree on the first few words?" mean anything. The old version here
        transcribed a fixed-size window that *slid* forward each pass (window
        N+1 started 2s later than window N), so the two hypotheses never
        shared a starting point and agreement could never be found even
        though the underlying audio genuinely did overlap. This version keeps
        the segment's start fixed and lets it grow until a pause or the
        LA_MAX_SEGMENT_SEC safety cap forces a reset.
        """
        min_new_samples = STEP_SAMPLES  # wait for ~2s of new audio between passes

        async with self._buffer_lock:
            grown_enough = (len(self._buffer) - self._la_last_samples) >= min_new_samples
            ready = len(self._buffer) >= WINDOW_SAMPLES and grown_enough
            if ready:
                queued_s = len(self._buffer) / SAMPLE_RATE
                window = self._buffer.copy()  # whole growing segment, not a slice
                self._la_last_samples = len(self._buffer)

        if not ready:
            await asyncio.sleep(0.1)
            return

        log.info("[LA] segment length: %.2fs", queued_s)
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

        if queued_s >= LA_MAX_SEGMENT_SEC:
            log.info("[LA] segment hit %.1fs cap — committing and starting a new segment", queued_s)
            async with self._buffer_lock:
                self._buffer = np.zeros(0, dtype=np.float32)
            self._la.reset()
            self._la_last_samples = 0

    async def _step_direct(self):
        """One direct step: 3s chunk → transcribe → emit immediately (legacy behaviour)."""
        chunk_samples   = int(SAMPLE_RATE * 4.0)
        # Overlap between consecutive windows. Disabled for now: the 2s overlap
        # re-transcribed and re-emitted the same audio, so every word near a
        # boundary reached the scanner ~twice. Set back to SAMPLE_RATE * 2.0 to
        # restore boundary-word coverage (at the cost of duplicates).
        overlap_samples = 0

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
        if self._is_mms and self._lm_decoder is not None:
            # n-gram-LM beam search over the raw CTC logits
            fe = self._pipe.feature_extractor
            iv = fe(audio, sampling_rate=SAMPLE_RATE, return_tensors="pt").input_values
            # feature_extractor() always returns a plain CPU tensor — unlike
            # calling self._pipe(...) directly (the non-LM branch below),
            # which handles device placement internally. Move it to wherever
            # the model actually lives (mps when MMS_USE_MPS=true) or this
            # crashes with a device-mismatch RuntimeError.
            iv = iv.to(self._pipe.device)
            with self._lm_torch.no_grad():
                logits = self._pipe.model(iv).logits[0].float().cpu().numpy()
            text = self._lm_decoder.decode(logits).strip()
        elif self._is_mms:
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
