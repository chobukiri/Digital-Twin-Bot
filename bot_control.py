# bot_control.py
"""The bot panel: sleep / restart / shut down from Discord (owner only). No Discord code here.

Typing the keyword "bot panel" (e.g. "open bot panel") opens the panel. Nothing else is typed:
sleep, restart and shut down only run when their BUTTON is pressed.

Sleep    - the bot stays online but ignores everything (it reacts with 😴) until the panel is
           opened again (typing "bot panel" wakes it) or Wake up is pressed.
Restart  - the bot closes and starts a fresh copy of itself (new console window).
Shutdown - the bot exits. Starting it again needs the PC (`python main_bot.py`).
"""
from __future__ import annotations

import re

PANEL = "panel"
KEYWORD = "bot panel"
MAX_WORDS = 8  # "open bot panel" counts; a long sentence that merely mentions it does not


def _normalize(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]+", "", (text or "").lower().replace("'", "")).split())


def parse(text: str) -> str | None:
    """'open bot panel' / 'Bot panel please' / '!panel' -> 'panel', anything else -> None."""
    if (text or "").strip().lower() == "!panel":
        return PANEL
    norm = _normalize(text)
    if f" {KEYWORD} " in f" {norm} " and len(norm.split()) <= MAX_WORDS:
        return PANEL
    return None


PANEL_AWAKE = "🟢 **Bot panel** · awake"
PANEL_ASLEEP = "😴 **Bot panel** · asleep (press Wake up, or type `open bot panel`)"
PANEL_CLOSED = "🔒 **Bot panel** · closed. Type `open bot panel` to open it again."
PANEL_CLOSED_ASLEEP = "🔒 **Bot panel** · closed. I'm still asleep. Type `open bot panel` to wake me."
MSG_WOKE = "☀️ I'm awake."
MSG_RESTART = "🔄 Restarting. A new window opens and I'll say when I'm back."
MSG_SHUTDOWN = ("🔌 Shutting down. To turn me on again, run `python main_bot.py` on your PC. "
                "Discord can't start me, because nothing is running to listen.")
MSG_ASK_SHUTDOWN = ("🔌 **Shut down completely?** You can only turn me back on from your PC. "
                    "If you just want a rest, use **Sleep** instead.")
