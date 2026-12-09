"""Open the live site in a real (headless) browser, so Streamlit's free hosting doesn't put it to sleep.

Run by GitHub every few hours (.github/workflows/keep_awake.yml); can also be run by hand:

    pip install playwright && python -m playwright install chromium
    python tools/keep_awake.py

Streamlit puts an app to sleep after a while without visitors; a recruiter then sees "This app has gone to
sleep" and must press a button and wait. A plain web request doesn't count as a visit, so this opens the page
in Chromium, presses "Yes, get this app back up!" if the app is already asleep, and waits until the page's
name heading shows. A page view writes nothing (no visitor number, no Discord card, no counted message):
only sending a message, an intro, a job or feedback does.
Exits 1 if the page never showed, so the GitHub run turns red and GitHub e-mails the owner.
"""
from __future__ import annotations

import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from site_content import SITE_URL  # noqa: E402  (plain constants, no other imports)

WAKE_BUTTON = re.compile(r"get this app back up", re.I)
READY = "h1.main-header"  # the hero's "Gui Shi Jun"
WAIT_SECONDS = 240


def page_ready(page) -> bool:
    """The app runs inside a frame on streamlit.app: look in every frame."""
    for frame in page.frames:
        try:
            if frame.locator(READY).count():
                return True
        except Exception:  # a frame that is navigating away
            pass
    return False


def main() -> int:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.goto(SITE_URL, wait_until="domcontentloaded", timeout=90_000)
        woke = False
        deadline = time.monotonic() + WAIT_SECONDS
        while time.monotonic() < deadline:
            if page_ready(page):
                print(f"Awake: the page showed{' after waking it' if woke else ''}.")
                page.wait_for_timeout(5_000)  # stay a moment, like a real visit
                browser.close()
                return 0
            button = page.get_by_role("button", name=WAKE_BUTTON)
            if not woke and button.count():
                print("The site was asleep: pressing the wake-up button.")
                button.first.click()
                woke = True
            page.wait_for_timeout(3_000)
        print(f"The page did not show within {WAIT_SECONDS} s.")
        browser.close()
        return 1


if __name__ == "__main__":
    sys.exit(main())
