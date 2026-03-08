import os
import time
import logging
from playwright.sync_api import sync_playwright, Page, Browser, BrowserContext

from .base_bot import BaseBot

logger = logging.getLogger(__name__)


class ZoomBot(BaseBot):
    """Joins and monitors a Zoom meeting via the Zoom Web Client."""

    _ZOOM_WC_BASE = "https://zoom.us/wc/join/"

    _END_SCREEN_SELECTORS = [
        '[aria-label="Meeting is ended by host"]',
        'div.meeting-end-dialog',
        'div:has-text("This meeting has been ended by the host")',
        'div:has-text("You have left the meeting")',
    ]
    _IN_MEETING_SELECTORS = [
        'div.meeting-app',
        'button[aria-label="Leave"]',
        '#suspension-video-container',
    ]

    def __init__(
        self,
        meeting_id: str | None = None,
        password: str | None = None,
        display_name: str = "Meeting Bot",
        headless: bool = True,
    ):
        self.meeting_id = meeting_id
        self.password = password or ""
        self.display_name = display_name
        self.headless = headless

        self._playwright = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self._active = False

    # ------------------------------------------------------------------
    # BaseBot interface
    # ------------------------------------------------------------------

    def join(self, meeting_url: str) -> None:
        # Accept either a full zoom URL or just use stored meeting_id
        if "zoom.us" in meeting_url:
            # Extract meeting ID from URL if possible
            parts = meeting_url.rstrip("/").split("/")
            numeric_parts = [p for p in parts if p.isdigit()]
            if numeric_parts:
                self.meeting_id = numeric_parts[-1]

        if not self.meeting_id:
            raise ValueError("Zoom meeting ID is required")

        wc_url = f"{self._ZOOM_WC_BASE}{self.meeting_id}"

        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch(
            headless=self.headless,
            args=[
                "--use-fake-ui-for-media-stream",
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
            ],
        )
        self._context = self._browser.new_context(
            permissions=["microphone", "camera"],
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/122.0.0.0 Safari/537.36"
            ),
        )
        self._page = self._context.new_page()

        logger.info("Navigating to Zoom Web Client: %s", wc_url)
        self._page.goto(wc_url, wait_until="domcontentloaded")
        self._page.wait_for_load_state("networkidle", timeout=20_000)

        self._fill_join_form()
        self._dismiss_audio_video_dialogs()
        self._active = True

    def leave(self) -> None:
        self._active = False
        try:
            if self._page and not self._page.is_closed():
                leave_btn = self._page.query_selector('button[aria-label="Leave"]')
                if leave_btn:
                    leave_btn.click()
                    time.sleep(0.5)
                    # Confirm "Leave Meeting" in the confirmation dialog
                    confirm = self._page.query_selector('button:has-text("Leave Meeting")')
                    if confirm:
                        confirm.click()
        except Exception as exc:
            logger.warning("Error while leaving Zoom meeting: %s", exc)
        finally:
            self._cleanup()

    def is_meeting_active(self) -> bool:
        if not self._active or self._page is None or self._page.is_closed():
            return False
        try:
            for selector in self._END_SCREEN_SELECTORS:
                if self._page.query_selector(selector):
                    logger.info("Zoom meeting end detected via: %s", selector)
                    self._active = False
                    return False
            return True
        except Exception as exc:
            logger.warning("is_meeting_active check failed: %s", exc)
            self._active = False
            return False

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _fill_join_form(self) -> None:
        """Fill in name and password on the Zoom Web Client join page."""
        try:
            name_input = self._page.wait_for_selector(
                'input#inputname, input[placeholder*="name"], input[placeholder*="Name"]',
                state="visible",
                timeout=10_000,
            )
            if name_input:
                name_input.fill(self.display_name)
        except Exception:
            logger.debug("Name input not found — skipping")

        if self.password:
            try:
                pwd_input = self._page.query_selector(
                    'input#inputpasscode, input[type="password"]'
                )
                if pwd_input:
                    pwd_input.fill(self.password)
            except Exception:
                logger.debug("Password input not found — skipping")

        # Click "Join" button
        try:
            join_btn = self._page.wait_for_selector(
                'button#joinBtn, button:has-text("Join")',
                state="visible",
                timeout=8_000,
            )
            if join_btn:
                join_btn.click()
                logger.info("Clicked Zoom join button")
        except Exception as exc:
            logger.warning("Could not click Zoom join button: %s", exc)

        time.sleep(3)

    def _dismiss_audio_video_dialogs(self) -> None:
        """Dismiss Zoom's audio/video pre-join dialogs."""
        time.sleep(2)
        # "Join Audio by Computer" or similar
        for label in [
            "Join Audio by Computer",
            "Join Audio",
            "Join with Computer Audio",
        ]:
            try:
                btn = self._page.query_selector(f'button:has-text("{label}")')
                if btn:
                    btn.click()
                    logger.debug("Dismissed audio dialog: %s", label)
                    time.sleep(0.5)
                    break
            except Exception:
                pass

        # Dismiss video dialog
        try:
            no_video = self._page.query_selector('button:has-text("Cancel")')
            if no_video:
                no_video.click()
        except Exception:
            pass

    def _cleanup(self) -> None:
        try:
            if self._context:
                self._context.close()
            if self._browser:
                self._browser.close()
            if self._playwright:
                self._playwright.stop()
        except Exception as exc:
            logger.debug("Cleanup error: %s", exc)
        finally:
            self._context = None
            self._browser = None
            self._playwright = None
            self._page = None
