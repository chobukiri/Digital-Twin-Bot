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
    message = await channel.send(twin_core.review_card_text(row), view=unknown_view(row))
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
                    await message.edit(content=twin_core.review_card_text(row), view=unknown_view(row))
                    await asyncio.to_thread(vocab.set_card, row["id"], message_id, row["seen_count"])
            except discord.HTTPException as exc:
                logger.warning("Could not update card for %r: %s", row.get("term"), type(exc).__name__)
            except Exception:
                logger.exception("Review sync failed for %r", row.get("term"))
        return len(rows)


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
