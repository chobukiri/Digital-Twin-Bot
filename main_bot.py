import asyncio
import logging
import re
import socket
import sys
import time
import discord
import requests

from database import get_setting, supabase_admin as supabase
import categories_store
import facts_store
import proposals_store
import review_board
import twin_core
import twin_memory
import vocab

logger = logging.getLogger(__name__)

DISCORD_BOT_TOKEN = get_setting("DISCORD_BOT_TOKEN")
GITHUB_TOKEN = get_setting("GITHUB_TOKEN")
GITHUB_USERNAME = get_setting("GITHUB_USERNAME") or "chobukiri"


def _parse_id(name: str) -> int | None:
    raw = get_setting(name)
    if raw and raw.isdigit():
        return int(raw)
    return None


# Only this Discord user, speaking in this one channel, can use the bot.
OWNER_DISCORD_ID = _parse_id("OWNER_DISCORD_ID")
CONSOLE_CHANNEL_ID = _parse_id("TWIN_CONSOLE_CHANNEL_ID")


def _is_authorized(message: discord.Message) -> bool:
    """Fail closed: unset IDs mean nobody is authorized."""
    if OWNER_DISCORD_ID is None or CONSOLE_CHANNEL_ID is None:
        return False
    return message.author.id == OWNER_DISCORD_ID and message.channel.id == CONSOLE_CHANNEL_ID

VALID_REPO_RE = re.compile(r"^[A-Za-z0-9._-]+$")

# 1. Enable Intents (only enable presences/members if toggled ON in Discord Developer Portal)
intents = discord.Intents.default()
intents.message_content = True

client = discord.Client(intents=intents)


def _insert_row(table: str, payload: dict[str, str]) -> None:
    if supabase is None:
        raise RuntimeError("Supabase client is not configured.")
    supabase.table(table).insert(payload).execute()


def _fetch_latest_commit(repo_name: str) -> requests.Response:
    headers = {"Accept": "application/vnd.github+json"}
    if GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {GITHUB_TOKEN}"
    url = f"https://api.github.com/repos/{GITHUB_USERNAME}/{repo_name}/commits"
    return requests.get(url, headers=headers, params={"per_page": 1}, timeout=10)


# ---------------------------------------------------------------------------
# Digital Twin commands and buttons (PLAN.md step 3; sections A, D, E, E2, F)
# ---------------------------------------------------------------------------
_CID = "tw"  # custom_id prefix for every Digital Twin button / menu / form

# Review cards live here (falls back to the console channel if not set).
REVIEW_CHANNEL_ID = _parse_id("TWIN_REVIEW_CHANNEL_ID") or CONSOLE_CHANNEL_ID
_ALLOWED_CHANNELS = {c for c in (CONSOLE_CHANNEL_ID, REVIEW_CHANNEL_ID) if c is not None}
_REVIEW_POLL_SEC = 45
_review_task: asyncio.Task | None = None


async def _send_chunks(channel, text: str) -> None:
    for chunk in twin_core.split_message(text):
        await channel.send(chunk)


def _proposal_view(proposal_id: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(
        label="Save", style=discord.ButtonStyle.success, custom_id=f"{_CID}:prop:approve:{proposal_id}"))
    view.add_item(discord.ui.Button(
        label="Cancel", style=discord.ButtonStyle.secondary, custom_id=f"{_CID}:prop:cancel:{proposal_id}"))
    return view


class _WriteTermModal(discord.ui.Modal):
    """'Write my own' form. The submission is handled in on_interaction."""

    def __init__(self, term_id: int):
        super().__init__(title="Write the term it means", custom_id=f"{_CID}:unkm:{term_id}")
        self.add_item(discord.ui.TextInput(
            label="What does it mean?", custom_id="term",
            placeholder="e.g. internship, projects, food preferences", max_length=60,
        ))


def _topic_picker_view(term_id: int, term: str) -> discord.ui.View:
    """Shown when the typed term is new: which topic does it belong to?"""
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Select(
        placeholder="Which topic does it belong to?",
        custom_id=f"{_CID}:unk:newterm:{term_id}|{term}",
        options=[discord.SelectOption(label=t, value=t) for t in facts_store.TOPICS],
    ))
    return view


def _find_value(node, key: str = "term") -> str | None:
    """Pull a text-input value out of a modal submission, whatever its nesting."""
    if isinstance(node, dict):
        if node.get("custom_id") == key and "value" in node:
            return node["value"]
        node = list(node.values())
    if isinstance(node, list):
        for child in node:
            found = _find_value(child, key)
            if found is not None:
                return found
    return None


async def _review_loop() -> None:
    """Posts new review cards by itself, so the owner only has to open the channel."""
    verify = True  # first pass also re-posts any card deleted while the bot was offline
    while True:
        try:
            await review_board.expire_due(client, REVIEW_CHANNEL_ID)  # 48h auto-ignore
            await review_board.sync(client, REVIEW_CHANNEL_ID, verify=verify)
        except Exception:
            logger.exception("Review sync failed")
        verify = False
        await asyncio.sleep(_REVIEW_POLL_SEC)


# --- Chat memory: follow-up questions ("what about dessert?") need the last few turns -------
_chat_lock = asyncio.Lock()  # replies stay in order even if messages arrive quickly
_chat_history: list[dict[str, str]] = []
_CHAT_IDLE_SEC = 30 * 60  # a chat idle for 30 minutes starts fresh
_chat_last_used = 0.0


def _recent_history() -> list[dict[str, str]]:
    if _chat_history and time.monotonic() - _chat_last_used > _CHAT_IDLE_SEC:
        _chat_history.clear()
    return list(_chat_history)


def _remember(question: str, reply_text: str) -> None:
    global _chat_last_used
    _chat_history.extend([
        {"role": "user", "content": question},
        {"role": "assistant", "content": reply_text},
    ])
    del _chat_history[:-twin_core.HISTORY_TURNS * 2]  # bounded
    _chat_last_used = time.monotonic()


async def _answer_in_channel(message: discord.Message, text: str, audience: str) -> None:
    """Answer one chat message (free chat or !ask) and post any follow-up prompts."""
    async with _chat_lock:
        history = _recent_history() if audience == "owner" else None
        try:
            async with message.channel.typing():
                reply = await asyncio.to_thread(twin_core.answer_question, text, audience, history=history)
        except Exception as exc:
            logger.exception("answer_question failed")
            await message.channel.send(f"❌ Something went wrong: {type(exc).__name__}")
            return
        prefix = "" if audience == "owner" else "👀 _Preview: what a visitor would see_\n"
        await _send_chunks(message.channel, prefix + reply.render())
        if audience == "owner":
            _remember(text, reply.text)
        if reply.kind == "not_understood" and reply.unknown_terms:
            await review_board.sync(client, REVIEW_CHANNEL_ID)  # card appears right away
        if reply.offer_answer_topic:
            await _post_answer_offer(
                message.channel,
                "💡 No stored fact answered that. Want to teach the answer? (optional)",
                reply.offer_answer_topic, text,
            )
        elif reply.offer_more_question and reply.offer_more_topic:
            await _post_answer_offer(
                message.channel,
                "➕ Want to add another answer to this? (optional)",
                reply.offer_more_topic, reply.offer_more_question, more=True,
            )


async def _handle_twin_command(message: discord.Message, cmd: str, arg: str) -> bool:
    """Returns True if the command was a Digital Twin command."""
    if cmd in ("!ask", "!askpublic"):
        if not arg:
            await message.channel.send(f"⚠️ Use: `{cmd} <question>`")
            return True
        await _answer_in_channel(message, arg, "owner" if cmd == "!ask" else "public")
        return True

    if cmd == "!newchat":
        _chat_history.clear()
        await message.channel.send("🧹 Fresh start. I've forgotten the last few messages.")
        return True

    if cmd == "!alias":
        alias, sep, canonical = arg.partition("=")
        if not sep or not alias.strip() or not canonical.strip():
            await message.channel.send("⚠️ Use: `!alias <word> = <term>`  e.g. `!alias industrial training = internship`")
            return True
        proposal, err = await asyncio.to_thread(twin_core.propose_alias, alias, canonical)
        if err:
            await message.channel.send(f"⚠️ {err}")
            return True
        sent = await message.channel.send(
            twin_core.describe_alias_proposal(proposal), view=_proposal_view(proposal["id"])
        )
        # Remember the message so it can be auto-ignored after 48 hours.
        await asyncio.to_thread(proposals_store.set_message, proposal["id"], message.channel.id, sent.id)
        return True

    if cmd in ("!categories", "!setcat", "!movecat", "!renamecat"):
        fn = {
            "!categories": lambda: twin_core.cmd_categories(),
            "!setcat": lambda: twin_core.cmd_setcat(arg),
            "!movecat": lambda: twin_core.cmd_movecat(arg),
            "!renamecat": lambda: twin_core.cmd_renamecat(arg),
        }[cmd]
        try:
            text = await asyncio.to_thread(fn)
        except Exception as exc:
            logger.exception("%s failed", cmd)
            text = f"❌ Something went wrong: {type(exc).__name__}"
        await _send_chunks(message.channel, text)
        return True

    if cmd == "!unknown":
        count = await review_board.sync(client, REVIEW_CHANNEL_ID, verify=True)
        if count == 0:
            await message.channel.send("🎉 No words waiting for review.")
        else:
            where = "this channel" if REVIEW_CHANNEL_ID == message.channel.id else f"<#{REVIEW_CHANNEL_ID}>"
            await message.channel.send(f"📝 {count} word(s) waiting for review in {where}.")
        return True

    return False


async def _finish_proposal(interaction: discord.Interaction, result: str) -> None:
    """Show the outcome of an alias proposal. Errors keep the buttons so the owner can retry."""
    if result.startswith("❌"):
        await interaction.followup.send(result, ephemeral=True)
        return
    original = interaction.message.content if interaction.message else ""
    await interaction.message.edit(content=f"{original}\n\n{result}", view=None)


def _answer_view(proposal_id: int, more: bool = False) -> discord.ui.View:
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
        custom_id=f"{_CID}:ans:owner_only:{proposal_id}"))
    view.add_item(discord.ui.Button(
        label=labels[1], style=discord.ButtonStyle.success,
        custom_id=f"{_CID}:ans:public:{proposal_id}"))
    view.add_item(discord.ui.Button(
        label=labels[2], style=discord.ButtonStyle.secondary,
        custom_id=f"{_CID}:ans:ignore:{proposal_id}"))
    return view


class _AnswerModal(discord.ui.Modal):
    """The answer form. Visibility was chosen by the button that opened it."""

    def __init__(self, visibility: str, proposal_id: int):
        super().__init__(title="Teach the answer", custom_id=f"{_CID}:ansm:{visibility}:{proposal_id}")
        self.add_item(discord.ui.TextInput(
            label="What should the bot say?", custom_id="answer",
            style=discord.TextStyle.paragraph, max_length=750,  # + the question must fit 1000 chars
            placeholder="e.g. My favourite pizza topping is pepperoni.",
        ))


async def _post_answer_offer(channel, text: str, topic: str, question: str, more: bool = False) -> None:
    """Post a tracked 'teach the answer' prompt (auto-ignored after 48 hours)."""
    proposal = await asyncio.to_thread(twin_core.create_answer_offer, topic, question, more)
    sent = await channel.send(text, view=_answer_view(proposal["id"], more))
    await asyncio.to_thread(proposals_store.set_message, proposal["id"], channel.id, sent.id)


async def _finish_unknown(interaction: discord.Interaction, term_id: int, ok: bool, msg: str) -> None:
    """Failure: explain and keep the card. Success: remove the card, then offer to teach the answer."""
    if not ok:
        await interaction.followup.send(msg, ephemeral=True)
        return
    row = await asyncio.to_thread(vocab.get_unknown, term_id)
    if row:
        await review_board.delete_card(client, REVIEW_CHANNEL_ID, row)
    await interaction.followup.send(msg, ephemeral=True)
    topic = twin_core.answer_topic_for(row.get("mapped_to")) if row else None
    if topic:
        channel = client.get_channel(REVIEW_CHANNEL_ID) or interaction.channel
        await _post_answer_offer(
            channel,
            f"💡 Want to teach the answer for **{row['term']}**? (optional)",
            topic, row.get("example_question") or row["term"],  # keep the real question with the answer
        )


def _category_view(fact_id: int) -> discord.ui.View:
    """One button on a saved answer, so a wrong category can be fixed right away."""
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(
        label="Change category", style=discord.ButtonStyle.secondary,
        custom_id=f"{_CID}:cat:change:{fact_id}"))
    return view


class _CategoryModal(discord.ui.Modal):
    def __init__(self, fact_id: int):
        super().__init__(title="Change category", custom_id=f"{_CID}:catm:change:{fact_id}")
        self.add_item(discord.ui.TextInput(
            label="Genre > Sub-genre > Item", custom_id="path", max_length=130,
            placeholder="e.g. Food & Drink > Food > Dessert",
        ))


async def _finish_answer(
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
    view = _category_view(fact_id) if fact_id else None
    await interaction.message.edit(content=f"{original}\n\n{msg}", view=view)


@client.event
async def on_interaction(interaction: discord.Interaction):
    data = interaction.data or {}
    custom_id = str(data.get("custom_id", ""))
    if not custom_id.startswith(f"{_CID}:"):
        return
    if (
        OWNER_DISCORD_ID is None
        or interaction.user.id != OWNER_DISCORD_ID
        or interaction.channel_id not in _ALLOWED_CHANNELS
    ):
        await interaction.response.send_message("Only the owner can use these controls.", ephemeral=True)
        return

    # custom_id shapes:  tw:<area>:<action>:<id>[|<extra>]   and   tw:unkm:<id>  (form)
    parts = custom_id.split(":", 3)
    area = parts[1] if len(parts) > 1 else ""
    if area == "unkm":
        action, rest = "", (parts[2] if len(parts) > 2 else "")
    else:
        action = parts[2] if len(parts) > 2 else ""
        rest = parts[3] if len(parts) > 3 else ""
    if area in ("cat", "catm"):  # 'Change category' button and its form
        try:
            fact_id = int(rest)
        except ValueError:
            return
        try:
            if area == "cat":
                await interaction.response.send_modal(_CategoryModal(fact_id))
            else:
                await interaction.response.defer(ephemeral=True)
                typed = _find_value(data.get("components") or [], "path") or ""
                ok, msg, _path = await asyncio.to_thread(categories_store.assign_by_text, fact_id, typed)
                await interaction.followup.send(msg, ephemeral=True)
                if ok and interaction.message is not None:
                    await interaction.message.edit(
                        content=f"{interaction.message.content}\n📂 Category changed: **{_path}**")
        except Exception as exc:
            logger.exception("Category change %s failed", custom_id)
            text = f"❌ Something went wrong: {type(exc).__name__}"
            if interaction.response.is_done():
                await interaction.followup.send(text, ephemeral=True)
            else:
                await interaction.response.send_message(text, ephemeral=True)
        return

    if area in ("ans", "ansm"):  # 'teach the answer' prompt: buttons and form
        try:
            proposal_id = int(rest)
        except ValueError:
            await interaction.response.send_message(
                "This prompt is from an older version. Ask the question again to get a new one.",
                ephemeral=True)
            return
        try:
            if area == "ans" and action in ("owner_only", "public"):
                await interaction.response.send_modal(_AnswerModal(action, proposal_id))
            elif area == "ans" and action == "ignore":
                await interaction.response.defer()
                ok, msg = await asyncio.to_thread(twin_core.ignore_answer_offer, proposal_id)
                await _finish_answer(interaction, ok, msg)
            elif area == "ansm":
                await interaction.response.defer(ephemeral=True)
                answer = _find_value(data.get("components") or [], "answer") or ""
                ok, msg, fact_id = await asyncio.to_thread(
                    twin_core.resolve_answer_offer, proposal_id, action, answer)
                await _finish_answer(interaction, ok, msg, fact_id)
        except Exception as exc:
            logger.exception("Answer prompt %s failed", custom_id)
            text = f"❌ Something went wrong: {type(exc).__name__}"
            if interaction.response.is_done():
                await interaction.followup.send(text, ephemeral=True)
            else:
                await interaction.response.send_message(text, ephemeral=True)
        return

    id_text, _, extra = rest.partition("|")
    try:
        obj_id = int(id_text)
    except ValueError:
        return

    try:
        if area == "unk" and action == "write":
            await interaction.response.send_modal(_WriteTermModal(obj_id))
            return

        if area == "unkm":
            await interaction.response.defer(ephemeral=True)
        else:
            await interaction.response.defer()

        if area == "prop" and action in ("approve", "cancel"):
            fn = twin_core.apply_proposal if action == "approve" else twin_core.cancel_proposal
            await _finish_proposal(interaction, await asyncio.to_thread(fn, obj_id))
        elif area == "unk" and action == "map":
            chosen = (data.get("values") or [""])[0]
            ok, msg = await asyncio.to_thread(twin_core.map_unknown, obj_id, chosen)
            await _finish_unknown(interaction, obj_id, ok, msg)
        elif area == "unk" and action == "accept":
            ok, msg = await asyncio.to_thread(twin_core.accept_suggestion, obj_id)
            await _finish_unknown(interaction, obj_id, ok, msg)
        elif area == "unk" and action == "ignore":
            ok, msg = await asyncio.to_thread(twin_core.ignore_unknown, obj_id)
            await _finish_unknown(interaction, obj_id, ok, msg)
        elif area == "unk" and action == "newterm":
            topic = (data.get("values") or [""])[0]
            ok, msg = await asyncio.to_thread(twin_core.map_unknown_new_term, obj_id, extra, topic)
            await _finish_unknown(interaction, obj_id, ok, msg)
        elif area == "unkm":
            typed = _find_value(data.get("components") or []) or ""
            status, msg = await asyncio.to_thread(twin_core.map_unknown_typed, obj_id, typed)
            if status == "need_topic":
                await interaction.followup.send(
                    f"I don't know **{msg}** yet. Which topic does it belong to?",
                    view=_topic_picker_view(obj_id, msg), ephemeral=True,
                )
            else:
                await _finish_unknown(interaction, obj_id, status in ("done", "stale"), msg)
    except Exception as exc:
        logger.exception("Interaction %s failed", custom_id)
        text = f"❌ Something went wrong: {type(exc).__name__}"
        if interaction.response.is_done():
            await interaction.followup.send(text, ephemeral=True)
        else:
            await interaction.response.send_message(text, ephemeral=True)


@client.event
async def on_ready():
    print("✅ Digital Twin Bridge is ONLINE!")
    print(f"Logged in successfully as {client.user}")

    global _review_task
    if _review_task is None or _review_task.done():  # on_ready can fire again after reconnects
        _review_task = asyncio.create_task(_review_loop())


@client.event
async def on_message(message):
    if message.author.bot:
        return

    if not _is_authorized(message):
        # Silently ignore everyone except the owner in the console channel.
        return

    content = message.content.strip()
    if not content:
        return  # attachments, stickers, etc.
    if not content.startswith("!"):
        await _answer_in_channel(message, content[:1000], "owner")  # free chat, no command needed
        return

    cmd, _, arg = content.partition(" ")
    arg = arg.strip()

    if await _handle_twin_command(message, cmd, arg):
        return

    # 1. Status Command
    if cmd == "!status":
        db_state = "Supabase Connected" if supabase is not None else "Supabase Disconnected"
        await message.channel.send(f"🟢 System Online. {db_state}.")

    # 2. Log Command
    elif cmd == "!log":
        if not arg:
            await message.channel.send("⚠️ **Format Error.** Use: `!log <event or note>`")
            return
        try:
            await asyncio.to_thread(
                _insert_row,
                "analytics_log",
                {"event_type": "Discord Command", "topic_tag": arg},
            )
            await message.channel.send(f"💾 Logged to Analytics: `{arg}`")
        except Exception as exc:
            logger.exception("Failed to log analytics event")
            await message.channel.send(f"❌ Database error: {type(exc).__name__}")

    # 3. Journal Command
    elif cmd == "!journal":
        parts = [piece.strip() for piece in arg.split("|", 2)]
        if len(parts) != 3 or not all(parts):
            await message.channel.send("⚠️ **Format Error.** Use: `!journal Phase | Concept | Learnings`")
            return
        try:
            await asyncio.to_thread(
                _insert_row,
                "engineering_journal",
                {
                    "development_phase": parts[0],
                    "core_concept": parts[1],
                    "key_learnings": parts[2],
                },
            )
            await message.channel.send(f"📓 **Journal Entry Secured!**\n**Phase:** {parts[0]}")
        except Exception as exc:
            logger.exception("Failed to save journal entry")
            await message.channel.send(f"❌ Database error: {type(exc).__name__}")

    # 4. Vault Command
    elif cmd == "!vault":
        parts = [piece.strip() for piece in arg.split("|", 2)]
        if len(parts) != 3 or not all(parts):
            await message.channel.send("⚠️ **Format Error.** Use: `!vault Language | Code | Summary`")
            return
        try:
            await asyncio.to_thread(
                _insert_row,
                "code_vault",
                {
                    "language": parts[0],
                    "code_snippet": parts[1],
                    "ai_summary": parts[2],
                },
            )
            await message.channel.send(f"🔐 **Code secured in the Vault!**\n**Language:** {parts[0]}")
        except Exception as exc:
            logger.exception("Failed to save vault entry")
            await message.channel.send(f"❌ Database error: {type(exc).__name__}")

    # 5. Teach Digital Twin Command
    elif cmd == "!teach":
        if not arg:
            await message.channel.send(
                "⚠️ **Format Error.** Use `!teach <style note>` or `!teach <question> | <how I reply>`"
            )
            return
        try:
            if "|" in arg:
                q_part, a_part = [p.strip() for p in arg.split("|", 1)]
                if not q_part or not a_part:
                    await message.channel.send("⚠️ Use `!teach <question> | <how I reply>`")
                    return
                await asyncio.to_thread(twin_memory.add_reply_example, q_part, a_part, True)
                await message.channel.send(f"🧠 **Learned reply example!**\n**Prompt:** {q_part}")
            else:
                await asyncio.to_thread(twin_memory.add_style_trait, arg, True)
                await message.channel.send(f"🧠 **Learned reply style:** `{arg}`")
        except Exception as exc:
            logger.exception("Failed to save Twin training entry")
            await message.channel.send(f"❌ Training error: {type(exc).__name__}")

    # 6. GitHub Command
    elif cmd == "!github":
        if not arg or not VALID_REPO_RE.fullmatch(arg):
            await message.channel.send("⚠️ **Format Error.** Use: `!github <repo-name>`")
            return

        try:
            response = await asyncio.to_thread(_fetch_latest_commit, arg)

            if response.status_code == 200:
                commits = response.json()
                if not commits:
                    await message.channel.send(f"ℹ️ Repository `{arg}` has no commits yet.")
                    return

                latest_commit = commits[0]["commit"]["message"].splitlines()[0]
                commit_url = commits[0]["html_url"]

                await asyncio.to_thread(
                    _insert_row,
                    "code_vault",
                    {
                        "language": "GitHub Update",
                        "code_snippet": commit_url,
                        "ai_summary": f"Latest commit in {arg}: {latest_commit}",
                    },
                )

                await message.channel.send(
                    f"🐙 **GitHub Synced!** Logged latest commit for `{arg}` to the Vault."
                )
            else:
                await message.channel.send(
                    f"⚠️ **GitHub Error {response.status_code}:** Could not fetch commits for `{arg}`."
                )

        except Exception as exc:
            logger.exception("Failed to fetch GitHub commit")
            await message.channel.send(f"❌ Connection error: {type(exc).__name__}")


# Single-instance lock: holding a local port means "the bot is running".
# The OS releases the port when the process exits, even after a crash,
# so there is no stale lock file to clean up.
_INSTANCE_LOCK_PORT = 47831
_instance_lock: socket.socket | None = None


def _acquire_single_instance_lock() -> socket.socket | None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", _INSTANCE_LOCK_PORT))
        sock.listen(1)
        return sock
    except OSError:
        sock.close()
        return None


if __name__ == "__main__":
    _instance_lock = _acquire_single_instance_lock()
    if _instance_lock is None:
        print("The Discord bot is already running. Stop the other copy first, then start again.")
        sys.exit(1)

    if not DISCORD_BOT_TOKEN:
        raise RuntimeError("DISCORD_BOT_TOKEN is not set in .env.")
    if OWNER_DISCORD_ID is None or CONSOLE_CHANNEL_ID is None:
        raise RuntimeError(
            "OWNER_DISCORD_ID and TWIN_CONSOLE_CHANNEL_ID must be set in .env "
            "(numeric Discord IDs). The bot refuses to start without them."
        )
    client.run(DISCORD_BOT_TOKEN)
