import os
import logging
import tempfile
from pathlib import Path

import numpy as np
import scipy.io.wavfile as wav

from .language_detector import LanguageDetector

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16_000


class Transcriber:
    """
    Whisper-based transcription wrapper.

    Controlled by the WHISPER_USE_API env var:
    - false (default): local openai-whisper
    - true: OpenAI Whisper API (requires OPENAI_API_KEY)

    Returns a list of segment dicts:
      [{"start": float, "end": float, "text": str, "language": str}]
    """

    def __init__(
        self,
        model: str | None = None,
        use_api: bool | None = None,
    ):
        self.model = model or os.environ.get("WHISPER_MODEL", "large-v3")
        if use_api is None:
            use_api = os.environ.get("WHISPER_USE_API", "false").lower() == "true"
        self.use_api = use_api

        self._local_model = None
        self._detector = LanguageDetector()

    # ------------------------------------------------------------------
    # Public
    # ------------------------------------------------------------------

    def transcribe_file(self, wav_path: str | Path) -> list[dict]:
        """Transcribe a WAV file and return tagged segments."""
        wav_path = Path(wav_path)
        logger.info("Transcribing %s (model=%s, api=%s)", wav_path.name, self.model, self.use_api)
        if self.use_api:
            segments = self._transcribe_api(wav_path)
        else:
            segments = self._transcribe_local(wav_path)
        return self._detector.tag(segments)

    def transcribe_chunks(self, chunks: list[dict]) -> list[dict]:
        """
        Transcribe pre-split audio chunks (from AudioProcessor.process()).
        Each chunk dict must have 'audio' (np.ndarray float32) and 'start_sec'.
        De-duplicates segments that fall in the overlap region.
        """
        all_segments: list[dict] = []
        last_end = 0.0

        for chunk in chunks:
            audio: np.ndarray = chunk["audio"]
            offset: float = chunk["start_sec"]

            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
                tmp_path = tf.name
            try:
                int16_audio = (audio * 32767).astype(np.int16)
                wav.write(tmp_path, SAMPLE_RATE, int16_audio)
                segs = self.transcribe_file(tmp_path)
            finally:
                Path(tmp_path).unlink(missing_ok=True)

            for seg in segs:
                abs_start = offset + seg["start"]
                abs_end = offset + seg["end"]
                # Skip segments that were already captured in previous chunk
                if abs_start < last_end - 0.5:
                    continue
                all_segments.append({
                    "start": round(abs_start, 2),
                    "end": round(abs_end, 2),
                    "text": seg["text"],
                    "language": seg.get("language", "en"),
                })
                last_end = abs_end

        return all_segments

    # ------------------------------------------------------------------
    # Backends
    # ------------------------------------------------------------------

    def _transcribe_local(self, wav_path: Path) -> list[dict]:
        import whisper  # openai-whisper

        if self._local_model is None:
            logger.info("Loading Whisper model '%s' (first run may download weights)…", self.model)
            self._local_model = whisper.load_model(self.model)

        result = self._local_model.transcribe(
            str(wav_path),
            task="transcribe",
            language=None,  # auto-detect
            verbose=False,
        )
        return [
            {
                "start": seg["start"],
                "end": seg["end"],
                "text": seg["text"].strip(),
                "language": result.get("language"),
            }
            for seg in result.get("segments", [])
        ]

    def _transcribe_api(self, wav_path: Path) -> list[dict]:
        from openai import OpenAI

        client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])
        with open(wav_path, "rb") as f:
            response = client.audio.transcriptions.create(
                model="whisper-1",
                file=f,
                response_format="verbose_json",
                timestamp_granularities=["segment"],
            )
        segments = getattr(response, "segments", []) or []
        return [
            {
                "start": seg.get("start", 0.0),
                "end": seg.get("end", 0.0),
                "text": seg.get("text", "").strip(),
                "language": getattr(response, "language", None),
            }
            for seg in segments
        ]
