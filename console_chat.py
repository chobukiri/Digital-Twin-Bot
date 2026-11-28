"""Chat: answering questions, follow-up memory, 'teach the answer' prompts and the category form.
"""
import asyncio
import logging
import time
import discord

import proposals_store
import review_board
import twin_core
import twin_write

import console_state as state
import console_cards

logger = logging.getLogger(__name__)


async def send_chunks(channel, text: str) -> None:
    for chunk in twin_core.split_message(text):
        await channel.send(chunk)


def find_value(node, key: str = "term") -> str | None:
    """Pull a text-input value out of a modal submission, whatever its nesting."""
    if isinstance(node, dict):
        if node.get("custom_id") == key and "value" in node:
            return node["value"]
        node = list(node.values())
    if isinstance(node, list):
        for child in node:
            found = find_value(child, key)
            if found is not None:
                return found
    return None


def with_category_line(content: str, path: str | None) -> str:
    """The message with ONE 'Category changed' line (audit B13: it used to grow with every change)."""
    kept = [line for line in (content or "").splitlines() if not line.startswith("📂 Category changed:")]
    tail = f"\n📂 Category changed: **{path}**"
    return "\n".join(kept)[: 2000 - len(tail)] + tail


def recent_history() -> list[dict[str, str]]:
    if state.chat_history and time.monotonic() - state.chat_last_used > state.CHAT_IDLE_SEC:
        state.chat_history.clear()
    return list(state.chat_history)


def remember(question: str, reply_text: str) -> None:
    state.chat_history.extend([
        {"role": "user", "content": question},
        {"role": "assistant", "content": reply_text},
    ])
    del state.chat_history[:-twin_core.HISTORY_TURNS * 2]  # bounded
    state.chat_last_used = time.monotonic()


def preview_note(audience: str, reply: twin_core.TwinReply) -> str:
    """Under a visitor preview: why the visitor got the generic reply (only the owner sees this)."""
    if audience == "owner" or reply.kind not in ("not_understood", "no_info"):
        return ""
    if reply.unknown_terms:
        why = f"I don't understand {twin_core._human_list(reply.unknown_terms)} yet"
    elif reply.topics:
        why = f"there are no public facts about {', '.join(reply.topics)}"
    else:
        why = "the question had no words I could place"
    return f"\n-# Only you see this: the visitor gets the generic reply because {why}."


async def answer_unlocked(channel, text: str, audience: str) -> None:
    """Answer one question and post any follow-up prompts. Caller holds _chat_lock."""
    history = recent_history() if audience == "owner" else None
    try:
        async with channel.typing():
            # Everything here is the owner's console, so "public" is only ever a preview: its words
            # are not queued as visitor unknowns (audit B15).
            reply = await asyncio.to_thread(
                twin_core.answer_question, text, audience=audience, history=history,
                record_unknown=audience == "owner")
    except Exception as exc:
        logger.exception("answer_question failed")
        await channel.send(f"❌ Something went wrong: {type(exc).__name__}")
        return
    prefix = "" if audience == "owner" else "👀 _Preview: what a visitor would see_\n"
    await send_chunks(channel, prefix + reply.render() + preview_note(audience, reply))
    if audience == "owner":
        remember(text, reply.text)
    if reply.kind == "not_understood" and reply.unknown_terms:
        await review_board.sync(state.client, state.REVIEW_CHANNEL_ID)  # card appears right away
    if reply.offer_answer_topic:
        await post_answer_offer(
            channel,
            "💡 No stored fact answered that. Want to teach the answer? (optional)",
            reply.offer_answer_topic, text,
        )
    elif reply.offer_more_question and reply.offer_more_topic:
        await post_answer_offer(
            channel,
            "➕ Want to add another answer to this? (optional)",
            reply.offer_more_topic, reply.offer_more_question, more=True,
        )


async def answer_in_channel(channel, text: str, audience: str) -> None:
    """Answer as a question only (!ask, !askpublic, 'It's a question')."""
    async with state.chat_lock:
        await answer_unlocked(channel, text, audience)


async def chat(channel, text: str) -> None:
    """Free chat (step 5): a question is answered; a statement or change request becomes cards."""
    async with state.chat_lock:
        try:
            async with channel.typing():
                plan = await asyncio.to_thread(twin_write.plan_message, text)
        except Exception:
            logger.exception("plan_message failed; answering as a question")
            plan = twin_write.MessagePlan(question=text)
        for note in plan.notes:
            await channel.send(note)
        for payload in plan.proposals:
            try:
                await console_cards.post_fact_card(channel, payload)
            except Exception as exc:
                logger.exception("Posting a fact card failed")
                await channel.send(f"❌ Couldn't make the card: {type(exc).__name__}")
        if plan.question:
            await answer_unlocked(channel, plan.question, "owner")


def answer_view(proposal_id: int, more: bool = False) -> discord.ui.View:
    """Buttons on a 'teach the answer' prompt. The prompt is tracked by proposal id.

    more=True is the "add ANOTHER answer" version shown after an answered question.
    """
    labels = (
        ("Add another (owner only)", "Add another (public)", "That's all")
        if more else ("Answer (owner only)", "Answer (public)", "Ignore")
    )
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(
        label=labels[0], style=discord.ButtonStyle.primary,
        custom_id=f"{state.CID}:ans:owner_only:{proposal_id}"))
    view.add_item(discord.ui.Button(
        label=labels[1], style=discord.ButtonStyle.success,
        custom_id=f"{state.CID}:ans:public:{proposal_id}"))
    view.add_item(discord.ui.Button(
        label=labels[2], style=discord.ButtonStyle.secondary,
        custom_id=f"{state.CID}:ans:ignore:{proposal_id}"))
    return view


class AnswerModal(discord.ui.Modal):
    """The answer form. Visibility was chosen by the button that opened it."""

    def __init__(self, visibility: str, proposal_id: int):
        super().__init__(title="Teach the answer", custom_id=f"{state.CID}:ansm:{visibility}:{proposal_id}")
        self.add_item(discord.ui.TextInput(
            label="What should the bot say?", custom_id="answer",
            style=discord.TextStyle.paragraph, max_length=750,  # + the question must fit 1000 chars
            placeholder="e.g. My favourite pizza topping is pepperoni.",
        ))


async def post_answer_offer(channel, text: str, topic: str, question: str, more: bool = False) -> None:
    """Post a tracked 'teach the answer' prompt (auto-ignored after 48 hours)."""
    proposal = await asyncio.to_thread(twin_core.create_answer_offer, topic, question, more)
    sent = await channel.send(text, view=answer_view(proposal["id"], more))
    await asyncio.to_thread(proposals_store.set_message, proposal["id"], channel.id, sent.id)


def category_view(fact_id: int) -> discord.ui.View:
    """One button on a saved answer, so a wrong category can be fixed right away."""
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(
        label="Change category", style=discord.ButtonStyle.secondary,
        custom_id=f"{state.CID}:cat:change:{fact_id}"))
    return view


class CategoryModal(discord.ui.Modal):
    def __init__(self, fact_id: int):
        super().__init__(title="Change category", custom_id=f"{state.CID}:catm:change:{fact_id}")
        self.add_item(discord.ui.TextInput(
            label="Genre > Sub-genre > Item", custom_id="path", max_length=130,
            placeholder="e.g. Food & Drink > Food > Dessert",
        ))


async def finish_answer(
    interaction: discord.Interaction, ok: bool, msg: str, fact_id: int | None = None
) -> None:
    """Show the outcome on the prompt itself. Resolved/ignored removes the answer buttons;
    a saved answer keeps one 'Change category' button."""
    if not ok and msg.startswith("⌛"):  # it expired while the buttons were still showing
        original = interaction.message.content if interaction.message else ""
        await interaction.message.edit(content=f"{original}\n\n{msg}", view=None)
        return
    if not ok:
        await interaction.followup.send(msg, ephemeral=True)
        return
    original = interaction.message.content if interaction.message else ""
    view = category_view(fact_id) if fact_id else None
    await interaction.message.edit(content=f"{original}\n\n{msg}", view=view)
