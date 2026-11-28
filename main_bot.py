import asyncio
import logging
import re
import socket
import sys
import discord
import requests

from database import get_setting, supabase_admin as supabase
import twin_memory

logger = logging.getLogger(__name__)

DISCORD_BOT_TOKEN = get_setting("DISCORD_BOT_TOKEN")
GITHUB_TOKEN = get_setting("GITHUB_TOKEN")
GITHUB_USERNAME = get_setting("GITHUB_USERNAME") or "chobukiri"


def _parse_id(name: str) -> int | None:
    raw = get_setting(name)
    if raw and raw.isdigit():
        return int(raw)
    return None


# Only this Discord user, speaking in this one channel, can use the bot.
OWNER_DISCORD_ID = _parse_id("OWNER_DISCORD_ID")
CONSOLE_CHANNEL_ID = _parse_id("TWIN_CONSOLE_CHANNEL_ID")


def _is_authorized(message: discord.Message) -> bool:
    """Fail closed: unset IDs mean nobody is authorized."""
    if OWNER_DISCORD_ID is None or CONSOLE_CHANNEL_ID is None:
        return False
    return message.author.id == OWNER_DISCORD_ID and message.channel.id == CONSOLE_CHANNEL_ID

VALID_REPO_RE = re.compile(r"^[A-Za-z0-9._-]+$")

# 1. Enable Intents (only enable presences/members if toggled ON in Discord Developer Portal)
intents = discord.Intents.default()
intents.message_content = True

client = discord.Client(intents=intents)


def _insert_row(table: str, payload: dict[str, str]) -> None:
    if supabase is None:
        raise RuntimeError("Supabase client is not configured.")
    supabase.table(table).insert(payload).execute()


def _fetch_latest_commit(repo_name: str) -> requests.Response:
    headers = {"Accept": "application/vnd.github+json"}
    if GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {GITHUB_TOKEN}"
    url = f"https://api.github.com/repos/{GITHUB_USERNAME}/{repo_name}/commits"
    return requests.get(url, headers=headers, params={"per_page": 1}, timeout=10)


@client.event
async def on_ready():
    print("✅ Digital Twin Bridge is ONLINE!")
    print(f"Logged in successfully as {client.user}")


@client.event
async def on_message(message):
    if message.author.bot:
        return

    if not _is_authorized(message):
        # Silently ignore everyone except the owner in the console channel.
        return

    content = message.content.strip()
    if not content.startswith("!"):
        return

    cmd, _, arg = content.partition(" ")
    arg = arg.strip()

    # 1. Status Command
    if cmd == "!status":
        db_state = "Supabase Connected" if supabase is not None else "Supabase Disconnected"
        await message.channel.send(f"🟢 System Online. {db_state}.")

    # 2. Log Command
    elif cmd == "!log":
        if not arg:
            await message.channel.send("⚠️ **Format Error.** Use: `!log <event or note>`")
            return
        try:
            await asyncio.to_thread(
                _insert_row,
                "analytics_log",
                {"event_type": "Discord Command", "topic_tag": arg},
            )
            await message.channel.send(f"💾 Logged to Analytics: `{arg}`")
        except Exception as exc:
            logger.exception("Failed to log analytics event")
            await message.channel.send(f"❌ Database error: {type(exc).__name__}")

    # 3. Journal Command
    elif cmd == "!journal":
        parts = [piece.strip() for piece in arg.split("|", 2)]
        if len(parts) != 3 or not all(parts):
            await message.channel.send("⚠️ **Format Error.** Use: `!journal Phase | Concept | Learnings`")
            return
        try:
            await asyncio.to_thread(
                _insert_row,
                "engineering_journal",
                {
                    "development_phase": parts[0],
                    "core_concept": parts[1],
                    "key_learnings": parts[2],
                },
            )
            await message.channel.send(f"📓 **Journal Entry Secured!**\n**Phase:** {parts[0]}")
        except Exception as exc:
            logger.exception("Failed to save journal entry")
            await message.channel.send(f"❌ Database error: {type(exc).__name__}")

    # 4. Vault Command
    elif cmd == "!vault":
        parts = [piece.strip() for piece in arg.split("|", 2)]
        if len(parts) != 3 or not all(parts):
            await message.channel.send("⚠️ **Format Error.** Use: `!vault Language | Code | Summary`")
            return
        try:
            await asyncio.to_thread(
                _insert_row,
                "code_vault",
                {
                    "language": parts[0],
                    "code_snippet": parts[1],
                    "ai_summary": parts[2],
                },
            )
            await message.channel.send(f"🔐 **Code secured in the Vault!**\n**Language:** {parts[0]}")
        except Exception as exc:
            logger.exception("Failed to save vault entry")
            await message.channel.send(f"❌ Database error: {type(exc).__name__}")

    # 5. Teach Digital Twin Command
    elif cmd == "!teach":
        if not arg:
            await message.channel.send(
                "⚠️ **Format Error.** Use `!teach <style note>` or `!teach <question> | <how I reply>`"
            )
            return
        try:
            if "|" in arg:
                q_part, a_part = [p.strip() for p in arg.split("|", 1)]
                if not q_part or not a_part:
                    await message.channel.send("⚠️ Use `!teach <question> | <how I reply>`")
                    return
                await asyncio.to_thread(twin_memory.add_reply_example, q_part, a_part, True)
                await message.channel.send(f"🧠 **Learned reply example!**\n**Prompt:** {q_part}")
            else:
                await asyncio.to_thread(twin_memory.add_style_trait, arg, True)
                await message.channel.send(f"🧠 **Learned reply style:** `{arg}`")
        except Exception as exc:
            logger.exception("Failed to save Twin training entry")
            await message.channel.send(f"❌ Training error: {type(exc).__name__}")

    # 6. GitHub Command
    elif cmd == "!github":
        if not arg or not VALID_REPO_RE.fullmatch(arg):
            await message.channel.send("⚠️ **Format Error.** Use: `!github <repo-name>`")
            return

        try:
            response = await asyncio.to_thread(_fetch_latest_commit, arg)

            if response.status_code == 200:
                commits = response.json()
                if not commits:
                    await message.channel.send(f"ℹ️ Repository `{arg}` has no commits yet.")
                    return

                latest_commit = commits[0]["commit"]["message"].splitlines()[0]
                commit_url = commits[0]["html_url"]

                await asyncio.to_thread(
                    _insert_row,
                    "code_vault",
                    {
                        "language": "GitHub Update",
                        "code_snippet": commit_url,
                        "ai_summary": f"Latest commit in {arg}: {latest_commit}",
                    },
                )

                await message.channel.send(
                    f"🐙 **GitHub Synced!** Logged latest commit for `{arg}` to the Vault."
                )
            else:
                await message.channel.send(
                    f"⚠️ **GitHub Error {response.status_code}:** Could not fetch commits for `{arg}`."
                )

        except Exception as exc:
            logger.exception("Failed to fetch GitHub commit")
            await message.channel.send(f"❌ Connection error: {type(exc).__name__}")


# Single-instance lock: holding a local port means "the bot is running".
# The OS releases the port when the process exits, even after a crash,
# so there is no stale lock file to clean up.
_INSTANCE_LOCK_PORT = 47831
_instance_lock: socket.socket | None = None


def _acquire_single_instance_lock() -> socket.socket | None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", _INSTANCE_LOCK_PORT))
        sock.listen(1)
        return sock
    except OSError:
        sock.close()
        return None


if __name__ == "__main__":
    _instance_lock = _acquire_single_instance_lock()
    if _instance_lock is None:
        print("The Discord bot is already running. Stop the other copy first, then start again.")
        sys.exit(1)

    if not DISCORD_BOT_TOKEN:
        raise RuntimeError("DISCORD_BOT_TOKEN is not set in .env.")
    if OWNER_DISCORD_ID is None or CONSOLE_CHANNEL_ID is None:
        raise RuntimeError(
            "OWNER_DISCORD_ID and TWIN_CONSOLE_CHANNEL_ID must be set in .env "
            "(numeric Discord IDs). The bot refuses to start without them."
        )
    client.run(DISCORD_BOT_TOKEN)
