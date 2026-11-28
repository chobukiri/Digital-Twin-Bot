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
    assert bot._mode == "sleep"
    assert db.rows("bot_status")[0]["state"] == "sleep"

    note = fake_message(OWNER_ID, bot.console, "hello?")
    run(bot.on_message(note))
    assert note.reactions == ["😴"]

    _press(bot, panel, "wake")
    assert bot._mode == "on"


def test_buttons_are_refused_while_asleep(bot):
    bot._mode = "sleep"
    inter = FakeInteraction(OWNER_ID, bot.console, "tw:cmd:facts:0")
    run(bot.on_interaction(inter))
    assert inter.replies == [bot_control.MSG_ASLEEP_REFUSE]


def test_turn_off_is_silent_and_start_bot_turns_it_on(bot):
    run(bot.on_message(fake_message(OWNER_ID, bot.console, "bot panel")))
    panel = bot.console.sent[-1]
    _press(bot, panel, "off")
    assert "Turn the bot off?" in panel.content
    _press(bot, panel, "offyes")
    assert bot._mode == "off"

    before = len(bot.console.sent)
    run(bot.on_message(fake_message(OWNER_ID, bot.console, "what are my skills?")))
    assert len(bot.console.sent) == before  # off: nothing at all

    run(bot.on_message(fake_message(OWNER_ID, bot.console, "start bot")))
    assert bot._mode == "on"
    assert bot_control.MSG_ON in bot.console.sent[-1].content


def test_close_only_removes_the_buttons(bot):
    run(bot.on_message(fake_message(OWNER_ID, bot.console, "bot panel")))
    panel = bot.console.sent[-1]
    _press(bot, panel, "close")
    assert panel.view is None and bot._mode == "on"


# --- B1: only the sleep itself is timed -----------------------------------------------------------
def _fast_status_loop(bot, monkeypatch):
    monkeypatch.setattr(bot, "_STATUS_EVERY_SEC", 0.01)
    monkeypatch.setattr(bot, "_SLEEP_GAP_SEC", 0.05)
    quits = []

    async def fake_quit(text, note, attempts=1):
        quits.append(note)
    monkeypatch.setattr(bot, "_quit", fake_quit)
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
            bot._stopping = True
    monkeypatch.setattr(status_store, "heartbeat", slow_heartbeat)
    run(asyncio.wait_for(bot._status_loop(), 5))
    assert quits == [] and len(beats) == 3


def test_b1_a_hanging_database_call_is_given_up_on(bot, monkeypatch):
    import time
    import status_store
    quits = _fast_status_loop(bot, monkeypatch)
    monkeypatch.setattr(bot, "_DB_TIMEOUT_SEC", 0.05)
    calls = []

    def hanging_heartbeat(mode):
        calls.append(mode)
        if len(calls) >= 2:
            bot._stopping = True
        time.sleep(0.3)
    monkeypatch.setattr(status_store, "heartbeat", hanging_heartbeat)
    run(asyncio.wait_for(bot._status_loop(), 5))
    assert quits == [] and len(calls) == 2


def test_b1_a_real_clock_jump_still_quits(bot, monkeypatch):
    quits = _fast_status_loop(bot, monkeypatch)
    clock = iter([1000.0, 1000.0 + 600])  # ten minutes passed during one short sleep
    monkeypatch.setattr(bot, "_wall_clock", lambda: next(clock))
    run(asyncio.wait_for(bot._status_loop(), 5))
    assert quits == ["PC was asleep"]
