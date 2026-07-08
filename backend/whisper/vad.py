"""Silero VAD wrapper — shared by all real ASR workers."""

import logging

import numpy as np

log = logging.getLogger("asr.vad")

SILERO_WIN = 512    # required chunk size at 16 kHz
SILENCE_RMS = 0.02  # RMS fallback threshold


class VoiceActivityDetector:
    """
    Wraps Silero VAD with an RMS fallback.

    On init, attempts to load the Silero model via torch.hub.
    If unavailable (no internet, no torch.hub cache) it falls back silently
    to an RMS energy threshold — the system keeps working either way.

    Usage:
        vad = VoiceActivityDetector(threshold=0.5)
        if vad.is_speech(chunk):
            ...
    """

    def __init__(self, enabled: bool = True, threshold: float = 0.5):
        self._threshold = threshold
        self._enabled   = enabled
        self._model     = None

        if not enabled:
            log.info("VAD disabled — all audio passes through.")
            return

        try:
            import torch
            model, _ = torch.hub.load(
                "snakers4/silero-vad", "silero_vad",
                force_reload=False, trust_repo=True,
            )
            model.eval()
            self._model = model
            log.info("Silero VAD loaded (threshold=%.2f).", threshold)
        except Exception as exc:
            log.warning("Silero VAD unavailable (%s) — using RMS silence gate", exc)

    def is_speech(self, chunk: np.ndarray) -> bool:
        """Return True if the chunk contains speech."""
        if not self._enabled:
            return True   # pass everything; silence is handled inside the transcription loop

        if self._model is None:
            return float(np.sqrt(np.mean(chunk ** 2))) >= SILENCE_RMS

        import torch
        try:
            with torch.no_grad():
                for start in range(0, len(chunk), SILERO_WIN):
                    piece = chunk[start:start + SILERO_WIN]
                    if len(piece) < SILERO_WIN:
                        piece = np.pad(piece, (0, SILERO_WIN - len(piece)))
                    prob = self._model(
                        torch.from_numpy(piece.copy()).float(), 16000
                    ).item()
                    if prob >= self._threshold:
                        return True
            return False
        except Exception as exc:
            log.debug("VAD error (%s) — using RMS fallback", exc)
            return float(np.sqrt(np.mean(chunk ** 2))) >= SILENCE_RMS
