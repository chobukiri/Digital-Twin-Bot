"""The bot panel: typed keywords, sleep / off / on, and refusing work while asleep or off."""
import asyncio

import pytest

import bot_control
from fakes.discord_fake import FakeInteraction, custom_ids, fake_message
from helpers import OWNER_ID, run


@pytest.mark.parametrize("text, expected", [
    ("bot panel", bot_control.PANEL),
    ("!panel", bot_control.PANEL),
    ("Bot panel please", bot_control.PANEL),
    ("start bot", bot_control.START),
    ("can you start bot now", bot_control.START),
    ("what does the bot panel do in my long project description here", None),  # > 8 words: chat
    ("tell me about my bot", None),
])
def test_typed_keywords(text, expected):
    assert bot_control.parse(text) == expected


def _press(bot, message, action):
    inter = FakeInteraction(OWNER_ID, bot.console, f"tw:ctl:{action}:0", message=message)
    run(bot.on_interaction(inter))
    return inter


def test_panel_sleep_and_wake(bot, db):
    run(bot.on_message(fake_message(OWNER_ID, bot.console, "bot panel")))
    panel = bot.console.sent[-1]
    assert custom_ids(panel.view) == ["tw:ctl:sleep:0", "tw:ctl:restart:0", "tw:ctl:off:0", "tw:ctl:close:0"]

    _press(bot, panel, "sleep")
    assert bot.state.mode == "sleep"
    assert db.rows("bot_status")[0]["state"] == "sleep"

    note = fake_message(OWNER_ID, bot.console, "hello?")
    run(bot.on_message(note))
    assert note.reactions == ["😴"]

    _press(bot, panel, "wake")
    assert bot.state.mode == "on"


def test_buttons_are_refused_while_asleep(bot):
    bot.state.mode = "sleep"
    inter = FakeInteraction(OWNER_ID, bot.console, "tw:cmd:facts:0")
    run(bot.on_interaction(inter))
    assert inter.replies == [bot_control.MSG_ASLEEP_REFUSE]


def test_turn_off_is_silent_and_start_bot_turns_it_on(bot):
    run(bot.on_message(fake_message(OWNER_ID, bot.console, "bot panel")))
    panel = bot.console.sent[-1]
    _press(bot, panel, "off")
    assert "Turn the bot off?" in panel.content
    _press(bot, panel, "offyes")
    assert bot.state.mode == "off"

    before = len(bot.console.sent)
    run(bot.on_message(fake_message(OWNER_ID, bot.console, "what are my skills?")))
    assert len(bot.console.sent) == before  # off: nothing at all

    run(bot.on_message(fake_message(OWNER_ID, bot.console, "start bot")))
    assert bot.state.mode == "on"
    assert bot_control.MSG_ON in bot.console.sent[-1].content


def test_close_only_removes_the_buttons(bot):
    run(bot.on_message(fake_message(OWNER_ID, bot.console, "bot panel")))
    panel = bot.console.sent[-1]
    _press(bot, panel, "close")
    assert panel.view is None and bot.state.mode == "on"


# --- B1: only the sleep itself is timed -----------------------------------------------------------
def _fast_status_loop(bot, monkeypatch):
    monkeypatch.setattr(bot.state, "STATUS_EVERY_SEC", 0.01)
    monkeypatch.setattr(bot.state, "SLEEP_GAP_SEC", 0.05)
    quits = []

    async def fake_quit(text, note, attempts=1):
        quits.append(note)
    monkeypatch.setattr(bot.console_power, "quit_bot", fake_quit)
    return quits


def test_b1_a_slow_database_is_not_a_pc_sleep(bot, monkeypatch):
    import time
    import status_store
    quits = _fast_status_loop(bot, monkeypatch)
    beats = []

    def slow_heartbeat(mode):
        time.sleep(0.15)  # far longer than sleep + gap together
        beats.append(mode)
        if len(beats) >= 3:
            bot.state.stopping = True
    monkeypatch.setattr(status_store, "heartbeat", slow_heartbeat)
    run(asyncio.wait_for(bot.console_power.status_loop(), 5))
    assert quits == [] and len(beats) == 3


def test_b1_a_hanging_database_call_is_given_up_on(bot, monkeypatch):
    import time
    import status_store
    quits = _fast_status_loop(bot, monkeypatch)
    monkeypatch.setattr(bot.state, "DB_TIMEOUT_SEC", 0.05)
    calls = []

    def hanging_heartbeat(mode):
        calls.append(mode)
        if len(calls) >= 2:
            bot.state.stopping = True
        time.sleep(0.3)
    monkeypatch.setattr(status_store, "heartbeat", hanging_heartbeat)
    run(asyncio.wait_for(bot.console_power.status_loop(), 5))
    assert quits == [] and len(calls) == 2


def test_b1_a_real_clock_jump_still_quits(bot, monkeypatch):
    quits = _fast_status_loop(bot, monkeypatch)
    clock = iter([1000.0, 1000.0 + 600])  # ten minutes passed during one short sleep
    monkeypatch.setattr(bot.console_power, "wall_clock", lambda: next(clock))
    run(asyncio.wait_for(bot.console_power.status_loop(), 5))
    assert quits == ["PC was asleep"]


# --- B2: "quit" is never overwritten --------------------------------------------------------------
def test_b2_a_heartbeat_after_quit_keeps_quit(db):
    import status_store
    status_store.heartbeat("on")
    status_store.mark_quit("quit from Discord")
    status_store.heartbeat("on")  # e.g. the status loop was mid-way when Quit was pressed
    row = db.rows("bot_status")[0]
    assert row["state"] == "quit" and row["note"] == "quit from Discord"


# --- quit, restart, /bot start --------------------------------------------------------------------
def _record_exits(bot, monkeypatch):
    exits = []
    monkeypatch.setattr(bot.console_power, "schedule_exit", lambda restart, delay=1.5: exits.append(restart))
    return exits


def test_quit_completely_records_it_and_exits(bot, db, monkeypatch):
    import status_store
    exits = _record_exits(bot, monkeypatch)
    status_store.write_marker(0, 0)
    run(bot.on_message(fake_message(OWNER_ID, bot.console, "bot panel")))
    panel = bot.console.sent[-1]
    _press(bot, panel, "off")
    _press(bot, panel, "quityes")
    assert exits == [False]
    assert db.rows("bot_status")[0]["state"] == "quit"
    assert status_store.read_marker() is None  # a clean exit: the next start reports no crash
    notice = bot.console.sent[-1]
    assert bot_control.MSG_QUIT in notice.content and f"<@{OWNER_ID}>" in notice.content  # phone ping


def test_restart_schedules_a_restart(bot, monkeypatch):
    exits = _record_exits(bot, monkeypatch)
    run(bot.on_message(fake_message(OWNER_ID, bot.console, "bot panel")))
    panel = bot.console.sent[-1]
    _press(bot, panel, "restart")
    assert exits == [True] and panel.content == bot_control.MSG_RESTART and panel.view is None


def test_bot_start_from_another_device_turns_it_on(bot, db, monkeypatch):
    from datetime import datetime, timezone
    bot.state.mode = "off"
    db.seed("bot_status", {"id": 1, "state": "off",
                           "start_requested_at": datetime.now(timezone.utc).isoformat()})
    monkeypatch.setattr(bot.state, "STATUS_EVERY_SEC", 0.01)

    async def until_on():
        task = asyncio.create_task(bot.console_power.status_loop())
        for _ in range(300):
            await asyncio.sleep(0.01)
            if bot.state.mode == "on":
                break
        bot.state.stopping = True
        await asyncio.wait_for(task, 2)
    run(until_on())

    assert bot.state.mode == "on"
    assert db.rows("bot_status")[0]["start_requested_at"] is None  # handled once
    assert "turned on with `/bot start`" in bot.console.sent[-1].content


def test_a_second_status_loop_tick_does_not_turn_on_again(db):
    import status_store
    db.seed("bot_status", {"id": 1, "start_requested_at": "2026-11-29T00:00:00+00:00"})
    assert status_store.take_start_request() is True
    assert status_store.take_start_request() is False
