"""Chat limit requests (PLAN.md step 10, M2.4): "A visitor reached the daily limit. Allow more?"

The site's limit function (sql/11) records a request when a visitor, or the whole site, reaches a
limit. The review loop posts each as a card in #twin-review that mentions the owner (confirmed by
the owner), with Yes +10 / Yes for today / No (or Yes +50 today / No for the site-wide limit).
No answer means no: the visitor stays blocked, and the request expires at midnight Malaysia time.
The cards carry no visitor text, only counts.
"""
import asyncio
import logging

import discord

import limits_store
import review_board

import console_state as state

logger = logging.getLogger(__name__)

OWNER_PING = discord.AllowedMentions(users=True, everyone=False, roles=False)
EXPIRED_NOTE = "⌛ The day ended with no answer, so the visitor stayed blocked. The limit has reset."
FOOTER = "No answer means no: they stay blocked. Unanswered requests expire at midnight (Malaysia time)."
_lock = asyncio.Lock()


def card_text(row: dict, settings: dict, month: int) -> str:
    ping = f"<@{state.OWNER_DISCORD_ID}> " if state.OWNER_DISCORD_ID else ""
    budget = f"This month: {month:,} of {int(settings['monthly_budget']):,} messages (a hard cap)."
    if row["kind"] == "global":
        return (f"{ping}🚦 **The site reached its daily limit for all visitors** ({row['used']} messages today). "
                f"Allow {limits_store.PLUS_GLOBAL} more today?\n{budget}\n{FOOTER}")
    return (f"{ping}🚦 **A visitor reached the daily chat limit** ({row['used']} messages). Allow more?\n"
            f"{budget}\n{FOOTER}")


def card_view(row: dict) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    rid = row["id"]
    choices = ([("Yes, +50 today", "plus50", discord.ButtonStyle.success)] if row["kind"] == "global" else
               [(f"Yes, +{limits_store.PLUS_SESSION}", "plus10", discord.ButtonStyle.success),
                ("Yes, for today", "today", discord.ButtonStyle.primary)])
    choices.append(("No", "denied", discord.ButtonStyle.secondary))
    for label, action, style in choices:
        view.add_item(discord.ui.Button(label=label, style=style, custom_id=f"{state.CID}:lim:{action}:{rid}"))
    return view


async def sync(client, channel_id: int | None) -> int:
    """Post cards for new requests and expire yesterday's. Returns how many cards were posted."""
    if channel_id is None:
        return 0
    async with _lock:
        for row in await asyncio.to_thread(limits_store.expire_old):
            if row.get("review_message_id"):
                await review_board.mark_message(client, channel_id, int(row["review_message_id"]), EXPIRED_NOTE)
        if await asyncio.to_thread(limits_store.desk_on_supabase):
            return 0  # the visitor desk (sql/12 + edge function) posts the cards, even with the PC off
        rows = await asyncio.to_thread(limits_store.new_requests)
        if not rows:
            return 0
        channel = await review_board._get_channel(client, channel_id)
        if channel is None:
            return 0
        settings = await asyncio.to_thread(limits_store.settings)
        month = await asyncio.to_thread(limits_store.month_used)
        posted = 0
        for row in rows:
            try:
                sent = await channel.send(card_text(row, settings, month), view=card_view(row),
                                          allowed_mentions=OWNER_PING)
                await asyncio.to_thread(limits_store.set_card, row["id"], sent.id)
                posted += 1
            except Exception:
                logger.exception("Posting limit request %s failed", row.get("id"))
                break
        return posted


async def handle(interaction: discord.Interaction, action: str, rest: str) -> None:
    """A button on a limit card: record the decision and show it on the card."""
    await interaction.response.defer()
    try:
        request_id = int(rest)
    except ValueError:
        return
    ok, msg = await asyncio.to_thread(limits_store.decide, request_id, action)
    message = interaction.message
    if ok or msg.startswith("⌛"):
        if message is not None:
            await message.edit(content=f"{message.content}\n\n{msg}"[:2000], view=None)
        return
    await interaction.followup.send(msg, ephemeral=True)
