"""Power: the bot panel, sleep / off / on, quit, restart, notifications, the status heartbeat,
PC sleep detection, database-outage notices and !status.
"""
import asyncio
import logging
import time
import discord

import bot_control
import facts_store
import proposals_store
import status_store
import vocab

import console_state as state
import console_interview

logger = logging.getLogger(__name__)


def people_in(guild) -> int:
    """Members who are people, not bots. With the members intent the list is exact; without it,
    the member count minus this bot and the Twin Power app (a bot member since the visitor desk)."""
    members = getattr(guild, "members", None) or []
    if len(members) == (getattr(guild, "member_count", None) or -1):
        return sum(1 for m in members if not getattr(m, "bot", False))
    known_bots = 1 + (1 if state.get_setting("POWER_APP_ID") else 0)
    return max(0, (getattr(guild, "member_count", None) or 0) - known_bots)


def visible_to_everyone() -> list[str]:
    """Console / review channels that @everyone can view (audit P10). Unknown = not reported."""
    exposed = []
    for channel_id in sorted(state.ALLOWED_CHANNELS):
        channel = state.client.get_channel(channel_id)
        guild = getattr(channel, "guild", None)
        if channel is None or guild is None:
            continue
        if people_in(guild) <= 1:
            continue  # only the owner (plus bots) is in the server: nobody else can look
        try:
            if channel.permissions_for(guild.default_role).view_channel:
                exposed.append(f"<#{channel_id}>")
        except Exception:
            logger.warning("Could not check who can see channel %s", channel_id)
    return exposed


def status_report() -> str:
    """!status: a real check of each part, not just 'a client object exists'."""
    import llm
    lines = [f"🤖 **Status** · bot is {state.mode}, running since <t:{int(state.started_at)}:R>"]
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
    review = "this channel" if state.REVIEW_CHANNEL_ID == state.CONSOLE_CHANNEL_ID else f"<#{state.REVIEW_CHANNEL_ID}>"
    lines.append(f"📝 Review cards go to {review}.")
    return "\n".join(lines)


def control_view(mode: str) -> discord.ui.View:
    view = discord.ui.View(timeout=None)

    def button(label: str, style: discord.ButtonStyle, act: str) -> None:
        view.add_item(discord.ui.Button(label=label, style=style, custom_id=f"{state.CID}:ctl:{act}:0"))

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


def off_confirm_view() -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    for label, style, act in (
        ("Turn off", discord.ButtonStyle.danger, "offyes"),
        ("Quit completely", discord.ButtonStyle.danger, "quityes"),
        ("Cancel", discord.ButtonStyle.secondary, "cancel"),
    ):
        view.add_item(discord.ui.Button(label=label, style=style, custom_id=f"{state.CID}:ctl:{act}:0"))
    return view


def panel_text() -> str:
    return {"sleep": bot_control.PANEL_ASLEEP, "off": "🔴 **Bot panel** · off"}.get(state.mode, bot_control.PANEL_ON)


async def notify(text: str, ping: bool = True, attempts: int = 1):
    """Post in the console channel. ping=True mentions the owner, so the phone gets a notification."""
    prefix = f"<@{state.OWNER_DISCORD_ID}> " if ping and state.OWNER_DISCORD_ID else ""
    for attempt in range(attempts):
        channel = state.client.get_channel(state.CONSOLE_CHANNEL_ID)
        if channel is not None:
            try:
                return await channel.send(
                    prefix + text, allowed_mentions=discord.AllowedMentions(users=True, everyone=False, roles=False))
            except (discord.HTTPException, OSError) as exc:
                logger.warning("Could not post a notice: %s", type(exc).__name__)
        if attempt + 1 < attempts:
            await asyncio.sleep(3)
    return None


async def set_mode(mode: str) -> None:
    state.mode = mode
    try:
        if mode == "sleep":
            await state.client.change_presence(status=discord.Status.idle, activity=discord.Game("sleeping"))
        elif mode == "off":
            await state.client.change_presence(status=discord.Status.invisible)  # looks offline
        else:
            await state.client.change_presence(status=discord.Status.online, activity=None)
    except Exception:
        logger.warning("Could not update the bot's presence")
    try:
        await asyncio.wait_for(asyncio.to_thread(status_store.heartbeat, mode), state.DB_TIMEOUT_SEC)
    except Exception:
        logger.warning("Could not record the bot's state")


async def turn_on(channel=None, how: str = "") -> None:
    """From sleep or off to on. Turning on from off is a power change, so it notifies."""
    was = state.mode
    await set_mode("on")
    if was == "off":
        await notify(bot_control.MSG_ON + how)
    elif was == "sleep" and channel is not None:
        await channel.send(bot_control.MSG_WOKE)


async def exit_soon(restart: bool, delay: float = 1.5) -> None:
    """Close the connection a moment later, so the reply that triggered this is delivered first."""
    state.restart_requested = restart
    await asyncio.sleep(delay)
    await state.client.close()  # makes client.run() return; the restart (if any) happens after that


def schedule_exit(restart: bool, delay: float = 1.5) -> None:
    state.exit_task = asyncio.create_task(exit_soon(restart, delay))


async def quit_bot(text: str, note: str, attempts: int = 1) -> None:
    """The program stops: say why (with a ping), record it, then exit. Only the PC can start it again."""
    if state.stopping:
        return
    state.stopping = True
    try:
        await asyncio.wait_for(notify(text, attempts=attempts), timeout=5 + 3 * attempts)
    except Exception:
        logger.warning("The quit notice was not delivered")
    try:
        await asyncio.wait_for(asyncio.to_thread(status_store.mark_quit, note), timeout=4)
    except Exception:
        logger.warning("Could not record the quit")
    status_store.clear_marker()
    schedule_exit(restart=False, delay=0.3)


def on_power_event(kind: str) -> None:
    """Called by power_events in its own thread just before the PC sleeps or shuts down."""
    loop = state.main_loop
    if loop is None or loop.is_closed() or state.stopping:
        return
    text = bot_control.MSG_PC_SLEEP if kind == "sleep" else bot_control.MSG_PC_SHUTDOWN
    future = asyncio.run_coroutine_threadsafe(quit_bot(text, f"PC {kind}"), loop)
    try:
        future.result(timeout=6)  # Windows waits only a few seconds
    except Exception:
        logger.warning("The %s notice did not finish in time", kind)


async def db_health(ok: bool, where: str = "") -> None:
    """Audit B8: background database failures used to show only in bot.log. Now the owner gets one
    notice when the database has been unreachable for a while, and one when it is back."""
    if ok:
        if state.db_notified:
            await notify(f"✅ **The database is reachable again** (it was down since <t:{int(state.db_down_since or 0)}:t>).",
                          ping=False)
        state.db_failures, state.db_down_since, state.db_notified = 0, None, False
        return
    state.db_failures += 1
    state.db_down_since = state.db_down_since or wall_clock()
    if state.db_failures >= state.DB_FAILS_BEFORE_NOTICE and not state.db_notified:
        state.db_notified = True
        await notify(f"⚠️ **I can't reach the database** (since <t:{int(state.db_down_since)}:R>, {where}). "
                      "Facts can't be read or saved until it's back. I'll say when it is.")


def wall_clock() -> float:
    return time.time()  # its own function so tests can move the clock


def slept(before: float, after: float) -> bool:
    """Did the clock jump across one asyncio.sleep(_STATUS_EVERY_SEC)? Then the PC was asleep."""
    return after - before > state.STATUS_EVERY_SEC + state.SLEEP_GAP_SEC


def owner_presence() -> str | None:
    """The owner's Discord status as the bot sees it (needs OWNER_PRESENCE=1), else None."""
    if not state.TRACK_PRESENCE or not state.OWNER_DISCORD_ID:
        return None
    for guild in getattr(state.client, "guilds", []) or []:
        member = guild.get_member(state.OWNER_DISCORD_ID)
        if member is not None:
            return str(member.status)
    return None


async def status_loop() -> None:
    """Heartbeat for /bot, the crash marker, /bot start requests, and 'the PC was asleep' detection.

    Only the sleep itself is timed (audit B1). A slow or hanging database call must never look like
    a clock jump: it used to count too, so a Wi-Fi drop made the bot quit with "the PC was asleep".
    """
    while not state.stopping:
        before = wall_clock()
        await asyncio.sleep(state.STATUS_EVERY_SEC)
        now = wall_clock()
        if slept(before, now):
            # The PC slept without telling us first. The owner wants the bot off after a sleep.
            await quit_bot(bot_control.msg_was_asleep(before), "PC was asleep", attempts=10)
            return
        status_store.write_marker(state.started_at, now)
        try:
            presence = owner_presence()
            beat = (state.mode,) if presence is None else (state.mode, presence)
            written = await asyncio.wait_for(asyncio.to_thread(status_store.heartbeat, *beat), state.DB_TIMEOUT_SEC)
            await db_health(bool(written), "status updates fail")
            asked = await asyncio.wait_for(asyncio.to_thread(status_store.take_start_request), state.DB_TIMEOUT_SEC)
            if asked and state.mode != "on" and not state.stopping:
                await turn_on(how=" (turned on with `/bot start`)")
        except asyncio.TimeoutError:
            logger.warning("The database did not answer the status update within %s s", state.DB_TIMEOUT_SEC)
            await db_health(False, "status updates time out")
        except Exception:
            logger.exception("Status update failed")
            await db_health(False, "status updates fail")


async def open_panel(channel) -> None:
    """The owner typed 'bot panel'. Opening the panel also turns a sleeping or turned-off bot on."""
    was = state.mode
    if was == "sleep":
        await set_mode("on")
        await channel.send(f"{bot_control.MSG_WOKE}\n{bot_control.PANEL_ON}", view=control_view("on"))
        return
    if was == "off":
        await turn_on()
    await channel.send(bot_control.PANEL_ON, view=control_view("on"))


async def start_typed(channel) -> None:
    """The owner typed 'start bot'."""
    if state.mode == "on":
        await channel.send(bot_control.MSG_ALREADY_ON)
    else:
        await turn_on(channel)


async def handle_control_interaction(interaction: discord.Interaction, action: str) -> None:
    await interaction.response.defer()
    message = interaction.message
    action = {"shutdown": "off", "shutdownyes": "quityes"}.get(action, action)  # panels from older versions
    if action == "sleep":
        await set_mode("sleep")
        await message.edit(content=bot_control.PANEL_ASLEEP, view=control_view("sleep"))
    elif action == "wake":
        was = state.mode
        await message.edit(content=bot_control.PANEL_CLOSED, view=None)  # the panel just closes
        if was == "off":
            await turn_on()
        else:
            await set_mode("on")
            await interaction.channel.send(bot_control.MSG_WOKE)
    elif action == "cancel":
        await message.edit(content=panel_text(), view=control_view(state.mode))
    elif action == "restart":
        await message.edit(content=bot_control.MSG_RESTART, view=None)
        await console_interview.save_interview_before_exit()
        schedule_exit(restart=True)
    elif action == "close":  # only hides the panel; the mode stays as it is
        await message.edit(
            content=bot_control.PANEL_CLOSED_ASLEEP if state.mode == "sleep" else bot_control.PANEL_CLOSED, view=None)
    elif action == "off":
        await message.edit(content=bot_control.MSG_ASK_OFF, view=off_confirm_view())
    elif action == "offyes":
        await message.edit(content=bot_control.PANEL_CLOSED, view=None)
        await set_mode("off")
        await notify(bot_control.MSG_OFF)
    elif action == "quityes":
        await message.edit(content=bot_control.PANEL_CLOSED, view=None)
        await console_interview.save_interview_before_exit()
        await quit_bot(bot_control.MSG_QUIT, "quit from Discord")
