"""M2.5 follow-up: "Chat with Gui" (sql/19 mirrored in the fake; the Discord side is in
tests/deno/call_test.ts). While the owner is online a visitor can ask to chat; the owner answers
Accept (= take over) or Not now. The page tells visitors they can, and only while the owner is online."""
import time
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
    assert site_reply("What is FPS-Mutation?", V) == "Gui built FPS-Mutation."  # the bot still answers (no "Public info:" on the site)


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
def _page(monkeypatch, tmp_path, session=None):
    """The site in a fresh browser tab. session: the id this browser keeps (a reload keeps it)."""
    import visitor_id
    from streamlit.testing.v1 import AppTest
    if session:
        monkeypatch.setattr(visitor_id, "current", lambda: session)
    return AppTest.from_file("../app.py", default_timeout=30).run()


def _call_button(at):
    found = [b for b in at.button if b.key == "call_gui_btn"]
    return found[0] if found else None


def _captions(at):
    return [c.value for c in at.caption]


def _chat_texts(at):
    return [m.markdown[0].value for m in at.chat_message if m.markdown] + _captions(at)


def test_the_page_tells_visitors_they_can_chat_with_gui_while_gui_is_online(world, monkeypatch, tmp_path):
    at = _page(monkeypatch, tmp_path)
    assert not at.exception
    button = _call_button(at)
    assert button is not None and button.label == "Chat with Gui" and not button.disabled
    assert any("Gui is online" in c and "notification" in c for c in _captions(at))


def test_the_page_has_no_button_while_gui_is_away(world, monkeypatch, tmp_path):
    world.rows("bot_status")[0]["owner_presence"] = "idle"
    at = _page(monkeypatch, tmp_path)
    assert _call_button(at) is None
    assert not any("Gui is online" in c for c in _captions(at))


def test_after_a_press_the_button_stays_but_is_dimmed(world, monkeypatch, tmp_path):
    at = _page(monkeypatch, tmp_path)
    _call_button(at).click().run()
    assert not at.exception
    sid = at.session_state["visitor_id"]
    assert row(world, sid)["call_state"] == "pending"
    assert _call_button(at).disabled is True  # still there, can't be pressed again
    assert any("Gui has been notified" in c for c in _captions(at))
    assert [t.value for t in at.toast] == ["Gui has been notified."]


def test_the_button_lights_up_again_when_the_wait_is_over(world, monkeypatch, tmp_path):
    at = _page(monkeypatch, tmp_path, session=V)
    _call_button(at).click().run()
    answer("decline")
    at.session_state["call_ready_at"] = time.time() - 1  # ten minutes later (the panel refreshes itself)
    at.run()
    assert _call_button(at).disabled is False


def test_the_request_lines_stay_out_of_the_chat(world, monkeypatch, tmp_path):
    at = _page(monkeypatch, tmp_path, session=V)
    _call_button(at).click().run()
    answer("decline")
    at.run()
    chat = _chat_texts(at)
    assert live_chat.CALL_WAITING_TEXT not in chat and live_chat.CALL_DECLINED_TEXT not in chat
    assert any("can't chat right now" in c and "about 10 min" in c for c in _captions(at))  # said once, by the button
    assert _call_button(at).disabled is True


def test_a_reload_keeps_the_wait_and_does_not_replay_old_notes(world, monkeypatch, tmp_path):
    at = _page(monkeypatch, tmp_path, session=V)
    _call_button(at).click().run()
    answer("decline")
    again = _page(monkeypatch, tmp_path, session=V)  # the visitor reloads the page
    assert _call_button(again).disabled is True
    assert any("can't chat right now" in c for c in _captions(again))
    again.session_state["pending_twin_query"] = "What is FPS-Mutation?"
    again.run()
    chat = _chat_texts(again)
    assert "What is FPS-Mutation?" in chat
    assert live_chat.CALL_WAITING_TEXT not in chat and live_chat.CALL_DECLINED_TEXT not in chat


def test_a_reload_after_the_wait_offers_the_button_again(world, monkeypatch, tmp_path):
    live_chat.call_gui(V)
    answer("decline")
    row(world)["call_at"] = (_now() - timedelta(minutes=11)).isoformat()
    at = _page(monkeypatch, tmp_path, session=V)
    assert _call_button(at).disabled is False


def test_no_requests_left_today_keeps_the_button_dimmed(world, monkeypatch, tmp_path):
    live_chat.call_gui(V)
    answer("decline")
    row(world).update(call_count=5, call_at=(_now() - timedelta(minutes=11)).isoformat())
    at = _page(monkeypatch, tmp_path, session=V)
    assert _call_button(at).disabled is True
    assert any("used today's requests" in c for c in _captions(at))


def test_when_gui_accepts_the_page_shows_the_chat_with_gui(world, monkeypatch, tmp_path):
    at = _page(monkeypatch, tmp_path)
    _call_button(at).click().run()
    sid = at.session_state["visitor_id"]
    assert answer("accept", sid) == "ok"
    at.run()
    assert "**Gui is chatting with you now.**" in _captions(at)
    assert _call_button(at) is None
    assert "Gui has joined the chat." in _captions(at)  # joined/left notes still show in the chat


def test_a_reload_while_gui_is_chatting_keeps_listening(world, monkeypatch, tmp_path):
    live_chat.call_gui(V)
    answer("accept")
    at = _page(monkeypatch, tmp_path, session=V)
    assert "**Gui is chatting with you now.**" in _captions(at)
    world.seed("chat_messages", {"session_id": V, "day": limits_store.today().isoformat(), "role": "owner",
                                 "text": "Hi, Gui here!"})
    at.run()
    assert at.session_state["twin_messages"][-1] == {"role": "gui", "content": "Hi, Gui here!"}


def test_a_failed_press_says_so_and_changes_nothing(world, monkeypatch, tmp_path):
    at = _page(monkeypatch, tmp_path)
    world.fail = lambda role, name, op: name == "call_gui"
    _call_button(at).click().run()
    assert not at.exception
    assert [t.value for t in at.toast] == ["Couldn't reach Gui right now. The assistant can still help."]
    assert world.rows("chat_messages") == []
    assert _call_button(at).disabled is False


def test_the_page_works_before_sql_20_is_run(world, monkeypatch, tmp_path):
    world.fail = lambda role, name, op: name == "call_status"
    at = _page(monkeypatch, tmp_path)
    assert not at.exception and _call_button(at).disabled is False


# --- the chat panel ---------------------------------------------------------------------------------------
def test_a_message_and_its_reply_show_in_order_without_a_thinking_spinner(world, monkeypatch, tmp_path):
    at = _page(monkeypatch, tmp_path)
    at.session_state["pending_twin_query"] = "What is FPS-Mutation?"
    at.run()
    assert not at.exception
    roles = [m.name for m in at.chat_message]
    texts = [m.markdown[0].value if m.markdown else "" for m in at.chat_message]
    assert roles[-2:] == ["user", "assistant"]
    assert texts[-2] == "What is FPS-Mutation?" and "Gui built FPS-Mutation." in texts[-1]
    assert at.get("spinner") == []  # the typing dots in the chat replaced "Thinking..."


def test_the_count_updates_right_after_a_reply(world, monkeypatch, tmp_path):
    at = _page(monkeypatch, tmp_path)
    at.session_state["pending_twin_query"] = "What is FPS-Mutation?"
    at.run()
    assert any(c.startswith("19 of 20") for c in _captions(at))


def test_typing_in_the_box_sends_the_message(world, monkeypatch, tmp_path):
    at = _page(monkeypatch, tmp_path)
    at.text_input(key="twin_input").input("What is FPS-Mutation?")
    next(b for b in at.button if b.label == "Send").click().run()
    assert not at.exception
    assert at.session_state["twin_messages"][-2] == {"role": "user", "content": "What is FPS-Mutation?"}


def test_clear_chat_keeps_only_the_greeting(world, monkeypatch, tmp_path):
    at = _page(monkeypatch, tmp_path)
    at.session_state["pending_twin_query"] = "What is FPS-Mutation?"
    at.run()
    next(b for b in at.button if b.key == "clear_floating_chat").click().run()
    assert len(at.session_state["twin_messages"]) == 1


# --- two states, kept apart: Gui (the person) and the assistant ------------------------------------------------
def _states(at):
    """(Gui's box, the assistant's line)"""
    caps = _captions(at)
    return (next((c for c in caps if c.startswith("**Gui is")), None),
            next((c for c in caps if c.startswith(("**Digital Twin (AI)**", "**You're chatting with Gui**"))), None))


def test_gui_and_the_assistant_have_separate_states(world, monkeypatch, tmp_path):
    gui, twin = _states(_page(monkeypatch, tmp_path))
    assert gui.startswith("**Gui is online now.**") and twin == "**Digital Twin (AI)** · online, full answers"
    world.rows("bot_status")[0]["owner_presence"] = "offline"  # the PC bot off: the AI still answers, still green
    gui, twin = _states(_page(monkeypatch, tmp_path))
    assert gui == "**Gui is away.** The assistant below can still help you." and twin == "**Digital Twin (AI)** · online, full answers"


@pytest.mark.parametrize("mode, words", [("low", "answers come straight from Gui's notes"),
                                         ("off", "switched off. You can still leave Gui a message here.")])
def test_the_assistant_s_state_follows_the_site_mode(world, monkeypatch, tmp_path, mode, words):
    world.seed("chat_limit_settings", {"id": 1, "site_mode": mode})
    gui, twin = _states(_page(monkeypatch, tmp_path))
    assert gui.startswith("**Gui is online") and twin.endswith(words)


def test_an_unknown_state_promises_nothing(world, monkeypatch, tmp_path):
    world.fail = lambda role, name, op: name == "chat_status"
    assert _states(_page(monkeypatch, tmp_path))[0] is None


def test_the_status_updates_by_itself_after_30_seconds(world, monkeypatch, tmp_path):
    world.rows("bot_status")[0]["owner_presence"] = "offline"
    at = _page(monkeypatch, tmp_path)
    world.rows("bot_status")[0]["owner_presence"] = "online"
    at.run()
    assert _states(at)[0].startswith("**Gui is away")  # not looked up on every 5-second refresh
    at.session_state["usage_checked_at"] = time.time() - 31
    at.run()
    assert _states(at)[0].startswith("**Gui is online") and _call_button(at) is not None


def test_a_quiet_page_looks_less_often(world, monkeypatch, tmp_path):
    at = _page(monkeypatch, tmp_path)
    world.rows("bot_status")[0]["owner_presence"] = "offline"
    at.session_state["panel_opened_at"] = time.time() - 3600
    at.session_state["usage_checked_at"] = time.time() - 60
    at.run()
    assert _states(at)[0].startswith("**Gui is online")
    at.session_state["usage_checked_at"] = time.time() - 121
    at.run()
    assert _states(at)[0].startswith("**Gui is away")


def test_a_hiccup_keeps_the_count_but_stops_promising_gui(world, monkeypatch, tmp_path):
    at = _page(monkeypatch, tmp_path)
    world.fail = lambda role, name, op: name == "chat_status"
    at.session_state["usage_checked_at"] = time.time() - 31
    at.run()
    assert _states(at)[0].startswith("**Gui is away") and any("20 of 20 messages left" in c for c in _captions(at))



def test_while_gui_answers_the_visitor_is_told_it_is_a_person(world, monkeypatch, tmp_path):
    live_chat.call_gui(V)
    answer("accept")
    at = _page(monkeypatch, tmp_path, session=V)
    assert _states(at)[1] == "**You're chatting with Gui** · a person, not the AI"
    world.seed("chat_messages", {"session_id": V, "day": limits_store.today().isoformat(), "role": "owner",
                                 "text": "Hi, Gui here!"})
    at.run()
    assert "**Gui** · a person, not the AI" in _captions(at)  # on each of Gui's messages


def test_every_state_has_its_own_dot_colour():
    import re
    import design
    css = open(design.__file__, encoding="utf-8").read()
    colours = {state: re.search(rf"\.st-key-twin_bot_{state} p::before \{{ background: (#[0-9A-F]{{6}})", css)
               for state in ("limited", "off", "gui")}
    assert colours["limited"].group(1) == "#D97706" and colours["off"].group(1) == "#DC2626"  # yellow, red
    assert colours["gui"].group(1) == "#6D4AFF" and ".st-key-twin_bot_online p::before" in css  # purple, green
