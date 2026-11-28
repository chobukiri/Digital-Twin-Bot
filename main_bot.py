import asyncio
import logging
import os
import re
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
import discord
import requests

from database import get_setting, supabase_admin as supabase
from database import supabase_admin as supabase_admin_client
import bot_control
import categories_store
import command_menu
import facts_store
import interview
import power_events
import proposals_store
import review_board
import status_store
import twin_core
import twin_write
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


def _with_category_line(content: str, path: str | None) -> str:
    """The message with ONE 'Category changed' line (audit B13: it used to grow with every change)."""
    kept = [line for line in (content or "").splitlines() if not line.startswith("📂 Category changed:")]
    tail = f"\n📂 Category changed: **{path}**"
    return "\n".join(kept)[: 2000 - len(tail)] + tail


_SOLO_SERVER_MEMBERS = 2  # the owner and this bot (the Twin Power app adds no member)


def _visible_to_everyone() -> list[str]:
    """Console / review channels that @everyone can view (audit P10). Unknown = not reported."""
    exposed = []
    for channel_id in sorted(_ALLOWED_CHANNELS):
        channel = client.get_channel(channel_id)
        guild = getattr(channel, "guild", None)
        if channel is None or guild is None:
            continue
        if (getattr(guild, "member_count", None) or 0) <= _SOLO_SERVER_MEMBERS:
            continue  # only the owner and this bot are in the server: nobody else can look
        try:
            if channel.permissions_for(guild.default_role).view_channel:
                exposed.append(f"<#{channel_id}>")
        except Exception:
            logger.warning("Could not check who can see channel %s", channel_id)
    return exposed


def _status_report() -> str:
    """!status: a real check of each part, not just 'a client object exists'."""
    import llm
    lines = [f"🤖 **Status** · bot is {_mode}, running since <t:{int(_started_at)}:R>"]
    try:
        facts = facts_store.list_facts(status="active")
        public = sum(1 for f in facts if f["visibility"] == "public")
        lines.append(f"🗄️ Database: ✅ {len(facts)} active facts ({public} public, {len(facts) - public} owner only)")
    except Exception as exc:
        lines.append(f"🗄️ Database: ❌ {type(exc).__name__}")
    try:
        lines.append(f"⏳ Waiting for a decision: {len(proposals_store.list_pending())} card(s), "
                     f"{len(vocab.list_pending_unknown(25))} word(s)")
    except Exception as exc:
        lines.append(f"⏳ Pending: ❌ {type(exc).__name__}")
    lines.append(f"🧠 Language model: {'✅ key set' if llm.is_configured() else '❌ no GEMINI_API_KEY'}"
                 f" ({llm.provider_name()})")
    review = "this channel" if REVIEW_CHANNEL_ID == CONSOLE_CHANNEL_ID else f"<#{REVIEW_CHANNEL_ID}>"
    lines.append(f"📝 Review cards go to {review}.")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Power (bot_control.py): on / sleep / off, quit, restart, notifications, crash + PC sleep detection
# ---------------------------------------------------------------------------
_mode = "on"                 # on | sleep | off.  ("quit" means the program exits.)
_restart_requested = False
_announced = False
_stopping = False
_exit_task: asyncio.Task | None = None
_status_task: asyncio.Task | None = None
_main_loop: asyncio.AbstractEventLoop | None = None
_started_at = time.time()
_STATUS_EVERY_SEC = 15       # heartbeat to Supabase (for /bot) and the local crash marker
_SLEEP_GAP_SEC = 90          # the clock jumped this much more than expected: the PC was asleep
_DB_TIMEOUT_SEC = 10         # give up on one status write rather than wait for the client's 120 s
_DB_FAILS_BEFORE_NOTICE = 3  # about 45 seconds of failed status writes
_db_failures = 0
_db_down_since: float | None = None
_db_notified = False


def _control_view(mode: str) -> discord.ui.View:
    view = discord.ui.View(timeout=None)

    def button(label: str, style: discord.ButtonStyle, act: str) -> None:
        view.add_item(discord.ui.Button(label=label, style=style, custom_id=f"{_CID}:ctl:{act}:0"))

    if mode == "sleep":
        button("Wake up", discord.ButtonStyle.success, "wake")
    elif mode == "off":
        button("Turn on", discord.ButtonStyle.success, "wake")
    else:
        button("Sleep", discord.ButtonStyle.primary, "sleep")
        button("Restart", discord.ButtonStyle.secondary, "restart")
        button("Turn off", discord.ButtonStyle.danger, "off")
    button("Close", discord.ButtonStyle.secondary, "close")
    return view


def _off_confirm_view() -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    for label, style, act in (
        ("Turn off", discord.ButtonStyle.danger, "offyes"),
        ("Quit completely", discord.ButtonStyle.danger, "quityes"),
        ("Cancel", discord.ButtonStyle.secondary, "cancel"),
    ):
        view.add_item(discord.ui.Button(label=label, style=style, custom_id=f"{_CID}:ctl:{act}:0"))
    return view


def _panel_text() -> str:
    return {"sleep": bot_control.PANEL_ASLEEP, "off": "🔴 **Bot panel** · off"}.get(_mode, bot_control.PANEL_ON)


async def _notify(text: str, ping: bool = True, attempts: int = 1):
    """Post in the console channel. ping=True mentions the owner, so the phone gets a notification."""
    prefix = f"<@{OWNER_DISCORD_ID}> " if ping and OWNER_DISCORD_ID else ""
    for attempt in range(attempts):
        channel = client.get_channel(CONSOLE_CHANNEL_ID)
        if channel is not None:
            try:
                return await channel.send(
                    prefix + text, allowed_mentions=discord.AllowedMentions(users=True, everyone=False, roles=False))
            except (discord.HTTPException, OSError) as exc:
                logger.warning("Could not post a notice: %s", type(exc).__name__)
        if attempt + 1 < attempts:
            await asyncio.sleep(3)
    return None


async def _set_mode(mode: str) -> None:
    global _mode
    _mode = mode
    try:
        if mode == "sleep":
            await client.change_presence(status=discord.Status.idle, activity=discord.Game("sleeping"))
        elif mode == "off":
            await client.change_presence(status=discord.Status.invisible)  # looks offline
        else:
            await client.change_presence(status=discord.Status.online, activity=None)
    except Exception:
        logger.warning("Could not update the bot's presence")
    try:
        await asyncio.wait_for(asyncio.to_thread(status_store.heartbeat, mode), _DB_TIMEOUT_SEC)
    except Exception:
        logger.warning("Could not record the bot's state")


async def _turn_on(channel=None, how: str = "") -> None:
    """From sleep or off to on. Turning on from off is a power change, so it notifies."""
    was = _mode
    await _set_mode("on")
    if was == "off":
        await _notify(bot_control.MSG_ON + how)
    elif was == "sleep" and channel is not None:
        await channel.send(bot_control.MSG_WOKE)


async def _exit_soon(restart: bool, delay: float = 1.5) -> None:
    """Close the connection a moment later, so the reply that triggered this is delivered first."""
    global _restart_requested
    _restart_requested = restart
    await asyncio.sleep(delay)
    await client.close()  # makes client.run() return; the restart (if any) happens after that


def _schedule_exit(restart: bool, delay: float = 1.5) -> None:
    global _exit_task
    _exit_task = asyncio.create_task(_exit_soon(restart, delay))


async def _quit(text: str, note: str, attempts: int = 1) -> None:
    """The program stops: say why (with a ping), record it, then exit. Only the PC can start it again."""
    global _stopping
    if _stopping:
        return
    _stopping = True
    try:
        await asyncio.wait_for(_notify(text, attempts=attempts), timeout=5 + 3 * attempts)
    except Exception:
        logger.warning("The quit notice was not delivered")
    try:
        await asyncio.wait_for(asyncio.to_thread(status_store.mark_quit, note), timeout=4)
    except Exception:
        logger.warning("Could not record the quit")
    status_store.clear_marker()
    _schedule_exit(restart=False, delay=0.3)


def _on_power_event(kind: str) -> None:
    """Called by power_events in its own thread just before the PC sleeps or shuts down."""
    loop = _main_loop
    if loop is None or loop.is_closed() or _stopping:
        return
    text = bot_control.MSG_PC_SLEEP if kind == "sleep" else bot_control.MSG_PC_SHUTDOWN
    future = asyncio.run_coroutine_threadsafe(_quit(text, f"PC {kind}"), loop)
    try:
        future.result(timeout=6)  # Windows waits only a few seconds
    except Exception:
        logger.warning("The %s notice did not finish in time", kind)


async def _db_health(ok: bool, where: str = "") -> None:
    """Audit B8: background database failures used to show only in bot.log. Now the owner gets one
    notice when the database has been unreachable for a while, and one when it is back."""
    global _db_failures, _db_down_since, _db_notified
    if ok:
        if _db_notified:
            await _notify(f"✅ **The database is reachable again** (it was down since <t:{int(_db_down_since or 0)}:t>).",
                          ping=False)
        _db_failures, _db_down_since, _db_notified = 0, None, False
        return
    _db_failures += 1
    _db_down_since = _db_down_since or _wall_clock()
    if _db_failures >= _DB_FAILS_BEFORE_NOTICE and not _db_notified:
        _db_notified = True
        await _notify(f"⚠️ **I can't reach the database** (since <t:{int(_db_down_since)}:R>, {where}). "
                      "Facts can't be read or saved until it's back. I'll say when it is.")


def _wall_clock() -> float:
    return time.time()  # its own function so tests can move the clock


def _slept(before: float, after: float) -> bool:
    """Did the clock jump across one asyncio.sleep(_STATUS_EVERY_SEC)? Then the PC was asleep."""
    return after - before > _STATUS_EVERY_SEC + _SLEEP_GAP_SEC


async def _status_loop() -> None:
    """Heartbeat for /bot, the crash marker, /bot start requests, and 'the PC was asleep' detection.

    Only the sleep itself is timed (audit B1). A slow or hanging database call must never look like
    a clock jump: it used to count too, so a Wi-Fi drop made the bot quit with "the PC was asleep".
    """
    while not _stopping:
        before = _wall_clock()
        await asyncio.sleep(_STATUS_EVERY_SEC)
        now = _wall_clock()
        if _slept(before, now):
            # The PC slept without telling us first. The owner wants the bot off after a sleep.
            await _quit(bot_control.msg_was_asleep(before), "PC was asleep", attempts=10)
            return
        status_store.write_marker(_started_at, now)
        try:
            written = await asyncio.wait_for(asyncio.to_thread(status_store.heartbeat, _mode), _DB_TIMEOUT_SEC)
            await _db_health(bool(written), "status updates fail")
            asked = await asyncio.wait_for(asyncio.to_thread(status_store.take_start_request), _DB_TIMEOUT_SEC)
            if asked and _mode != "on" and not _stopping:
                await _turn_on(how=" (turned on with `/bot start`)")
        except asyncio.TimeoutError:
            logger.warning("The database did not answer the status update within %s s", _DB_TIMEOUT_SEC)
            await _db_health(False, "status updates time out")
        except Exception:
            logger.exception("Status update failed")
            await _db_health(False, "status updates fail")


async def _open_panel(channel) -> None:
    """The owner typed 'bot panel'. Opening the panel also turns a sleeping or turned-off bot on."""
    was = _mode
    if was == "sleep":
        await _set_mode("on")
        await channel.send(f"{bot_control.MSG_WOKE}\n{bot_control.PANEL_ON}", view=_control_view("on"))
        return
    if was == "off":
        await _turn_on()
    await channel.send(bot_control.PANEL_ON, view=_control_view("on"))


async def _start_typed(channel) -> None:
    """The owner typed 'start bot'."""
    if _mode == "on":
        await channel.send(bot_control.MSG_ALREADY_ON)
    else:
        await _turn_on(channel)


async def _handle_control_interaction(interaction: discord.Interaction, action: str) -> None:
    await interaction.response.defer()
    message = interaction.message
    action = {"shutdown": "off", "shutdownyes": "quityes"}.get(action, action)  # panels from older versions
    if action == "sleep":
        await _set_mode("sleep")
        await message.edit(content=bot_control.PANEL_ASLEEP, view=_control_view("sleep"))
    elif action == "wake":
        was = _mode
        await message.edit(content=bot_control.PANEL_CLOSED, view=None)  # the panel just closes
        if was == "off":
            await _turn_on()
        else:
            await _set_mode("on")
            await interaction.channel.send(bot_control.MSG_WOKE)
    elif action == "cancel":
        await message.edit(content=_panel_text(), view=_control_view(_mode))
    elif action == "restart":
        await message.edit(content=bot_control.MSG_RESTART, view=None)
        await _save_interview_before_exit()
        _schedule_exit(restart=True)
    elif action == "close":  # only hides the panel; the mode stays as it is
        await message.edit(
            content=bot_control.PANEL_CLOSED_ASLEEP if _mode == "sleep" else bot_control.PANEL_CLOSED, view=None)
    elif action == "off":
        await message.edit(content=bot_control.MSG_ASK_OFF, view=_off_confirm_view())
    elif action == "offyes":
        await message.edit(content=bot_control.PANEL_CLOSED, view=None)
        await _set_mode("off")
        await _notify(bot_control.MSG_OFF)
    elif action == "quityes":
        await message.edit(content=bot_control.PANEL_CLOSED, view=None)
        await _save_interview_before_exit()
        await _quit(bot_control.MSG_QUIT, "quit from Discord")


async def _finish_idle_interview() -> None:
    """Audit B14: after 30 idle minutes the answers go to the review, which is stored in the database,
    instead of waiting in memory for the next message (a restart used to lose them)."""
    if _interview is None or not _interview.idle:
        return
    channel = client.get_channel(CONSOLE_CHANNEL_ID)
    if channel is None:
        return
    try:
        async with _chat_lock:
            if _interview is not None and _interview.idle:
                await _interview_finish(channel, idle=True)
    except Exception:
        logger.exception("Finishing an idle interview failed")


async def _save_interview_before_exit() -> None:
    """Quit or Restart while interviewing: post the review first, so the answers survive (B14)."""
    if _interview is None or not _interview.answers:
        return
    channel = client.get_channel(CONSOLE_CHANNEL_ID)
    if channel is None:
        return
    try:
        await asyncio.wait_for(_chat_lock.acquire(), 10)
    except asyncio.TimeoutError:
        logger.warning("Could not save the interview before stopping (chat busy)")
        return
    try:
        await asyncio.wait_for(_interview_finish(
            channel, head="⏸️ **Interview ended because the bot is stopping.** Review your answers below; "
                          "this review survives the restart."), 60)
    except Exception:
        logger.exception("Saving the interview before stopping failed")
    finally:
        _chat_lock.release()


async def _review_loop() -> None:
    """Posts new review cards by itself, so the owner only has to open the channel."""
    verify = True  # first pass also re-posts any card deleted while the bot was offline
    while True:
        await _finish_idle_interview()
        if _mode == "on":  # asleep or off means no new cards and nothing expired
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


def _preview_note(audience: str, reply: twin_core.TwinReply) -> str:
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


async def _answer_unlocked(channel, text: str, audience: str) -> None:
    """Answer one question and post any follow-up prompts. Caller holds _chat_lock."""
    history = _recent_history() if audience == "owner" else None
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
    await _send_chunks(channel, prefix + reply.render() + _preview_note(audience, reply))
    if audience == "owner":
        _remember(text, reply.text)
    if reply.kind == "not_understood" and reply.unknown_terms:
        await review_board.sync(client, REVIEW_CHANNEL_ID)  # card appears right away
    if reply.offer_answer_topic:
        await _post_answer_offer(
            channel,
            "💡 No stored fact answered that. Want to teach the answer? (optional)",
            reply.offer_answer_topic, text,
        )
    elif reply.offer_more_question and reply.offer_more_topic:
        await _post_answer_offer(
            channel,
            "➕ Want to add another answer to this? (optional)",
            reply.offer_more_topic, reply.offer_more_question, more=True,
        )


async def _answer_in_channel(channel, text: str, audience: str) -> None:
    """Answer as a question only (!ask, !askpublic, 'It's a question')."""
    async with _chat_lock:
        await _answer_unlocked(channel, text, audience)


async def _chat(channel, text: str) -> None:
    """Free chat (step 5): a question is answered; a statement or change request becomes cards."""
    async with _chat_lock:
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
                await _post_fact_card(channel, payload)
            except Exception as exc:
                logger.exception("Posting a fact card failed")
                await channel.send(f"❌ Couldn't make the card: {type(exc).__name__}")
        if plan.question:
            await _answer_unlocked(channel, plan.question, "owner")


# --- Interview mode (step 6) ---------------------------------------------------------------
# The bot asks, the owner answers. Answers are held in memory (nothing is stored). When the round
# ends they go to a REVIEW: each answer gets Owner only / Public / Don't save, then Confirm saves.
# Stop interview discards this round's answers (with a confirm); Done keeps them for the review.
_interview: interview.Session | None = None
_confirming: set[int] = set()  # interview reviews whose Confirm is running right now


def _interview_view(n: int) -> discord.ui.View:
    """Done / Skip / Stop interview under question number n."""
    view = discord.ui.View(timeout=None)
    for label, style, act in (
        ("Done", discord.ButtonStyle.success, "done"),
        ("Skip", discord.ButtonStyle.secondary, "skip"),
        ("Stop interview", discord.ButtonStyle.danger, "stop"),
    ):
        view.add_item(discord.ui.Button(label=label, style=style, custom_id=f"{_CID}:iv:{act}:{n}"))
    return view


def _stop_confirm_view(n: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(
        label="Yes, discard my answers", style=discord.ButtonStyle.danger, custom_id=f"{_CID}:iv:stopyes:{n}"))
    view.add_item(discord.ui.Button(
        label="Keep going", style=discord.ButtonStyle.secondary, custom_id=f"{_CID}:iv:resume:{n}"))
    return view


def _review_view(proposal_id: int, payload: dict) -> discord.ui.View:
    """Owner only / Public / Don't save for one answer. The chosen one is highlighted."""
    choice = payload.get("choice")
    view = discord.ui.View(timeout=None)
    for label, act, key, on_style in (
        ("Owner only", "own", "owner_only", discord.ButtonStyle.primary),
        ("Public", "pub", "public", discord.ButtonStyle.success),
        ("Don't save", "skip", "skip", discord.ButtonStyle.danger),
    ):
        view.add_item(discord.ui.Button(
            label=label, style=on_style if choice == key else discord.ButtonStyle.secondary,
            custom_id=f"{_CID}:ivr:{act}:{proposal_id}"))
    return view


def _review_summary_view(token: int, counts: dict) -> discord.ui.View:
    """Confirm stays disabled until every answer has a choice."""
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(
        label="Confirm", style=discord.ButtonStyle.success, disabled=counts["unresolved"] > 0,
        custom_id=f"{_CID}:ivr:confirm:{token}"))
    view.add_item(discord.ui.Button(
        label="Discard all", style=discord.ButtonStyle.secondary, custom_id=f"{_CID}:ivr:cancel:{token}"))
    return view


def _saved_answer_view(fact_id: int, visibility: str) -> discord.ui.View:
    """After saving: change visibility or category any time. (Edit the text by telling me the new version.)"""
    view = discord.ui.View(timeout=None)
    if visibility == "public":
        view.add_item(discord.ui.Button(
            label="Make owner only", style=discord.ButtonStyle.secondary, custom_id=f"{_CID}:ivfix:own:{fact_id}"))
    else:
        view.add_item(discord.ui.Button(
            label="Make public", style=discord.ButtonStyle.secondary, custom_id=f"{_CID}:ivfix:pub:{fact_id}"))
    view.add_item(discord.ui.Button(
        label="Change category", style=discord.ButtonStyle.secondary, custom_id=f"{_CID}:cat:change:{fact_id}"))
    return view


async def _close_question(session: interview.Session, note: str) -> None:
    """Remove the buttons from the current question and say what happened to it."""
    message, session.message = session.message, None
    if message is None:
        return
    try:
        await message.edit(content=f"{message.content}\n{note}"[:2000], view=None)
    except discord.HTTPException:
        logger.warning("Could not update the interview question message")


async def _interview_ask(channel) -> None:
    """Ask the next question, or go to the review when the round is over."""
    session = _interview
    if session is None:
        return
    try:
        async with channel.typing():
            question = await asyncio.to_thread(interview.next_question, session)
    except Exception:
        logger.exception("Interview question failed")
        question = None
    if question is None:
        await _interview_finish(channel)
        return
    n = len(session.asked)
    session.question_text = (
        f"🎤 **Question {n} of {interview.MAX_QUESTIONS}** · {session.topic}\n{question}\n"
        "_Reply to answer, or use the buttons._")
    session.message = await channel.send(session.question_text, view=_interview_view(n))


async def _ask_stop_confirm(channel, session: interview.Session) -> None:
    """Stopping throws this round's answers away, so ask first. (Done keeps them for the review.)"""
    n = len(session.asked)
    text = (f"{session.question_text}\n\n🛑 **Stop and discard your {session.answered} answer(s) from this "
            "round?** Nothing has been saved yet, and facts from earlier interviews are not affected. "
            "Press **Done** instead to review and save the answers you gave.")
    if session.message is not None:
        await session.message.edit(content=text[:2000], view=_stop_confirm_view(n))
    else:
        session.message = await channel.send(text[:2000], view=_stop_confirm_view(n))


async def _request_stop(channel) -> None:
    """Typed `stop` / `!stop` / Stop interview. Caller holds _chat_lock."""
    session = _interview
    if session is None:
        return
    if session.answered == 0:
        await _interview_discard(channel)  # nothing to lose
    else:
        await _ask_stop_confirm(channel, session)


async def _interview_discard(channel) -> None:
    global _interview
    session, _interview = _interview, None
    if session is None:
        return
    await _close_question(session, "🛑 Stopped.")
    lost = f" The {session.answered} answer(s) from this round were discarded." if session.answered else ""
    await channel.send(f"🛑 **Interview stopped.**{lost} Nothing was saved, and facts from earlier "
                       "interviews are untouched.")


async def _refresh_review_summary(token: int, message) -> None:
    counts = await asyncio.to_thread(twin_write.review_counts, token)
    try:
        await message.edit(content=twin_write.review_summary_text(counts)[:2000],
                           view=_review_summary_view(token, counts))
    except discord.HTTPException:
        logger.warning("Could not update the review summary")


async def _interview_finish(channel, idle: bool = False, head: str | None = None) -> None:
    """Done, 15 questions, nothing left to ask, idle, or the bot stopping: review the answers given."""
    global _interview
    session, _interview = _interview, None
    if session is None:
        return
    await _close_question(session, "⏸️ Stopped." if head else ("⌛ No reply." if idle else "🏁 Done."))
    head = head or ("⌛ **Interview ended** (no reply for 30 minutes)." if idle else "🏁 **Interview finished.**")
    stats = f"Topic: {session.topic} · {session.answered} answered, {session.skipped} skipped."
    if not session.answers:
        await channel.send(f"{head} {stats} No answers, so there is nothing to review.")
        return
    try:
        payloads, notes = await asyncio.to_thread(
            twin_write.build_review, session.token, session.topic, session.answers)
    except Exception as exc:
        logger.exception("Building the interview review failed")
        await channel.send(f"{head} {stats}\n❌ Couldn't build the review ({type(exc).__name__}). "
                           "Your answers are lost, sorry. Start the interview again.")
        return
    await channel.send(f"{head} {stats}")
    for note in notes:
        await channel.send(note)
    if not payloads:
        await channel.send("Nothing new to review: everything you said is already saved.")
        return
    summary = await channel.send("📋 **Review your answers** …")
    for payload in payloads:
        payload["summary_channel"], payload["summary_id"] = str(channel.id), str(summary.id)
        try:
            proposal = await asyncio.to_thread(twin_write.create_proposal, payload)
            sent = await channel.send(twin_write.review_text(payload), view=_review_view(proposal["id"], payload))
            await asyncio.to_thread(proposals_store.set_message, proposal["id"], channel.id, sent.id)
        except Exception as exc:
            logger.exception("Posting a review item failed")
            await channel.send(f"❌ Couldn't show answer {payload.get('index')}: {type(exc).__name__}")
    await _refresh_review_summary(session.token, summary)


async def _start_interview(channel, topic: str) -> None:
    global _interview
    async with _chat_lock:
        if _interview is not None:
            await channel.send(f"An interview about **{_interview.topic}** is already running. "
                               "Say `stop` (or press **Stop interview**) to end it first.")
            return
        _interview = interview.Session(topic)
        await channel.send(
            f"🎤 **Interview: {topic}.** I'll ask up to {interview.MAX_QUESTIONS} questions, one at a time. "
            "Nothing is saved while we talk. At the end you review every answer, choose Owner only or "
            "Public for each, and press Confirm. **Done** ends early and reviews what you answered; "
            "**Stop interview** throws this round's answers away.")
        await _interview_ask(channel)


async def _interview_reply(channel, text: str) -> None:
    """The owner's message while an interview is running is the answer to the current question."""
    async with _chat_lock:
        session = _interview
        if session is None:
            return
        if interview.is_stop(text):
            if interview.is_done(text):
                await _interview_finish(channel)
            else:
                await _request_stop(channel)
            return
        if interview.is_skip(text):
            session.skipped += 1
            await _close_question(session, "⏭️ Skipped.")
            await _interview_ask(channel)
            return
        try:
            async with channel.typing():
                facts = await asyncio.to_thread(interview.extract_facts, session.current or "", text)
        except Exception as exc:
            logger.exception("Interview answer failed")
            await channel.send(f"❌ Something went wrong ({type(exc).__name__}). "
                               "Send your answer again, or press **Skip**.")
            return
        session.touch()
        if facts:
            session.answers.append((session.current or "", facts))
            session.answered += 1
            noted = "\n".join(f"• {f[:200]}" for f in facts)
            await _close_question(session, f"✅ Answered. I noted:\n{noted}")
        else:
            session.skipped += 1
            await _close_question(session, "🤔 I couldn't find a fact in that, so I moved on.")
        await _interview_ask(channel)


async def _handle_interview_button(interaction: discord.Interaction, action: str, rest: str) -> None:
    """Done / Skip / Stop interview under a question (and the stop confirmation)."""
    await interaction.response.defer()
    try:
        n = int(rest)
    except ValueError:
        return
    async with _chat_lock:
        session = _interview
        if session is None or len(session.asked) != n or session.current is None or session.message is None:
            # Old question (already answered, or the bot restarted): remove its buttons.
            if interaction.message is not None:
                await interaction.message.edit(view=None)
            await interaction.followup.send(
                "That question was already handled, or the interview is over.", ephemeral=True)
            return
        channel = interaction.channel
        if action == "skip":
            session.skipped += 1
            await _close_question(session, "⏭️ Skipped.")
            await _interview_ask(channel)
        elif action == "done":
            await _interview_finish(channel)
        elif action == "stop":
            await _request_stop(channel)
        elif action == "stopyes":
            await _interview_discard(channel)
        elif action == "resume":
            await session.message.edit(content=session.question_text, view=_interview_view(n))


async def _handle_review(interaction: discord.Interaction, action: str, rest: str) -> None:
    """Buttons of the end-of-interview review: a choice per answer, Confirm, Discard all."""
    await interaction.response.defer()
    try:
        number = int(rest)
    except ValueError:
        return
    message = interaction.message

    if action in ("own", "pub", "skip"):
        choice = {"own": "owner_only", "pub": "public", "skip": "skip"}[action]
        payload, err = await asyncio.to_thread(twin_write.review_choose, number, choice)
        if payload is None:
            await interaction.followup.send(err or "That answer can't be changed any more.", ephemeral=True)
            return
        await message.edit(content=twin_write.review_text(payload), view=_review_view(number, payload))
        if payload.get("summary_channel") and payload.get("summary_id"):
            summary = await review_board.fetch_message(
                client, int(payload["summary_channel"]), int(payload["summary_id"]))
            if summary is not None:
                await _refresh_review_summary(payload["interview"], summary)
        return

    token = number
    if action == "cancel":
        refs = await asyncio.to_thread(twin_write.review_cancel, token)
        for ref in refs:
            if ref.get("channel_id") and ref.get("message_id"):
                await review_board.mark_message(
                    client, int(ref["channel_id"]), int(ref["message_id"]), "🗑️ Discarded. Nothing was saved.")
        await message.edit(content=f"🗑️ **Review discarded.** {len(refs)} answer(s) were not saved.", view=None)
        return

    if action == "confirm":
        # A double click must not run Confirm twice: the second run would report every answer the
        # first one saved as "already handled" and overwrite the ✅ messages (audit B3).
        if token in _confirming:
            await interaction.followup.send("⏳ Already saving these answers.", ephemeral=True)
            return
        _confirming.add(token)
        try:
            await _confirm_review(interaction, message, token)
        finally:
            _confirming.discard(token)


async def _confirm_review(interaction: discord.Interaction, message, token: int) -> None:
    counts = await asyncio.to_thread(twin_write.review_counts, token)
    if counts["unresolved"]:
        await interaction.followup.send(
            f"Choose Owner only, Public or Don't save for every answer first "
            f"({counts['unresolved']} left).", ephemeral=True)
        return
    await message.edit(content="⏳ Saving your answers…", view=None)
    async with interaction.channel.typing():
        result = await asyncio.to_thread(twin_write.review_confirm, token)
    if result["error"]:
        await message.edit(content=result["error"])
        return
    for item in result["saved"]:
        where = "owner only" if item["visibility"] == "owner_only" else "public"
        if item.get("channel_id") and item.get("message_id"):
            await review_board.replace_message(
                client, int(item["channel_id"]), int(item["message_id"]),
                twin_write.review_text(item["payload"], final=f"✅ Saved as fact #{item['fact_id']} ({where})."),
                _saved_answer_view(item["fact_id"], item["visibility"]))
    for item in result["skipped"] + result["failed"]:
        failed = item in result["failed"]
        if item.get("channel_id") and item.get("message_id"):
            note = f"⚠️ Not saved: {item.get('reason', '')}" if failed else (
                "ℹ️ " + item["reason"] if item.get("reason") else "🗑️ Not saved.")
            await review_board.replace_message(
                client, int(item["channel_id"]), int(item["message_id"]),
                twin_write.review_text(item["payload"], final=note), None)
    lines = [f"✅ **Saved {len(result['saved'])} answer(s).**"]
    if result["skipped"]:
        lines.append(f"🗑️ {len(result['skipped'])} not saved.")
    if result["failed"]:
        lines.append(f"⚠️ {len(result['failed'])} could not be saved (see their messages).")
    lines.append("You can change any of them later: the buttons on each answer (visibility, category), "
                 "`!facts`, `!hide`, `!share`, `!delete`, or just tell me the new version.")
    await message.edit(content="\n".join(lines))


async def _handle_fix(interaction: discord.Interaction, action: str, rest: str) -> None:
    """'Make public' / 'Make owner only' on a saved answer: opens the usual confirm card."""
    await interaction.response.defer()
    visibility = "public" if action == "pub" else "owner_only"
    proposal, err = await asyncio.to_thread(twin_write.propose_visibility, rest, visibility)
    if proposal is None:
        await interaction.followup.send(f"⚠️ {err}", ephemeral=True)
        return
    await _show_fact_card(interaction.channel, proposal)


# --- Fact cards: add / update / delete / visibility / unclear (step 5) ----------------------
def _fact_view(proposal_id: int, payload: dict) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    action = payload.get("action")

    def button(label: str, style: discord.ButtonStyle, act: str) -> None:
        view.add_item(discord.ui.Button(
            label=label, style=style, row=0, custom_id=f"{_CID}:fact:{act}:{proposal_id}"))

    if action in ("add", "update"):
        button("Save (owner only)", discord.ButtonStyle.primary, "own")
        button("Save (public)", discord.ButtonStyle.success, "pub")
        button("Edit text", discord.ButtonStyle.secondary, "edit")
        if action == "update" and payload.get("auto"):
            button("Add as new instead", discord.ButtonStyle.secondary, "new")
        button("Cancel", discord.ButtonStyle.secondary, "cancel")
        view.add_item(discord.ui.Select(
            placeholder="Topic", row=1, custom_id=f"{_CID}:fact:topic:{proposal_id}",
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


class _FactEditModal(discord.ui.Modal):
    def __init__(self, proposal_id: int, current: str):
        super().__init__(title="Edit the fact", custom_id=f"{_CID}:factm:edit:{proposal_id}")
        self.add_item(discord.ui.TextInput(
            label="The fact, as it should be saved", custom_id="text",
            style=discord.TextStyle.paragraph, max_length=facts_store.MAX_FACT_LENGTH,
            default=current[:facts_store.MAX_FACT_LENGTH] or None,
        ))


_card_text: dict[int, str] = {}  # proposal id -> the fact text its card shows (for Edit text, B12)


async def _show_fact_card(channel, proposal: dict) -> None:
    payload = proposal["payload"]
    _card_text[proposal["id"]] = str(payload.get("text") or "")
    sent = await channel.send(twin_write.describe(payload), view=_fact_view(proposal["id"], payload))
    # Remember the message so it can be auto-ignored after 48 hours and linked from !pending.
    await asyncio.to_thread(proposals_store.set_message, proposal["id"], channel.id, sent.id)


async def _post_fact_card(channel, payload: dict) -> None:
    proposal = await asyncio.to_thread(twin_write.create_proposal, payload)
    await _show_fact_card(channel, proposal)


_CARD_ONLY_LINES = ("_Expires in 48 hours._", twin_write.PUBLIC_WARNING)


async def _finish_fact(interaction: discord.Interaction, proposal_id: int, outcome) -> None:
    message = interaction.message
    if outcome.payload is not None:
        _card_text[proposal_id] = str(outcome.payload.get("text") or "")
    if outcome.payload is not None and message is not None:  # the card changed: show the new version
        await message.edit(content=twin_write.describe(outcome.payload),
                           view=_fact_view(proposal_id, outcome.payload))
        return
    if not outcome.final or message is None:
        await interaction.followup.send(outcome.message or "Done.", ephemeral=True)
    else:
        kept = [line for line in message.content.splitlines() if line not in _CARD_ONLY_LINES]
        tail = f"\n\n{outcome.message}"[:1000]
        card = "\n".join(kept).rstrip()[: 2000 - len(tail)]
        view = _category_view(outcome.fact_id) if outcome.fact_id else None
        await message.edit(content=card + tail, view=view)
    if outcome.question:
        await _answer_in_channel(interaction.channel, outcome.question, "owner")


async def _handle_fact_interaction(interaction: discord.Interaction, area: str, action: str, rest: str) -> None:
    data = interaction.data or {}
    try:
        proposal_id = int(rest)
    except ValueError:
        return
    if area == "fact" and action == "edit":
        # Discord allows 3 seconds before a form must open (audit B12): use the text the card was
        # shown with, and only ask the database (briefly) if this card is from before a restart.
        current = _card_text.get(proposal_id)
        if current is None:
            try:
                row = await asyncio.wait_for(asyncio.to_thread(proposals_store.get, proposal_id), 2)
                current = str(((row or {}).get("payload") or {}).get("text") or "")
            except Exception:
                current = ""
        await interaction.response.send_modal(_FactEditModal(proposal_id, current))
        return
    await interaction.response.defer()
    if area == "factm":
        typed = _find_value(data.get("components") or [], "text") or ""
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
    await _finish_fact(interaction, proposal_id, outcome)


async def _handle_twin_command(message: discord.Message, cmd: str, arg: str) -> bool:
    """Returns True if the command was a Digital Twin command."""
    if cmd in command_menu.HELP_COMMANDS:  # the list only; `action` opens the buttons
        await _send_chunks(message.channel, command_menu.commands_text())
        return True

    if cmd in ("!ask", "!askpublic"):
        if not arg:
            await message.channel.send(f"⚠️ Use: `{cmd} <question>`")
            return True
        await _answer_in_channel(message.channel, arg, "owner" if cmd == "!ask" else "public")
        return True

    if cmd in ("!facts", "!pending"):
        try:
            if cmd == "!facts":
                text = await asyncio.to_thread(twin_write.cmd_facts, arg)
            else:
                guild_id = message.guild.id if message.guild else None
                text = await asyncio.to_thread(twin_write.cmd_pending, guild_id)
        except Exception as exc:
            logger.exception("%s failed", cmd)
            text = f"❌ Something went wrong: {type(exc).__name__}"
        await _send_chunks(message.channel, text)
        return True

    if cmd in ("!delete", "!hide", "!share"):
        if not arg:
            await message.channel.send(f"⚠️ Use: `{cmd} <fact id>`. `!facts` shows the ids.")
            return True
        try:
            if cmd == "!delete":
                proposal, err = await asyncio.to_thread(twin_write.propose_delete, arg)
            else:
                visibility = "owner_only" if cmd == "!hide" else "public"
                proposal, err = await asyncio.to_thread(twin_write.propose_visibility, arg, visibility)
            if proposal is None:
                await message.channel.send(f"⚠️ {err}")
            else:
                await _show_fact_card(message.channel, proposal)
        except Exception as exc:
            logger.exception("%s failed", cmd)
            await message.channel.send(f"❌ Something went wrong: {type(exc).__name__}")
        return True

    if cmd == "!interview":
        topic = interview.parse_topic(arg)
        if topic is None:
            await message.channel.send(
                f"⚠️ Use: `!interview <topic>`. Topics: {', '.join(facts_store.TOPICS)}.")
        else:
            await _start_interview(message.channel, topic)
        return True

    if cmd == "!stop":
        if _interview is None:
            await message.channel.send("No interview is running.")
        else:
            async with _chat_lock:
                await _request_stop(message.channel)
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
        text = await asyncio.to_thread(twin_core.describe_alias_proposal, proposal)  # audit B11
        sent = await message.channel.send(text, view=_proposal_view(proposal["id"]))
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


# --- Command menu: every command as a button (`action`, `!commands`) -------------------------
def _menu_view() -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Select(
        placeholder="🎤 Start an interview about…", row=0, custom_id=f"{_CID}:cmd:interview:0",
        options=[discord.SelectOption(label=t, value=t) for t in command_menu.INTERVIEW_TOPICS],
    ))
    for row, keys in enumerate(command_menu.ROWS, start=1):
        for key in keys:
            if key == command_menu.CLOSE:
                view.add_item(discord.ui.Button(label="Close", style=discord.ButtonStyle.danger, row=row,
                                                custom_id=f"{_CID}:cmd:{key}:0"))
                continue
            c = command_menu.BY_KEY[key]
            style = discord.ButtonStyle.secondary if c.fields else discord.ButtonStyle.primary
            view.add_item(discord.ui.Button(label=c.label, style=style, row=row,
                                            custom_id=f"{_CID}:cmd:{key}:0"))
    return view


class _CommandModal(discord.ui.Modal):
    """The small form for a command that needs input. Submitted values go to _handle_menu."""

    def __init__(self, command: command_menu.Command):
        super().__init__(title=command.label.rstrip("…")[:45], custom_id=f"{_CID}:cmdm:{command.key}:0")
        for f in command.fields:
            self.add_item(discord.ui.TextInput(
                label=f.label[:45], custom_id=f.id, placeholder=f.placeholder[:100] or None,
                style=discord.TextStyle.paragraph if f.paragraph else discord.TextStyle.short,
                max_length=f.max_length,
            ))


async def _run_as_typed(interaction: discord.Interaction, text: str) -> None:
    """Run a command exactly as if the owner had typed it in the console."""
    async def add_reaction(_emoji) -> None:
        return None
    message = SimpleNamespace(content=text, channel=interaction.channel, guild=interaction.guild,
                              author=interaction.user, add_reaction=add_reaction)
    await on_message(message)


async def _send_menu(channel) -> None:
    await channel.send(command_menu.MENU_TEXT, view=_menu_view())


async def _handle_menu(interaction: discord.Interaction, area: str, action: str) -> None:
    data = interaction.data or {}
    command = command_menu.BY_KEY.get(action)
    if area == "cmd" and action == "interview":
        await interaction.response.defer()
        topic = (data.get("values") or [""])[0]
        await _run_as_typed(interaction, f"!interview {topic}")
        return
    if area == "cmd" and action == command_menu.CLOSE:
        await interaction.response.defer()
        if interaction.message is not None:
            await interaction.message.edit(content=command_menu.MENU_CLOSED, view=None)
        return
    if command is None:
        await interaction.response.send_message("That button is from an older version.", ephemeral=True)
        return
    if area == "cmd":
        if command.fields:
            await interaction.response.send_modal(_CommandModal(command))
            return
        await interaction.response.defer()
        await _run_as_typed(interaction, command.cmd)
        return
    # area == "cmdm": the form was submitted
    await interaction.response.defer()
    values = {f.id: _find_value(data.get("components") or [], f.id) or "" for f in command.fields}
    text, err = command_menu.build(command, values)
    if text is None:
        await interaction.followup.send(f"⚠️ {err}", ephemeral=True)
        return
    await _run_as_typed(interaction, text)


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
    if area == "ctl":  # control panel buttons
        try:
            await _handle_control_interaction(interaction, action)
        except Exception as exc:
            logger.exception("Control button %s failed", custom_id)
            if interaction.response.is_done():
                await interaction.followup.send(f"❌ Something went wrong: {type(exc).__name__}", ephemeral=True)
        return

    if _mode != "on":
        await interaction.response.send_message(
            bot_control.MSG_ASLEEP_REFUSE if _mode == "sleep" else bot_control.MSG_OFF_REFUSE, ephemeral=True)
        return

    if area in ("cmd", "cmdm"):  # command menu buttons, topic menu and forms
        try:
            await _handle_menu(interaction, area, action)
        except Exception as exc:
            logger.exception("Menu %s failed", custom_id)
            text = f"❌ Something went wrong: {type(exc).__name__}"
            if interaction.response.is_done():
                await interaction.followup.send(text, ephemeral=True)
            else:
                await interaction.response.send_message(text, ephemeral=True)
        return

    if area in ("iv", "ivr", "ivfix"):  # interview buttons (step 6)
        try:
            handler = {"iv": _handle_interview_button, "ivr": _handle_review, "ivfix": _handle_fix}[area]
            await handler(interaction, action, rest)
        except Exception as exc:
            logger.exception("Interview control %s failed", custom_id)
            text = f"❌ Something went wrong: {type(exc).__name__}"
            if interaction.response.is_done():
                await interaction.followup.send(text, ephemeral=True)
            else:
                await interaction.response.send_message(text, ephemeral=True)
        return

    if area in ("fact", "factm"):  # fact cards (step 5): buttons, topic menu, edit form
        try:
            await _handle_fact_interaction(interaction, area, action, rest)
        except Exception as exc:
            logger.exception("Fact card %s failed", custom_id)
            text = f"❌ Something went wrong: {type(exc).__name__}"
            if interaction.response.is_done():
                await interaction.followup.send(text, ephemeral=True)
            else:
                await interaction.response.send_message(text, ephemeral=True)
        return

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
                    await interaction.message.edit(content=_with_category_line(interaction.message.content, _path))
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
    logger.info("Digital Twin Bridge is ONLINE as %s", client.user)
    print("✅ Digital Twin Bridge is ONLINE!")

    global _review_task, _announced, _main_loop, _status_task
    _main_loop = asyncio.get_running_loop()
    if not _announced:  # once per start, not on every reconnect
        _announced = True
        previous = status_store.read_marker()  # still there = the last run ended without warning
        status_store.write_marker(_started_at, time.time())
        if previous is not None:
            await _notify(bot_control.msg_unexpected(previous.get("last_seen")))
        await _notify(bot_control.MSG_ON)
        exposed = _visible_to_everyone()
        if exposed:
            await _notify(f"⚠️ **Privacy check:** {', '.join(exposed)} can be seen by everyone in the server, "
                          "so owner-only facts shown there are not private. In Discord: channel settings → "
                          "Permissions → @everyone → turn off **View Channel**.")
        try:
            await asyncio.to_thread(status_store.heartbeat, _mode)
        except Exception:
            logger.warning("Could not record the bot's state")
        if power_events.start(_on_power_event):
            logger.info("Watching for PC sleep and shutdown")
        _status_task = asyncio.create_task(_status_loop())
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
    keyword = bot_control.parse(content)  # "bot panel" / "!panel" / "start bot"
    if keyword == bot_control.PANEL:
        await _open_panel(message.channel)
        return
    if keyword == bot_control.START:
        await _start_typed(message.channel)
        return
    if _mode == "sleep":
        try:
            await message.add_reaction("😴")  # asleep: acknowledge, do nothing else
        except discord.HTTPException:
            pass
        return
    if _mode == "off":
        return  # turned off: silent until "start bot" / "bot panel" / /bot start
    if command_menu.is_menu_request(content):  # "action": the menu of buttons (also mid-interview)
        await _send_menu(message.channel)
        return
    if _interview is not None and _interview.idle:
        async with _chat_lock:
            await _interview_finish(message.channel, idle=True)
    if not content.startswith("!"):
        if _interview is not None:  # during an interview every message is an answer
            await _interview_reply(message.channel, content[:1000])
        else:
            await _chat(message.channel, content[:1000])  # free chat: questions, new facts, changes
        return

    cmd, _, arg = content.partition(" ")
    arg = arg.strip()

    if await _handle_twin_command(message, cmd, arg):
        return

    # 1. Status Command
    if cmd == "!status":
        await message.channel.send(await asyncio.to_thread(_status_report))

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

    # 5. !teach is retired (audit P4): it wrote to engineering_journal and twin_memory.json, which
    # the PUBLIC site reads, so console notes became public. It saves nothing any more.
    elif cmd == "!teach":
        await message.channel.send(
            "🧠 `!teach` is retired, and nothing was saved. It used to publish what you typed on the "
            "public site. Just tell me the fact instead (it becomes a card where you choose owner only "
            "or public), or use the answer prompts."
        )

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


LOG_PATH = Path(__file__).resolve().parent / "bot.log"
ERR_PATH = Path(__file__).resolve().parent / "bot.err"  # the background copy's stderr (crashes before logging)


def _setup_logging() -> None:
    """Everything goes to bot.log (rotated at 1 MB). With a console, it is shown there too."""
    from logging.handlers import RotatingFileHandler

    background = "--background" in sys.argv
    has_console = not background and sys.stdout is not None and sys.stderr is not None
    if not has_console:  # pythonw: print() and stray writes would otherwise fail or vanish
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
        if sys.stderr is None:
            sys.stderr = sys.stdout
        # In the background, stderr is bot.err (set by the launcher): it catches a crash that happens
        # before logging starts, such as an import error, which would otherwise leave no trace.
    fmt = logging.Formatter("[%(asctime)s] [%(levelname)-7s] %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    for noisy in ("httpx", "httpcore", "hpack"):  # one line per database request otherwise
        logging.getLogger(noisy).setLevel(logging.WARNING)
    file_handler = RotatingFileHandler(LOG_PATH, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    file_handler.setFormatter(fmt)
    root.addHandler(file_handler)
    if has_console:
        console = logging.StreamHandler()
        console.setFormatter(fmt)
        root.addHandler(console)

    def log_uncaught(exc_type, exc, tb):
        logging.getLogger("main_bot").critical("Uncaught error", exc_info=(exc_type, exc, tb))
    sys.excepthook = log_uncaught
    threading.excepthook = lambda args: log_uncaught(args.exc_type, args.exc_value, args.exc_traceback)


def _launch_background() -> bool:
    """Start a copy of the bot with no window, independent of this terminal. True if it started."""
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    cmd = [str(pythonw if pythonw.exists() else exe), str(Path(__file__).resolve()), "--background"]
    detached = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    for flags in (detached | 0x01000000, detached):  # first try to also leave the terminal's job
        try:
            with open(ERR_PATH, "w", encoding="utf-8") as err:
                subprocess.Popen(cmd, cwd=str(Path(__file__).resolve().parent), creationflags=flags,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err,
                                 close_fds=True)
            return True
        except OSError:
            continue
    return False


def _wait_until_running(timeout: float = 20.0) -> bool:
    """Audit B10: True once a bot copy holds the single-instance port. It CONNECTS to the port and
    never binds it, so checking can't stop the new copy from taking the lock."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            socket.create_connection(("127.0.0.1", _INSTANCE_LOCK_PORT), timeout=0.5).close()
            return True
        except OSError:
            time.sleep(0.5)
    return False


def _startup_error() -> str:
    """The end of bot.err: why a background copy died before its logging started."""
    try:
        lines = ERR_PATH.read_text(encoding="utf-8", errors="replace").strip().splitlines()
    except OSError:
        return ""
    return "\n".join(lines[-6:])


if __name__ == "__main__":
    _setup_logging()
    _args = sys.argv[1:]
    if sys.platform == "win32" and "--background" not in _args and "--foreground" not in _args:
        # Started from a terminal or by double-clicking start_bot.bat: move to the background, so
        # closing the window does not stop the bot. (`python main_bot.py --foreground` stays here.)
        _probe = _acquire_single_instance_lock()
        if _probe is None:
            print("The Discord bot is already running. Use the bot panel in Discord to restart or quit it.")
            sys.exit(1)
        _probe.close()
        if _launch_background():
            print("⏳ Starting the bot in the background…")
            if _wait_until_running():
                print("✅ The bot is running in the background. You can close this window.")
                print(f"   It will say 'Bot is on' in Discord. Log file: {LOG_PATH}")
                sys.exit(0)
            print("❌ The bot did not start. The last lines of the error log:")
            print(_startup_error() or f"   (nothing in {ERR_PATH.name}; see {LOG_PATH})")
            sys.exit(1)
        print("Could not start in the background, so it runs here (closing this window stops it).")

    _instance_lock = _acquire_single_instance_lock()
    if _instance_lock is None:
        logger.error("The Discord bot is already running. Stop the other copy first, then start again.")
        print("The Discord bot is already running. Stop the other copy first, then start again.")
        sys.exit(1)

    if not DISCORD_BOT_TOKEN:
        raise RuntimeError("DISCORD_BOT_TOKEN is not set in .env.")
    if OWNER_DISCORD_ID is None or CONSOLE_CHANNEL_ID is None:
        raise RuntimeError(
            "OWNER_DISCORD_ID and TWIN_CONSOLE_CHANNEL_ID must be set in .env "
            "(numeric Discord IDs). The bot refuses to start without them."
        )
    if supabase_admin_client is None:
        raise RuntimeError("SUPABASE_SERVICE_KEY must be set in .env: the bot can't read or save facts without it.")
    logger.info("Starting the bot (pid %s)", os.getpid())
    try:
        client.run(DISCORD_BOT_TOKEN, log_handler=None)  # returns after client.close() or Ctrl+C
    except (discord.LoginFailure, discord.ConnectionClosed) as exc:
        if isinstance(exc, discord.ConnectionClosed) and exc.code != 4004:
            raise  # any other disconnect: a real crash, reported on the next start
        # Audit B9: a rejected token is not a crash. Say so plainly and record a clean stop.
        logger.error("Discord rejected DISCORD_BOT_TOKEN. Put the current token in .env, then start again.")
        status_store.clear_marker()
        status_store.mark_quit("Discord rejected the bot token")
        sys.exit(1)
    status_store.clear_marker()  # a clean exit: the next start must not report a crash
    if not _stopping and not _restart_requested:
        status_store.mark_quit("stopped on the PC")  # e.g. Ctrl+C in --foreground mode
    if _restart_requested:
        # Free the single-instance port first, or the new copy would refuse to start.
        _instance_lock.close()
        if _launch_background():
            logger.info("Restarting: a new copy was started in the background.")
        else:
            logger.error("Could not start a new copy. Run start_bot.bat yourself.")
    logger.info("The bot has stopped.")
