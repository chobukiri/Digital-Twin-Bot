"""Live chat view and takeover, Python side (sql/14 mirrored in the fake; the Discord side is in
tests/deno/live_test.ts).

Every answered visitor message is logged for #twin-live; while Gui has taken over, the bot makes no
model call and counts nothing, the visitor's message is logged, and Gui's replies reach the page.
"""
import time
from datetime import datetime, timedelta, timezone

import pytest

import limits_store
import live_chat
from fakes.llm_fake import ANSWER
from fakes.supabase_fake import FakeAPIError
from helpers import site_reply

V = "visitor-live-0001"


@pytest.fixture
def world(db, llm):
    db.seed("facts", {"id": 1, "topic": "projects", "text": "Built FPS-Mutation with a five-person team.",
                      "visibility": "public"})
    llm.on(ANSWER, {"reply": "Gui built FPS-Mutation.", "used_fact_ids": [1]})
    return db


def lines(db, session=V):
    return [(m["role"], m["text"]) for m in db.rows("chat_messages") if m["session_id"] == session]


def take_over(db, session=V, minutes_ago=0):
    row = next(r for r in db.rows("chat_usage") if r["session_id"] == session)
    row["taken_over"] = True
    row["last_owner_at"] = (datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)).isoformat()


# --- the transcript ---------------------------------------------------------------------------------------
def test_each_answer_is_logged_for_the_owner(world):
    site_reply("What is FPS-Mutation?", V)
    assert lines(world) == [("visitor", "What is FPS-Mutation?"),
                            ("bot", "**Public info:**\n\nGui built FPS-Mutation.")]


def test_refused_messages_are_not_logged(world):
    world.seed("chat_limit_settings", {"id": 1, "per_session_daily": 1})
    site_reply("What is FPS-Mutation?", V)
    site_reply("And again?", V)  # over the limit
    assert [r for r, _ in lines(world)] == ["visitor", "bot"]


def test_the_transcript_cannot_be_padded(world):
    site_reply("What is FPS-Mutation?", V)
    assert live_chat.log_turn(V, "fake question", "fake answer") is False  # one bot line per counted message
    assert live_chat.log_turn(V, "fake question", None) is False          # visitor-only lines need a takeover
    assert len(lines(world)) == 2


def test_the_public_key_cannot_read_the_transcript(world):
    from database import supabase
    site_reply("What is FPS-Mutation?", V)
    assert supabase.table("chat_messages").select("*").execute().data == []
    with pytest.raises(FakeAPIError):
        supabase.table("chat_messages").insert({"session_id": V, "role": "owner", "text": "x"}).execute()


# --- takeover --------------------------------------------------------------------------------------------
def test_while_taken_over_the_bot_stays_quiet_and_counts_nothing(world, llm):
    site_reply("What is FPS-Mutation?", V)
    take_over(world)
    reply = site_reply("Can I talk to Gui?", V)
    assert reply == live_chat.TAKEN_OVER_NOTE
    assert len(llm.calls_for(ANSWER)) == 1  # only the first message reached the model
    assert world.rows("chat_usage")[0]["used"] == 1
    assert lines(world)[-1] == ("visitor", "Can I talk to Gui?")


def test_gui_replies_reach_the_page(world):
    site_reply("What is FPS-Mutation?", V)
    take_over(world)
    world.seed("chat_messages", {"session_id": V, "day": limits_store.today().isoformat(), "role": "system",
                                 "text": "Gui has joined the chat."},
               {"session_id": V, "day": limits_store.today().isoformat(), "role": "owner", "text": "Hi, Gui here!"})
    got = live_chat.updates(V)
    assert got.taken_over is True
    assert [(x["role"], x["text"]) for x in got.lines] == [("system", "Gui has joined the chat."), ("owner", "Hi, Gui here!")]
    again = live_chat.updates(V, got.lines[-1]["id"])
    assert again.lines == [] and again.taken_over is True


def _age_lines(db, minutes):
    old = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()
    for m in db.rows("chat_messages"):
        m["created_at"] = old


def test_takeover_ends_after_ten_quiet_minutes_on_both_sides(world, llm):
    """sql/17: the idle time is a setting, 10 minutes by default (20 was too long for the owner)."""
    site_reply("What is FPS-Mutation?", V)
    take_over(world, minutes_ago=6)
    _age_lines(world, 6)
    assert live_chat.updates(V).taken_over is True  # 6 quiet minutes: still Gui's chat
    take_over(world, minutes_ago=11)
    _age_lines(world, 11)
    got = live_chat.updates(V)
    assert got.taken_over is False
    assert got.lines[-1]["text"].startswith("Gui has left the chat")
    assert "FPS-Mutation" in site_reply("What is FPS-Mutation?", V)  # the bot answers again


def test_the_idle_time_follows_the_setting(world):
    world.seed("chat_limit_settings", {"id": 1, "idle_minutes": 30})
    site_reply("What is FPS-Mutation?", V)
    take_over(world, minutes_ago=20)
    _age_lines(world, 20)
    assert live_chat.updates(V).taken_over is True


def test_a_visitor_message_keeps_the_takeover_alive(world):
    """Quiet means BOTH sides: a visitor writing at minute 8 keeps Gui's chat going past minute 10."""
    site_reply("What is FPS-Mutation?", V)
    take_over(world, minutes_ago=8)
    _age_lines(world, 8)
    site_reply("Are you still there?", V)  # a fresh visitor line (logged while taken over)
    take_over(world, minutes_ago=15)       # Gui's last reply is now 15 minutes old
    assert live_chat.updates(V).taken_over is True


def test_the_page_checks_in(world):
    site_reply("What is FPS-Mutation?", V)
    live_chat.updates(V)
    assert world.rows("chat_usage")[0]["page_seen_at"]


def test_updates_fail_softly(world):
    world.fail = lambda role, name, op: name == "chat_updates"
    assert live_chat.updates(V) is None


def test_other_visitors_never_see_gui_replies(world):
    site_reply("What is FPS-Mutation?", V)
    world.seed("chat_messages", {"session_id": V, "day": limits_store.today().isoformat(), "role": "owner", "text": "private"})
    assert live_chat.updates("visitor-live-0002").lines == []


# --- the page ----------------------------------------------------------------------------------------------
def test_the_page_shows_gui_replies(world, monkeypatch, tmp_path):
    import twin_memory
    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(twin_memory, "MEMORY_PATH", tmp_path / "twin_memory.json")
    at = AppTest.from_file("../app.py", default_timeout=30)
    at.session_state["pending_twin_query"] = "What is FPS-Mutation?"
    at.run()
    sid = at.session_state["visitor_id"]
    take_over(world, session=sid)
    world.seed("chat_messages", {"session_id": sid, "day": limits_store.today().isoformat(), "role": "owner",
                                 "text": "Hi, Gui here!"})
    at.run()
    messages = at.session_state["twin_messages"]
    assert messages[-1] == {"role": "gui", "content": "Hi, Gui here!"}
    assert "🙋 **Gui is chatting with you now.**" in [c.value for c in at.caption]


def test_the_page_does_not_poll_for_idle_visitors(world, monkeypatch, tmp_path):
    import twin_memory
    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(twin_memory, "MEMORY_PATH", tmp_path / "twin_memory.json")
    calls = []
    monkeypatch.setattr(live_chat, "updates", lambda *a: calls.append(a))
    AppTest.from_file("../app.py", default_timeout=30).run()
    assert calls == []  # never chatted: no polling


# --- typing a reply in the visitor's thread (sql/16, PC bot) ------------------------------------------------
class _Thread:
    def __init__(self, thread_id, parent_id):
        self.id, self.parent_id, self.sent = thread_id, parent_id, []

    async def send(self, content=None, **kwargs):
        self.sent.append((content, kwargs))


class _Msg:
    def __init__(self, author_id, channel, content, msg_id=5555):
        from types import SimpleNamespace
        self.author = SimpleNamespace(id=author_id, bot=False)
        self.channel, self.content, self.id, self.reactions = channel, content, msg_id, []

    async def add_reaction(self, emoji):
        self.reactions.append(emoji)


@pytest.fixture
def thread(bot, world):
    import console_live
    site_reply("What is FPS-Mutation?", V)
    world.rows("chat_usage")[0]["thread_id"] = "777"
    world.seed("desk_config", {"id": 1, "live_channel_id": "555"})
    console_live._live_channel.update(id=None, at=0.0)
    return _Thread(777, 555)


def test_typing_in_the_thread_reaches_the_visitor_once(bot, world, thread):
    from helpers import OWNER_ID, run
    msg = _Msg(OWNER_ID, thread, "Hi, Gui here!")
    run(bot.on_message(msg))
    assert msg.reactions == ["✅"]
    owner = [m for m in world.rows("chat_messages") if m["role"] == "owner"]
    assert [(m["text"], m["posted"]) for m in owner] == [("Hi, Gui here!", "5555")]  # stored as already posted
    got = live_chat.updates(V)
    assert got.taken_over is True and [x["text"] for x in got.lines][-1] == "Hi, Gui here!"


def test_only_the_owner_and_only_live_threads(bot, world, thread):
    from helpers import OTHER_ID, OWNER_ID, run
    run(bot.on_message(_Msg(OTHER_ID, thread, "I'm not Gui")))
    run(bot.on_message(_Msg(OWNER_ID, _Thread(888, 999), "elsewhere")))
    assert not [m for m in world.rows("chat_messages") if m["role"] == "owner"]


def test_typing_in_an_old_days_thread_says_so(bot, world, thread):
    from helpers import OWNER_ID, run
    world.rows("chat_usage")[0]["day"] = "2000-01-01"
    msg = _Msg(OWNER_ID, thread, "late reply")
    run(bot.on_message(msg))
    assert msg.reactions == ["⌛"] and "That day is over" in thread.sent[-1][0]


# --- the privacy check counts people, not bots -------------------------------------------------------------
def test_privacy_check_ignores_bot_members(bot, settings):
    from types import SimpleNamespace
    settings["POWER_APP_ID"] = "123"
    owner_bot_and_twin_power = SimpleNamespace(member_count=3, members=[])
    assert bot.console_power.people_in(owner_bot_and_twin_power) == 1
    with_members = SimpleNamespace(member_count=3, members=[SimpleNamespace(bot=False), SimpleNamespace(bot=True),
                                                            SimpleNamespace(bot=True)])
    assert bot.console_power.people_in(with_members) == 1
    a_friend = SimpleNamespace(member_count=4, members=[])
    assert bot.console_power.people_in(a_friend) == 2


def test_limits_idle_sets_the_minutes(bot, db):
    from helpers import say
    db.seed("chat_limit_settings", {"id": 1})
    say(bot, "!limits idle 15")
    assert db.rows("chat_limit_settings")[0]["idle_minutes"] == 15
    assert "ends after **15** quiet minutes" in bot.console.texts[-1]
    say(bot, "!limits idle 1")
    assert bot.console.texts[-1].startswith("⚠️") and db.rows("chat_limit_settings")[0]["idle_minutes"] == 15
