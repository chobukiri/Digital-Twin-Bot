"""Fact cards (step 5): add / update / delete / visibility / unclear cards and alias proposals.
"""
import asyncio
import logging
import discord

import facts_store
import proposals_store
import twin_write

import console_state as state
import console_chat

logger = logging.getLogger(__name__)


def proposal_view(proposal_id: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(
        label="Save", style=discord.ButtonStyle.success, custom_id=f"{state.CID}:prop:approve:{proposal_id}"))
    view.add_item(discord.ui.Button(
        label="Cancel", style=discord.ButtonStyle.secondary, custom_id=f"{state.CID}:prop:cancel:{proposal_id}"))
    return view


# --- Fact cards: add / update / delete / visibility / unclear (step 5) ----------------------
def fact_view(proposal_id: int, payload: dict) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    action = payload.get("action")

    def button(label: str, style: discord.ButtonStyle, act: str) -> None:
        view.add_item(discord.ui.Button(
            label=label, style=style, row=0, custom_id=f"{state.CID}:fact:{act}:{proposal_id}"))

    if action in ("add", "update"):
        button("Save (owner only)", discord.ButtonStyle.primary, "own")
        button("Save (public)", discord.ButtonStyle.success, "pub")
        button("Edit text", discord.ButtonStyle.secondary, "edit")
        if action == "update" and payload.get("auto"):
            button("Add as new instead", discord.ButtonStyle.secondary, "new")
        button("Cancel", discord.ButtonStyle.secondary, "cancel")
        view.add_item(discord.ui.Select(
            placeholder="Topic", row=1, custom_id=f"{state.CID}:fact:topic:{proposal_id}",
            options=[discord.SelectOption(label=t, value=t, default=(t == payload.get("topic")))
                     for t in facts_store.TOPICS],
        ))
    elif action == "delete":
        button("Delete", discord.ButtonStyle.danger, "confirm")
        button("Cancel", discord.ButtonStyle.secondary, "cancel")
    elif action == "visibility":
        if payload.get("visibility") == "public":
            button("Make public", discord.ButtonStyle.success, "confirm")
        else:
            button("Make owner only", discord.ButtonStyle.primary, "confirm")
        button("Cancel", discord.ButtonStyle.secondary, "cancel")
    elif action == "unclear":
        button("It's a fact", discord.ButtonStyle.primary, "isfact")
        button("It's a question", discord.ButtonStyle.secondary, "isq")
    return view


class FactEditModal(discord.ui.Modal):
    def __init__(self, proposal_id: int, current: str):
        super().__init__(title="Edit the fact", custom_id=f"{state.CID}:factm:edit:{proposal_id}")
        self.add_item(discord.ui.TextInput(
            label="The fact, as it should be saved", custom_id="text",
            style=discord.TextStyle.paragraph, max_length=facts_store.MAX_FACT_LENGTH,
            default=current[:facts_store.MAX_FACT_LENGTH] or None,
        ))


async def show_fact_card(channel, proposal: dict, **send) -> None:
    payload = proposal["payload"]
    state.card_text[proposal["id"]] = str(payload.get("text") or "")
    sent = await channel.send(twin_write.describe(payload), view=fact_view(proposal["id"], payload), **send)
    # Remember the message so it can be auto-ignored after 48 hours and linked from !pending.
    await asyncio.to_thread(proposals_store.set_message, proposal["id"], channel.id, sent.id)


async def post_fact_card(channel, payload: dict) -> None:
    proposal = await asyncio.to_thread(twin_write.create_proposal, payload)
    await show_fact_card(channel, proposal)


CARD_ONLY_LINES = ("_Expires in 48 hours._", twin_write.PUBLIC_WARNING)


async def finish_fact(interaction: discord.Interaction, proposal_id: int, outcome) -> None:
    message = interaction.message
    if outcome.payload is not None:
        state.card_text[proposal_id] = str(outcome.payload.get("text") or "")
    if outcome.payload is not None and message is not None:  # the card changed: show the new version
        await message.edit(content=twin_write.describe(outcome.payload),
                           view=fact_view(proposal_id, outcome.payload))
        return
    if not outcome.final or message is None:
        await interaction.followup.send(outcome.message or "Done.", ephemeral=True)
    else:
        kept = [line for line in message.content.splitlines() if line not in CARD_ONLY_LINES]
        tail = f"\n\n{outcome.message}"[:1000]
        card = "\n".join(kept).rstrip()[: 2000 - len(tail)]
        view = console_chat.category_view(outcome.fact_id) if outcome.fact_id else None
        await message.edit(content=card + tail, view=view)
    if outcome.question:
        await console_chat.answer_in_channel(interaction.channel, outcome.question, "owner")


async def handle_fact_interaction(interaction: discord.Interaction, area: str, action: str, rest: str) -> None:
    data = interaction.data or {}
    try:
        proposal_id = int(rest)
    except ValueError:
        return
    if area == "fact" and action == "edit":
        # Discord allows 3 seconds before a form must open (audit B12): use the text the card was
        # shown with, and only ask the database (briefly) if this card is from before a restart.
        current = state.card_text.get(proposal_id)
        if current is None:
            try:
                row = await asyncio.wait_for(asyncio.to_thread(proposals_store.get, proposal_id), 2)
                current = str(((row or {}).get("payload") or {}).get("text") or "")
            except Exception:
                current = ""
        await interaction.response.send_modal(FactEditModal(proposal_id, current))
        return
    await interaction.response.defer()
    if area == "factm":
        typed = console_chat.find_value(data.get("components") or [], "text") or ""
        outcome = await asyncio.to_thread(twin_write.edit_text, proposal_id, typed)
    elif action in ("own", "pub", "confirm"):
        choice = {"own": "owner_only", "pub": "public", "confirm": "confirm"}[action]
        outcome = await asyncio.to_thread(twin_write.apply, proposal_id, choice)
    elif action == "topic":
        topic = (data.get("values") or [""])[0]
        outcome = await asyncio.to_thread(twin_write.set_topic, proposal_id, topic)
    else:
        fn = {
            "cancel": twin_write.cancel, "new": twin_write.as_new,
            "isfact": twin_write.unclear_is_fact, "isq": twin_write.unclear_is_question,
        }.get(action)
        if fn is None:
            return
        outcome = await asyncio.to_thread(fn, proposal_id)
    await finish_fact(interaction, proposal_id, outcome)


async def finish_proposal(interaction: discord.Interaction, result: str) -> None:
    """Show the outcome of an alias proposal. Errors keep the buttons so the owner can retry."""
    if result.startswith("❌"):
        await interaction.followup.send(result, ephemeral=True)
        return
    original = interaction.message.content if interaction.message else ""
    await interaction.message.edit(content=f"{original}\n\n{result}", view=None)
