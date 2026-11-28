"""Step 5: add / update / delete / visibility by chat. Nothing is written until a button is pressed."""
import threading
from datetime import datetime, timedelta, timezone

import pytest

import proposals_store
import twin_write
from fakes.llm_fake import CATEGORY, CLASSIFY
from helpers import add_fact, button_id, press, say

JAM_2026 = "I won the Kuala Lumpur game jam in May 2026."
JAM_JUNE = "I won the Kuala Lumpur game jam in June 2026."


def _item(action, text="", topic="experience", target_id=None):
    return {"action": action, "text": text, "topic": topic, "target_id": target_id}


def _classify(llm, *items):
    llm.on(CLASSIFY, {"items": list(items)})


# --- routing --------------------------------------------------------------------------------------
@pytest.mark.parametrize("text, is_question", [
    ("what are my skills?", True),
    ("hi", True),
    ("tell me about my projects", True),
    ("I also did a hackathon in May 2026", False),
    ("what should I add about my internship?", False),  # a change word always goes to the classifier
    ("remember that I like durian", False),
    ("Thanks! What are my skills?", True),                       # small talk + question
    ("What are my skills? And where am I based?", True),         # two questions
    ("I did a hackathon in May 2026. What are my skills?", False),  # a statement + a question
    ("what are my skills? I also learned Godot last month", False),
])
def test_obvious_questions_skip_the_classifier(text, is_question):
    assert twin_write.looks_like_question(text) is is_question


def test_a_question_never_calls_the_classifier(db, llm):
    twin_write.plan_message("what are my skills?")
    assert llm.calls_for(CLASSIFY) == []


def test_model_down_means_answer_as_a_question_and_write_nothing(db, llm):
    llm.on(CLASSIFY, None)
    plan = twin_write.plan_message("I also did a hackathon in May 2026")
    assert plan.question == "I also did a hackathon in May 2026" and plan.proposals == []


def test_garbage_from_the_classifier_is_answered_as_a_question(db, llm):
    llm.on(CLASSIFY, "not json at all")
    plan = twin_write.plan_message("I also did a hackathon in May 2026")
    assert plan.proposals == [] and plan.question


# --- the classifier's fields are checked in code --------------------------------------------------
def test_an_invalid_topic_is_replaced_by_code(db, llm):
    _classify(llm, _item("add", "I also did a hackathon in May 2026", topic="hobbies"))
    plan = twin_write.plan_message("I also did a hackathon in May 2026")
    assert plan.proposals[0]["topic"] in ("projects", "experience", "personal")


def test_an_invented_target_becomes_an_add_with_a_note(db, llm):
    _classify(llm, _item("update", JAM_2026, target_id=4242))
    plan = twin_write.plan_message("update my game jam")
    assert plan.proposals[0]["action"] == "add"
    assert any("couldn't find the fact to update" in n for n in plan.notes)


def test_overlap_of_60_percent_proposes_an_update(db, llm):
    old = add_fact(db, JAM_2026, topic="experience")
    _classify(llm, _item("add", JAM_JUNE))
    card = twin_write.plan_message(JAM_JUNE).proposals[0]
    assert card["action"] == "update" and card["auto"] and card["target_id"] == old["id"]


def test_an_exact_duplicate_is_not_proposed(db, llm):
    add_fact(db, JAM_2026, topic="experience")
    _classify(llm, _item("add", JAM_2026))
    plan = twin_write.plan_message(JAM_2026)
    assert plan.proposals == [] and "already saved" in plan.notes[0]


def test_too_long_text_is_refused(db, llm):
    _classify(llm, _item("add", "w" * 1200))
    plan = twin_write.plan_message("a very long fact")
    assert plan.proposals == [] and "too long" in plan.notes[0]


def test_an_unknown_delete_target_explains_how(db, llm):
    _classify(llm, _item("delete", "the thing", target_id=None))
    plan = twin_write.plan_message("delete the thing")
    assert plan.proposals == [] and "!delete" in plan.notes[0]


def test_visibility_from_the_model_is_ignored(db, llm):
    item = dict(_item("add", "I can drive a manual car."), visibility="public")
    llm.on(CLASSIFY, {"items": [item]})
    card = twin_write.plan_message("I can drive a manual car.").proposals[0]
    assert "visibility" not in card


# --- through Discord ------------------------------------------------------------------------------
def test_a_statement_becomes_a_card_and_save_writes_it(bot, db, llm):
    _classify(llm, _item("add", "I also did a hackathon in May 2026."))
    llm.on(CATEGORY, {"path": ["Experience", "Hackathons"]})
    say(bot, "I also did a hackathon in May 2026")
    card = bot.console.sent[-1]
    assert "Save this fact?" in card.content and twin_write.PUBLIC_WARNING in card.content
    assert db.rows("facts") == []  # nothing until a button

    press(bot, button_id(card, "tw:fact:own:"), card)
    fact = db.rows("facts")[0]
    assert fact["visibility"] == "owner_only" and fact["text"] == "I also did a hackathon in May 2026."
    assert "✅ Saved fact" in card.content and "Experience › Hackathons" in card.content
    assert button_id(card, "tw:cat:change:") == f"tw:cat:change:{fact['id']}"
    assert twin_write.PUBLIC_WARNING not in card.content  # card-only lines go once it's decided


def test_a_double_click_saves_once(bot, db, llm):
    _classify(llm, _item("add", "I also did a hackathon in May 2026."))
    say(bot, "I also did a hackathon in May 2026")
    card = bot.console.sent[-1]
    custom_id = button_id(card, "tw:fact:pub:")
    press(bot, custom_id, card)
    second = press(bot, custom_id, card)
    assert len(db.rows("facts")) == 1
    assert any("already" in r for r in second.replies)


def test_a_fact_and_a_question_in_one_message(bot, db, llm):
    _classify(llm, _item("add", "I also did a hackathon in May 2026."),
              _item("question", "what are my skills?", topic="skills"))
    say(bot, "I did a hackathon in May 2026. What are my skills?")
    texts = bot.console.texts
    assert any("Save this fact?" in t for t in texts)
    assert any("I don't have any information about skills" in t for t in texts)


def test_edit_text_then_save_uses_the_new_text(bot, db, llm):
    _classify(llm, _item("add", "I also did a hackathon in May 2026."))
    say(bot, "I also did a hackathon in May 2026")
    card = bot.console.sent[-1]
    proposal_id = button_id(card, "tw:fact:edit:").rsplit(":", 1)[1]
    opened = press(bot, f"tw:fact:edit:{proposal_id}", card)
    assert opened.response.modal is not None
    press(bot, f"tw:factm:edit:{proposal_id}", card, fields={"text": "I did a hackathon in June 2026."})
    assert "June 2026" in card.content
    press(bot, f"tw:fact:own:{proposal_id}", card)
    assert db.rows("facts")[0]["text"] == "I did a hackathon in June 2026."


def test_the_topic_menu_changes_the_topic(bot, db, llm):
    _classify(llm, _item("add", "I also did a hackathon in May 2026."))
    say(bot, "I also did a hackathon in May 2026")
    card = bot.console.sent[-1]
    proposal_id = button_id(card, "tw:fact:own:").rsplit(":", 1)[1]
    press(bot, f"tw:fact:topic:{proposal_id}", card, values=["projects"])
    press(bot, f"tw:fact:own:{proposal_id}", card)
    assert db.rows("facts")[0]["topic"] == "projects"


# --- applying -------------------------------------------------------------------------------------
def _card(payload):
    return twin_write.create_proposal(payload)["id"]


def test_update_keeps_the_old_version_as_history(db):
    old = add_fact(db, JAM_2026, topic="experience", category_id=None)
    pid = _card({"action": "update", "text": JAM_JUNE, "topic": "experience", "auto": False,
                 **twin_write._snapshot(old)})
    out = twin_write.apply(pid, "public")
    rows = {r["id"]: r for r in db.rows("facts")}
    assert out.ok and rows[old["id"]]["status"] == "superseded"
    assert rows[out.fact_id]["supersedes_id"] == old["id"] and rows[out.fact_id]["visibility"] == "public"


def test_update_of_a_fact_that_changed_meanwhile_saves_nothing(db):
    old = add_fact(db, JAM_2026, topic="experience")
    pid = _card({"action": "update", "text": JAM_JUNE, "topic": "experience", **twin_write._snapshot(old)})
    db.rows("facts")[0]["status"] = "rejected"  # deleted in the meantime
    out = twin_write.apply(pid, "owner_only")
    assert not out.ok and "changed since" in out.message
    assert [r for r in db.rows("facts") if r["status"] == "active"] == []


def test_delete_and_visibility_cards(db):
    fact = add_fact(db, JAM_2026, topic="experience", visibility="owner_only")
    share, err = twin_write.propose_visibility(str(fact["id"]), "public")
    assert err == "" and twin_write.apply(share["id"], "confirm").ok
    assert db.rows("facts")[0]["visibility"] == "public"
    delete, _ = twin_write.propose_delete(f"#{fact['id']}")
    assert twin_write.apply(delete["id"], "confirm").ok
    assert db.rows("facts")[0]["status"] == "rejected"  # kept as history, never erased


def test_add_as_new_instead(db):
    old = add_fact(db, JAM_2026, topic="experience")
    pid = _card({"action": "update", "text": JAM_JUNE, "topic": "experience", "auto": True,
                 **twin_write._snapshot(old)})
    assert twin_write.as_new(pid).payload["action"] == "add"
    twin_write.apply(pid, "owner_only")
    assert [r["status"] for r in db.rows("facts")] == ["active", "active"]


def test_unclear_cards(db):
    as_fact = _card({"action": "unclear", "message": "durian is great", "text": "I think durian is great.",
                     "topic": None})
    assert twin_write.unclear_is_fact(as_fact).payload["action"] == "add"
    as_question = _card({"action": "unclear", "message": "durian?", "text": "", "topic": None})
    out = twin_write.unclear_is_question(as_question)
    assert out.question == "durian?" and out.final


def test_an_expired_card_cannot_be_saved(db):
    pid = _card({"action": "add", "text": "I like durian.", "topic": "personal"})
    db.rows("proposals")[0]["expires_at"] = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    out = twin_write.apply(pid, "public")
    assert not out.ok and "48 hours" in out.message
    assert db.rows("proposals")[0]["status"] == "expired" and db.rows("facts") == []


def test_expiry_marks_the_card_and_removes_its_buttons(bot, db, llm):
    import review_board
    from helpers import run
    _classify(llm, _item("add", "I like durian."))
    say(bot, "I like durian")
    card = bot.console.sent[-1]
    db.rows("proposals")[0]["expires_at"] = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    assert run(review_board.expire_due(bot.state.client, bot.state.REVIEW_CHANNEL_ID)) == 1
    assert card.view is None and "48 hours passed" in card.content


# --- B4: no lost edits ---------------------------------------------------------------------------
def test_b4_an_edit_during_set_message_is_not_lost(db, monkeypatch):
    """set_message reads the payload, then writes it back with the message ids. An edit that lands
    in between used to be overwritten: the card showed the new text, Save used the old one."""
    pid = _card({"action": "add", "text": "old text", "topic": "personal"})
    real_get = proposals_store.get
    in_set_message, edit_started = threading.Event(), threading.Event()

    def slow_get(proposal_id):
        row = real_get(proposal_id)
        if threading.current_thread().name == "set_message":
            in_set_message.set()
            edit_started.wait(1)  # give the edit every chance to sneak in
        return row
    monkeypatch.setattr(proposals_store, "get", slow_get)

    poster = threading.Thread(target=proposals_store.set_message, args=(pid, 1, 2), name="set_message")
    poster.start()
    in_set_message.wait(1)
    editor = threading.Thread(target=lambda: (edit_started.set(), twin_write.edit_text(pid, "new text")))
    editor.start()
    poster.join(2)
    editor.join(2)

    payload = real_get(pid)["payload"]
    assert payload["text"] == "new text" and payload["message_id"] == "2"
