"""Typing a reply straight into a visitor's #twin-live thread (sql/16). PC bot only.

The owner types in the visitor's thread; the PC bot (which can read messages, unlike the Twin Power
edge function) stores it as Gui's reply: it takes the chat over like Reply…, reaches the visitor's
page within seconds, and isn't repeated in the thread. The Reply… button on the header still works
from anywhere, PC on or off.
"""
import asyncio
import logging
import time

import discord

import console_state as state
from database import supabase_admin

logger = logging.getLogger(__name__)

_CACHE_SEC = 60
_live_channel: dict = {"id": None, "at": 0.0}
REACTIONS = {"ok": "✅", "expired": "⌛", "no chat": "❓", "bad": "❓"}


def live_channel_id() -> int | None:
    """#twin-live's id from desk_config (cached for a minute)."""
    if time.monotonic() - _live_channel["at"] < _CACHE_SEC:
        return _live_channel["id"]
    value = None
    if supabase_admin is not None:
        try:
            rows = supabase_admin.table("desk_config").select("live_channel_id").eq("id", 1).execute().data
            value = int(rows[0]["live_channel_id"]) if rows and rows[0].get("live_channel_id") else None
        except Exception as exc:
            logger.warning("Could not read #twin-live's id: %s", type(exc).__name__)
            value = _live_channel["id"]
    _live_channel.update(id=value, at=time.monotonic())
    return value


def send_typed(thread_id: int, text: str, message_id: int) -> str:
    """ok | expired | no chat | bad."""
    if supabase_admin is None:
        return "bad"
    data = supabase_admin.rpc("live_owner_typed", {"p_thread": str(thread_id), "p_text": text,
                                                  "p_message": str(message_id)}).execute().data
    return str(data[0] if isinstance(data, list) else data)


async def handle_thread_message(message: discord.Message) -> bool:
    """True if this was the owner writing in a #twin-live visitor thread (then it is handled here)."""
    channel = message.channel
    parent = getattr(channel, "parent_id", None)
    if parent is None or state.OWNER_DISCORD_ID is None or message.author.id != state.OWNER_DISCORD_ID:
        return False
    live = await asyncio.to_thread(live_channel_id)
    if live is None or parent != live:
        return False
    text = (message.content or "").strip()
    if not text:
        return True
    try:
        result = await asyncio.to_thread(send_typed, channel.id, text, message.id)
    except Exception:
        logger.exception("Sending a typed reply failed")
        result = "bad"
    try:
        await message.add_reaction(REACTIONS.get(result, "❓"))
        if result == "expired":
            await channel.send("⌛ That day is over, so the visitor can't get this.",
                               allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException:
        pass
    return True
