# review_board.py
"""The #twin-review inbox (PLAN.md section E2).

Keeps one Discord card per pending unknown phrase:
  * posts a card automatically for new phrases (with one model suggestion),
  * edits the "seen N×" count when a phrase comes up again,
  * deletes the card when the owner resolves it.

The card buttons are handled by on_interaction in main_bot.py (custom_ids start
with "tw:unk:"), so cards keep working after a bot restart.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

import discord

import facts_store
import proposals_store
import twin_core
import vocab

logger = logging.getLogger(__name__)

CID = "tw"
_lock = asyncio.Lock()


def unknown_view(row: dict[str, Any]) -> discord.ui.View:
    """Buttons for a review card. 'Accept' only exists when there is a suggestion."""
    term_id = row["id"]
    view = discord.ui.View(timeout=None)
    if row.get("suggestion"):
        view.add_item(discord.ui.Button(
            label="Accept suggestion", style=discord.ButtonStyle.success,
            custom_id=f"{CID}:unk:accept:{term_id}"))
    view.add_item(discord.ui.Button(
        label="Write my own", style=discord.ButtonStyle.primary,
        custom_id=f"{CID}:unk:write:{term_id}"))
    view.add_item(discord.ui.Button(
        label="Ignore", style=discord.ButtonStyle.secondary,
        custom_id=f"{CID}:unk:ignore:{term_id}"))
    view.add_item(discord.ui.Select(
        placeholder="Or map it to a topic…",
        custom_id=f"{CID}:unk:map:{term_id}",
        options=[discord.SelectOption(label=t, value=t) for t in facts_store.TOPICS],
    ))
    return view


async def _get_channel(client: discord.Client, channel_id: int):
    channel = client.get_channel(channel_id)
    if channel is None:
        try:
            channel = await client.fetch_channel(channel_id)
        except discord.HTTPException as exc:
            logger.warning("Review channel %s is not reachable: %s", channel_id, type(exc).__name__)
            return None
    return channel


async def _ensure_suggestion(row: dict[str, Any]) -> None:
    """One model call per new phrase, never repeated (NULL = not tried, '' = tried)."""
    if row.get("suggestion") is not None:
        return
    try:
        suggestion = await asyncio.to_thread(
            twin_core.suggest_for_unknown, row["term"], row.get("example_question") or ""
        )
    except Exception:
        logger.exception("Suggestion failed for %r", row["term"])
        suggestion = None
    row["suggestion"] = suggestion or ""
    await asyncio.to_thread(vocab.set_suggestion, row["id"], row["suggestion"])


async def _post_card(channel, row: dict[str, Any]) -> None:
    text = await asyncio.to_thread(twin_core.review_card_text, row)  # reads vocabulary (audit B11)
    # A card can quote a visitor's question: nothing in it may ping anyone (M2.2).
    message = await channel.send(text, view=unknown_view(row), allowed_mentions=discord.AllowedMentions.none())
    await asyncio.to_thread(vocab.set_card, row["id"], str(message.id), row["seen_count"])


async def sync(client: discord.Client, channel_id: int | None, verify: bool = False) -> int:
    """Bring the channel in line with the database. Returns how many phrases are pending.

    verify=True also checks that every card still exists (re-posts deleted ones).
    """
    if channel_id is None:
        return 0
    async with _lock:
        rows = await asyncio.to_thread(vocab.list_pending_unknown, 25)
        channel = await _get_channel(client, channel_id)
        if channel is None:
            return len(rows)
        for row in rows:
            try:
                await _ensure_suggestion(row)
                message_id = row.get("review_message_id")
                if not message_id:
                    await _post_card(channel, row)
                    continue
                needs_edit = row.get("posted_seen_count") != row["seen_count"]
                if not (needs_edit or verify):
                    continue
                try:
                    message = await channel.fetch_message(int(message_id))
                except discord.NotFound:
                    await _post_card(channel, row)  # the card was deleted by hand
                    continue
                if needs_edit:
                    text = await asyncio.to_thread(twin_core.review_card_text, row)
                    await message.edit(content=text, view=unknown_view(row),
                                       allowed_mentions=discord.AllowedMentions.none())
                    await asyncio.to_thread(vocab.set_card, row["id"], message_id, row["seen_count"])
            except discord.HTTPException as exc:
                logger.warning("Could not update card for %r: %s", row.get("term"), type(exc).__name__)
            except Exception:
                logger.exception("Review sync failed for %r", row.get("term"))
        return len(rows)


async def fetch_message(client: discord.Client, channel_id: int, message_id: int):
    """A message by id, or None if it is gone or unreachable."""
    channel = await _get_channel(client, channel_id)
    if channel is None:
        return None
    try:
        return await channel.fetch_message(message_id)
    except discord.HTTPException:
        return None


async def replace_message(client: discord.Client, channel_id: int, message_id: int,
                          content: str, view: discord.ui.View | None) -> None:
    """Rewrite a message and its buttons. Missing messages are fine."""
    message = await fetch_message(client, channel_id, message_id)
    if message is None:
        return
    try:
        await message.edit(content=content[:2000], view=view)
    except discord.HTTPException as exc:
        logger.warning("Could not update message: %s", type(exc).__name__)


async def delete_card(client: discord.Client, channel_id: int | None, row: dict[str, Any]) -> None:
    """Remove a resolved card. Missing/forbidden messages are fine."""
    message_id = row.get("review_message_id")
    if not message_id or channel_id is None:
        return
    channel = await _get_channel(client, channel_id)
    if channel is None:
        return
    try:
        message = await channel.fetch_message(int(message_id))
        await message.delete()
    except (discord.NotFound, discord.Forbidden):
        pass
    except discord.HTTPException as exc:
        logger.warning("Could not delete card: %s", type(exc).__name__)


# ---------------------------------------------------------------------------
# Auto-ignore after 48 hours: the message stays, shows the note, and loses its buttons
# ---------------------------------------------------------------------------
_EXPIRED_NOTES = {
    "answer": "⌛ 48 hours passed with no answer, so this was auto-ignored.",
    "alias": "⌛ 48 hours passed with no decision, so this proposal was auto-ignored.",
    "fact": "⌛ 48 hours passed with no decision, so this proposal was auto-ignored.",
}
_EXPIRED_FRESH_NOTE = "⌛ Not answered, so nothing changed. I'll ask again another month."
_EXPIRED_WORD_NOTE = (
    "⌛ 48 hours passed with no decision, so this word was auto-ignored. "
    "If it comes up again, I'll ask again."
)


async def mark_message(client: discord.Client, channel_id: int, message_id: int, note: str) -> None:
    """Append a note to a message and remove its buttons. Missing messages are fine."""
    channel = await _get_channel(client, channel_id)
    if channel is None:
        return
    try:
        message = await channel.fetch_message(message_id)
        await message.edit(content=f"{message.content}\n\n{note}"[:2000], view=None)
    except (discord.NotFound, discord.Forbidden):
        pass
    except discord.HTTPException as exc:
        logger.warning("Could not mark message as expired: %s", type(exc).__name__)


async def expire_due(client: discord.Client, review_channel_id: int | None) -> int:
    """Auto-ignore everything that has waited 48 hours. Returns how many items expired."""
    expired = 0
    async with _lock:
        for row in await asyncio.to_thread(proposals_store.list_due):
            if not await asyncio.to_thread(proposals_store.claim, row["id"], "expired"):
                continue
            expired += 1
            info = row.get("payload") or {}
            if info.get("channel_id") and info.get("message_id"):
                await mark_message(
                    client, int(info["channel_id"]), int(info["message_id"]),
                    _EXPIRED_FRESH_NOTE if info.get("action") == "fresh"
                    else _EXPIRED_NOTES.get(row["kind"], _EXPIRED_NOTES["alias"]),
                )
        for row in await asyncio.to_thread(vocab.list_expired_unknown):
            if not await asyncio.to_thread(vocab.resolve_unknown, row["id"], "expired"):
                continue
            expired += 1
            if row.get("review_message_id") and review_channel_id:
                await mark_message(client, review_channel_id, int(row["review_message_id"]), _EXPIRED_WORD_NOTE)
    return expired
