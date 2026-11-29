"""Set up and check the visitor desk (live cards per site visitor in #twin-review, sql/12).

    python tools/setup_visitor_desk.py           # check only: says what is missing
    python tools/setup_visitor_desk.py --apply   # also fills desk_config (function URL, channel)

Prints no keys or secrets. Checks, in order:
  1. sql/12 has been run (desk_config exists).
  2. desk_config points at the power-switch function and at #twin-review (--apply fills them in).
  3. The Twin Power bot's token works and can see #twin-review (else: the invite link to use).
  4. The deployed power-switch function has the desk code (it refuses a wrong desk secret with 403).
  5. The live chat view (sql/14): a channel named #twin-live that Twin Power can see; --apply
     stores its id in desk_config.live_channel_id.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from database import get_setting, supabase_admin  # noqa: E402

API = "https://discord.com/api/v10"
# View Channel, Send Messages, Read Message History, Create Public Threads, Send Messages in Threads
PERMISSIONS = 1024 + 2048 + 65536 + (1 << 35) + (1 << 38) + (1 << 34)  # ... + Manage Threads
LIVE_CHANNEL_NAME = "twin-live"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="fill desk_config (function URL and channel)")
    args = ap.parse_args()
    problems = 0

    if supabase_admin is None:
        print("FAIL  SUPABASE_URL / SUPABASE_SERVICE_KEY missing in .env")
        return 1
    url = (get_setting("SUPABASE_URL") or "").rstrip("/")
    channel = get_setting("TWIN_REVIEW_CHANNEL_ID") or get_setting("TWIN_CONSOLE_CHANNEL_ID")
    function_url = f"{url}/functions/v1/power-switch"

    # 1-2. sql/12 and desk_config
    try:
        row = supabase_admin.table("desk_config").select("function_url, channel_id").eq("id", 1).execute().data
    except Exception:
        print("FAIL  desk_config is missing: run sql/12_visitor_desk.sql in Supabase first.")
        return 1
    current = row[0] if row else {}
    if current.get("function_url") == function_url and current.get("channel_id") == channel:
        print("PASS  desk_config points at the power-switch function and #twin-review")
    elif args.apply:
        supabase_admin.table("desk_config").update(
            {"function_url": function_url, "channel_id": channel}).eq("id", 1).execute()
        print("DONE  desk_config filled in (function URL and #twin-review)")
    else:
        problems += 1
        print("TODO  desk_config isn't filled in yet: run this tool again with --apply")

    # 3. The Twin Power bot
    token, app_id = get_setting("POWER_BOT_TOKEN"), get_setting("POWER_APP_ID")
    if not token:
        print("FAIL  POWER_BOT_TOKEN missing in .env")
        return 1
    auth = {"Authorization": f"Bot {token}"}
    me = requests.get(f"{API}/users/@me", headers=auth, timeout=10)
    if me.status_code != 200:
        print(f"FAIL  the Twin Power token doesn't work (HTTP {me.status_code}): reset it in the Developer Portal")
        return 1
    print(f"PASS  the Twin Power token works ({me.json().get('username')})")
    seen = requests.get(f"{API}/channels/{channel}", headers=auth, timeout=10)
    if seen.status_code == 200:
        print("PASS  Twin Power can see #twin-review")
    else:
        problems += 1
        invite = (f"https://discord.com/oauth2/authorize?client_id={app_id}"
                  f"&scope=bot%20applications.commands&permissions={PERMISSIONS}")
        print(f"TODO  Twin Power can't see #twin-review yet (HTTP {seen.status_code}). Two steps:\n"
              f"      a) open this link and add Twin Power to your server (as a bot this time):\n"
              f"         {invite}\n"
              "      b) #twin-review > Edit Channel > Permissions > add Twin Power: View Channel,\n"
              "         Send Messages, Read Message History.")

    # 4. The deployed function
    try:
        probe = requests.post(function_url, headers={"x-desk-secret": "wrong"}, json={}, timeout=15)
        if probe.status_code == 403:
            print("PASS  the deployed power-switch function has the visitor desk code")
        else:
            problems += 1
            print(f"TODO  the deployed power-switch function is the old version (HTTP {probe.status_code}): "
                  "deploy the new index.ts and desk.ts, and add the POWER_BOT_TOKEN secret")
    except requests.RequestException as exc:
        problems += 1
        print(f"TODO  couldn't reach the power-switch function ({type(exc).__name__})")

    # 5. #twin-live (sql/14)
    try:
        live_row = supabase_admin.table("desk_config").select("live_channel_id").eq("id", 1).execute().data
        has_column = True
    except Exception:
        has_column = False
    if not has_column:
        problems += 1
        print("TODO  live chat view: run sql/14_live_chat.sql in Supabase")
    elif seen.status_code == 200:
        guild = seen.json().get("guild_id")
        channels = requests.get(f"{API}/guilds/{guild}/channels", headers=auth, timeout=10)
        live = [c for c in (channels.json() if channels.status_code == 200 else [])
                if c.get("name") == LIVE_CHANNEL_NAME and c.get("type") == 0]
        if not live:
            problems += 1
            print(f"TODO  create a private text channel named #{LIVE_CHANNEL_NAME} and add Twin Power to it\n"
                  "      (View Channel, Send Messages, Read Message History, Create Public Threads,\n"
                  "      Send Messages in Threads)")
        elif requests.get(f"{API}/channels/{live[0]['id']}", headers=auth, timeout=10).status_code != 200:
            problems += 1
            print(f"TODO  Twin Power can't see #{LIVE_CHANNEL_NAME}: add it in the channel's permissions")
        elif (live_row[0] if live_row else {}).get("live_channel_id") == live[0]["id"]:
            print(f"PASS  #{LIVE_CHANNEL_NAME} is set up for the live chat view")
            main = get_setting("DISCORD_BOT_TOKEN")
            mine = requests.get(f"{API}/channels/{live[0]['id']}", headers={"Authorization": f"Bot {main}"}, timeout=10)
            if mine.status_code == 200:
                print(f"PASS  the PC bot can see #{LIVE_CHANNEL_NAME} (typed replies in threads work)")
            else:
                problems += 1
                print(f"TODO  add the PC bot (Portfolio Assistance) to #{LIVE_CHANNEL_NAME} (View Channel,\n"
                      "      Read Message History, Add Reactions) so you can type replies in visitor threads;\n"
                      "      and give Twin Power **Manage Threads** there so Delete chat removes threads.")
        elif args.apply:
            supabase_admin.table("desk_config").update({"live_channel_id": live[0]["id"]}).eq("id", 1).execute()
            print(f"DONE  #{LIVE_CHANNEL_NAME} stored for the live chat view")
        else:
            problems += 1
            print(f"TODO  #{LIVE_CHANNEL_NAME} found: run this tool again with --apply to use it")

    print("\nAll set." if not problems else f"\n{problems} step(s) left.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
