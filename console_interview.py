"""Interview mode (step 6): questions, answers, the review, Confirm, and saving it before a stop.
"""
import asyncio
import logging
import discord

import interview
import proposals_store
import review_board
import twin_write

import console_state as state
import console_cards

logger = logging.getLogger(__name__)


async def finish_idle_interview() -> None:
    """Audit B14: after 30 idle minutes the answers go to the review, which is stored in the database,
    instead of waiting in memory for the next message (a restart used to lose them)."""
    if state.interview is None or not state.interview.idle:
        return
    channel = state.client.get_channel(state.CONSOLE_CHANNEL_ID)
    if channel is None:
        return
    try:
        async with state.chat_lock:
            if state.interview is not None and state.interview.idle:
                await interview_finish(channel, idle=True)
    except Exception:
        logger.exception("Finishing an idle interview failed")


async def save_interview_before_exit() -> None:
    """Quit or Restart while interviewing: post the review first, so the answers survive (B14)."""
    if state.interview is None or not state.interview.answers:
        return
    channel = state.client.get_channel(state.CONSOLE_CHANNEL_ID)
    if channel is None:
        return
    try:
        await asyncio.wait_for(state.chat_lock.acquire(), 10)
    except asyncio.TimeoutError:
        logger.warning("Could not save the interview before stopping (chat busy)")
        return
    try:
        await asyncio.wait_for(interview_finish(
            channel, head="⏸️ **Interview ended because the bot is stopping.** Review your answers below; "
                          "this review survives the restart."), 60)
    except Exception:
        logger.exception("Saving the interview before stopping failed")
    finally:
        state.chat_lock.release()


def interview_view(n: int) -> discord.ui.View:
    """Done / Skip / Stop interview under question number n."""
    view = discord.ui.View(timeout=None)
    for label, style, act in (
        ("Done", discord.ButtonStyle.success, "done"),
        ("Skip", discord.ButtonStyle.secondary, "skip"),
        ("Stop interview", discord.ButtonStyle.danger, "stop"),
    ):
        view.add_item(discord.ui.Button(label=label, style=style, custom_id=f"{state.CID}:iv:{act}:{n}"))
    return view


def stop_confirm_view(n: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(
        label="Yes, discard my answers", style=discord.ButtonStyle.danger, custom_id=f"{state.CID}:iv:stopyes:{n}"))
    view.add_item(discord.ui.Button(
        label="Keep going", style=discord.ButtonStyle.secondary, custom_id=f"{state.CID}:iv:resume:{n}"))
    return view


def review_view(proposal_id: int, payload: dict) -> discord.ui.View:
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
            custom_id=f"{state.CID}:ivr:{act}:{proposal_id}"))
    return view


def review_summary_view(token: int, counts: dict) -> discord.ui.View:
    """Confirm stays disabled until every answer has a choice."""
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(
        label="Confirm", style=discord.ButtonStyle.success, disabled=counts["unresolved"] > 0,
        custom_id=f"{state.CID}:ivr:confirm:{token}"))
    view.add_item(discord.ui.Button(
        label="Discard all", style=discord.ButtonStyle.secondary, custom_id=f"{state.CID}:ivr:cancel:{token}"))
    return view


def saved_answer_view(fact_id: int, visibility: str) -> discord.ui.View:
    """After saving: change visibility or category any time. (Edit the text by telling me the new version.)"""
    view = discord.ui.View(timeout=None)
    if visibility == "public":
        view.add_item(discord.ui.Button(
            label="Make owner only", style=discord.ButtonStyle.secondary, custom_id=f"{state.CID}:ivfix:own:{fact_id}"))
    else:
        view.add_item(discord.ui.Button(
            label="Make public", style=discord.ButtonStyle.secondary, custom_id=f"{state.CID}:ivfix:pub:{fact_id}"))
    view.add_item(discord.ui.Button(
        label="Change category", style=discord.ButtonStyle.secondary, custom_id=f"{state.CID}:cat:change:{fact_id}"))
    return view


async def close_question(session: interview.Session, note: str) -> None:
    """Remove the buttons from the current question and say what happened to it."""
    message, session.message = session.message, None
    if message is None:
        return
    try:
        await message.edit(content=f"{message.content}\n{note}"[:2000], view=None)
    except discord.HTTPException:
        logger.warning("Could not update the interview question message")


async def interview_ask(channel) -> None:
    """Ask the next question, or go to the review when the round is over."""
    session = state.interview
    if session is None:
        return
    try:
        async with channel.typing():
            question = await asyncio.to_thread(interview.next_question, session)
    except Exception:
        logger.exception("Interview question failed")
        question = None
    if question is None:
        await interview_finish(channel)
        return
    n = len(session.asked)
    session.question_text = (
        f"🎤 **Question {n} of {interview.MAX_QUESTIONS}** · {session.topic}\n{question}\n"
        "_Reply to answer, or use the buttons._")
    session.message = await channel.send(session.question_text, view=interview_view(n))


async def ask_stop_confirm(channel, session: interview.Session) -> None:
    """Stopping throws this round's answers away, so ask first. (Done keeps them for the review.)"""
    n = len(session.asked)
    text = (f"{session.question_text}\n\n🛑 **Stop and discard your {session.answered} answer(s) from this "
            "round?** Nothing has been saved yet, and facts from earlier interviews are not affected. "
            "Press **Done** instead to review and save the answers you gave.")
    if session.message is not None:
        await session.message.edit(content=text[:2000], view=stop_confirm_view(n))
    else:
        session.message = await channel.send(text[:2000], view=stop_confirm_view(n))


async def request_stop(channel) -> None:
    """Typed `stop` / `!stop` / Stop interview. Caller holds _chat_lock."""
    session = state.interview
    if session is None:
        return
    if session.answered == 0:
        await interview_discard(channel)  # nothing to lose
    else:
        await ask_stop_confirm(channel, session)


async def interview_discard(channel) -> None:
    session, state.interview = state.interview, None
    if session is None:
        return
    await close_question(session, "🛑 Stopped.")
    lost = f" The {session.answered} answer(s) from this round were discarded." if session.answered else ""
    await channel.send(f"🛑 **Interview stopped.**{lost} Nothing was saved, and facts from earlier "
                       "interviews are untouched.")


async def refresh_review_summary(token: int, message) -> None:
    counts = await asyncio.to_thread(twin_write.review_counts, token)
    try:
        await message.edit(content=twin_write.review_summary_text(counts)[:2000],
                           view=review_summary_view(token, counts))
    except discord.HTTPException:
        logger.warning("Could not update the review summary")


async def interview_finish(channel, idle: bool = False, head: str | None = None) -> None:
    """Done, 15 questions, nothing left to ask, idle, or the bot stopping: review the answers given."""
    session, state.interview = state.interview, None
    if session is None:
        return
    await close_question(session, "⏸️ Stopped." if head else ("⌛ No reply." if idle else "🏁 Done."))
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
            sent = await channel.send(twin_write.review_text(payload), view=review_view(proposal["id"], payload))
            await asyncio.to_thread(proposals_store.set_message, proposal["id"], channel.id, sent.id)
        except Exception as exc:
            logger.exception("Posting a review item failed")
            await channel.send(f"❌ Couldn't show answer {payload.get('index')}: {type(exc).__name__}")
    await refresh_review_summary(session.token, summary)


async def start_interview(channel, topic: str) -> None:
    async with state.chat_lock:
        if state.interview is not None:
            await channel.send(f"An interview about **{state.interview.topic}** is already running. "
                               "Say `stop` (or press **Stop interview**) to end it first.")
            return
        state.interview = interview.Session(topic)
        await channel.send(
            f"🎤 **Interview: {topic}.** I'll ask up to {interview.MAX_QUESTIONS} questions, one at a time. "
            "Nothing is saved while we talk. At the end you review every answer, choose Owner only or "
            "Public for each, and press Confirm. **Done** ends early and reviews what you answered; "
            "**Stop interview** throws this round's answers away.")
        await interview_ask(channel)


async def interview_reply(channel, text: str) -> None:
    """The owner's message while an interview is running is the answer to the current question."""
    async with state.chat_lock:
        session = state.interview
        if session is None:
            return
        if interview.is_stop(text):
            if interview.is_done(text):
                await interview_finish(channel)
            else:
                await request_stop(channel)
            return
        if interview.is_skip(text):
            session.skipped += 1
            await close_question(session, "⏭️ Skipped.")
            await interview_ask(channel)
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
            await close_question(session, f"✅ Answered. I noted:\n{noted}")
        else:
            session.skipped += 1
            await close_question(session, "🤔 I couldn't find a fact in that, so I moved on.")
        await interview_ask(channel)


async def handle_interview_button(interaction: discord.Interaction, action: str, rest: str) -> None:
    """Done / Skip / Stop interview under a question (and the stop confirmation)."""
    await interaction.response.defer()
    try:
        n = int(rest)
    except ValueError:
        return
    async with state.chat_lock:
        session = state.interview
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
            await close_question(session, "⏭️ Skipped.")
            await interview_ask(channel)
        elif action == "done":
            await interview_finish(channel)
        elif action == "stop":
            await request_stop(channel)
        elif action == "stopyes":
            await interview_discard(channel)
        elif action == "resume":
            await session.message.edit(content=session.question_text, view=interview_view(n))


async def handle_review(interaction: discord.Interaction, action: str, rest: str) -> None:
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
        await message.edit(content=twin_write.review_text(payload), view=review_view(number, payload))
        if payload.get("summary_channel") and payload.get("summary_id"):
            summary = await review_board.fetch_message(
                state.client, int(payload["summary_channel"]), int(payload["summary_id"]))
            if summary is not None:
                await refresh_review_summary(payload["interview"], summary)
        return

    token = number
    if action == "cancel":
        refs = await asyncio.to_thread(twin_write.review_cancel, token)
        for ref in refs:
            if ref.get("channel_id") and ref.get("message_id"):
                await review_board.mark_message(
                    state.client, int(ref["channel_id"]), int(ref["message_id"]), "🗑️ Discarded. Nothing was saved.")
        await message.edit(content=f"🗑️ **Review discarded.** {len(refs)} answer(s) were not saved.", view=None)
        return

    if action == "confirm":
        # A double click must not run Confirm twice: the second run would report every answer the
        # first one saved as "already handled" and overwrite the ✅ messages (audit B3).
        if token in state.confirming:
            await interaction.followup.send("⏳ Already saving these answers.", ephemeral=True)
            return
        state.confirming.add(token)
        try:
            await confirm_review(interaction, message, token)
        finally:
            state.confirming.discard(token)


async def confirm_review(interaction: discord.Interaction, message, token: int) -> None:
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
                state.client, int(item["channel_id"]), int(item["message_id"]),
                twin_write.review_text(item["payload"], final=f"✅ Saved as fact #{item['fact_id']} ({where})."),
                saved_answer_view(item["fact_id"], item["visibility"]))
    for item in result["skipped"] + result["failed"]:
        failed = item in result["failed"]
        if item.get("channel_id") and item.get("message_id"):
            note = f"⚠️ Not saved: {item.get('reason', '')}" if failed else (
                "ℹ️ " + item["reason"] if item.get("reason") else "🗑️ Not saved.")
            await review_board.replace_message(
                state.client, int(item["channel_id"]), int(item["message_id"]),
                twin_write.review_text(item["payload"], final=note), None)
    lines = [f"✅ **Saved {len(result['saved'])} answer(s).**"]
    if result["skipped"]:
        lines.append(f"🗑️ {len(result['skipped'])} not saved.")
    if result["failed"]:
        lines.append(f"⚠️ {len(result['failed'])} could not be saved (see their messages).")
    lines.append("You can change any of them later: the buttons on each answer (visibility, category), "
                 "`!facts`, `!hide`, `!share`, `!delete`, or just tell me the new version.")
    await message.edit(content="\n".join(lines))


async def handle_fix(interaction: discord.Interaction, action: str, rest: str) -> None:
    """'Make public' / 'Make owner only' on a saved answer: opens the usual confirm card."""
    await interaction.response.defer()
    visibility = "public" if action == "pub" else "owner_only"
    proposal, err = await asyncio.to_thread(twin_write.propose_visibility, rest, visibility)
    if proposal is None:
        await interaction.followup.send(f"⚠️ {err}", ephemeral=True)
        return
    await console_cards.show_fact_card(interaction.channel, proposal)
