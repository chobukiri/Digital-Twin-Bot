"""Shared state and settings of the Discord console. Every console_* module reads and writes
the bot's state here (state.mode, state.interview, ...), so there is one copy of each value.
"""
import asyncio
import time

import discord

from database import get_setting


DISCORD_BOT_TOKEN = get_setting("DISCORD_BOT_TOKEN")
GITHUB_TOKEN = get_setting("GITHUB_TOKEN")
GITHUB_USERNAME = get_setting("GITHUB_USERNAME") or "chobukiri"


def parse_id(name: str) -> int | None:
    raw = get_setting(name)
    if raw and raw.isdigit():
        return int(raw)
    return None


# Only this Discord user, speaking in this one channel, can use the bot.
OWNER_DISCORD_ID = parse_id("OWNER_DISCORD_ID")
CONSOLE_CHANNEL_ID = parse_id("TWIN_CONSOLE_CHANNEL_ID")

# 1. Enable Intents (only enable presences/members if toggled ON in Discord Developer Portal)
intents = discord.Intents.default()
intents.message_content = True
# The site shows visitors whether the owner is online (M2.4 follow-up). Reading presence needs the
# privileged "Presence Intent" and "Server Members Intent" switched on for the bot in the Discord
# Developer Portal FIRST; otherwise Discord refuses the login. So it is off unless .env says
# OWNER_PRESENCE=1.
TRACK_PRESENCE = (get_setting("OWNER_PRESENCE") or "").strip() == "1"
if TRACK_PRESENCE:
    intents.presences = True
    intents.members = True

# No @everyone / @here or role pings from anything the bot posts, whatever text ends up in it
# (M2.2: visitor text). Owner pings still work: they are user mentions (console_power).
NO_MASS_PINGS = discord.AllowedMentions(everyone=False, roles=False, users=True, replied_user=True)
client = discord.Client(intents=intents, allowed_mentions=NO_MASS_PINGS)


# ---------------------------------------------------------------------------
# Digital Twin commands and buttons (PLAN.md step 3; sections A, D, E, E2, F)
# ---------------------------------------------------------------------------
CID = "tw"  # custom_id prefix for every Digital Twin button / menu / form

# Review cards live here (falls back to the console channel if not set).
REVIEW_CHANNEL_ID = parse_id("TWIN_REVIEW_CHANNEL_ID") or CONSOLE_CHANNEL_ID
ALLOWED_CHANNELS = {c for c in (CONSOLE_CHANNEL_ID, REVIEW_CHANNEL_ID) if c is not None}
REVIEW_POLL_SEC = 45
review_task: asyncio.Task | None = None


SOLO_SERVER_MEMBERS = 2  # (older check) the owner and this bot; see console_power.people_in


# ---------------------------------------------------------------------------
# Power (bot_control.py): on / sleep / off, quit, restart, notifications, crash + PC sleep detection
# ---------------------------------------------------------------------------
mode = "on"                 # on | sleep | off.  ("quit" means the program exits.)
restart_requested = False
announced = False
stopping = False
exit_task: asyncio.Task | None = None
status_task: asyncio.Task | None = None
main_loop: asyncio.AbstractEventLoop | None = None
started_at = time.time()
STATUS_EVERY_SEC = 15       # heartbeat to Supabase (for /bot) and the local crash marker
SLEEP_GAP_SEC = 90          # the clock jumped this much more than expected: the PC was asleep
DB_TIMEOUT_SEC = 10         # give up on one status write rather than wait for the client's 120 s
DB_FAILS_BEFORE_NOTICE = 3  # about 45 seconds of failed status writes
db_failures = 0
db_down_since: float | None = None
db_notified = False


# --- Chat memory: follow-up questions ("what about dessert?") need the last few turns -------
chat_lock = asyncio.Lock()  # replies stay in order even if messages arrive quickly
chat_history: list[dict[str, str]] = []
CHAT_IDLE_SEC = 30 * 60  # a chat idle for 30 minutes starts fresh
chat_last_used = 0.0


# --- Interview mode (step 6) ---------------------------------------------------------------
# The bot asks, the owner answers. Answers are held in memory (nothing is stored). When the round
# ends they go to a REVIEW: each answer gets Owner only / Public / Don't save, then Confirm saves.
# Stop interview discards this round's answers (with a confirm); Done keeps them for the review.
interview = None  # the running interview.Session, or None
confirming: set[int] = set()  # interview reviews whose Confirm is running right now


card_text: dict[int, str] = {}  # proposal id -> the fact text its card shows (for Edit text, B12)
