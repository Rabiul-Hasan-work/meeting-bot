import logging
from pathlib import Path

import numpy as np
import scipy.io.wavfile as wav
import scipy.signal as signal

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16_000
CHUNK_SECONDS = 30
OVERLAP_SECONDS = 5


class AudioProcessor:
    """
    Normalizes audio and splits it into overlapping chunks for transcription.

    Args:
        use_noise_reduction: Apply noisereduce before chunking (slower but cleaner).
    """

    def __init__(self, use_noise_reduction: bool = False):
        self.use_noise_reduction = use_noise_reduction

    def process(self, wav_path: str | Path) -> list[dict]:
        """
        Load, normalize (and optionally denoise) a WAV file, then return a list
        of chunks: [{"index": int, "start_sec": float, "audio": np.ndarray}]
        """
        wav_path = Path(wav_path)
        rate, audio = wav.read(str(wav_path))

        if rate != SAMPLE_RATE:
            audio = self._resample(audio, rate, SAMPLE_RATE)

        audio = self._to_mono(audio)
        audio = self._normalize(audio)

        if self.use_noise_reduction:
            audio = self._denoise(audio)

        chunks = self._split(audio)
        logger.info(
            "Processed %s → %d chunk(s) (%.1fs total)",
            wav_path.name,
            len(chunks),
            len(audio) / SAMPLE_RATE,
        )
        return chunks

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _to_mono(self, audio: np.ndarray) -> np.ndarray:
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        return audio.astype(np.float32)

    def _normalize(self, audio: np.ndarray) -> np.ndarray:
        peak = np.abs(audio).max()
        if peak > 0:
            audio = audio / peak * 0.95
        return audio

    def _resample(self, audio: np.ndarray, orig_rate: int, target_rate: int) -> np.ndarray:
        num_samples = int(len(audio) * target_rate / orig_rate)
        return signal.resample(audio, num_samples).astype(np.float32)

    def _denoise(self, audio: np.ndarray) -> np.ndarray:
        try:
            import noisereduce as nr
            return nr.reduce_noise(y=audio, sr=SAMPLE_RATE).astype(np.float32)
        except ImportError:
            logger.warning("noisereduce not installed — skipping noise reduction")
            return audio

    def _split(self, audio: np.ndarray) -> list[dict]:
        chunk_len = CHUNK_SECONDS * SAMPLE_RATE
        step_len = (CHUNK_SECONDS - OVERLAP_SECONDS) * SAMPLE_RATE
        chunks = []
        start = 0
        idx = 0
        while start < len(audio):
            end = min(start + chunk_len, len(audio))
            chunks.append({
                "index": idx,
                "start_sec": start / SAMPLE_RATE,
                "audio": audio[start:end],
            })
            if end == len(audio):
                break
            start += step_len
            idx += 1
        return chunks
