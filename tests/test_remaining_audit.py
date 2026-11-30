"""The rest of the audit: B8, B10, B11, B12, B14, P3, P6 (decision) and P10 for a one-person server."""
import importlib.util
import socket
from pathlib import Path
from types import SimpleNamespace

import pytest

from fakes.llm_fake import CATEGORY, EXTRACT, INTERVIEW_QUESTION
from helpers import button_id, press, run, say, with_button

ROOT = Path(__file__).resolve().parent.parent


# --- P10: a server with only the owner and the bot gives no warning ------------------------------
@pytest.mark.parametrize("members, warned", [(1, False), (2, False), (3, True)])
def test_p10_only_warns_when_someone_else_is_in_the_server(bot, members, warned):
    guild = SimpleNamespace(default_role="everyone", member_count=members)
    for channel in (bot.console, bot.review):
        channel.guild = guild
        channel.permissions_for = lambda role: SimpleNamespace(view_channel=True)
    assert bool(bot.console_power.visible_to_everyone()) is warned


# --- B8: database outages are announced once, and so is the recovery ---------------------------
def test_b8_one_notice_after_three_failures_and_one_on_recovery(bot):
    async def go():
        for _ in range(5):
            await bot.console_power.db_health(False, "status updates fail")
        await bot.console_power.db_health(True)
        await bot.console_power.db_health(True)
    run(go())
    texts = bot.console.texts
    assert sum("can't reach the database" in t for t in texts) == 1
    assert sum("reachable again" in t for t in texts) == 1


def test_b8_a_short_blip_is_not_announced(bot):
    async def go():
        await bot.console_power.db_health(False)
        await bot.console_power.db_health(False)
        await bot.console_power.db_health(True)
    run(go())
    assert bot.console.texts == []


def test_b8_heartbeat_reports_whether_it_was_written(db):
    import status_store
    assert status_store.heartbeat("on") is True
    db.fail = lambda role, table, op: table == "bot_status"
    assert status_store.heartbeat("on") is False


def test_b8_the_status_loop_announces_an_outage(bot, db, monkeypatch):
    import asyncio
    monkeypatch.setattr(bot.state, "STATUS_EVERY_SEC", 0.01)
    db.fail = lambda role, table, op: table == "bot_status"

    async def until_notice():
        task = asyncio.create_task(bot.console_power.status_loop())
        for _ in range(300):
            await asyncio.sleep(0.01)
            if any("can't reach the database" in t for t in bot.console.texts):
                break
        bot.state.stopping = True
        await asyncio.wait_for(task, 2)
    run(until_notice())
    assert any("can't reach the database" in t for t in bot.console.texts)


# --- B12: Edit text opens without a database round trip ----------------------------------------
def test_b12_edit_text_uses_the_text_the_card_shows(bot, db, llm):
    from fakes.llm_fake import CLASSIFY
    llm.on(CLASSIFY, {"items": [{"action": "add", "text": "I like durian.", "topic": "personal"}]})
    say(bot, "I like durian")
    card = bot.console.sent[-1]
    db.fail = lambda role, table, op: table == "proposals"  # the database is slow / down right now
    opened = press(bot, button_id(card, "tw:fact:edit:"), card)
    assert opened.response.modal is not None
    assert opened.response.modal.children[0].default == "I like durian."


# --- B14: interviews are not lost to idleness or a restart --------------------------------------
QUESTIONS = ["Where are you based right now?", "What hobbies do you enjoy most?"]


def _interview_with_one_answer(bot, llm):
    llm.on(INTERVIEW_QUESTION, *[{"question": q} for q in QUESTIONS])
    llm.on(EXTRACT, {"facts": ["I live in Kuala Lumpur."]})
    llm.on(CATEGORY, {"path": None})
    say(bot, "!interview personal")
    say(bot, "Kuala Lumpur")


def test_b14_an_idle_interview_goes_to_the_review_by_itself(bot, db, llm, monkeypatch):
    import interview
    _interview_with_one_answer(bot, llm)
    monkeypatch.setattr(interview, "IDLE_SEC", -1)  # 30 minutes have passed
    run(bot.console_interview.finish_idle_interview())
    assert bot.state.interview is None
    assert any("no reply for 30 minutes" in t for t in bot.console.texts)
    assert len(with_button(bot, "tw:ivr:own:")) == 1 and len(db.rows("proposals")) == 1  # stored


def test_b14_restart_saves_the_interview_first(bot, db, llm, monkeypatch):
    exits = []
    monkeypatch.setattr(bot.console_power, "schedule_exit", lambda restart, delay=1.5: exits.append(restart))
    _interview_with_one_answer(bot, llm)
    say(bot, "bot panel")
    panel = bot.console.sent[-1]
    press(bot, "tw:ctl:restart:0", panel)
    assert exits == [True] and bot.state.interview is None
    assert any("because the bot is stopping" in t for t in bot.console.texts)
    assert len(db.rows("proposals")) == 1  # the review is in the database, so it survives


def test_b14_an_interview_with_no_answers_is_simply_dropped(bot, db, llm, monkeypatch):
    monkeypatch.setattr(bot.console_power, "schedule_exit", lambda restart, delay=1.5: None)
    llm.on(INTERVIEW_QUESTION, {"question": QUESTIONS[0]})
    say(bot, "!interview personal")
    run(bot.console_interview.save_interview_before_exit())
    assert db.rows("proposals") == []


# --- B10: the launcher only reports success once the bot really runs ------------------------------
def test_b10_wait_until_running_sees_a_held_port(bot, monkeypatch):
    holder = socket.socket()
    holder.bind(("127.0.0.1", 0))
    holder.listen(1)
    monkeypatch.setattr(bot.launcher, "INSTANCE_LOCK_PORT", holder.getsockname()[1])
    try:
        assert bot.launcher.wait_until_running(timeout=2) is True
    finally:
        holder.close()


def test_b10_wait_until_running_gives_up(bot, monkeypatch):
    free = socket.socket()
    free.bind(("127.0.0.1", 0))
    port = free.getsockname()[1]
    free.close()  # nothing listens here now
    monkeypatch.setattr(bot.launcher, "INSTANCE_LOCK_PORT", port)
    assert bot.launcher.wait_until_running(timeout=0.6) is False


def test_b10_the_startup_error_is_shown(bot, monkeypatch, tmp_path):
    err = tmp_path / "bot.err"
    err.write_text("Traceback (most recent call last):\nModuleNotFoundError: No module named 'discord'\n",
                   encoding="utf-8")
    monkeypatch.setattr(bot.launcher, "ERR_PATH", err)
    assert "No module named 'discord'" in bot.launcher.startup_error()


# --- P3: the public site never holds the service key --------------------------------------------
def _load_real_database(monkeypatch, env):
    """Import the REAL database.py with .env loading and client creation stubbed out."""
    import dotenv
    import supabase
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **k: None)
    monkeypatch.setattr(supabase, "create_client", lambda url, key: SimpleNamespace(key=key))
    for name in ("SUPABASE_URL", "SUPABASE_KEY", "SUPABASE_SERVICE_KEY", "TWIN_PUBLIC_SITE"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    spec = importlib.util.spec_from_file_location("real_database_under_test", ROOT / "database.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


KEYS = {"SUPABASE_URL": "https://x.supabase.co", "SUPABASE_KEY": "publishable", "SUPABASE_SERVICE_KEY": "secret"}


def test_p3_the_public_site_gets_no_admin_client_and_no_key(monkeypatch):
    import os
    module = _load_real_database(monkeypatch, {**KEYS, "TWIN_PUBLIC_SITE": "1"})
    assert module.supabase_admin is None and module.supabase.key == "publishable"
    assert "SUPABASE_SERVICE_KEY" not in os.environ


def test_p3_the_bot_gets_the_admin_client(monkeypatch):
    module = _load_real_database(monkeypatch, KEYS)
    assert module.supabase_admin.key == "secret"


def test_p3_a_missing_service_key_no_longer_falls_back_to_the_public_key(monkeypatch):
    module = _load_real_database(monkeypatch, {k: v for k, v in KEYS.items() if k != "SUPABASE_SERVICE_KEY"})
    assert module.supabase_admin is None


def test_p3_app_marks_itself_as_the_public_site_before_importing_database():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    marker = source.index('os.environ["TWIN_PUBLIC_SITE"] = "1"')
    assert marker < source.index("import database")
    for module in ("ai_service", "limits_store", "live_chat", "visitor_id"):  # each imports database
        assert marker < source.index(f"import {module}")


# --- P6 (decision): the owner is told that taught words apply to visitors -----------------------
def test_p6_alias_cards_say_visitors_use_the_word_too(db):
    import twin_core
    proposal, err = twin_core.propose_alias("industrial training", "internship")
    assert err == ""
    assert "Visitors' questions will understand this word too" in twin_core.describe_alias_proposal(proposal)


# --- B11: the alias card is built off the event loop and still posts --------------------------
def test_b11_alias_command_still_posts_its_card(bot, db):
    say(bot, "!alias industrial training = internship")
    card = bot.console.sent[-1]
    assert "Learn a new word?" in card.content and button_id(card, "tw:prop:approve:")


def test_review_card_still_posts_after_b11(bot, db, llm):
    import review_board
    db.seed("unknown_terms", {"term": "flibbertigibbet", "example_question": "what is a flibbertigibbet?"})
    assert run(review_board.sync(bot.state.client, bot.state.REVIEW_CHANNEL_ID)) == 1
    assert "flibbertigibbet" in bot.review.texts[-1]


def test_nothing_imports_twin_write_from_the_site():
    for name in ("app.py", "ai_service.py"):
        source = (ROOT / name).read_text(encoding="utf-8")
        assert "import twin_write" not in source and "import main_bot" not in source

