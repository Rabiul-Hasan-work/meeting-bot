import os
import time
import logging
import threading
import queue
from pathlib import Path

import numpy as np
import sounddevice as sd
import scipy.io.wavfile as wav

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16_000
CHANNELS = 1


class AudioRecorder:
    """
    Records audio from a named sounddevice input to WAV files.

    Supports chunked recording: each chunk is saved as
    `<output_dir>/<session_id>_chunk<N>.wav`, then merged on stop().
    The final merged file is `<output_dir>/<session_id>.wav`.
    """

    def __init__(
        self,
        session_id: str,
        output_dir: str = "./outputs/audio",
        device: str | None = None,
        chunk_minutes: int = 10,
    ):
        self.session_id = session_id
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.device = device or os.environ.get("AUDIO_DEVICE")
        self.chunk_minutes = chunk_minutes

        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._chunk_index = 0
        self._chunk_paths: list[Path] = []
        self._audio_queue: queue.Queue = queue.Queue()

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def start(self) -> None:
        """Begin recording in a background thread."""
        if self._thread and self._thread.is_alive():
            raise RuntimeError("Recorder is already running")
        self._stop_event.clear()
        self._chunk_index = 0
        self._chunk_paths = []
        self._thread = threading.Thread(target=self._record_loop, daemon=True)
        self._thread.start()
        logger.info("Recording started (device=%s, chunk=%dmin)", self.device, self.chunk_minutes)

    def stop(self) -> Path:
        """Stop recording and return path to the merged WAV file."""
        if not self._thread:
            raise RuntimeError("Recorder was never started")
        self._stop_event.set()
        self._thread.join(timeout=30)
        merged = self._merge_chunks()
        logger.info("Recording saved to %s", merged)
        return merged

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _record_loop(self) -> None:
        chunk_samples = self.chunk_minutes * 60 * SAMPLE_RATE
        device_index = self._resolve_device()

        while not self._stop_event.is_set():
            frames: list[np.ndarray] = []
            samples_recorded = 0

            def callback(indata, frame_count, time_info, status):
                if status:
                    logger.debug("sounddevice status: %s", status)
                frames.append(indata.copy())

            with sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=CHANNELS,
                dtype="int16",
                device=device_index,
                callback=callback,
                blocksize=1024,
            ):
                while not self._stop_event.is_set():
                    time.sleep(0.1)
                    samples_recorded = sum(len(f) for f in frames)
                    if samples_recorded >= chunk_samples:
                        break

            if frames:
                audio = np.concatenate(frames, axis=0)
                chunk_path = self.output_dir / f"{self.session_id}_chunk{self._chunk_index}.wav"
                wav.write(str(chunk_path), SAMPLE_RATE, audio)
                self._chunk_paths.append(chunk_path)
                logger.debug("Saved chunk %d → %s", self._chunk_index, chunk_path)
                self._chunk_index += 1
                frames.clear()

    def _resolve_device(self) -> int | None:
        """Find device index by name substring, or return None for default."""
        if not self.device:
            return None
        devices = sd.query_devices()
        for i, dev in enumerate(devices):
            if self.device.lower() in dev["name"].lower() and dev["max_input_channels"] > 0:
                logger.info("Using audio device [%d]: %s", i, dev["name"])
                return i
        logger.warning("Audio device '%s' not found — using system default", self.device)
        return None

    def _merge_chunks(self) -> Path:
        """Concatenate all chunk WAVs into a single output file."""
        merged_path = self.output_dir / f"{self.session_id}.wav"
        if not self._chunk_paths:
            # Write a silent placeholder so downstream steps don't crash
            silent = np.zeros((SAMPLE_RATE,), dtype="int16")
            wav.write(str(merged_path), SAMPLE_RATE, silent)
            return merged_path

        if len(self._chunk_paths) == 1:
            self._chunk_paths[0].rename(merged_path)
            return merged_path

        all_audio = []
        for path in self._chunk_paths:
            _, data = wav.read(str(path))
            all_audio.append(data)
            path.unlink()  # remove chunk after merging

        merged = np.concatenate(all_audio, axis=0)
        wav.write(str(merged_path), SAMPLE_RATE, merged)
        return merged_path
