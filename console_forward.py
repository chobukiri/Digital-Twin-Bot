"""Forwarded visitor questions (PLAN.md step 8, M2.3): from the site's outbox to #twin-review.

Every 45 seconds (the review loop) new rows in `visitor_questions` become cards. A card is a
"teach the answer" prompt: Answer (owner only) / Answer (public) / Ignore, handled by the existing
`tw:ans:` buttons, and auto-ignored after 48 hours like every other card. The same question asked
again (same words) bumps "asked N×" on its open card and restarts its 48 hours instead of adding a card.

Visitor text is untrusted (M2.2): shown in an inert code block and sent with no mentions allowed.
"""
import asyncio
import logging

import discord

import proposals_store
import review_board
import twin_core
import visitor_questions

import console_state as state
import console_chat

logger = logging.getLogger(__name__)

MAX_OPEN_CARDS = 20  # more waiting questions stay queued until the owner clears some (flood guard)
NO_PINGS = discord.AllowedMentions.none()
_lock = asyncio.Lock()


def _open_visitor_offers() -> dict[str, dict]:
    rows = proposals_store.list_pending(limit=500)
    return {r["payload"].get("key"): r for r in rows
            if r["kind"] == "answer" and (r.get("payload") or {}).get("visitor")}


async def _bump(client, row: dict) -> None:
    payload = dict(row["payload"])
    payload["seen"] = int(payload.get("seen") or 1) + 1
    if await asyncio.to_thread(proposals_store.extend, row["id"], payload) is None:
        return  # resolved meanwhile
    row["payload"] = payload
    if payload.get("channel_id") and payload.get("message_id"):
        message = await review_board.fetch_message(client, int(payload["channel_id"]), int(payload["message_id"]))
        if message is not None:
            try:
                await message.edit(content=twin_core.visitor_card_text(payload), allowed_mentions=NO_PINGS)
            except discord.HTTPException as exc:
                logger.warning("Could not update a visitor card: %s", type(exc).__name__)


async def _post(channel, question: str, kind: str | None) -> dict:
    proposal = await asyncio.to_thread(twin_core.new_visitor_offer, question, kind)
    try:
        sent = await channel.send(twin_core.visitor_card_text(proposal["payload"]),
                                  view=console_chat.answer_view(proposal["id"]), allowed_mentions=NO_PINGS)
    except Exception:
        await asyncio.to_thread(proposals_store.claim, proposal["id"], "cancelled")  # retried next round
        raise
    await asyncio.to_thread(proposals_store.set_message, proposal["id"], channel.id, sent.id)
    proposal["payload"].update(channel_id=str(channel.id), message_id=str(sent.id))
    return proposal


async def forward_new(client, channel_id: int | None) -> int:
    """Turn new visitor questions into cards. Returns how many rows were handled."""
    if channel_id is None:
        return 0
    async with _lock:
        rows = await asyncio.to_thread(visitor_questions.list_new, 25)
        if not rows:
            return 0
        channel = await review_board._get_channel(client, channel_id)
        if channel is None:
            return 0
        open_offers = await asyncio.to_thread(_open_visitor_offers)
        handled = 0
        for row in rows:
            try:
                key = twin_core.visitor_question_key(row.get("question") or "")
                if not key:
                    await asyncio.to_thread(visitor_questions.mark, row["id"], "skipped")
                elif key in open_offers:
                    await _bump(client, open_offers[key])
                    await asyncio.to_thread(visitor_questions.mark, row["id"], "merged", open_offers[key]["id"])
                elif len(open_offers) >= MAX_OPEN_CARDS:
                    break  # stays 'new' until there is room
                else:
                    proposal = await _post(channel, row["question"], row.get("kind"))
                    open_offers[key] = proposal
                    await asyncio.to_thread(visitor_questions.mark, row["id"], "forwarded", proposal["id"])
                handled += 1
            except Exception:
                logger.exception("Forwarding visitor question %s failed", row.get("id"))
                break  # keep the order; try again next round
        return handled
