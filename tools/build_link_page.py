"""The link preview page: https://chobukiri.github.io/ (repository chobukiri/chobukiri.github.io, GitHub Pages).

Streamlit can't set a page's preview tags, so a link to the site pasted in LinkedIn, WhatsApp or an e-mail shows
Streamlit's default. This small page carries the owner's own preview (title, text, picture) and sends people on
to the real site at once (link_page/index.html).

    python tools/build_link_page.py            # draws link_page/preview.png from link_page/card.html
    python tools/build_link_page.py --publish  # also pushes index.html and preview.png to the Pages repository

Needs Playwright (pip install playwright && python -m playwright install chromium). Publishing uses this PC's
normal git login and the repository's noreply e-mail; the Pages repository holds only these two files.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "link_page"
PAGES_REPO = "https://github.com/chobukiri/chobukiri.github.io.git"
PUBLISHED = ("index.html", "preview.png")


def draw() -> Path:
    from playwright.sync_api import sync_playwright

    out = PAGE / "preview.png"
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1200, "height": 630})
        page.goto((PAGE / "card.html").as_uri())
        page.wait_for_timeout(500)
        page.screenshot(path=str(out))
        browser.close()
    print(f"Drew {out.relative_to(ROOT)} (1200 x 630).")
    return out


def git(*args: str, cwd: Path) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def publish() -> None:
    email = git("config", "user.email", cwd=ROOT)  # the repo-only noreply address (GitHub refuses the Gmail)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "pages"
        subprocess.run(["git", "clone", "-q", PAGES_REPO, str(work)], check=True)
        for name in PUBLISHED:
            shutil.copy2(PAGE / name, work / name)
        (work / ".nojekyll").write_text("")  # serve the files as they are
        git("config", "user.email", email, cwd=work)
        git("add", *PUBLISHED, ".nojekyll", cwd=work)
        if not git("status", "--porcelain", cwd=work):
            print("The Pages repository is already up to date.")
            return
        git("commit", "-q", "-m", "Link preview page", cwd=work)
        git("push", "-q", "origin", "HEAD:main", cwd=work)  # Pages serves main (also from an empty repository)
    print("Published: https://chobukiri.github.io/ (GitHub needs a minute or two).")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--publish", action="store_true", help="push the page to the GitHub Pages repository")
    args = ap.parse_args()
    draw()
    if args.publish:
        publish()
    return 0


if __name__ == "__main__":
    sys.exit(main())
