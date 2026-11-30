"""The optional "Introduce yourself" form (sql/22, mirrored in the fake; the cards are in tests/deno/)."""
import pytest

import visitor_intro
from database import supabase
from fakes.llm_fake import ANSWER
from helpers import add_fact, site_reply

V = "visitor-intro-0001"


@pytest.fixture
def world(db, llm):
    add_fact(db, "Built FPS-Mutation with a five-person team.", "projects")
    llm.on(ANSWER, {"reply": "Gui built FPS-Mutation.", "used_fact_ids": [db.rows("facts")[0]["id"]]})
    return db


def _page(monkeypatch, session=V):
    import visitor_id
    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(visitor_id, "current", lambda: session)
    return AppTest.from_file("../app.py", default_timeout=30).run()


def _press(at, label):
    next(b for b in at.button if b.label == label).click().run()
    assert not at.exception


def _introduce(at, name="Sarah", company="ABC Games"):
    _press(at, "Introduce yourself")
    at.text_input(key="intro_name").input(name)
    at.text_input(key="intro_company").input(company)
    _press(at, "Save")


def test_details_need_a_message_first_then_save_and_come_back(world):
    assert visitor_intro.save(V, "Sarah", "ABC") == "no_chat" and world.rows("visitors") == []
    site_reply("What is FPS-Mutation?", V)
    assert visitor_intro.save(V, " Sarah\u200b ", "ABC") == "saved"
    assert visitor_intro.me(V) == ("Sarah", "ABC")
    assert visitor_intro.me("visitor-intro-0002") == ("", "")


def test_details_fail_softly(world):
    world.fail = lambda role, name, op: name.startswith("visitor_")  # before sql/22
    assert visitor_intro.me(V) == ("", "") and visitor_intro.save(V, "a", "b") == "unavailable"


def test_the_public_key_cannot_read_other_visitors(world):
    site_reply("What is FPS-Mutation?", V)
    visitor_intro.save(V, "Sarah", "ABC")
    assert supabase.table("visitors").select("*").execute().data == []


def test_typed_before_the_first_message_is_saved_with_it(world, monkeypatch):
    at = _page(monkeypatch)
    _introduce(at)
    assert world.rows("visitors") == [] and "first message" in at.toast[0].value
    at.session_state["pending_twin_query"] = "What is FPS-Mutation?"
    at.run()
    assert (world.rows("visitors")[0]["name"], world.rows("visitors")[0]["company"]) == ("Sarah", "ABC Games")


def test_the_form_saves_and_the_page_remembers_after_a_reload(world, monkeypatch):
    site_reply("What is FPS-Mutation?", V)
    at = _page(monkeypatch)
    _introduce(at)
    assert world.rows("visitors")[0]["name"] == "Sarah"
    assert not [t for t in at.text_input if t.key == "intro_name"]  # the chat is back
    again = _page(monkeypatch)
    _press(again, "Your details")
    assert again.text_input(key="intro_name").value == "Sarah"


def test_cancel_changes_nothing_and_it_is_never_required(world, monkeypatch):
    at = _page(monkeypatch)
    _press(at, "Introduce yourself")
    _press(at, "Cancel")
    at.session_state["pending_twin_query"] = "What is FPS-Mutation?"
    at.run()
    assert "Gui built FPS-Mutation." in at.session_state["twin_messages"][-1]["content"]
    assert world.rows("visitors") == []


def test_the_form_says_who_sees_it(world, monkeypatch):
    at = _page(monkeypatch)
    _press(at, "Introduce yourself")
    assert any("Only Gui sees this" in c.value for c in at.caption)


def test_the_details_never_reach_the_model(world, monkeypatch, llm):
    at = _page(monkeypatch)
    _introduce(at, "ZEBRACANARY", "ZEBRACANARY Ltd")
    at.session_state["pending_twin_query"] = "What is FPS-Mutation?"
    at.run()
    assert llm.calls_for(ANSWER) and "ZEBRACANARY" not in llm.prompt_text()


def test_the_page_works_before_sql_22(world, monkeypatch):
    world.fail = lambda role, name, op: name.startswith("visitor_")
    at = _page(monkeypatch)
    _introduce(at)
    assert at.toast[0].value == "Couldn't save your details right now."
