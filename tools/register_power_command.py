"""Register the `/bot start`, `/bot status` and `/bot site` commands for the "Twin Power" Discord app.

One-time setup (see PLAN.md, "Bot panel"). Run from the project folder:
    python tools/register_power_command.py

Needs in .env:
    POWER_APP_ID       the Twin Power application's ID      (Developer Portal > General Information)
    POWER_BOT_TOKEN    the Twin Power application's token   (Developer Portal > Bot > Reset Token)
    DISCORD_BOT_TOKEN, TWIN_CONSOLE_CHANNEL_ID, SUPABASE_URL   (already there; used to find the server)

The command is registered for your server only (it appears immediately) and is hidden from
members without the Administrator permission. The edge function also checks it is you.
"""
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from database import get_setting  # noqa: E402

API = "https://discord.com/api/v10"

COMMAND = {
    "name": "bot",
    "description": "Turn the Digital Twin bot on, or check whether the PC and bot are running",
    "default_member_permissions": "8",  # Administrator only (the server owner always qualifies)
    "options": [
        {"type": 1, "name": "start", "description": "Turn the bot on (works when the PC is on)"},
        {"type": 1, "name": "status", "description": "Is the PC on, and is the bot on, asleep or off?"},
        {"type": 1, "name": "site", "description": "The website chat: usage today and this month, and its mode",
         "options": [{"type": 3, "name": "mode", "description": "Switch the chat's mode (leave empty to just look)",
                      "required": False, "choices": [
                          {"name": "normal (AI answers)", "value": "normal"},
                          {"name": "low usage (no AI: your notes, messages reach you)", "value": "low"},
                          {"name": "off (a notice; visitors can still leave a message)", "value": "off"}]}]},
    ],
}


def main() -> int:
    app_id = get_setting("POWER_APP_ID")
    token = get_setting("POWER_BOT_TOKEN")
    main_token = get_setting("DISCORD_BOT_TOKEN")
    channel_id = get_setting("TWIN_CONSOLE_CHANNEL_ID")
    missing = [n for n, v in (("POWER_APP_ID", app_id), ("POWER_BOT_TOKEN", token),
                              ("DISCORD_BOT_TOKEN", main_token), ("TWIN_CONSOLE_CHANNEL_ID", channel_id)) if not v]
    if missing:
        print(f"Missing in .env: {', '.join(missing)}")
        return 1

    resp = requests.get(f"{API}/channels/{channel_id}", headers={"Authorization": f"Bot {main_token}"}, timeout=10)
    if resp.status_code != 200:
        print(f"Could not look up the console channel (HTTP {resp.status_code}).")
        return 1
    guild_id = resp.json()["guild_id"]

    resp = requests.put(
        f"{API}/applications/{app_id}/guilds/{guild_id}/commands",
        headers={"Authorization": f"Bot {token}", "Content-Type": "application/json"},
        json=[COMMAND], timeout=10,
    )
    if resp.status_code not in (200, 201):
        print(f"Registering failed (HTTP {resp.status_code}): {resp.text[:300]}")
        print("Is the Twin Power app added to your server with the 'applications.commands' scope?")
        return 1
    print("✅ Registered /bot start, /bot status and /bot site for your server.")
    url = (get_setting("SUPABASE_URL") or "https://<your-project>.supabase.co").rstrip("/")
    print(f"Interactions Endpoint URL for the Twin Power app: {url}/functions/v1/power-switch")
    return 0


if __name__ == "__main__":
    sys.exit(main())
