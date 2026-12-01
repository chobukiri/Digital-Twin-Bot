"""The review inbox: unknown-word cards' forms and buttons, and the background review loop.
"""
import asyncio
import logging
import discord

import facts_store
import review_board
import twin_core
import vocab

import console_state as state
import console_chat
import console_forward
import console_checks
import console_github
import console_weekly
import console_limits
import console_interview

logger = logging.getLogger(__name__)


class WriteTermModal(discord.ui.Modal):
    """'Write my own' form. The submission is handled in on_interaction."""

    def __init__(self, term_id: int):
        super().__init__(title="Write the term it means", custom_id=f"{state.CID}:unkm:{term_id}")
        self.add_item(discord.ui.TextInput(
            label="What does it mean?", custom_id="term",
            placeholder="e.g. internship, projects, food preferences", max_length=60,
        ))


def encode_topics(topics: list[str]) -> str:
    """Topics as indexes into TOPICS ("026"), so they fit in a button's 100-character custom_id."""
    return "".join(str(facts_store.TOPICS.index(t)) for t in topics if t in facts_store.TOPICS)


def decode_topics(code: str) -> list[str]:
    return [facts_store.TOPICS[int(c)] for c in code if c.isdigit() and int(c) < len(facts_store.TOPICS)]


def topic_picker_view(term_id: int, term: str, suggested: list[str] | None = None) -> discord.ui.View:
    """Shown when the typed term is new: which topics does it belong to? Several may be ticked.
    The bot's suggestion is pre-ticked, and 'Use suggestion' saves it in one click."""
    suggested = [t for t in (suggested or []) if t in facts_store.TOPICS]
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Select(
        placeholder="Pick one or more topics…",
        custom_id=f"{state.CID}:unk:newterm:{term_id}|{term}",
        min_values=1, max_values=len(facts_store.TOPICS),
        options=[discord.SelectOption(label=t, value=t, default=t in suggested) for t in facts_store.TOPICS],
    ))
    if suggested:
        label = "Use suggestion: " + ("every topic" if len(suggested) == len(facts_store.TOPICS)
                                      else ", ".join(suggested))
        view.add_item(discord.ui.Button(
            label=label[:80], style=discord.ButtonStyle.success,
            custom_id=f"{state.CID}:unk:nt:{term_id}|{encode_topics(suggested)}|{term}"))
    view.add_item(discord.ui.Button(
        label="Every topic", style=discord.ButtonStyle.secondary,
        custom_id=f"{state.CID}:unk:nt:{term_id}|{encode_topics(list(facts_store.TOPICS))}|{term}"))
    return view


def topic_picker_text(term: str, suggested: list[str]) -> str:
    text = f"I don't know **{term}** yet. Which topics can questions with it be about? Pick one or more."
    if suggested:
        text += "\n💡 Suggested: **" + ", ".join(suggested) + "** (already ticked in the menu)."
    return text


async def review_loop() -> None:
    """Posts new review cards by itself, so the owner only has to open the channel."""
    verify = True  # first pass also re-posts any card deleted while the bot was offline
    while True:
        await console_interview.finish_idle_interview()
        if state.mode == "on":  # asleep or off means no new cards and nothing expired
            try:
                await review_board.expire_due(state.client, state.REVIEW_CHANNEL_ID)  # 48h auto-ignore
                await review_board.sync(state.client, state.REVIEW_CHANNEL_ID, verify=verify)
            except Exception:
                logger.exception("Review sync failed")
            try:
                await console_forward.forward_new(state.client, state.REVIEW_CHANNEL_ID)  # visitors' questions (M2.3)
            except Exception:
                logger.exception("Forwarding visitor questions failed")
            try:
                await console_limits.sync(state.client, state.REVIEW_CHANNEL_ID)  # "allow more?" cards (M2.4)
            except Exception:
                logger.exception("Limit requests failed")
            console_github.tick()  # once a day: learn from GitHub (M3.4)
            console_weekly.tick()  # Mondays: the weekly report (M3.5)
            console_checks.tick()  # monthly: are the facts right; weekly: answer quality (M3.6)
            verify = False
        await asyncio.sleep(state.REVIEW_POLL_SEC)


async def finish_unknown(interaction: discord.Interaction, term_id: int, ok: bool, msg: str) -> None:
    """Failure: explain and keep the card. Success: remove the card, then offer to teach the answer."""
    if not ok:
        await interaction.followup.send(msg, ephemeral=True)
        return
    row = await asyncio.to_thread(vocab.get_unknown, term_id)
    if row:
        await review_board.delete_card(state.client, state.REVIEW_CHANNEL_ID, row)
    await interaction.followup.send(msg, ephemeral=True)
    topic = twin_core.answer_topic_for(row.get("mapped_to")) if row else None
    if topic:
        channel = state.client.get_channel(state.REVIEW_CHANNEL_ID) or interaction.channel
        await console_chat.post_answer_offer(
            channel,
            f"💡 Want to teach the answer for **{row['term']}**? (optional)",
            topic, row.get("example_question") or row["term"],  # keep the real question with the answer
        )
