# Meeting Bot

An automated meeting bot that joins Google Meet and Zoom sessions, records audio, transcribes speech (Bangla and English), and generates a structured meeting summary.

## Features

- Joins **Google Meet** and **Zoom** meetings headlessly
- Records meeting audio via VB-Cable (Windows) or PulseAudio (Linux)
- Transcribes with **OpenAI Whisper** (`large-v3`) — supports Bangla, English, and mixed speech
- Generates structured summaries (key points, decisions, action items) via **Claude API**
- Outputs transcript (JSON + TXT) and summary (Markdown) per session

## Requirements

- Python 3.10+
- [VB-Cable](https://vb-audio.com/Cable/) virtual audio device (Windows) — set as default playback device
- `ffmpeg` on PATH (fallback audio capture)
- Anthropic API key (for summarization)
- OpenAI API key (optional — for Whisper API instead of local inference)
- ~10 GB RAM for `large-v3` Whisper model (use `medium` as a lighter alternative)

## Installation

```bash
pip install -r requirements.txt
playwright install chromium
```

Copy `.env.example` to `.env` and fill in your credentials:

```bash
cp .env.example .env
```

## Configuration (`.env`)

| Variable | Description |
|----------|-------------|
| `GOOGLE_EMAIL` | Google account email for Meet authentication |
| `GOOGLE_PASSWORD` | Google account password |
| `ZOOM_SDK_KEY` / `ZOOM_SDK_SECRET` | Zoom SDK credentials (optional) |
| `ANTHROPIC_API_KEY` | Claude API key for summarization |
| `OPENAI_API_KEY` | OpenAI API key (only if using Whisper API) |
| `AUDIO_DEVICE` | Audio input device name (default: VB-Cable) |
| `OUTPUT_DIR` | Output directory (default: `./outputs`) |
| `WHISPER_MODEL` | Whisper model size (default: `large-v3`) |
| `WHISPER_USE_API` | `true` to use OpenAI Whisper API, `false` for local |
| `SUMMARY_LANGUAGE` | Summary language: `en`, `bn`, or `auto` |

## Usage

**Google Meet:**
```bash
python main.py --platform meet --url https://meet.google.com/xxx-xxxx-xxx
```

**Zoom:**
```bash
python main.py --platform zoom --meeting-id 123456789 --password secret
```

**All options:**
```
--platform      meet | zoom (required)
--url           Full meeting URL (Meet)
--meeting-id    Zoom meeting ID
--password      Zoom meeting password
--name          Display name shown in the meeting (default: "Meeting Bot")
--output-dir    Override default output directory
--model         Whisper model to use (default: large-v3)
--summary-lang  Summary language: en | bn | auto (default: en)
--no-summary    Skip summarization, output transcript only
--chunk-size    Audio chunk size in minutes (default: 10)
--noise-reduction  Apply noise reduction (slower)
```

## Output Files

All outputs are saved under `./outputs/` with a session ID (`<platform>_<YYYYMMDD_HHMMSS>`):

| File | Path | Format |
|------|------|--------|
| Raw audio | `outputs/audio/<session_id>.wav` | WAV, 16kHz mono |
| Transcript | `outputs/transcripts/<session_id>.json` | JSON segments with timestamps and language tags |
| Plain transcript | `outputs/transcripts/<session_id>.txt` | Timestamped plain text |
| Summary | `outputs/summaries/<session_id>.md` | Markdown |

## Architecture

```
main.py (CLI)
└── pipeline.py (orchestrator)
        ├── bots/
        │     ├── google_meet_bot.py   — joins Google Meet via Playwright
        │     └── zoom_bot.py          — joins Zoom web client via Playwright
        ├── audio/
        │     ├── recorder.py          — captures meeting audio
        │     └── processor.py         — normalizes and chunks audio
        ├── transcription/
        │     ├── transcriber.py       — Whisper wrapper
        │     └── language_detector.py — per-segment language tagging
        └── summarization/
              └── summarizer.py        — Claude API summarization
```

## Notes

- On first Google Meet use, Playwright runs in headed mode for Google login. After saving session cookies it can run headlessly.
- For Linux/CI: use a PulseAudio virtual sink instead of VB-Cable, and Xvfb for headless display.
- `large-v3` gives the best Bangla + English accuracy. Use `--model medium` for faster/lighter inference.
