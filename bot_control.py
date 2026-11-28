# bot_control.py
"""The bot panel and power messages (owner only). No Discord code here.

Typed keywords (the whole message must be short, so a sentence that merely mentions them is chat):
    "bot panel"  opens the panel (and wakes a sleeping or turned-off bot)
    "start bot"  turns a sleeping or turned-off bot on
Everything else runs only when its BUTTON is pressed.

Sleep        - online but idle; ignores everything (reacts with 😴).
Turn off     - looks offline and ignores everything silently, but still listens for "start bot",
               "bot panel" and /bot start, so it can be turned on from a phone.
Quit         - the program stops. Only the PC can start it again (start_bot.bat).
Restart      - a fresh copy of the program, in the background (no window).
"""
from __future__ import annotations

import re

PANEL = "panel"
START = "start"
KEYWORD = "bot panel"
START_KEYWORD = "start bot"
MAX_WORDS = 8


def _normalize(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]+", "", (text or "").lower().replace("'", "")).split())


def parse(text: str) -> str | None:
    """'start bot' -> 'start', 'bot panel' / '!panel' -> 'panel', anything else -> None."""
    if (text or "").strip().lower() == "!panel":
        return PANEL
    norm = _normalize(text)
    if len(norm.split()) > MAX_WORDS:
        return None
    padded = f" {norm} "
    if f" {START_KEYWORD} " in padded:
        return START
    if f" {KEYWORD} " in padded:
        return PANEL
    return None


def _when(unix: float | None) -> str:
    """A Discord timestamp: shown in the reader's own time zone."""
    return f"<t:{int(unix)}:f>" if unix else "an unknown time"


PANEL_ON = "🟢 **Bot panel** · on"
PANEL_ASLEEP = "😴 **Bot panel** · asleep (press Wake up, or type `bot panel`)"
PANEL_CLOSED = "🔒 **Bot panel** · closed. Type `bot panel` to open it again."
PANEL_CLOSED_ASLEEP = "🔒 **Bot panel** · closed. I'm still asleep. Type `bot panel` to wake me."

MSG_ON = "🟢 **Bot is on.**"
MSG_WOKE = "☀️ Bot is awake."
MSG_ALREADY_ON = "🟢 The bot is already on."
MSG_RESTART = "🔄 Restarting in the background. I'll say **Bot is on** when I'm back."
MSG_ASK_OFF = (
    "🔴 **Turn the bot off?**\n"
    "• **Turn off**: I look offline and ignore everything, but you can turn me back on from anywhere: "
    "type `start bot` here, or use `/bot start`.\n"
    "• **Quit completely**: the program stops, and only the PC can start it again."
)
MSG_OFF = "🔴 **Bot is off.** Type `start bot` (or use `/bot start`) to turn it on."
MSG_QUIT = "🔌 **Bot quit.** Only the PC can start it again (double-click `start_bot.bat`)."
MSG_PC_SLEEP = "💤 **The PC is going to sleep, so the bot turned off.** Start it on the PC when you're back."
MSG_PC_SHUTDOWN = "🔌 **The PC is shutting down, so the bot turned off.** Start it on the PC when you're back."
MSG_ASLEEP_REFUSE = "😴 I'm asleep. Press **Wake up** (or type `bot panel`) first."
MSG_OFF_REFUSE = "🔴 I'm turned off. Type `start bot` (or `bot panel`) first."


def msg_was_asleep(since: float | None) -> str:
    return (f"💤 **The PC was asleep** (since about {_when(since)}), so the bot turned itself off. "
            "Start it on the PC when you're back.")


def msg_unexpected(last_seen: float | None) -> str:
    return (f"⚠️ **Last time the bot stopped without warning** (last seen {_when(last_seen)}). "
            "The PC may have crashed or lost power, or the program was closed.")
