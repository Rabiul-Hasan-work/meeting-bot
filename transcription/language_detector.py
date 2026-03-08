import logging

logger = logging.getLogger(__name__)

# Languages we care about
SUPPORTED = {"bn", "en"}
_BENGALI_SCRIPT_START = 0x0980
_BENGALI_SCRIPT_END = 0x09FF


def _has_bengali_script(text: str) -> bool:
    return any(_BENGALI_SCRIPT_START <= ord(c) <= _BENGALI_SCRIPT_END for c in text)


class LanguageDetector:
    """
    Tags transcript segments with 'bn' or 'en'.

    Strategy:
    1. If Whisper already reported a language in the segment, use that when it's
       one of our supported codes.
    2. Presence of Bengali Unicode characters → 'bn'.
    3. Fallback to langdetect for ambiguous/code-switched text.
    """

    def tag(self, segments: list[dict]) -> list[dict]:
        """
        Accept a list of Whisper-style segment dicts and add/update the
        'language' key on each.
        """
        tagged = []
        for seg in segments:
            lang = self._detect(seg.get("text", ""), seg.get("language"))
            tagged.append({**seg, "language": lang})
        return tagged

    def _detect(self, text: str, whisper_lang: str | None) -> str:
        # 1. Trust Whisper if it produced a supported language code
        if whisper_lang in SUPPORTED:
            return whisper_lang

        # 2. Bengali script heuristic
        if _has_bengali_script(text):
            return "bn"

        # 3. langdetect fallback
        return self._langdetect_fallback(text)

    def _langdetect_fallback(self, text: str) -> str:
        stripped = text.strip()
        if not stripped:
            return "en"
        try:
            from langdetect import detect, LangDetectException
            lang = detect(stripped)
            # langdetect uses 'bn' for Bengali, 'en' for English
            return lang if lang in SUPPORTED else "en"
        except Exception as exc:
            logger.debug("langdetect failed for %r: %s", stripped[:40], exc)
            return "en"
