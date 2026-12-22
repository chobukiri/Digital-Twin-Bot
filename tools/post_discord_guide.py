"""Post the quick guide (docs/discord_guide/message_1..4.md) in #commands, one message each,
and pin the first one. The bot posts it, so nothing has to be copied by hand. A guide the bot posted
before is updated in place, so there is never a second one.

    python tools/post_discord_guide.py            # shows what it would post (no changes)
    python tools/post_discord_guide.py --post     # posts (or updates) the messages and pins the first

Uses the main bot's token from .env (never printed). The bot must be able to see #commands and
send messages there (and Manage Messages to pin). Each message is checked against Discord's
2,000-character limit first.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from database import get_setting  # noqa: E402

API = "https://discord.com/api/v10"
GUIDE = ROOT / "docs" / "discord_guide"
CHANNEL_NAME = "commands"


def messages() -> list[str]:
    files = sorted(GUIDE.glob("message_*.md"))
    texts = [f.read_text(encoding="utf-8").strip() for f in files]
    for f, t in zip(files, texts):
        if len(t) > 2000:
            raise SystemExit(f"{f.name} is {len(t)} characters; Discord allows 2,000.")
    return texts


def headings(texts: list[str]) -> list[str]:
    return [t.splitlines()[0] for t in texts]


def existing(recent: list[dict], bot_id: str, texts: list[str]) -> list[str | None]:
    """Ids of the bot's own guide, by each message's first line.

    Every part found: all their ids (updated in place). The first parts found and only new parts at the end
    missing: their ids, then None for each new part (posted after them, so the order stays). Anything else
    (nothing found, or a gap): [] and the whole guide is posted anew."""
    found = [next((m["id"] for m in recent if m["author"]["id"] == bot_id
                   and ((m.get("content") or "").splitlines() or [""])[0] == heading), None)
             for heading in headings(texts)]
    lead = next((i for i, mid in enumerate(found) if mid is None), len(found))  # parts found from the start
    if lead == 0 or any(found[lead:]):
        return []
    return found


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--post", action="store_true", help="post the messages (otherwise only show them)")
    args = ap.parse_args()
    texts = messages()
    token, console = get_setting("DISCORD_BOT_TOKEN"), get_setting("TWIN_CONSOLE_CHANNEL_ID")
    auth = {"Authorization": f"Bot {token}"}
    guild = requests.get(f"{API}/channels/{console}", headers=auth, timeout=10).json().get("guild_id")
    channels = requests.get(f"{API}/guilds/{guild}/channels", headers=auth, timeout=10).json()
    target = next((c for c in channels if c.get("name") == CHANNEL_NAME and c.get("type") == 0), None)
    if target is None:
        print(f"No text channel named #{CHANNEL_NAME} found (or the bot can't see it).")
        return 1
    for i, t in enumerate(texts, 1):
        print(f"message {i}: {len(t)} characters")
    if not args.post:
        print(f"Would post {len(texts)} message(s) in #{CHANNEL_NAME} and pin the first. Run with --post.")
        return 0
    url = f"{API}/channels/{target['id']}/messages"
    me = requests.get(f"{API}/users/@me", headers=auth, timeout=10).json().get("id")
    recent = requests.get(url, headers=auth, params={"limit": 100}, timeout=10)
    if recent.status_code >= 300:
        print(f"Couldn't read #{CHANNEL_NAME} (HTTP {recent.status_code}), so nothing was posted.")
        return 1
    ids = existing(recent.json(), me, texts) or [None] * len(texts)
    first = ids[0]
    for n, (mid, t) in enumerate(zip(ids, texts), 1):
        if mid and next((m.get("content") for m in recent.json() if m["id"] == mid), None) == t:
            continue  # already up to date: no call, so Discord's edit limit isn't spent on it
        body = {"content": t, "allowed_mentions": {"parse": []}}
        for _attempt in range(4):  # Discord's rate limit (HTTP 429): wait as long as it says, then try again
            r = (requests.patch(f"{url}/{mid}", headers=auth, timeout=10, json=body) if mid
                 else requests.post(url, headers=auth, timeout=10, json=body))
            if r.status_code != 429:
                break
            wait = float(r.json().get("retry_after", 5))
            print(f"message {n}: Discord asks to wait {wait:.0f} s (rate limit).")
            if wait > 120:
                break
            time.sleep(wait + 0.5)
        if r.status_code == 429:
            print(f"Discord's rate limit stopped message {n}; try again later.")
            return 1
        if r.status_code >= 300:
            print(f"Posting failed (HTTP {r.status_code}): does the bot have Send Messages in #{CHANNEL_NAME}?")
            return 1
        first = first or r.json()["id"]
    pin = requests.put(f"{API}/channels/{target['id']}/pins/{first}", headers=auth, timeout=10)
    current = {m["id"]: m.get("content") for m in recent.json()}
    same = sum(1 for mid, t in zip(ids, texts) if mid and current.get(mid) == t)
    updated, new = sum(1 for m in ids if m) - same, sum(1 for m in ids if not m)
    if same:
        print(f"{same} message(s) already up to date (left as they are).")
    print(f"Updated {updated}, posted {new} new." + (" Pinned the first message." if pin.status_code < 300
          else f" Couldn't pin it (HTTP {pin.status_code}): pin it by hand, or give the bot Manage Messages."))
    return 0


if __name__ == "__main__":
    sys.exit(main())
