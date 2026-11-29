"""M2.5 follow-up: "Chat with Gui" (sql/19 mirrored in the fake; the Discord side is in
tests/deno/call_test.ts). While the owner is online a visitor can ask to chat; the owner answers
Accept (= take over) or Not now. The page tells visitors they can, and only while the owner is online."""
from datetime import datetime, timedelta, timezone

import pytest

import limits_store
import live_chat
from database import supabase, supabase_admin
from fakes.llm_fake import ANSWER
from fakes.supabase_fake import FakeAPIError
from helpers import site_reply

V = "visitor-call-0001"
W = "visitor-call-0002"


def _now():
    return datetime.now(timezone.utc)


@pytest.fixture
def world(db, llm):
    db.seed("facts", {"id": 1, "topic": "projects", "text": "Built FPS-Mutation with a five-person team.",
                      "visibility": "public"})
    llm.on(ANSWER, {"reply": "Gui built FPS-Mutation.", "used_fact_ids": [1]})
    db.seed("bot_status", {"id": 1, "state": "on", "owner_presence": "online", "owner_presence_at": _now().isoformat()})
    return db


def row(db, session=V):
    return next(r for r in db.rows("chat_usage") if r["session_id"] == session)


def texts(db, session=V, role=None):
    return [m["text"] for m in db.rows("chat_messages") if m["session_id"] == session and (role is None or m["role"] == role)]


def answer(action, session=V):
    return supabase_admin.rpc("call_answer", {"p_session": session, "p_day": limits_store.today().isoformat(),
                                              "p_action": action}).execute().data


# --- asking -----------------------------------------------------------------------------------------------
def test_asking_while_gui_is_online_sends_a_request_the_visitor_can_see(world):
    assert live_chat.call_gui(V) == "sent"
    assert (row(world)["call_state"], row(world)["call_count"]) == ("pending", 1)
    assert live_chat.updates(V).lines[-1]["text"] == "You asked to chat with Gui. Waiting for an answer…"


@pytest.mark.parametrize("presence", ["idle", "dnd", "offline", None])
def test_nothing_is_sent_unless_gui_is_online(world, presence):
    world.rows("bot_status")[0]["owner_presence"] = presence
    assert live_chat.call_gui(V) == "offline"
    assert world.rows("chat_usage") == [] and world.rows("chat_messages") == []


def test_a_stale_presence_counts_as_offline(world):
    world.rows("bot_status")[0]["owner_presence_at"] = (_now() - timedelta(seconds=200)).isoformat()
    assert live_chat.call_gui(V) == "offline"


def test_one_request_every_ten_minutes(world):
    assert live_chat.call_gui(V) == "sent"
    assert live_chat.call_gui(V) == "pending"  # still waiting: no second ping
    assert len(texts(world, role="system")) == 1
    answer("decline")
    assert live_chat.call_gui(V) == "wait"     # answered, but too soon to ask again
    row(world)["call_at"] = (_now() - timedelta(minutes=11)).isoformat()
    assert live_chat.call_gui(V) == "sent"


def test_five_requests_a_day_at_most(world):
    for n in range(5):
        assert live_chat.call_gui(V) == "sent"
        answer("decline")
        row(world)["call_at"] = (_now() - timedelta(minutes=11)).isoformat()
    assert live_chat.call_gui(V) == "limit"
    assert row(world)["call_count"] == 5


def test_while_gui_is_chatting_there_is_nothing_to_ask(world):
    site_reply("What is FPS-Mutation?", V)
    row(world).update(taken_over=True, last_owner_at=_now().isoformat())
    assert live_chat.call_gui(V) == "chatting"
    assert row(world)["call_state"] is None


def test_an_ended_chat_opens_again(world):
    site_reply("What is FPS-Mutation?", V)
    row(world).update(chat_state="ended", ended_at=_now().isoformat())
    assert live_chat.call_gui(V) == "sent"
    assert row(world)["chat_state"] == "open"


def test_requests_do_not_use_up_the_visitors_messages(world):
    live_chat.call_gui(V)
    assert row(world)["used"] == 0
    assert world.rows("chat_usage_daily") == [] or world.rows("chat_usage_daily")[0]["used"] == 0


def test_asking_fails_softly(world):
    world.fail = lambda role, name, op: name == "call_gui"
    assert live_chat.call_gui(V) == "unavailable"  # before sql/19 is run, or the database is down


def test_a_bad_session_id_is_refused(world):
    with pytest.raises(FakeAPIError):
        supabase.rpc("call_gui", {"p_session": "bad id!"}).execute()


# --- answering --------------------------------------------------------------------------------------------
def test_accept_takes_over_and_the_visitor_is_told(world):
    live_chat.call_gui(V)
    assert answer("accept") == "ok"
    assert (row(world)["call_state"], row(world)["taken_over"]) == ("accepted", True)
    got = live_chat.updates(V)
    assert got.taken_over is True
    assert "Gui has joined the chat." in [line["text"] for line in got.lines]


def test_not_now_tells_the_visitor_and_the_assistant_keeps_going(world):
    live_chat.call_gui(V)
    assert answer("decline") == "ok"
    assert row(world)["call_state"] == "declined" and row(world)["taken_over"] is False
    assert live_chat.CALL_DECLINED_TEXT in [line["text"] for line in live_chat.updates(V).lines]
    assert "Public info" in site_reply("What is FPS-Mutation?", V)  # the bot still answers


def test_a_request_is_answered_once(world):
    live_chat.call_gui(V)
    assert answer("accept") == "ok"
    assert answer("decline") == "already"
    assert answer("accept") == "already"
    assert row(world)["call_state"] == "accepted"


def test_answers_for_an_old_day_or_a_stranger_change_nothing(world):
    live_chat.call_gui(V)
    day = limits_store.today().isoformat()
    assert supabase_admin.rpc("call_answer", {"p_session": V, "p_day": "2020-01-01", "p_action": "accept"}).execute().data == "expired"
    assert supabase_admin.rpc("call_answer", {"p_session": W, "p_day": day, "p_action": "accept"}).execute().data == "bad"
    assert supabase_admin.rpc("call_answer", {"p_session": V, "p_day": day, "p_action": "delete"}).execute().data == "bad"
    assert row(world)["call_state"] == "pending"


# --- who may do what --------------------------------------------------------------------------------------
def test_the_public_key_can_only_ask(world):
    live_chat.call_gui(V)
    day = limits_store.today().isoformat()
    for name, params in [("call_answer", {"p_session": V, "p_day": day, "p_action": "accept"}),
                         ("call_info", {"p_session": V, "p_day": day})]:
        with pytest.raises(FakeAPIError):
            supabase.rpc(name, params).execute()
    assert row(world)["call_state"] == "pending"


def test_the_info_for_the_ping_has_the_latest_question(world):
    world.seed("desk_config", {"id": 1, "live_channel_id": "555"})
    site_reply("What is FPS-Mutation?", V)
    live_chat.call_gui(V)
    info = supabase_admin.rpc("call_info", {"p_session": V, "p_day": limits_store.today().isoformat()}).execute().data
    assert (info["last_question"], info["call_state"], info["live_channel_id"]) == ("What is FPS-Mutation?", "pending", "555")


# --- the page ---------------------------------------------------------------------------------------------
def _page(monkeypatch, tmp_path):
    import twin_memory
    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(twin_memory, "MEMORY_PATH", tmp_path / "twin_memory.json")
    return AppTest.from_file("../app.py", default_timeout=30).run()


def _call_buttons(at):
    return [b for b in at.button if b.key == "call_gui_btn"]


def test_the_page_tells_visitors_they_can_chat_with_gui_while_gui_is_online(world, monkeypatch, tmp_path):
    at = _page(monkeypatch, tmp_path)
    assert not at.exception
    assert any("Chat with Gui" in b.label for b in _call_buttons(at))
    assert any("Gui is online right now" in i.value and "notification" in i.value for i in at.info)


def test_the_page_has_no_button_while_gui_is_away(world, monkeypatch, tmp_path):
    world.rows("bot_status")[0]["owner_presence"] = "idle"
    at = _page(monkeypatch, tmp_path)
    assert _call_buttons(at) == []
    assert not any("Gui is online right now" in i.value for i in at.info)


def test_pressing_the_button_notifies_gui_and_waits(world, monkeypatch, tmp_path):
    at = _page(monkeypatch, tmp_path)
    _call_buttons(at)[0].click().run()
    assert not at.exception
    sid = at.session_state["visitor_id"]
    assert row(world, sid)["call_state"] == "pending"
    assert _call_buttons(at) == []  # no second press while waiting
    assert any("Gui has been notified" in c.value for c in at.caption)


def test_when_gui_accepts_the_page_shows_the_chat_with_gui(world, monkeypatch, tmp_path):
    at = _page(monkeypatch, tmp_path)
    _call_buttons(at)[0].click().run()
    sid = at.session_state["visitor_id"]
    assert answer("accept", sid) == "ok"
    at.run()
    assert "🙋 Gui is chatting with you now." in [c.value for c in at.caption]
    assert _call_buttons(at) == []


def test_when_gui_says_not_now_the_page_says_so_and_does_not_offer_again(world, monkeypatch, tmp_path):
    at = _page(monkeypatch, tmp_path)
    _call_buttons(at)[0].click().run()
    sid = at.session_state["visitor_id"]
    answer("decline", sid)
    at.run()
    assert any("can't chat right now" in c.value for c in at.caption)
    assert _call_buttons(at) == []


def test_a_failed_press_says_so_and_changes_nothing(world, monkeypatch, tmp_path):
    at = _page(monkeypatch, tmp_path)
    world.fail = lambda role, name, op: name == "call_gui"
    _call_buttons(at)[0].click().run()
    assert not at.exception
    assert [t.value for t in at.toast] == ["Couldn't reach Gui right now. The assistant can still help."]
    assert world.rows("chat_messages") == []
