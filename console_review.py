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


def topic_picker_view(term_id: int, term: str) -> discord.ui.View:
    """Shown when the typed term is new: which topic does it belong to?"""
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Select(
        placeholder="Which topic does it belong to?",
        custom_id=f"{state.CID}:unk:newterm:{term_id}|{term}",
        options=[discord.SelectOption(label=t, value=t) for t in facts_store.TOPICS],
    ))
    return view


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
