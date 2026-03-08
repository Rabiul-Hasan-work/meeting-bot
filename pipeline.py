import json
import logging
import os
import time
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

from audio.recorder import AudioRecorder
from audio.processor import AudioProcessor
from transcription.transcriber import Transcriber
from summarization.summarizer import Summarizer

load_dotenv()

logger = logging.getLogger(__name__)

POLL_INTERVAL = 10  # seconds between is_meeting_active() checks


def run(
    platform: str,
    url: str | None = None,
    meeting_id: str | None = None,
    password: str | None = None,
    display_name: str = "Meeting Bot",
    output_dir: str | None = None,
    whisper_model: str | None = None,
    summary_lang: str = "en",
    no_summary: bool = False,
    chunk_size: int = 10,
    use_noise_reduction: bool = False,
) -> dict:
    """
    Full pipeline: join → record → transcribe → summarize.
    Returns a dict with paths to output files.
    """

    # ── Step 1: Validate config ────────────────────────────────────────
    _validate_config(platform, url, meeting_id, no_summary)

    output_base = Path(output_dir or os.environ.get("OUTPUT_DIR", "./outputs"))
    session_id = f"{platform}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    logger.info("Session ID: %s", session_id)

    # ── Step 2: Select bot ─────────────────────────────────────────────
    bot = _create_bot(platform, meeting_id, password, display_name)

    # ── Step 3: Start recorder ─────────────────────────────────────────
    recorder = AudioRecorder(
        session_id=session_id,
        output_dir=str(output_base / "audio"),
        chunk_minutes=chunk_size,
    )
    recorder.start()

    # ── Step 4: Join meeting ───────────────────────────────────────────
    join_url = url or f"https://zoom.us/wc/join/{meeting_id}"
    start_time = datetime.now()
    logger.info("Joining meeting at %s", join_url)
    bot.join(join_url)

    # ── Step 5: Poll until meeting ends ───────────────────────────────
    logger.info("Meeting joined. Polling for end (every %ds)…", POLL_INTERVAL)
    while bot.is_meeting_active():
        time.sleep(POLL_INTERVAL)
    end_time = datetime.now()
    logger.info("Meeting ended")

    # ── Step 6: Stop recorder ─────────────────────────────────────────
    audio_path = recorder.stop()
    bot.leave()

    duration_str = _fmt_duration(start_time, end_time)
    logger.info("Duration: %s", duration_str)

    # ── Step 7: Process audio ─────────────────────────────────────────
    processor = AudioProcessor(use_noise_reduction=use_noise_reduction)
    chunks = processor.process(audio_path)

    # ── Step 8: Transcribe ────────────────────────────────────────────
    transcriber = Transcriber(model=whisper_model)
    segments = transcriber.transcribe_chunks(chunks)
    logger.info("Transcription complete: %d segments", len(segments))

    # ── Step 9: Save transcript ───────────────────────────────────────
    transcript_dir = output_base / "transcripts"
    transcript_dir.mkdir(parents=True, exist_ok=True)

    json_path = transcript_dir / f"{session_id}.json"
    json_path.write_text(json.dumps(segments, ensure_ascii=False, indent=2), encoding="utf-8")

    txt_path = transcript_dir / f"{session_id}.txt"
    txt_path.write_text(_segments_to_text(segments), encoding="utf-8")

    logger.info("Transcript saved: %s", json_path)

    result = {
        "session_id": session_id,
        "audio": str(audio_path),
        "transcript_json": str(json_path),
        "transcript_txt": str(txt_path),
        "summary": None,
    }

    if no_summary:
        logger.info("Skipping summarization (--no-summary)")
        return result

    # ── Step 10: Summarize ────────────────────────────────────────────
    summarizer = Summarizer(summary_lang=summary_lang)
    platform_label = "Google Meet" if platform == "meet" else "Zoom"
    summary_md = summarizer.summarize(
        segments,
        platform=platform_label,
        date=start_time.strftime("%Y-%m-%d"),
        duration=duration_str,
    )

    # ── Step 11: Save summary ─────────────────────────────────────────
    summary_dir = output_base / "summaries"
    summary_dir.mkdir(parents=True, exist_ok=True)
    summary_path = summary_dir / f"{session_id}.md"
    summary_path.write_text(summary_md, encoding="utf-8")
    logger.info("Summary saved: %s", summary_path)

    result["summary"] = str(summary_path)

    # ── Step 12: Print output path ────────────────────────────────────
    print(f"\nSummary: {summary_path}")
    return result


# ── Helpers ────────────────────────────────────────────────────────────

def _validate_config(platform: str, url: str | None, meeting_id: str | None, no_summary: bool) -> None:
    if platform not in ("meet", "zoom"):
        raise ValueError(f"Unsupported platform: {platform!r}. Use 'meet' or 'zoom'.")
    if platform == "meet" and not url:
        raise ValueError("--url is required for Google Meet")
    if platform == "zoom" and not meeting_id and not url:
        raise ValueError("--meeting-id or --url is required for Zoom")
    if not no_summary and not os.environ.get("ANTHROPIC_API_KEY"):
        raise EnvironmentError("ANTHROPIC_API_KEY is not set. Use --no-summary to skip summarization.")


def _create_bot(platform: str, meeting_id: str | None, password: str | None, display_name: str):
    if platform == "meet":
        from bots.google_meet_bot import GoogleMeetBot
        return GoogleMeetBot(display_name=display_name)
    else:
        from bots.zoom_bot import ZoomBot
        return ZoomBot(meeting_id=meeting_id, password=password, display_name=display_name)


def _fmt_duration(start: datetime, end: datetime) -> str:
    total = int((end - start).total_seconds())
    h, remainder = divmod(total, 3600)
    m, s = divmod(remainder, 60)
    if h:
        return f"{h}h {m}m {s}s"
    return f"{m}m {s}s"


def _segments_to_text(segments: list[dict]) -> str:
    lines = []
    for seg in segments:
        start = _fmt_time(seg.get("start", 0))
        end = _fmt_time(seg.get("end", 0))
        lang = seg.get("language", "")
        text = seg.get("text", "").strip()
        lang_tag = f" [{lang}]" if lang else ""
        lines.append(f"[{start} → {end}]{lang_tag} {text}")
    return "\n".join(lines)


def _fmt_time(seconds: float) -> str:
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"
