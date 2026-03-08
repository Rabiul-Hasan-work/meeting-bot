# Meeting Bot — Technical Specification

## 1. Overview

A Python-based automated meeting bot that joins Google Meet and Zoom sessions, records audio, transcribes speech in Bangla and English (including mixed/code-switched speech), and produces a structured meeting summary.

---

## 2. Goals

- Join a meeting on Google Meet or Zoom given a URL or meeting ID
- Record all audio from the meeting session
- Transcribe audio with accurate Bangla and English support
- Detect and preserve language context in the transcript
- Generate a structured summary including key decisions, action items, and attendee contributions
- Run headlessly (no manual UI interaction required after launch)

## 3. Non-Goals

- Video recording
- Real-time live transcription display (post-meeting processing is sufficient for v1)
- Support for platforms beyond Google Meet and Zoom (v1)
- Speaker diarization (v1 — may be added later)
- Mobile or browser extension deployment

---

## 4. System Architecture

```
main.py (CLI)
    └── pipeline.py (orchestrator)
            ├── bots/
            │     ├── google_meet_bot.py   — joins and stays in Google Meet
            │     └── zoom_bot.py          — joins and stays in Zoom
            ├── audio/
            │     ├── recorder.py          — captures meeting audio to file
            │     └── processor.py         — chunks, normalizes audio
            ├── transcription/
            │     ├── transcriber.py       — Whisper wrapper
            │     └── language_detector.py — per-segment language tagging
            └── summarization/
                  └── summarizer.py        — Claude API summarization
```

---

## 5. Components

### 5.1 Bot Automation

**Platform:** Playwright (Python), headless Chromium

**Google Meet Bot (`google_meet_bot.py`)**
- Authenticates with a Google account via stored session cookies or `.env` credentials
- Navigates to a meeting URL
- Dismisses pre-join prompts (camera/mic, "Join now")
- Monitors meeting state; detects when the meeting ends (redirect or end screen)
- Signals the recorder to stop on meeting end

**Zoom Bot (`zoom_bot.py`)**
- Uses the Zoom Web Client (`zoom.us/wc/join/<meeting_id>`) — no Zoom app install required
- Accepts meeting ID, password, and display name from config
- Dismisses audio/video pre-join dialogs
- Monitors for meeting end state

**Shared bot interface (`bots/base_bot.py`)**
```python
class BaseBot:
    def join(self, meeting_url: str) -> None: ...
    def leave(self) -> None: ...
    def is_meeting_active(self) -> bool: ...
```

### 5.2 Audio Recording

**Capture method (Windows):**
- Primary: VB-Cable virtual audio device — routes meeting audio output to a recordable input
- Fallback: `ffmpeg` with DirectShow (`dshow`) to capture desktop audio

**`recorder.py`**
- Starts/stops recording on command from the pipeline
- Records to `outputs/audio/<session_id>.wav` (16kHz mono, PCM)
- Supports chunked recording for long meetings (configurable chunk size, default 10 min)

**`processor.py`**
- Normalizes audio levels
- Applies basic noise reduction (optional, via `noisereduce` library)
- Splits audio into overlapping chunks for transcription (30s chunks, 5s overlap)

### 5.3 Transcription

**Engine:** OpenAI Whisper

- Default model: `large-v3` (best Bangla + English accuracy)
- Lightweight alternative: `medium` (faster, slightly lower accuracy)
- Supports local inference (free) or OpenAI Whisper API (paid, faster)

**`transcriber.py`**
- Accepts audio file path or chunk list
- Returns structured transcript:
```json
[
  {
    "start": 0.0,
    "end": 4.5,
    "text": "আজকের মিটিংয়ে আমরা Q2 পরিকল্পনা নিয়ে আলোচনা করব।",
    "language": "bn"
  },
  {
    "start": 4.5,
    "end": 8.2,
    "text": "Let's start with the budget review.",
    "language": "en"
  }
]
```

**`language_detector.py`**
- Tags each Whisper segment with detected language (`bn` or `en`)
- Handles code-switching within segments using langdetect as a fallback

**Whisper configuration:**
```python
WHISPER_MODEL = "large-v3"          # or "medium" for speed
WHISPER_LANGUAGE = None             # None = auto-detect per segment
WHISPER_TASK = "transcribe"         # "transcribe" preserves original language
                                    # "translate" converts all to English
```

### 5.4 Summarization

**Engine:** Claude API (`claude-sonnet-4-6`)

**`summarizer.py`**
- Accepts full transcript (mixed Bangla/English)
- Sends to Claude with a structured prompt
- Returns a summary in the same language mix or English-only (configurable)

**Summary output structure:**
```
## Meeting Summary

**Date:** <date>
**Platform:** <Google Meet / Zoom>
**Duration:** <duration>

### Key Discussion Points
- ...

### Decisions Made
- ...

### Action Items
| Task | Owner | Deadline |
|------|-------|----------|
| ...  | ...   | ...      |

### Next Steps
- ...
```

**Prompt strategy:**
- Instruct Claude to respond in English for the summary structure
- Preserve Bangla terms/names as-is where relevant
- Handle mixed-language transcripts without requiring translation

---

## 6. Pipeline Orchestration (`pipeline.py`)

Sequence of operations:

```
1. Validate config and credentials
2. Select bot (Meet or Zoom) based on input
3. Start audio recorder
4. Bot joins the meeting
5. Wait for meeting to end (poll `is_meeting_active()`)
6. Stop audio recorder — save to outputs/audio/
7. Process audio (normalize, chunk)
8. Transcribe all chunks — merge into single transcript
9. Save raw transcript to outputs/transcripts/
10. Generate summary via Claude API
11. Save summary to outputs/summaries/
12. Print summary path to stdout
```

---

## 7. CLI Interface (`main.py`)

```
Usage:
  python main.py --platform meet --url <google_meet_url>
  python main.py --platform zoom --meeting-id <id> --password <pw>

Options:
  --platform      meet | zoom (required)
  --url           Full meeting URL (Meet)
  --meeting-id    Zoom meeting ID
  --password      Zoom meeting password
  --name          Display name in meeting (default: "Meeting Bot")
  --output-dir    Override default output directory
  --model         Whisper model to use (default: large-v3)
  --summary-lang  Language for summary output: en | bn | auto (default: en)
  --no-summary    Skip summarization step, output transcript only
  --chunk-size    Audio chunk size in minutes (default: 10)
```

---

## 8. Configuration (`.env`)

```env
# Google Account
GOOGLE_EMAIL=your@gmail.com
GOOGLE_PASSWORD=your_password

# Zoom (if using Zoom SDK instead of web client)
ZOOM_SDK_KEY=
ZOOM_SDK_SECRET=

# Anthropic (for summarization)
ANTHROPIC_API_KEY=sk-ant-...

# OpenAI (if using Whisper API instead of local)
OPENAI_API_KEY=sk-...

# Audio
AUDIO_DEVICE=CABLE Output (VB-Audio Virtual Cable)  # Windows virtual audio device name

# Paths
OUTPUT_DIR=./outputs

# Model settings
WHISPER_MODEL=large-v3
WHISPER_USE_API=false   # true = use OpenAI API, false = run locally
SUMMARY_LANGUAGE=en
```

---

## 9. Output Files

| File | Path | Format |
|------|------|--------|
| Raw audio | `outputs/audio/<session_id>.wav` | WAV, 16kHz mono |
| Raw transcript | `outputs/transcripts/<session_id>.json` | JSON array of segments |
| Plain transcript | `outputs/transcripts/<session_id>.txt` | Plain text, timestamped |
| Summary | `outputs/summaries/<session_id>.md` | Markdown |

`session_id` format: `<platform>_<YYYYMMDD_HHMMSS>`
Example: `meet_20260308_143022`

---

## 10. Dependencies

```
playwright          # Browser automation
python-dotenv       # Config/secrets
sounddevice         # Audio capture
scipy               # WAV file I/O
numpy               # Audio processing
noisereduce         # Optional noise reduction
openai-whisper      # Local transcription
torch               # Required by Whisper
anthropic           # Claude API for summarization
langdetect          # Language detection fallback
ffmpeg-python       # Audio fallback capture
```

Python version: **3.10+**

---

## 11. Platform-Specific Notes

### Windows
- VB-Cable must be installed separately (free): https://vb-audio.com/Cable/
- Set VB-Cable as the default playback device OR configure per-app audio routing
- `ffmpeg` with `-f dshow` is the fallback if VB-Cable is not available
- Playwright on Windows runs Chromium in headed mode by default for Google auth; switch to headless after first login

### Linux / CI
- Use `pulseaudio` virtual sink instead of VB-Cable
- Xvfb required for headless browser display

---

## 12. Known Constraints & Risks

| Risk | Mitigation |
|------|-----------|
| Google Meet bot detection | Use realistic browser fingerprint; add human-like delays |
| Google login 2FA / CAPTCHA | Use app password or pre-saved session cookies |
| Zoom web client limitations | Falls back to Zoom SDK if web client is blocked |
| Whisper accuracy on noisy audio | Apply noise reduction in `processor.py` before transcription |
| Large Whisper model disk/RAM usage | `large-v3` requires ~10GB RAM; `medium` is the fallback |
| Long meetings exceeding API limits | Chunked audio processing handles arbitrary length |
| Mixed Bangla/English transcript quality | Whisper `large-v3` is trained on multilingual data including Bangla |

---

## 13. Future Enhancements (Post-v1)

- Real-time transcription with WebSocket streaming
- Speaker diarization (identify who said what)
- Microsoft Teams support
- Web UI / dashboard for managing bot sessions
- Webhook/email delivery of summaries
- Bangla-language summary output option
- Calendar integration (auto-join from Google Calendar events)
