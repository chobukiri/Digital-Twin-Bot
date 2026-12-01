"""The bot's own checks (M3.6) in Discord: the monthly fact check, the weekly answer quality, and `!check`.

Both post in #twin-review. A fact card has Still right / Edit… / Delete…; Edit and Delete make the usual
cards, so nothing changes until those are confirmed. A quiet week posts nothing. `!check` runs both now.

custom_id shapes:  tw:chk:<right|edit|del>:<proposal>   tw:chkm:edit:<proposal>|<fact> (form)
"""
import asyncio
import logging
import time

import discord

import background
import facts_store
import freshness
import proposals_store
import quality_check
import twin_core
import twin_write
import weekly_report

import console_cards
import console_chat
import console_state as state

logger = logging.getLogger(__name__)

NO_PINGS = discord.AllowedMentions.none()
RETRY_SEC = 60 * 60
CHECK_SEC = 10 * 60

busy = False
_next_try: dict[str, float] = {}
_task: asyncio.Task | None = None


async def _review_channel():
    return state.client.get_channel(state.REVIEW_CHANNEL_ID) or await state.client.fetch_channel(state.REVIEW_CHANNEL_ID)


def fresh_view(proposal_id: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    for label, style, act in (("Still right", discord.ButtonStyle.success, "right"),
                              ("Edit…", discord.ButtonStyle.primary, "edit"),
                              ("Delete…", discord.ButtonStyle.danger, "del")):
        view.add_item(discord.ui.Button(label=label, style=style, custom_id=f"{state.CID}:chk:{act}:{proposal_id}"))
    return view


class EditModal(discord.ui.Modal):
    def __init__(self, proposal_id: int, fact_id: int, current: str):
        super().__init__(title=f"Edit fact #{fact_id}"[:45], custom_id=f"{state.CID}:chkm:edit:{proposal_id}")
        self.add_item(discord.ui.TextInput(
            label="The fact, as it should be saved", custom_id="text", style=discord.TextStyle.paragraph,
            max_length=facts_store.MAX_FACT_LENGTH, default=current[:facts_store.MAX_FACT_LENGTH] or None))


async def _post(channel, proposal: dict, text: str, view: discord.ui.View) -> None:
    try:
        sent = await channel.send(text, view=view, allowed_mentions=NO_PINGS)
    except Exception:
        await asyncio.to_thread(proposals_store.claim, proposal["id"], "expired")  # no card: nobody could decide it
        raise
    await asyncio.to_thread(proposals_store.set_message, proposal["id"], channel.id, sent.id)


# --- the two checks -----------------------------------------------------------------------------
async def run_freshness(asked: bool = False, mark: bool = False) -> int:
    """Post the monthly message and its cards. Returns the number of cards."""
    items = await asyncio.to_thread(freshness.pick, asked)
    site = await asyncio.to_thread(freshness.compare_site)
    channel = await _review_channel()
    await channel.send(freshness.text(len(items), site), allowed_mentions=NO_PINGS)
    if mark:  # before the cards: a crash loses a card at worst, and never repeats the message every hour
        await asyncio.to_thread(background.mark_done, freshness.JOB)
    for item in items:
        proposal = await asyncio.to_thread(freshness.propose, item)
        await _post(channel, proposal, twin_write.describe(proposal["payload"]), fresh_view(proposal["id"]))
    return len(items)


async def run_quality(period, asked: bool = False, mark: bool = False) -> int:
    """Post what stood out, with its cards. Quiet when nothing did, unless the owner asked."""
    result = await asyncio.to_thread(quality_check.find, period)
    cards = await asyncio.to_thread(quality_check.suggest, result)
    channel = await _review_channel()
    if asked or result.found or result.raw:
        await channel.send(quality_check.text(result, cards), allowed_mentions=NO_PINGS)
    if mark:
        await asyncio.to_thread(background.mark_done, quality_check.JOB)
    for s in cards:
        proposal = await asyncio.to_thread(quality_check.make_card, s)
        if proposal is None:
            continue
        payload = proposal["payload"]
        if proposal["kind"] == "answer":
            await _post(channel, proposal, twin_core.visitor_card_text(payload), console_chat.answer_view(proposal["id"]))
        else:
            state.card_text[proposal["id"]] = str(payload.get("text") or "")
            await _post(channel, proposal, twin_write.describe(payload), console_cards.fact_view(proposal["id"], payload))
    return len(cards)


async def command(channel) -> None:
    """`!check`: both checks now, in #twin-review."""
    global busy
    if busy:
        await channel.send("⏳ A check is already running.")
        return
    busy = True
    try:
        await channel.send("🔎 Checking your facts, the site's text and the last 7 days of answers…")
        facts = await run_freshness(asked=True)
        answers = await run_quality(weekly_report.last_days(7), asked=True)
        where = f" in <#{state.REVIEW_CHANNEL_ID}>" if state.REVIEW_CHANNEL_ID else ""
        total = facts + answers
        await channel.send(f"✅ Done{where}: {total} card{'' if total == 1 else 's'} to decide. Nothing changes until you press a button.")
    except Exception as exc:
        logger.exception("!check failed")
        await channel.send(f"❌ Couldn't finish the check ({type(exc).__name__}). Is the database reachable?")
    finally:
        busy = False


async def scheduled() -> None:
    """Monthly and weekly, whichever is due. One failing never stops the other."""
    global busy
    for job, is_due, run in (
            (freshness.JOB, freshness.due, lambda: run_freshness(mark=True)),
            (quality_check.JOB, lambda: weekly_report.due(quality_check.JOB),
             lambda: run_quality(weekly_report.last_week(), mark=True))):
        if busy or state.mode != "on" or time.time() < _next_try.get(job, 0):
            continue
        _next_try[job] = time.time() + RETRY_SEC
        busy = True
        try:
            if await asyncio.to_thread(is_due):
                await run()
            _next_try[job] = time.time() + CHECK_SEC
        except Exception as exc:  # sql/24 not run, database or Discord down
            logger.warning("The %s check failed (%s). Trying again in an hour.", job, type(exc).__name__)
        finally:
            busy = False


def tick() -> None:
    """Called by the review loop. Runs beside it, so it never delays the cards."""
    global _task
    if _task is None or _task.done():
        _task = asyncio.create_task(scheduled())


# --- the fact cards' buttons ----------------------------------------------------------------------
async def _finish(interaction: discord.Interaction, outcome: twin_write.Outcome) -> None:
    if outcome.final and interaction.message is not None:
        kept = [line for line in interaction.message.content.splitlines() if not line.startswith("_If you leave it")]
        await interaction.message.edit(content=("\n".join(kept) + f"\n\n{outcome.message}")[:2000], view=None)
    else:
        await interaction.followup.send(outcome.message, ephemeral=True)


async def handle(interaction: discord.Interaction, area: str, action: str, rest: str) -> None:
    if not rest.isdigit():
        return
    proposal_id = int(rest)
    if area == "chk" and action == "edit":  # the form must open within 3 seconds
        try:
            payload, problem = await asyncio.wait_for(asyncio.to_thread(freshness.open_card, proposal_id), 2)
        except asyncio.TimeoutError:
            await interaction.response.send_message("The database is slow right now. Please press it again.", ephemeral=True)
            return
        if payload is None:
            await interaction.response.defer()
            await _finish(interaction, problem)
            return
        await interaction.response.send_modal(EditModal(proposal_id, payload["target_id"], payload["target_text"]))
        return

    await interaction.response.defer()
    if area == "chk" and action == "right":
        await _finish(interaction, await asyncio.to_thread(freshness.still_right, proposal_id))
        return
    payload, problem = await asyncio.to_thread(freshness.open_card, proposal_id)
    if payload is None:
        await _finish(interaction, problem)
        return
    fact_id = payload["target_id"]
    if area == "chkm":
        typed = console_chat.find_value((interaction.data or {}).get("components") or [], "text") or ""
        proposal, err = await asyncio.to_thread(twin_write.propose_edit, fact_id, typed)
        done = "✏️ You chose Edit: the card is below. Nothing changes until you save it."
    elif action == "del":
        proposal, err = await asyncio.to_thread(twin_write.propose_delete, str(fact_id))
        done = "🗑️ You chose Delete: confirm it on the card below."
    else:
        return
    if proposal is None:
        await interaction.followup.send(f"⚠️ {err}", ephemeral=True)
        return
    await console_cards.show_fact_card(interaction.channel, proposal, allowed_mentions=NO_PINGS)
    await asyncio.to_thread(freshness.close, proposal_id)
    await _finish(interaction, twin_write.Outcome(True, done, final=True))
