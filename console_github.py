"""Learn from GitHub (M3.4): the daily reading and `!github`. Posts the usual fact cards in #twin-review.

Nothing here saves a fact. A repository is marked as read only after all its cards are posted, so a crash
or a full day loses nothing: it is read again next time, and what already has a card is skipped.
"""
import asyncio
import logging
import time

import discord

import background
import github_learn
import limits_store
import proposals_store
import twin_write

import console_cards
import console_state as state

logger = logging.getLogger(__name__)

NO_PINGS = discord.AllowedMentions.none()
RETRY_SEC = 60 * 60       # after a failed daily reading
NOT_READY = "⚠️ Learning from GitHub isn't set up yet: run `sql/24_github_learning.sql` in Supabase first."
FULL = f"today's {github_learn.MAX_A_DAY} cards are used up; the rest comes from tomorrow"
FULL_OPEN = f"{github_learn.MAX_A_DAY} cards are still open; decide them first, the rest comes another day"
WHY = {"model": "the model didn't give a usable answer", **background.CALLS_TEXT}

busy = False              # one reading at a time (everything runs on one event loop)
_next_try = 0.0
_day_done: str | None = None
_task: asyncio.Task | None = None


async def _post(channel, payload: dict) -> None:
    proposal = await asyncio.to_thread(twin_write.create_proposal, payload)
    try:
        await console_cards.show_fact_card(channel, proposal, allowed_mentions=NO_PINGS)
    except Exception:
        # No card, so nobody could decide it. "expired", not "cancelled": the owner did not refuse it.
        await asyncio.to_thread(proposals_store.claim, proposal["id"], "expired")
        raise


async def _review_channel():
    return state.client.get_channel(state.REVIEW_CHANNEL_ID) or await state.client.fetch_channel(state.REVIEW_CHANNEL_ID)


async def read_all() -> tuple[int, list[str], str]:
    """One reading: (cards posted, repositories read, why it stopped early or '')."""
    global busy
    busy = True
    try:
        channel = await _review_channel()
        posted, read = 0, []
        for repo in await asyncio.to_thread(github_learn.list_repos):
            if state.mode != "on":
                return posted, read, "the bot was put to sleep or turned off"
            snap = await asyncio.to_thread(github_learn.snapshot, repo)
            if snap is None:
                continue
            left, waiting = await asyncio.to_thread(github_learn.room)
            if left <= 0:  # "still open" only for older cards: five posted just now are not a backlog
                return posted, read, FULL_OPEN if waiting >= github_learn.MAX_A_DAY and not posted else FULL
            result = await asyncio.to_thread(github_learn.propose, snap)
            if result.status != "ok":
                return posted, read, WHY.get(result.status, result.status)
            for payload in result.payloads[:left]:
                await _post(channel, payload)
                posted += 1
            if len(result.payloads) > left:
                return posted, read, FULL
            await asyncio.to_thread(github_learn.mark_seen, snap)
            read.append(repo)
        return posted, read, ""
    finally:
        busy = False


def report(posted: int, read: list[str], why: str) -> str:
    where = f" in <#{state.REVIEW_CHANNEL_ID}>" if state.REVIEW_CHANNEL_ID else ""
    if posted:
        lines = [f"🐙 **GitHub:** {posted} fact{'s' if posted != 1 else ''} to decide{where}. "
                 "Nothing is saved until you press a button."]
    elif why:
        lines = ["🐙 **GitHub:** no new cards."]
    else:
        lines = ["🐙 **GitHub:** nothing new to learn." if read else
                 "🐙 **GitHub:** no repository changed since the last time."]
    if read:
        lines.append("Read: " + ", ".join(f"`{r}`" for r in read)[:1200])
    if why:
        lines.append(f"Stopped early: {why}.")
    return "\n".join(lines)


async def command(channel) -> None:
    """`!github` without a repository name."""
    if busy:
        await channel.send("⏳ I'm already reading GitHub.")
        return
    try:
        await asyncio.to_thread(background.done_today, github_learn.JOB)  # is sql/24 there?
    except Exception as exc:
        logger.warning("GitHub reading not set up: %s", type(exc).__name__)
        await channel.send(NOT_READY)
        return
    if busy:  # the daily reading started meanwhile
        await channel.send("⏳ I'm already reading GitHub.")
        return
    await channel.send("🐙 Reading your public GitHub repositories…")
    try:
        text = report(*await read_all())
    except github_learn.GitHubError as exc:
        text = f"⚠️ {exc} Cards already posted stay open."
    except Exception as exc:
        logger.exception("Reading GitHub failed")
        text = f"❌ Something went wrong: {type(exc).__name__}"
    await channel.send(text, allowed_mentions=NO_PINGS)


async def daily() -> None:
    """Once a Malaysia day, quietly: the owner hears about it only when there are cards."""
    global _next_try, _day_done
    today = limits_store.today().isoformat()
    if busy or _day_done == today or time.time() < _next_try:
        return
    _next_try = time.time() + RETRY_SEC
    if await asyncio.to_thread(background.done_today, github_learn.JOB):
        _day_done = today
        return
    if busy:
        return
    posted, read, why = await read_all()
    if posted:
        await (await _review_channel()).send(report(posted, read, why), allowed_mentions=NO_PINGS)
    if why in ("", FULL, FULL_OPEN):
        await asyncio.to_thread(background.mark_done, github_learn.JOB)
        _day_done = today


async def _daily_safely() -> None:
    try:
        await daily()
    except github_learn.GitHubError as exc:
        logger.warning("Daily GitHub reading: %s Trying again in an hour.", exc)
    except Exception as exc:  # sql/24 not run, database down
        logger.warning("Daily GitHub reading failed (%s). Trying again in an hour.", type(exc).__name__)


def tick() -> None:
    """Called by the review loop. Runs beside it, so a slow reading never delays the cards."""
    global _task
    if _task is None or _task.done():
        _task = asyncio.create_task(_daily_safely())
