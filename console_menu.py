"""The action panel (`action`): every command as a button that runs the typed command.
"""
import logging
from types import SimpleNamespace
import discord

import command_menu

import console_state as state
import console_browser
import console_chat

logger = logging.getLogger(__name__)


# --- Command menu: every command as a button (`action`, `!commands`) -------------------------
def _add_rows(view: discord.ui.View, rows, first_row: int) -> None:
    for row, keys in enumerate(rows, start=first_row):
        for key in keys:
            if key in command_menu.PANEL_BUTTONS:  # Close / More › / ‹ Back: the panel's own buttons
                style = discord.ButtonStyle.danger if key == command_menu.CLOSE else discord.ButtonStyle.success
                view.add_item(discord.ui.Button(label=command_menu.PANEL_BUTTONS[key], style=style, row=row,
                                                custom_id=f"{state.CID}:cmd:{key}:0"))
                continue
            c = command_menu.BY_KEY[key]
            style = discord.ButtonStyle.secondary if c.fields else discord.ButtonStyle.primary
            view.add_item(discord.ui.Button(label=c.label, style=style, row=row,
                                            custom_id=f"{state.CID}:cmd:{key}:0"))


def menu_view() -> discord.ui.View:
    """Page 1: the interview menu and the everyday buttons."""
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Select(
        placeholder="🎤 Start an interview about…", row=0, custom_id=f"{state.CID}:cmd:interview:0",
        options=[discord.SelectOption(label=t, value=t) for t in command_menu.INTERVIEW_TOPICS],
    ))
    _add_rows(view, command_menu.ROWS, 1)
    return view


def more_view() -> discord.ui.View:
    """Page 2: the bot's own work (report, checks, learning from GitHub)."""
    view = discord.ui.View(timeout=None)
    _add_rows(view, command_menu.MORE_ROWS, 0)
    return view


class CommandModal(discord.ui.Modal):
    """The small form for a command that needs input. Submitted values go to _handle_menu."""

    def __init__(self, command: command_menu.Command):
        super().__init__(title=command.label.rstrip("…")[:45], custom_id=f"{state.CID}:cmdm:{command.key}:0")
        for f in command.fields:
            self.add_item(discord.ui.TextInput(
                label=f.label[:45], custom_id=f.id, placeholder=f.placeholder[:100] or None,
                style=discord.TextStyle.paragraph if f.paragraph else discord.TextStyle.short,
                max_length=f.max_length,
            ))


async def run_as_typed(interaction: discord.Interaction, text: str) -> None:
    """Run a command exactly as if the owner had typed it in the console."""
    async def add_reaction(_emoji) -> None:
        return None
    message = SimpleNamespace(content=text, channel=interaction.channel, guild=interaction.guild,
                              author=interaction.user, add_reaction=add_reaction)
    await state.handle_message(message)


async def send_menu(channel) -> None:
    await channel.send(command_menu.MENU_TEXT, view=menu_view())


async def handle_menu(interaction: discord.Interaction, area: str, action: str) -> None:
    data = interaction.data or {}
    command = command_menu.BY_KEY.get(action)
    if area == "cmd" and action == "interview":
        await interaction.response.defer()
        topic = (data.get("values") or [""])[0]
        await run_as_typed(interaction, f"!interview {topic}")
        return
    if area == "cmd" and action == "facts":  # Browse facts: the browser instead of the plain list
        await interaction.response.defer()
        await console_browser.open_browser(interaction.channel)
        return
    if area == "cmd" and action == command_menu.CLOSE:
        await interaction.response.defer()
        if interaction.message is not None:
            await interaction.message.edit(content=command_menu.MENU_CLOSED, view=None)
        return
    if area == "cmd" and action in (command_menu.MORE, command_menu.BACK):  # switch pages in place
        await interaction.response.defer()
        if interaction.message is not None:
            more = action == command_menu.MORE
            await interaction.message.edit(content=command_menu.MORE_TEXT if more else command_menu.MENU_TEXT,
                                           view=more_view() if more else menu_view())
        return
    if command is None:
        await interaction.response.send_message("That button is from an older version.", ephemeral=True)
        return
    if area == "cmd":
        if command.fields:
            await interaction.response.send_modal(CommandModal(command))
            return
        await interaction.response.defer()
        await run_as_typed(interaction, command.cmd)
        return
    # area == "cmdm": the form was submitted
    await interaction.response.defer()
    values = {f.id: console_chat.find_value(data.get("components") or [], f.id) or "" for f in command.fields}
    text, err = command_menu.build(command, values)
    if text is None:
        await interaction.followup.send(f"⚠️ {err}", ephemeral=True)
        return
    await run_as_typed(interaction, text)
