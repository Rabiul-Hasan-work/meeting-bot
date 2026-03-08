import os
import time
import logging
from playwright.sync_api import sync_playwright, Page, Browser, BrowserContext

from .base_bot import BaseBot

logger = logging.getLogger(__name__)


class GoogleMeetBot(BaseBot):
    """Joins and monitors a Google Meet session using Playwright + headless Chromium."""

    # Selectors — Google frequently changes these; update as needed
    _JOIN_BUTTON_SELECTORS = [
        'button[jsname="Qx7uuf"]',          # "Join now"
        'button[data-idom-class*="join"]',
        'button:has-text("Join now")',
        'button:has-text("Ask to join")',
    ]
    _END_SCREEN_SELECTORS = [
        '[data-call-ended="true"]',
        'div[jsname="r4nke"]',              # "You left the meeting" card
        'div:has-text("You\'ve left the meeting")',
        'div:has-text("The meeting has ended")',
    ]

    def __init__(
        self,
        email: str | None = None,
        password: str | None = None,
        display_name: str = "Meeting Bot",
        headless: bool = True,
    ):
        self.email = email or os.environ["GOOGLE_EMAIL"]
        self.password = password or os.environ["GOOGLE_PASSWORD"]
        self.display_name = display_name
        self.headless = headless

        self._playwright = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self._meeting_url: str | None = None
        self._active = False

    # ------------------------------------------------------------------
    # BaseBot interface
    # ------------------------------------------------------------------

    def join(self, meeting_url: str) -> None:
        self._meeting_url = meeting_url
        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch(
            headless=self.headless,
            args=[
                "--use-fake-ui-for-media-stream",   # auto-allow mic/camera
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

        self._google_login()
        self._navigate_to_meeting(meeting_url)
        self._active = True

    def leave(self) -> None:
        self._active = False
        try:
            if self._page and not self._page.is_closed():
                # Click the "Leave call" button if still visible
                leave_btn = self._page.query_selector('[aria-label="Leave call"]')
                if leave_btn:
                    leave_btn.click()
                    time.sleep(1)
        except Exception as exc:
            logger.warning("Error while leaving meeting: %s", exc)
        finally:
            self._cleanup()

    def is_meeting_active(self) -> bool:
        if not self._active or self._page is None or self._page.is_closed():
            return False
        try:
            # Check for end-screen elements
            for selector in self._END_SCREEN_SELECTORS:
                if self._page.query_selector(selector):
                    logger.info("Meeting end detected via selector: %s", selector)
                    self._active = False
                    return False
            # Check URL redirect (Meet sends to landing page when meeting ends)
            current_url = self._page.url
            if "meet.google.com" in current_url and "/lookup/" not in current_url:
                if not any(c.isalpha() and c.islower() for c in current_url.split("/")[-1]):
                    logger.info("Meeting end detected via URL change: %s", current_url)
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

    def _google_login(self) -> None:
        logger.info("Logging in to Google account: %s", self.email)
        self._page.goto("https://accounts.google.com/signin/v2/identifier", wait_until="networkidle")
        self._page.fill('input[type="email"]', self.email)
        self._page.click("#identifierNext")
        self._page.wait_for_selector('input[type="password"]', state="visible", timeout=10_000)
        time.sleep(0.8)  # human-like delay
        self._page.fill('input[type="password"]', self.password)
        self._page.click("#passwordNext")
        self._page.wait_for_load_state("networkidle", timeout=20_000)
        logger.info("Google login complete")

    def _navigate_to_meeting(self, url: str) -> None:
        logger.info("Navigating to meeting: %s", url)
        self._page.goto(url, wait_until="domcontentloaded")
        self._page.wait_for_load_state("networkidle", timeout=15_000)

        # Dismiss pre-join overlays (name input, camera/mic prompts)
        self._dismiss_prejoin_prompts()

        # Click "Join now" / "Ask to join"
        joined = False
        for selector in self._JOIN_BUTTON_SELECTORS:
            try:
                btn = self._page.wait_for_selector(selector, state="visible", timeout=5_000)
                if btn:
                    btn.click()
                    joined = True
                    logger.info("Clicked join button: %s", selector)
                    break
            except Exception:
                continue

        if not joined:
            logger.warning("Could not find a join button — may already be in the meeting")

        time.sleep(2)  # wait for meeting UI to settle

    def _dismiss_prejoin_prompts(self) -> None:
        """Attempt to dismiss camera/mic permission dialogs and name input."""
        # Turn off camera and mic before joining to avoid being noticed
        for aria_label in ["Turn off microphone", "Turn off camera"]:
            try:
                btn = self._page.query_selector(f'button[aria-label="{aria_label}"]')
                if btn:
                    btn.click()
                    time.sleep(0.3)
            except Exception:
                pass

        # Fill display name if prompted
        try:
            name_input = self._page.query_selector('input[placeholder="Your name"]')
            if name_input:
                name_input.fill(self.display_name)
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
