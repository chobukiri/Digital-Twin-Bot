"""The fact browser in Discord: type `facts` (or press Browse facts in the action panel).

One message, edited in place, with two screens (see fact_browser.py): the list and one fact. Every
change is made through the existing cards (twin_write / console_cards): Edit makes an update card,
Make public / owner only and Delete make confirm cards, a new fact makes an Add card; the old
version is always kept as history. Changing a category is immediate, like everywhere else.
Owner only; asleep or off, every button is refused like all the others (main_bot).

custom_id shapes:  tw:fb:<action>:<ident>|<screen>   (buttons, menus)
                   tw:fbm:<action>:<ident>|<screen>  (forms)
<screen> is fact_browser.Screen.encode(); <ident> is a fact number (or 0).
"""
import asyncio
import logging

import discord

import categories_store
import facts_store
import fact_browser
import twin_write

import console_state as state
import console_cards
import console_chat

logger = logging.getLogger(__name__)

PREFIX = f"{state.CID}:fb"
FORM_PREFIX = f"{state.CID}:fbm"
CLOSED = "🔒 **Fact browser** · closed. Type `facts` to open it again."


def _id(action: str, screen: fact_browser.Screen, ident: int | str = 0) -> str:
    return f"{PREFIX}:{action}:{ident}|{screen.encode()}"


def _form_id(action: str, screen: fact_browser.Screen, ident: int | str = 0) -> str:
    return f"{FORM_PREFIX}:{action}:{ident}|{screen.encode()}"


# --- the two screens ----------------------------------------------------------------------------
def list_view(screen: fact_browser.Screen, page: fact_browser.Page) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Select(
        placeholder="Topic: " + ("all" if screen.topic == "all" else screen.topic), row=0,
        custom_id=_id("topic", screen),
        options=[discord.SelectOption(label="All topics" if t == "all" else t, value=t, default=(t == screen.topic))
                 for t in fact_browser.TOPIC_CHOICES],
    ))
    if page.rows:
        view.add_item(discord.ui.Select(
            placeholder="Open a fact to edit, hide, share, delete or file it…", row=1,
            custom_id=_id("open", screen.with_(page=page.page)),
            options=[discord.SelectOption(
                label=f"#{f['id']} · {f['topic']} · {fact_browser.short(f['text'], 70)}"[:100],
                value=str(f["id"]), emoji=fact_browser.icon(f)) for f in page.rows],
        ))
    here = screen.with_(page=page.page)
    view.add_item(discord.ui.Button(label="‹ Previous", row=2, disabled=page.page == 0,
                                    style=discord.ButtonStyle.secondary, custom_id=_id("prev", here)))
    view.add_item(discord.ui.Button(label="Next ›", row=2, disabled=page.page >= page.pages - 1,
                                    style=discord.ButtonStyle.secondary, custom_id=_id("next", here)))
    view.add_item(discord.ui.Button(label="Show: " + fact_browser.VIS_WORD[screen.vis], row=2,
                                    style=discord.ButtonStyle.secondary, custom_id=_id("vis", here)))
    view.add_item(discord.ui.Button(label="Search…" if not screen.query else "Search: " + screen.query[:20] + "…",
                                    row=2, style=discord.ButtonStyle.secondary, custom_id=_id("search", here)))
    view.add_item(discord.ui.Button(label="Add a fact…", row=3, style=discord.ButtonStyle.success,
                                    custom_id=_id("add", here)))
    if screen.query:
        view.add_item(discord.ui.Button(label="Clear search", row=3, style=discord.ButtonStyle.secondary,
                                        custom_id=_id("clear", here)))
    view.add_item(discord.ui.Button(label="Close", row=3, style=discord.ButtonStyle.danger,
                                    custom_id=_id("close", here)))
    return view


def detail_view(fact: dict, screen: fact_browser.Screen) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    fid = fact["id"]
    make_public = fact["visibility"] != "public"
    view.add_item(discord.ui.Button(label="Edit…", style=discord.ButtonStyle.primary, row=0,
                                    custom_id=_id("dedit", screen, fid)))
    view.add_item(discord.ui.Button(label="Make public" if make_public else "Make owner only",
                                    style=discord.ButtonStyle.success if make_public else discord.ButtonStyle.secondary,
                                    row=0, custom_id=_id("dvis", screen, fid)))
    view.add_item(discord.ui.Button(label="Delete…", style=discord.ButtonStyle.danger, row=0,
                                    custom_id=_id("ddel", screen, fid)))
    view.add_item(discord.ui.Button(label="Change category…", style=discord.ButtonStyle.secondary, row=0,
                                    custom_id=_id("dcat", screen, fid)))
    view.add_item(discord.ui.Button(label="‹ Back to the list", style=discord.ButtonStyle.secondary, row=1,
                                    custom_id=_id("back", screen)))
    return view


# --- forms --------------------------------------------------------------------------------------
class EditModal(discord.ui.Modal):
    def __init__(self, screen: fact_browser.Screen, fact_id: int, current: str):
        super().__init__(title=f"Edit fact #{fact_id}"[:45], custom_id=_form_id("edit", screen, fact_id))
        self.add_item(discord.ui.TextInput(
            label="The fact, as it should be saved", custom_id="text", style=discord.TextStyle.paragraph,
            max_length=facts_store.MAX_FACT_LENGTH, default=current[:facts_store.MAX_FACT_LENGTH] or None))


class AddModal(discord.ui.Modal):
    def __init__(self, screen: fact_browser.Screen):
        topic = "" if screen.topic == "all" else f" ({screen.topic})"
        super().__init__(title=f"Add a fact{topic}"[:45], custom_id=_form_id("add", screen))
        self.add_item(discord.ui.TextInput(
            label="The fact", custom_id="text", style=discord.TextStyle.paragraph,
            max_length=facts_store.MAX_FACT_LENGTH, placeholder="e.g. I can start my internship in April 2027."))


class SearchModal(discord.ui.Modal):
    def __init__(self, screen: fact_browser.Screen):
        super().__init__(title="Search the facts", custom_id=_form_id("search", screen))
        self.add_item(discord.ui.TextInput(
            label="Words or a fact number", custom_id="q", max_length=fact_browser.MAX_QUERY, required=False,
            default=screen.query or None, placeholder="e.g. pizza or 18"))


class CategoryModal(discord.ui.Modal):
    def __init__(self, screen: fact_browser.Screen, fact_id: int):
        super().__init__(title="Change category", custom_id=_form_id("cat", screen, fact_id))
        self.add_item(discord.ui.TextInput(
            label="Genre > Sub-genre > Item", custom_id="path", max_length=130,
            placeholder="e.g. Food & Drink > Food > Dessert"))


# --- drawing --------------------------------------------------------------------------------------
async def _list_content(screen: fact_browser.Screen) -> tuple[str, discord.ui.View]:
    page = await asyncio.to_thread(fact_browser.load, screen)
    return fact_browser.list_text(screen, page), list_view(screen, page)


async def open_browser(channel) -> None:
    """Send a fresh browser (the first screen: all topics, all facts)."""
    text, view = await _list_content(fact_browser.Screen())
    await channel.send(text, view=view)


async def _show_list(interaction: discord.Interaction, screen: fact_browser.Screen) -> None:
    text, view = await _list_content(screen)
    if interaction.message is not None:
        await interaction.message.edit(content=text, view=view)


async def _show_fact(interaction: discord.Interaction, fact_id: int, screen: fact_browser.Screen,
                     note: str = "") -> bool:
    """Show one fact. False if it is gone (then the list is shown instead, with a note)."""
    fact = await asyncio.to_thread(fact_browser.get_active, fact_id)
    if fact is None:
        await _show_list(interaction, screen)
        await interaction.followup.send(f"Fact #{fact_id} isn't active any more (it may have been deleted).",
                                        ephemeral=True)
        return False
    text = await asyncio.to_thread(fact_browser.detail_text, fact)
    if interaction.message is not None:
        await interaction.message.edit(content=(text + (f"\n\n{note}" if note else ""))[:2000],
                                       view=detail_view(fact, screen))
    return True


async def _card(interaction: discord.Interaction, proposal, err: str, what: str) -> None:
    """Post the confirm card for a change, under the browser, and say so privately."""
    if proposal is None:
        await interaction.followup.send(f"⚠️ {err}", ephemeral=True)
        return
    await console_cards.show_fact_card(interaction.channel, proposal)
    await interaction.followup.send(f"{what} The card is below: nothing changes until you press its button.",
                                    ephemeral=True)


# --- buttons and forms ------------------------------------------------------------------------------
async def handle(interaction: discord.Interaction, area: str, action: str, rest: str) -> None:
    data = interaction.data or {}
    ident, _, encoded = rest.partition("|")
    screen = fact_browser.Screen.decode(encoded)
    fact_id = int(ident) if ident.isdigit() else 0

    # Forms that open at once (they need no database, or only a quick read: Discord allows 3 seconds).
    if area == "fb":
        if action == "search":
            await interaction.response.send_modal(SearchModal(screen))
            return
        if action == "add":
            await interaction.response.send_modal(AddModal(screen))
            return
        if action == "dcat":
            await interaction.response.send_modal(CategoryModal(screen, fact_id))
            return
        if action == "dedit":
            try:
                fact = await asyncio.wait_for(asyncio.to_thread(fact_browser.get_active, fact_id), 2)
            except Exception:
                fact = None
            current = (fact or {}).get("text") or ""
            if fact is None:
                await interaction.response.send_message(f"Fact #{fact_id} isn't active any more.", ephemeral=True)
                return
            await interaction.response.send_modal(EditModal(screen, fact_id, current))
            return

    await interaction.response.defer(ephemeral=(area == "fbm"))

    if area == "fbm":
        typed = console_chat.find_value(data.get("components") or [], "text") or ""
        if action == "search":
            query = fact_browser.clean_query(console_chat.find_value(data.get("components") or [], "q"))
            await _show_list(interaction, screen.with_(query=query, page=0))
        elif action == "add":
            hint = None if screen.topic == "all" else screen.topic
            proposal, err = await asyncio.to_thread(twin_write.propose_new, typed, hint)
            await _card(interaction, proposal, err, "📝 New fact.")
        elif action == "edit":
            proposal, err = await asyncio.to_thread(twin_write.propose_edit, fact_id, typed)
            await _card(interaction, proposal, err, f"✏️ Edit of fact #{fact_id}.")
        elif action == "cat":
            path = console_chat.find_value(data.get("components") or [], "path") or ""
            ok, msg, shown = await asyncio.to_thread(categories_store.assign_by_text, fact_id, path)
            await interaction.followup.send(msg, ephemeral=True)
            if ok:
                await _show_fact(interaction, fact_id, screen, note=f"📂 Category changed: **{shown}**")
        return

    if action == "topic":
        topic = (data.get("values") or ["all"])[0]
        await _show_list(interaction, screen.with_(topic=topic if topic in fact_browser.TOPIC_CHOICES else "all",
                                                   page=0))
    elif action in ("prev", "next"):
        await _show_list(interaction, screen.with_(page=max(0, screen.page + (1 if action == "next" else -1))))
    elif action == "vis":
        await _show_list(interaction, screen.next_filter())
    elif action == "clear":
        await _show_list(interaction, screen.with_(query="", page=0))
    elif action == "back":
        await _show_list(interaction, screen)
    elif action == "close":
        if interaction.message is not None:
            await interaction.message.edit(content=CLOSED, view=None)
    elif action == "open":
        values = data.get("values") or []
        if values and str(values[0]).isdigit():
            await _show_fact(interaction, int(values[0]), screen)
    elif action in ("dvis", "ddel"):
        fact = await asyncio.to_thread(fact_browser.get_active, fact_id)
        if fact is None:
            await _show_list(interaction, screen)
            await interaction.followup.send(f"Fact #{fact_id} isn't active any more.", ephemeral=True)
            return
        if action == "ddel":
            proposal, err = await asyncio.to_thread(twin_write.propose_delete, str(fact_id))
            await _card(interaction, proposal, err, f"🗑️ Delete of fact #{fact_id}.")
        else:
            target = "owner_only" if fact["visibility"] == "public" else "public"
            proposal, err = await asyncio.to_thread(twin_write.propose_visibility, str(fact_id), target)
            await _card(interaction, proposal, err, f"🔁 Visibility of fact #{fact_id}.")
