import os
import logging
from datetime import datetime

import anthropic

logger = logging.getLogger(__name__)

MODEL = "claude-sonnet-4-6"

_SYSTEM_PROMPT = """\
You are an expert meeting analyst. You will be given a transcript of a meeting that may \
contain a mix of English and Bangla (Bengali) text. Your task is to produce a structured \
summary in English. Preserve Bangla proper nouns, names, and culturally specific terms \
as-is. Do not translate names or technical terms unnecessarily.

Respond only with the structured Markdown summary — no preamble, no explanation.\
"""

_USER_TEMPLATE = """\
## Meeting Information
- **Platform:** {platform}
- **Date:** {date}
- **Duration:** {duration}

## Transcript
{transcript}

---

Please produce the summary in this exact Markdown format:

## Meeting Summary

**Date:** {date}
**Platform:** {platform}
**Duration:** {duration}

### Key Discussion Points
- <point>

### Decisions Made
- <decision>

### Action Items
| Task | Owner | Deadline |
|------|-------|----------|
| ...  | ...   | ...      |

### Next Steps
- <next step>
"""


class Summarizer:
    """
    Generates a structured meeting summary using the Claude API.
    """

    def __init__(self, model: str = MODEL, summary_lang: str = "en"):
        self.model = model
        self.summary_lang = summary_lang
        self._client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])

    def summarize(
        self,
        segments: list[dict],
        platform: str = "Unknown",
        date: str | None = None,
        duration: str = "Unknown",
    ) -> str:
        """
        Accept a list of transcript segments and return a Markdown summary string.
        """
        if date is None:
            date = datetime.now().strftime("%Y-%m-%d")

        transcript = self._format_transcript(segments)

        if not transcript.strip():
            return "*(No transcript content to summarize.)*"

        user_content = _USER_TEMPLATE.format(
            platform=platform,
            date=date,
            duration=duration,
            transcript=transcript,
        )

        if self.summary_lang == "bn":
            system = _SYSTEM_PROMPT + "\n\nWrite the summary in Bangla (Bengali)."
        else:
            system = _SYSTEM_PROMPT

        logger.info("Sending transcript to Claude for summarization (model=%s)…", self.model)
        message = self._client.messages.create(
            model=self.model,
            max_tokens=2048,
            system=system,
            messages=[{"role": "user", "content": user_content}],
        )
        return message.content[0].text

    def _format_transcript(self, segments: list[dict]) -> str:
        lines = []
        for seg in segments:
            start = self._fmt_time(seg.get("start", 0))
            end = self._fmt_time(seg.get("end", 0))
            text = seg.get("text", "").strip()
            lang = seg.get("language", "")
            lang_tag = f" [{lang}]" if lang else ""
            lines.append(f"[{start} → {end}]{lang_tag} {text}")
        return "\n".join(lines)

    @staticmethod
    def _fmt_time(seconds: float) -> str:
        minutes, secs = divmod(int(seconds), 60)
        hours, minutes = divmod(minutes, 60)
        if hours:
            return f"{hours:02d}:{minutes:02d}:{secs:02d}"
        return f"{minutes:02d}:{secs:02d}"
