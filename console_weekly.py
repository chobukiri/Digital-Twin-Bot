"""The weekly report (M3.5): on Mondays (or the first start after) in #twin-review, and `!report` at any time.

One message, then a "teach the answer" card for each open gap (at most 5), with the existing buttons.
`!report` shows the last 7 days in the console and posts no cards, so it can be used to look only.
Nothing is sent to visitors and no fact is saved here.
"""
import asyncio
import logging
import time

import discord

import background
import proposals_store
import twin_core
import weekly_report

import console_chat
import console_state as state

logger = logging.getLogger(__name__)

NO_PINGS = discord.AllowedMentions.none()
RETRY_SEC = 60 * 60
CHECK_SEC = 10 * 60       # how often the loop looks whether a new week has started

busy = False
_next_try = 0.0
_task: asyncio.Task | None = None


async def _review_channel():
    return state.client.get_channel(state.REVIEW_CHANNEL_ID) or await state.client.fetch_channel(state.REVIEW_CHANNEL_ID)


async def _post_card(channel, gap: weekly_report.Gap) -> None:
    proposal = await asyncio.to_thread(weekly_report.gap_offer, gap)
    try:
        sent = await channel.send(twin_core.visitor_card_text(proposal["payload"]),
                                  view=console_chat.answer_view(proposal["id"]), allowed_mentions=NO_PINGS)
    except Exception:
        # No card, so nobody could decide it. "expired": the owner did not press Ignore.
        await asyncio.to_thread(proposals_store.claim, proposal["id"], "expired")
        raise
    await asyncio.to_thread(proposals_store.set_message, proposal["id"], channel.id, sent.id)


async def weekly() -> bool:
    """Post last week's report if it is due. True if it was posted."""
    global _next_try, busy
    if busy or time.time() < _next_try:
        return False
    _next_try = time.time() + RETRY_SEC
    if not await asyncio.to_thread(weekly_report.due):
        _next_try = time.time() + CHECK_SEC
        return False
    if busy:
        return False
    busy = True
    try:
        report = await asyncio.to_thread(weekly_report.collect, weekly_report.last_week())
        channel = await _review_channel()
        guild = getattr(channel, "guild", None)
        await channel.send(weekly_report.text(report, guild.id if guild else None), allowed_mentions=NO_PINGS)
        # Marked before the cards: a crash then loses a card at worst, and never repeats the report every hour.
        await asyncio.to_thread(background.mark_done, weekly_report.JOB)
        _next_try = time.time() + CHECK_SEC
        for gap in report.to_post:
            await _post_card(channel, gap)
        return True
    finally:
        busy = False


async def command(channel) -> None:
    """`!report`: the last 7 days, without cards."""
    global busy
    if busy:
        await channel.send("⏳ A report is already being made.")
        return
    busy = True
    try:
        report = await asyncio.to_thread(weekly_report.collect, weekly_report.last_days(7))
        guild = getattr(channel, "guild", None)
        out = weekly_report.text(report, guild.id if guild else None)
        out = out.replace("📊 **Weekly report**", "📊 **The last 7 days**", 1).replace("· card below", "· no card open")
        await channel.send(out, allowed_mentions=NO_PINGS)
    except Exception as exc:
        logger.exception("!report failed")
        await channel.send(f"❌ Couldn't make the report ({type(exc).__name__}). Is the database reachable, and has sql/24 been run?")
    finally:
        busy = False


async def _weekly_safely() -> None:
    try:
        await weekly()
    except Exception as exc:  # sql/24 not run, database or Discord down
        logger.warning("Weekly report failed (%s). Trying again in an hour.", type(exc).__name__)


def tick() -> None:
    """Called by the review loop. Runs beside it, so it never delays the cards."""
    global _task
    if _task is None or _task.done():
        _task = asyncio.create_task(_weekly_safely())
