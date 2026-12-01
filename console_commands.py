"""Typed commands: the Digital Twin commands (!facts, !interview, ...) and the older site commands
(!status, !log, !journal, !vault, !teach, !github).
"""
import asyncio
import logging
import re
import discord
import requests

from database import supabase_admin as supabase
import command_menu
import facts_store
import interview
import proposals_store
import review_board
import twin_core
import limits_store
import twin_write

import console_state as state
import console_power
import console_chat
import console_checks
import console_github
import console_interview
import console_jobs
import console_weekly
import console_cards

logger = logging.getLogger(__name__)

VALID_REPO_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def insert_row(table: str, payload: dict[str, str]) -> None:
    if supabase is None:
        raise RuntimeError("Supabase client is not configured.")
    supabase.table(table).insert(payload).execute()


def fetch_latest_commit(repo_name: str) -> requests.Response:
    headers = {"Accept": "application/vnd.github+json"}
    if state.GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {state.GITHUB_TOKEN}"
    url = f"https://api.github.com/repos/{state.GITHUB_USERNAME}/{repo_name}/commits"
    return requests.get(url, headers=headers, params={"per_page": 1}, timeout=10)


async def handle_twin_command(message: discord.Message, cmd: str, arg: str) -> bool:
    """Returns True if the command was a Digital Twin command."""
    if cmd in command_menu.HELP_COMMANDS:  # the list only; `action` opens the buttons
        await console_chat.send_chunks(message.channel, command_menu.commands_text())
        return True

    if cmd in ("!ask", "!askpublic"):
        if not arg:
            await message.channel.send(f"⚠️ Use: `{cmd} <question>`")
            return True
        await console_chat.answer_in_channel(message.channel, arg, "owner" if cmd == "!ask" else "public")
        return True

    if cmd == "!limits":
        text = await asyncio.to_thread(limits_command, arg)
        await message.channel.send(text)
        return True

    if cmd == "!github" and not arg:  # learn from GitHub (M3.4); with a name it is the older vault sync
        await console_github.command(message.channel)
        return True

    if cmd == "!report":  # the last 7 days (M3.5)
        await console_weekly.command(message.channel)
        return True

    if cmd == "!check":  # facts, the site's text and answer quality (M3.6)
        await console_checks.command(message.channel)
        return True

    if cmd == "!jobs":  # the job scopes visitors sent (sql/23)
        await console_jobs.open_jobs(message, arg)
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
        await console_chat.send_chunks(message.channel, text)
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
                await console_cards.show_fact_card(message.channel, proposal)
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
            await console_interview.start_interview(message.channel, topic)
        return True

    if cmd == "!stop":
        if state.interview is None:
            await message.channel.send("No interview is running.")
        else:
            async with state.chat_lock:
                await console_interview.request_stop(message.channel)
        return True

    if cmd == "!newchat":
        state.chat_history.clear()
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
        sent = await message.channel.send(text, view=console_cards.proposal_view(proposal["id"]))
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
        await console_chat.send_chunks(message.channel, text)
        return True

    if cmd == "!unknown":
        count = await review_board.sync(state.client, state.REVIEW_CHANNEL_ID, verify=True)
        if count == 0:
            await message.channel.send("🎉 No words waiting for review.")
        else:
            where = "this channel" if state.REVIEW_CHANNEL_ID == message.channel.id else f"<#{state.REVIEW_CHANNEL_ID}>"
            await message.channel.send(f"📝 {count} word(s) waiting for review in {where}.")
        return True

    return False


async def handle_legacy_command(message, cmd: str, arg: str) -> None:
    """The older commands that feed the public site's tabs (kept, owner only)."""
    # 1. Status Command
    if cmd == "!status":
        await message.channel.send(await asyncio.to_thread(console_power.status_report))

    # 2. Log Command
    elif cmd == "!log":
        if not arg:
            await message.channel.send("⚠️ **Format Error.** Use: `!log <event or note>`")
            return
        try:
            await asyncio.to_thread(
                insert_row,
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
                insert_row,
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
                insert_row,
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
        if not VALID_REPO_RE.fullmatch(arg):
            await message.channel.send("⚠️ **Format Error.** Use: `!github` to learn from GitHub, or `!github <repo-name>` to log its latest commit.")
            return

        try:
            response = await asyncio.to_thread(fetch_latest_commit, arg)

            if response.status_code == 200:
                commits = response.json()
                if not commits:
                    await message.channel.send(f"ℹ️ Repository `{arg}` has no commits yet.")
                    return

                latest_commit = commits[0]["commit"]["message"].splitlines()[0]
                commit_url = commits[0]["html_url"]

                await asyncio.to_thread(
                    insert_row,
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


LIMITS_HELP = (
    "Use: `!limits` to see them, or `!limits <name> <number>` to change one:\n"
    "• `visitor` messages per visitor per day · `daily` for all visitors per day · "
    "`month` the monthly budget (a hard cap) · `requests` open requests at once · "
    "`idle` quiet minutes that end a live chat or takeover · "
    "`background` model calls a day for the bot's own work (GitHub)"
)


def limits_command(arg: str) -> str:
    """!limits (show) and !limits <visitor|daily|month|requests|idle|background> <number> (change one default)."""
    parts = arg.split()
    try:
        if parts:
            if len(parts) != 2 or parts[0].lower() not in limits_store.SETTING_NAMES or not parts[1].isdigit():
                return "⚠️ " + LIMITS_HELP
            limits_store.set_setting(limits_store.SETTING_NAMES[parts[0].lower()], int(parts[1]))
        s = limits_store.settings()
        month = limits_store.month_used()
    except ValueError as exc:
        return f"⚠️ {exc}"
    except Exception as exc:
        logger.exception("!limits failed")
        return f"❌ Couldn't read the limits ({type(exc).__name__}). Did you run sql/11?"
    head = "✅ Changed. " if parts else ""
    mode = s.get("site_mode") or "normal"
    mode_line = f"• site mode: **{mode}**" + (" (switched by itself)" if s.get("mode_set_by") == "auto" else "")
    mode_line += " · change it with `/bot site`\n"
    return (f"{head}🚦 **Chat limits** (the site; Malaysia days)\n"
            f"• per visitor per day: **{s['per_session_daily']}**\n"
            f"• all visitors per day: **{s['global_daily']}**\n"
            f"• monthly budget (hard cap): **{s['monthly_budget']:,}** · used this month: {month:,}\n"
            f"• open requests at once: **{s.get('max_open_requests', 10)}**\n"
            f"• a live chat or takeover ends after **{s.get('idle_minutes', 10)}** quiet minutes\n"
            f"• the bot's own work (GitHub, weekly report): **{s.get('background_daily', 20)}** model calls a day\n" + mode_line +
            "To give one visitor more, use the buttons on their card in #twin-review.\n" + LIMITS_HELP)
