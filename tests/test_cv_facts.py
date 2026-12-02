"""Facts from the owner's CVs (cv_facts.py, console_cv.py): `!cv` posts cards 5 at a time; the owner decides each."""
import re

import pytest

import console_cv
import cv_facts
import facts_store
import proposals_store
import twin_write
from helpers import add_fact, button_id, press, say


@pytest.fixture(autouse=True)
def idle(monkeypatch):
    monkeypatch.setattr(console_cv, "busy", False)


def cards(bot):
    return [m for m in bot.review.sent if "From your CV" in (m.content or "")]


def expire_all(db):
    for row in db.rows("proposals"):
        row["expires_at"] = "2026-11-01T00:00:00+00:00"


# --- the sentences -------------------------------------------------------------------------------------------
def test_the_facts_are_clean_short_and_valid():
    assert len(cv_facts.BY_KEY) == len(cv_facts.CV_FACTS) <= 25
    for f in cv_facts.CV_FACTS:
        assert f.topic in facts_store.TOPICS and set(f.cvs) <= set(twin_write.CV_NAMES)
        assert 20 <= len(f.text) <= 300 and f.text.startswith(("Gui", "Before", "From", "In ", "For ", "At ", "As ",
                                                               "Tropical", "Interactive"))
        # no email, link, phone number (01x-xxxxxxx) or IC number (yymmdd-xx-xxxx)
        assert "Gui" in f.text and not re.search(r"@|https?:|www\.|\b01\d[- ]?\d{7,8}\b|\b\d{6}-\d{2}-\d{4}\b", f.text)


def test_escape_from_mutation_is_blueprints_and_a_team_project():
    efm = [f.text for f in cv_facts.CV_FACTS if "Escape From Mutation" in f.text]
    assert efm and all("C++" not in t for t in efm) and any("Blueprints" in t for t in efm)


# --- the cards -----------------------------------------------------------------------------------------------
def test_five_cards_at_a_time_and_nothing_saved(bot, db):
    say(bot, "!cv")
    assert len(cards(bot)) == 5 and db.rows("facts") == []
    assert "5 facts to decide" in bot.console.texts[-1] and "more after these" in bot.console.texts[-1]
    say(bot, "!cv")
    assert len(cards(bot)) == 5 and "still open" in bot.console.texts[-1]
    assert cards(bot)[0].kwargs["allowed_mentions"].to_dict() == {"parse": []}


def test_saving_one_makes_room_for_one_more(bot, db):
    say(bot, "!cv")
    first = cards(bot)[0]
    press(bot, button_id(first, "tw:fact:pub:"), first)
    assert "Saved fact" in first.content and db.rows("facts")[0]["visibility"] == "public"
    say(bot, "!cv")
    assert len(cards(bot)) == 6 and "1 fact to decide" in bot.console.texts[-1]


def test_decided_cards_never_come_back_but_expired_ones_do(bot, db):
    say(bot, "!cv")
    rows = db.rows("proposals")
    proposals_store.claim(rows[0]["id"], "cancelled")
    proposals_store.claim(rows[1]["id"], "expired")
    expire_all(db)  # the other three: 48 hours passed, undecided
    payloads, waiting, _ = cv_facts.next_cards()
    keys = [p["cv"]["key"] for p in payloads]
    assert waiting == 0 and rows[0]["payload"]["cv"]["key"] not in keys
    assert rows[1]["payload"]["cv"]["key"] == keys[0]


def test_all_of_them_then_nothing_left(bot, db):
    for _ in range(10):
        say(bot, "!cv")
        for row in db.rows("proposals"):
            if row["status"] == "pending":
                proposals_store.claim(row["id"], "cancelled")
    assert {r["payload"]["cv"]["key"] for r in db.rows("proposals")} == set(cv_facts.BY_KEY)
    assert len(db.rows("proposals")) == len(cv_facts.CV_FACTS)
    assert "nothing left to ask" in bot.console.texts[-1]


def test_a_known_fact_is_skipped(db):
    add_fact(db, cv_facts.BY_KEY["degree"].text + " Extra words.", "education")
    keys = {p["cv"]["key"] for p in cv_facts.next_cards()[0]}
    assert "degree" not in keys and "school" in keys


def test_a_target_fact_becomes_an_update_card(bot, db):
    old = add_fact(db, "Gui is a final semester student studying Digital Media Technology.", "education", id=5)
    [p] = [p for p in cv_facts.next_cards()[0] if p["cv"]["key"] == "degree"]
    assert p["action"] == "update" and p["target_id"] == old["id"] and p["auto"]
    say(bot, "!cv")
    card = next(m for m in cards(bot) if "fact #5" in m.content)
    assert "From your CV (game, AR / VR, general)" in card.content and "Gui is a final semester" in card.content


def test_a_missing_target_falls_back_to_add(db):
    p = cv_facts.payload_for(cv_facts.BY_KEY["based"], [])
    assert p["action"] == "add" and p["cv"] == {"key": "based", "from": ["game", "arvr", "general"]}


def test_the_pending_list_marks_cv_cards(bot, db):
    say(bot, "!cv")
    assert "📄 " in twin_write.cmd_pending(None)


def test_a_failure_is_one_line(bot, db, monkeypatch):
    def boom():
        raise RuntimeError("db down")
    monkeypatch.setattr(cv_facts, "next_cards", boom)
    say(bot, "!cv")
    assert "Something went wrong: RuntimeError" in bot.console.texts[-1] and not console_cv.busy


# --- once saved, visitors' questions reach them (routing only; the live tool checks the replies) -------------
@pytest.mark.parametrize("question", __import__("step7_questions").CV_QUESTIONS, ids=lambda q: q.id)
def test_cv_questions_reach_their_facts(db, llm, question):
    import twin_core
    from fakes.llm_fake import ANSWER, SMALL_TALK
    from step7_questions import FACTS
    for fact_id, topic, text, _ in FACTS:
        db.seed("facts", {"id": fact_id, "topic": topic, "text": text, "visibility": "public", "status": "active"})
    for f in cv_facts.CV_FACTS:
        db.seed("facts", {"topic": f.topic, "text": f.text, "visibility": "public", "status": "active"})
    llm.on(ANSWER, {"reply": "scripted", "used_fact_ids": []})
    llm.on(SMALL_TALK, "Hello!")
    reply = twin_core.answer_question(question.question, audience="public", record_unknown=False)
    sent = "\n".join(c["system"].partition("\nFacts:\n")[2] for c in llm.calls_for(ANSWER))
    assert reply.kind == "answer" and all(n in sent for n in question.prompt_has), question.question
