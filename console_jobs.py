"""!jobs: the job scopes visitors sent (M3.3), as one message edited in place.

List: every scope in one line, and a menu to open one. Detail: the whole description, company, role,
internship or job, how to reach them, when and from which visitor it came; the same menu to open another,
Back to the list, and a link to its card in #twin-review (deciding and deleting stay on the card, which
works with the PC off). Read-only. Works in #twin-console and #twin-review, owner only.

Everything typed by the visitor is inert: plain words or a code block, and nothing here may ping anyone.
custom_id shapes: tw:job:open:0 (the menu) and tw:job:list:0, so the screens survive a restart.
"""
import asyncio
import logging

import discord

import job_offers
import untrusted

import console_state as state

logger = logging.getLogger(__name__)

PREFIX = f"{state.CID}:job"
NO_PINGS = discord.AllowedMentions.none()
FAILED = "❌ Couldn't read the job scopes. Is the database reachable, and has sql/23 been run?"


def _menu(rows: list[dict], current: int | None = None) -> discord.ui.Select:
    return discord.ui.Select(
        placeholder="Open a job scope…", row=0, custom_id=f"{PREFIX}:open:0",
        options=[discord.SelectOption(label=job_offers.option_label(r), description=job_offers.preview(r),
                                      value=str(r["id"]), default=r["id"] == current) for r in rows])


def list_view(rows: list[dict]) -> discord.ui.View | None:
    if not rows:
        return None
    view = discord.ui.View(timeout=None)
    view.add_item(_menu(rows))
    return view


def detail_view(row: dict, rows: list[dict], guild_id: int | None) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    if rows:
        view.add_item(_menu(rows, row["id"]))
    view.add_item(discord.ui.Button(label="‹ Back to the list", style=discord.ButtonStyle.secondary, row=1,
                                    custom_id=f"{PREFIX}:list:0"))
    card = str(row.get("message_id") or "")
    if guild_id and card.isdigit() and state.REVIEW_CHANNEL_ID:
        view.add_item(discord.ui.Button(label="Open its card", row=1, style=discord.ButtonStyle.link,
                                        url=f"https://discord.com/channels/{guild_id}/{state.REVIEW_CHANNEL_ID}/{card}"))
    return view


def detail_embed(row: dict) -> discord.Embed:
    """The description in full: an embed holds 4,096 characters, a scope at most 4,000."""
    embed = discord.Embed(description=untrusted.for_discord(row["scope"], job_offers.MAX_SCOPE), color=0x6D4AFF)
    if row.get("contact"):
        embed.add_field(name="How to reach them (only for a reply)",
                        value=untrusted.for_discord(row["contact"], job_offers.MAX_CONTACT), inline=False)
    return embed


def _screen(arg: str, guild_id: int | None) -> dict:
    """What to send or edit the message to (runs in a thread)."""
    try:
        rows = job_offers.list_all()
        row = None
        note = ""
        if arg:
            if not arg.isdigit():
                note = "⚠️ Use: `!jobs` or `!jobs <number>`\n"
            else:
                row = job_offers.get(int(arg))
                note = "" if row else f"There is no job scope #{arg[:10]} (any more).\n"
        if row:
            return {"content": job_offers.detail_text(row), "embed": detail_embed(row),
                    "view": detail_view(row, rows, guild_id)}
        return {"content": note + job_offers.list_text(rows), "embed": None, "view": list_view(rows)}
    except Exception as exc:
        logger.warning("!jobs failed: %s", type(exc).__name__)
        return {"content": FAILED, "embed": None, "view": None}


async def open_jobs(message: discord.Message, arg: str) -> None:
    guild = getattr(message, "guild", None)
    screen = await asyncio.to_thread(_screen, arg.strip().lstrip("#"), guild.id if guild else None)
    extras = {k: v for k, v in screen.items() if k != "content" and v is not None}
    await message.channel.send(screen["content"], allowed_mentions=NO_PINGS, **extras)


async def handle(interaction: discord.Interaction, action: str) -> None:
    """The menu and Back: redraw the same message."""
    await interaction.response.defer()
    if action not in ("open", "list") or interaction.message is None:
        return
    chosen = str(((interaction.data or {}).get("values") or [""])[0]) if action == "open" else ""
    guild = getattr(interaction, "guild", None)
    screen = await asyncio.to_thread(_screen, chosen, guild.id if guild else None)
    await interaction.message.edit(allowed_mentions=NO_PINGS, **screen)
