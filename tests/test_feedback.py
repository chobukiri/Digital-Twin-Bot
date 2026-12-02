"""Feedback about the bot (sql/26): a visitor reports a problem or suggests an idea. sql/26 is mirrored in the
fake; the Discord cards are in tests/deno/feedback_test.ts."""
import pytest

import bot_feedback
from database import supabase
from fakes.supabase_fake import FakeAPIError

V = "visitor-feedback-0001"


def usage(db, session=V):
    return next(r for r in db.rows("chat_usage") if r["session_id"] == session)


# --- sending ---------------------------------------------------------------------------------------------------
def test_feedback_is_stored_clean_and_no_model_is_called(db, llm):
    assert bot_feedback.send(V, "idea", " Add​ a dark\nmode ", " me@example.com ") == "sent"
    row = db.rows("bot_feedback")[0]
    assert (row["kind"], row["text"], row["contact"], row["status"]) == ("idea", "Add a dark\nmode", "me@example.com", "new")
    assert llm.calls == [] and llm.unscripted == []
    assert db.rows("chat_messages")[-1]["role"] == "note"  # a line in the owner's thread only


@pytest.mark.parametrize("mode", ["normal", "low", "off"])
def test_feedback_works_in_every_mode_and_counts_no_message(db, mode):
    db.seed("chat_limit_settings", {"id": 1, "site_mode": mode, "per_session_daily": 1, "global_daily": 1})
    assert bot_feedback.send(V, "problem", "The reply was cut off") == "sent" and usage(db)["used"] == 0


def test_three_a_day_per_visitor_and_twenty_in_all_even_after_deleting(db):
    assert [bot_feedback.send(V, "problem", "x") for _ in range(4)] == ["sent"] * 3 + ["limit"]
    db.rows("bot_feedback").clear()
    assert bot_feedback.send(V, "problem", "x") == "limit"
    results = [bot_feedback.send(f"visitor-flood-{i:04}", "idea", "x") for i in range(20)]
    assert results.count("sent") == 17 and results[-1] == "full"


def test_empty_long_and_odd_fields(db):
    assert bot_feedback.send(V, "problem", " ​ ") == "empty"
    assert bot_feedback.send(V, "evil", "y" * 9000, "k" * 900) == "sent"
    row = db.rows("bot_feedback")[0]
    assert (row["kind"], len(row["text"]), len(row["contact"])) == ("problem", 2000, 200)


def test_feedback_fails_softly(db):
    db.fail = lambda role, name, op: name == "send_feedback"
    assert bot_feedback.send(V, "idea", "x") == "unavailable"
    assert set(bot_feedback.RESULTS) | {"unavailable"} == set(bot_feedback.MESSAGES)


def test_the_public_key_cannot_read_or_write_the_table(db):
    bot_feedback.send(V, "idea", "x")
    assert supabase.table("bot_feedback").select("*").execute().data == []
    with pytest.raises(FakeAPIError):
        supabase.table("bot_feedback").insert({"session_id": V, "kind": "idea", "text": "x"}).execute()
    assert supabase.table("bot_feedback").update({"status": "done"}).eq("id", 1).execute().data == []


def test_the_sql_file_matches_the_fake():
    from pathlib import Path
    sql = (Path(__file__).resolve().parent.parent / "sql" / "26_feedback.sql").read_text(encoding="utf-8")
    assert "if g.feedback >= 20 then return 'full'" in sql and "if u.feedback >= 3 then return 'limit'" in sql
    assert "check (length(text) between 1 and 2000)" in sql and "check (length(contact) <= 200)" in sql
    assert "revoke all on public.bot_feedback from anon, authenticated" in sql
    assert "grant execute on function public.send_feedback(text, text, text, text) to anon" in sql


# --- the page ------------------------------------------------------------------------------------------------------
def _page(monkeypatch, session=V):
    import visitor_id
    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(visitor_id, "current", lambda: session)
    return AppTest.from_file("../app.py", default_timeout=30).run()


def _press(at, label):
    next(b for b in at.button if b.label == label).click().run()
    assert not at.exception


@pytest.mark.parametrize("mode", ["normal", "low", "off"])
def test_the_chat_offers_feedback_in_every_mode(db, monkeypatch, mode):
    db.seed("chat_limit_settings", {"id": 1, "site_mode": mode})
    assert "Feedback" in [b.label for b in _page(monkeypatch).button]


def test_the_page_sends_an_idea_and_says_thank_you(db, monkeypatch, llm):
    at = _page(monkeypatch)
    _press(at, "Feedback")
    assert any("Only Gui sees this" in c.value and "no AI reads it" in c.value for c in at.caption)
    at.segmented_control(key="feedback_kind").set_value("Suggest an idea")
    at.text_area(key="feedback_text").input("Let me ask in Malay too")
    at.text_input(key="feedback_contact").input("me@example.com")
    _press(at, "Send to Gui")
    row = db.rows("bot_feedback")[0]
    assert (row["kind"], row["text"], row["contact"]) == ("idea", "Let me ask in Malay too", "me@example.com")
    assert bot_feedback.MESSAGES["sent"] in at.session_state["twin_messages"][-1]["content"]
    assert not at.text_area and llm.calls == []


def test_a_problem_is_the_default_and_empty_keeps_the_form(db, monkeypatch):
    at = _page(monkeypatch)
    _press(at, "Feedback")
    _press(at, "Send to Gui")
    assert at.toast[0].value == bot_feedback.MESSAGES["empty"] and db.rows("bot_feedback") == []
    at.text_area(key="feedback_text").input("The reply never came")
    _press(at, "Send to Gui")
    assert db.rows("bot_feedback")[0]["kind"] == "problem"


def test_a_failed_send_keeps_what_they_typed_and_cancel_closes(db, monkeypatch):
    db.fail = lambda role, name, op: name == "send_feedback"
    at = _page(monkeypatch)
    _press(at, "Feedback")
    at.text_area(key="feedback_text").input("Buttons overlap on my phone")
    at.text_input(key="feedback_contact").input("me@example.com")
    _press(at, "Send to Gui")
    assert at.toast[0].value == bot_feedback.MESSAGES["unavailable"]
    assert at.text_area(key="feedback_text").value == "Buttons overlap on my phone"
    assert at.text_input(key="feedback_contact").value == "me@example.com"
    _press(at, "Cancel")
    assert not at.text_area
