"""The Discord bot: event handlers and the routing of messages and buttons.

The work is done in the console_* modules (power, chat, interview, cards, review, menu,
commands); shared state is in console_state; start-up is in launcher. Run: python main_bot.py
"""
import asyncio
import logging
import time
import discord

import bot_control
import categories_store
import command_menu
import power_events
import status_store
import twin_core
import vocab

import console_state as state
import console_power
import console_chat
import console_interview
import console_cards
import console_checks
import console_jobs
import console_limits
import console_live
import console_review
import console_weekly
import console_menu
import console_browser
import console_commands
import launcher

logger = logging.getLogger(__name__)

client = state.client  # the Discord client (one per process)


def is_authorized(message: discord.Message) -> bool:
    """Fail closed: unset IDs mean nobody is authorized."""
    if state.OWNER_DISCORD_ID is None or state.CONSOLE_CHANNEL_ID is None:
        return False
    return message.author.id == state.OWNER_DISCORD_ID and message.channel.id == state.CONSOLE_CHANNEL_ID


@state.client.event
async def on_interaction(interaction: discord.Interaction):
    data = interaction.data or {}
    custom_id = str(data.get("custom_id", ""))
    if not custom_id.startswith(f"{state.CID}:"):
        return
    if (
        state.OWNER_DISCORD_ID is None
        or interaction.user.id != state.OWNER_DISCORD_ID
        or interaction.channel_id not in state.ALLOWED_CHANNELS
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
            await console_power.handle_control_interaction(interaction, action)
        except Exception as exc:
            logger.exception("Control button %s failed", custom_id)
            if interaction.response.is_done():
                await interaction.followup.send(f"❌ Something went wrong: {type(exc).__name__}", ephemeral=True)
        return

    if state.mode != "on":
        await interaction.response.send_message(
            bot_control.MSG_ASLEEP_REFUSE if state.mode == "sleep" else bot_control.MSG_OFF_REFUSE, ephemeral=True)
        return

    if area == "lim":  # "allow more?" cards for the site's chat limits (M2.4)
        try:
            await console_limits.handle(interaction, action, rest)
        except Exception as exc:
            logger.exception("Limit card %s failed", custom_id)
            if interaction.response.is_done():
                await interaction.followup.send(f"❌ Something went wrong: {type(exc).__name__}", ephemeral=True)
        return

    if area == "old":  # the weekly report's Delete… for old, finished feedback and job scopes
        try:
            await console_weekly.handle_old(interaction, action)
        except Exception as exc:
            logger.exception("Old items %s failed", custom_id)
            text = f"❌ Something went wrong: {type(exc).__name__}. Nothing more was deleted."
            if interaction.response.is_done():
                await interaction.followup.send(text, ephemeral=True)
            else:
                await interaction.response.send_message(text, ephemeral=True)
        return

    if area == "job":  # !jobs: the menu and Back (console_jobs.py)
        try:
            await console_jobs.handle(interaction, action)
        except Exception as exc:
            logger.exception("Job scopes %s failed", custom_id)
            if interaction.response.is_done():
                await interaction.followup.send(f"❌ Something went wrong: {type(exc).__name__}", ephemeral=True)
        return

    if area in ("fb", "fbm"):  # the fact browser: screens, buttons, forms (console_browser.py)
        try:
            await console_browser.handle(interaction, area, action, rest)
        except Exception as exc:
            logger.exception("Fact browser %s failed", custom_id)
            text = f"❌ Something went wrong: {type(exc).__name__}"
            if interaction.response.is_done():
                await interaction.followup.send(text, ephemeral=True)
            else:
                await interaction.response.send_message(text, ephemeral=True)
        return

    if area in ("cmd", "cmdm"):  # command menu buttons, topic menu and forms
        try:
            await console_menu.handle_menu(interaction, area, action)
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
            handler = {"iv": console_interview.handle_interview_button, "ivr": console_interview.handle_review, "ivfix": console_interview.handle_fix}[area]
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
            await console_cards.handle_fact_interaction(interaction, area, action, rest)
        except Exception as exc:
            logger.exception("Fact card %s failed", custom_id)
            text = f"❌ Something went wrong: {type(exc).__name__}"
            if interaction.response.is_done():
                await interaction.followup.send(text, ephemeral=True)
            else:
                await interaction.response.send_message(text, ephemeral=True)
        return

    if area in ("chk", "chkm"):  # the monthly "still right?" cards (M3.6)
        try:
            await console_checks.handle(interaction, area, action, rest)
        except Exception as exc:
            logger.exception("Check card %s failed", custom_id)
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
                await interaction.response.send_modal(console_chat.CategoryModal(fact_id))
            else:
                await interaction.response.defer(ephemeral=True)
                typed = console_chat.find_value(data.get("components") or [], "path") or ""
                ok, msg, _path = await asyncio.to_thread(categories_store.assign_by_text, fact_id, typed)
                await interaction.followup.send(msg, ephemeral=True)
                if ok and interaction.message is not None:
                    await interaction.message.edit(content=console_chat.with_category_line(interaction.message.content, _path))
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
                await interaction.response.send_modal(console_chat.AnswerModal(action, proposal_id))
            elif area == "ans" and action == "ignore":
                await interaction.response.defer()
                ok, msg = await asyncio.to_thread(twin_core.ignore_answer_offer, proposal_id)
                await console_chat.finish_answer(interaction, ok, msg)
            elif area == "ansm":
                await interaction.response.defer(ephemeral=True)
                answer = console_chat.find_value(data.get("components") or [], "answer") or ""
                ok, msg, fact_id = await asyncio.to_thread(
                    twin_core.resolve_answer_offer, proposal_id, action, answer)
                await console_chat.finish_answer(interaction, ok, msg, fact_id)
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
            await interaction.response.send_modal(console_review.WriteTermModal(obj_id))
            return

        if area == "unkm":
            await interaction.response.defer(ephemeral=True)
        else:
            await interaction.response.defer()

        if area == "prop" and action in ("approve", "cancel"):
            fn = twin_core.apply_proposal if action == "approve" else twin_core.cancel_proposal
            await console_cards.finish_proposal(interaction, await asyncio.to_thread(fn, obj_id))
        elif area == "unk" and action == "map":
            chosen = (data.get("values") or [""])[0]
            ok, msg = await asyncio.to_thread(twin_core.map_unknown, obj_id, chosen)
            await console_review.finish_unknown(interaction, obj_id, ok, msg)
        elif area == "unk" and action == "accept":
            ok, msg = await asyncio.to_thread(twin_core.accept_suggestion, obj_id)
            await console_review.finish_unknown(interaction, obj_id, ok, msg)
        elif area == "unk" and action == "ignore":
            ok, msg = await asyncio.to_thread(twin_core.ignore_unknown, obj_id)
            await console_review.finish_unknown(interaction, obj_id, ok, msg)
        elif area == "unk" and action == "newterm":  # the topic menu: one or more topics ticked
            topics = [v for v in (data.get("values") or []) if v]
            ok, msg = await asyncio.to_thread(twin_core.map_unknown_new_term, obj_id, extra, topics)
            await console_review.finish_unknown(interaction, obj_id, ok, msg)
        elif area == "unk" and action == "nt":  # "Use suggestion" / "Every topic" buttons
            code, _, term = extra.partition("|")
            topics = console_review.decode_topics(code)
            ok, msg = await asyncio.to_thread(twin_core.map_unknown_new_term, obj_id, term, topics)
            await console_review.finish_unknown(interaction, obj_id, ok, msg)
        elif area == "unkm":
            typed = console_chat.find_value(data.get("components") or []) or ""
            status, msg = await asyncio.to_thread(twin_core.map_unknown_typed, obj_id, typed)
            if status == "need_topic":
                row = await asyncio.to_thread(vocab.get_unknown, obj_id)
                example = (row or {}).get("example_question") or msg
                suggested = await asyncio.to_thread(twin_core.suggest_topics, msg, example)
                await interaction.followup.send(
                    console_review.topic_picker_text(msg, suggested),
                    view=console_review.topic_picker_view(obj_id, msg, suggested), ephemeral=True,
                )
            else:
                await console_review.finish_unknown(interaction, obj_id, status in ("done", "stale"), msg)
    except Exception as exc:
        logger.exception("Interaction %s failed", custom_id)
        text = f"❌ Something went wrong: {type(exc).__name__}"
        if interaction.response.is_done():
            await interaction.followup.send(text, ephemeral=True)
        else:
            await interaction.response.send_message(text, ephemeral=True)


@state.client.event
async def on_ready():
    logger.info("Digital Twin Bridge is ONLINE as %s", state.client.user)
    print("✅ Digital Twin Bridge is ONLINE!")
    state.main_loop = asyncio.get_running_loop()
    if not state.announced:  # once per start, not on every reconnect
        state.announced = True
        previous = status_store.read_marker()  # still there = the last run ended without warning
        status_store.write_marker(state.started_at, time.time())
        if previous is not None:
            await console_power.notify(bot_control.msg_unexpected(previous.get("last_seen")))
        await console_power.notify(bot_control.MSG_ON)
        exposed = console_power.visible_to_everyone()
        if exposed:
            await console_power.notify(f"⚠️ **Privacy check:** {', '.join(exposed)} can be seen by everyone in the server, "
                          "so owner-only facts shown there are not private. In Discord: channel settings → "
                          "Permissions → @everyone → turn off **View Channel**.")
        try:
            await asyncio.to_thread(status_store.heartbeat, state.mode)
        except Exception:
            logger.warning("Could not record the bot's state")
        if power_events.start(console_power.on_power_event):
            logger.info("Watching for PC sleep and shutdown")
        state.status_task = asyncio.create_task(console_power.status_loop())
    if state.review_task is None or state.review_task.done():  # on_ready can fire again after reconnects
        state.review_task = asyncio.create_task(console_review.review_loop())


@state.client.event
async def on_message(message):
    if message.author.bot:
        return

    # The owner typing in a visitor's #twin-live thread: that is a reply to the visitor (sql/16).
    if state.mode == "on" and await console_live.handle_thread_message(message):
        return

    # !jobs also works in #twin-review, where the job cards are (owner only, like everything).
    words = message.content.strip().split(maxsplit=1)
    if (words and words[0] == "!jobs" and state.mode == "on" and state.OWNER_DISCORD_ID is not None
            and message.author.id == state.OWNER_DISCORD_ID and message.channel.id == state.REVIEW_CHANNEL_ID):
        await console_jobs.open_jobs(message, words[1] if len(words) > 1 else "")
        return

    if not is_authorized(message):
        # Silently ignore everyone except the owner in the console channel.
        return

    content = message.content.strip()
    if not content:
        return  # attachments, stickers, etc.
    keyword = bot_control.parse(content)  # "bot panel" / "!panel" / "start bot"
    if keyword == bot_control.PANEL:
        await console_power.open_panel(message.channel)
        return
    if keyword == bot_control.START:
        await console_power.start_typed(message.channel)
        return
    if state.mode == "sleep":
        try:
            await message.add_reaction("😴")  # asleep: acknowledge, do nothing else
        except discord.HTTPException:
            pass
        return
    if state.mode == "off":
        return  # turned off: silent until "start bot" / "bot panel" / /bot start
    if command_menu.is_menu_request(content):  # "action": the menu of buttons (also mid-interview)
        await console_menu.send_menu(message.channel)
        return
    if command_menu.is_facts_request(content):  # "facts": the fact browser (also mid-interview)
        await console_browser.open_browser(message.channel)
        return
    if state.interview is not None and state.interview.idle:
        async with state.chat_lock:
            await console_interview.interview_finish(message.channel, idle=True)
    if not content.startswith("!"):
        if state.interview is not None:  # during an interview every message is an answer
            await console_interview.interview_reply(message.channel, content[:1000])
        else:
            await console_chat.chat(message.channel, content[:1000])  # free chat: questions, new facts, changes
        return

    cmd, _, arg = content.partition(" ")
    arg = arg.strip()

    if not await console_commands.handle_twin_command(message, cmd, arg):
        await message.channel.send("I don't know that command, so nothing was done. `!commands` lists them.")


state.handle_message = on_message  # the action panel runs typed commands through it


if __name__ == "__main__":
    launcher.main()
