"""Session 2 of the audit: privacy fixes P1, P2, P4, P5, P6 (cheap part), P7 (twin_core part),
P8 and B15. Each test names the audit item it covers."""
import pytest

import twin_core
from fakes.discord_fake import fake_message
from fakes.llm_fake import ANSWER
from helpers import OWNER_ID, add_fact, run

DESSERT_Q = "what is my favourite dessert?"


# --- P5: no default audience ----------------------------------------------------------------------
def test_p5_audience_is_required(db):
    with pytest.raises(TypeError):
        twin_core.answer_question(DESSERT_Q)  # forgetting it must fail, not return owner facts
    with pytest.raises(TypeError):
        twin_core.answer_question(DESSERT_Q, "owner")  # keyword only
    with pytest.raises(ValueError):
        twin_core.answer_question(DESSERT_Q, audience="visitor")


# --- P6 (cheap part): one reply for every "can't answer" case ---------------------------------------
def test_p6_visitors_cannot_tell_taught_words_from_unknown_ones(db, llm):
    """A taught keyword, a word only in owner-only facts, a topic with no public facts and a word
    nobody taught must all give a visitor exactly the same reply, with no model call.

    Known gap (full P6 fix, before Milestone 2): when a taught word maps to a topic that HAS
    public facts, the model is asked and its wording can still differ."""
    db.seed("custom_keywords", {"keyword": "therapy", "topic": "experience"})
    add_fact(db, "I keep a ZEBRACANARY diary", topic="personal", visibility="owner_only")
    replies = [
        twin_core.answer_question(q, audience="public", record_unknown=False).text
        for q in ("therapy?", "zebracanary?", "what are your skills?", "flibbertigibbet?", "???")
    ]
    assert set(replies) == {twin_core.PUBLIC_NO_INFO}
    assert llm.calls == []


def test_p6_the_owner_still_gets_the_specific_replies(db):
    unknown = twin_core.answer_question("flibbertigibbet?", audience="owner")
    no_info = twin_core.answer_question("what are your skills?", audience="owner")
    assert "flibbertigibbet" in unknown.text
    assert "skills" in no_info.text and no_info.offer_answer_topic == "skills"


# --- P7 (twin_core part): visitors never see error details ------------------------------------------
def test_p7_public_fallback_hides_the_model_error(db, llm):
    add_fact(db, "Q: what is my favourite dessert | A: Mango", visibility="public")
    llm.on(ANSWER, None)
    public = twin_core.answer_question(DESSERT_Q, audience="public")
    owner = twin_core.answer_question(DESSERT_Q, audience="owner")
    assert "scripted failure" not in public.text
    assert "scripted failure" in owner.text


# --- P8: the label is never dropped ---------------------------------------------------------------
@pytest.mark.parametrize("ids", [[], None, [424242], "not a list"])
def test_p8_no_usable_ids_means_label_from_every_fact(db, llm, ids):
    add_fact(db, "Q: what is my favourite dessert | A: Mango", visibility="owner_only")
    llm.on(ANSWER, {"reply": "You like mango.", "used_fact_ids": ids})
    reply = twin_core.answer_question(DESSERT_Q, audience="owner")
    assert reply.label == twin_core.LABEL_PRIVATE


def test_p8_one_invented_id_is_enough_to_distrust_the_list(db, llm):
    public = add_fact(db, "Q: what is my favourite dessert | A: Mango", visibility="public")
    add_fact(db, "Q: what is my secret dessert | A: Durian", visibility="owner_only")
    llm.on(ANSWER, {"reply": "Mango and durian.", "used_fact_ids": [public["id"], 424242]})
    assert twin_core.answer_question(DESSERT_Q, audience="owner").label == twin_core.LABEL_PRIVATE


def test_p8_ids_sent_as_text_still_count(db, llm):
    public = add_fact(db, "Q: what is my favourite dessert | A: Mango", visibility="public")
    add_fact(db, "Q: what is my secret dessert | A: Durian", visibility="owner_only")
    llm.on(ANSWER, {"reply": "Mango.", "used_fact_ids": [f"#{public['id']}"]})
    reply = twin_core.answer_question(DESSERT_Q, audience="owner")
    assert reply.used_fact_ids == [public["id"]] and reply.label == twin_core.LABEL_PUBLIC


def test_p8_public_facts_only_stay_labelled_public(db, llm):
    add_fact(db, "Q: what is my favourite dessert | A: Mango", visibility="public")
    llm.on(ANSWER, {"reply": "Mango.", "used_fact_ids": []})
    assert twin_core.answer_question(DESSERT_Q, audience="public").label == twin_core.LABEL_PUBLIC


# --- B15: previews don't fill the review queue ---------------------------------------------------
def test_b15_askpublic_records_no_visitor_words_and_explains_itself(bot, db, llm):
    run(bot.on_message(fake_message(OWNER_ID, bot.console, "!askpublic what is a flibbertigibbet?")))
    assert db.rows("unknown_terms") == []
    text = bot.console.texts[-1]
    assert twin_core.PUBLIC_NO_INFO in text
    assert "Only you see this" in text and "flibbertigibbet" in text


def test_b15_owner_chat_still_records_unknown_words(bot, db):
    run(bot.on_message(fake_message(OWNER_ID, bot.console, "what is a flibbertigibbet?")))
    assert [r["term"] for r in db.rows("unknown_terms")] == ["flibbertigibbet"]


# --- P4: !teach is retired --------------------------------------------------------------------------
def test_p4_teach_saves_nothing(bot, db, monkeypatch, tmp_path):
    import twin_memory
    monkeypatch.setattr(twin_memory, "MEMORY_PATH", tmp_path / "twin_memory.json")
    run(bot.on_message(fake_message(OWNER_ID, bot.console, "!teach reply shorter | ok")))
    assert "retired" in bot.console.texts[-1]
    assert not (tmp_path / "twin_memory.json").exists()
    assert db.rows("engineering_journal") == []


# --- P1, P2: the public site never learns from visitors -------------------------------------------
def test_p1_chat_is_never_learned_without_owner_mode(monkeypatch, llm):
    import ai_service
    learned = []
    monkeypatch.setattr(ai_service, "schedule_style_learning", learned.append)
    llm.on("Digital Twin", "Hello!")
    ai_service.generate_twin_reply("I always answer in one short line", learn_from_user=True)
    assert learned == []


def test_p1_chat_can_be_learned_in_owner_mode(monkeypatch, llm, settings):
    import ai_service
    settings["SITE_OWNER_MODE"] = "1"
    learned = []
    monkeypatch.setattr(ai_service, "schedule_style_learning", learned.append)
    llm.on("Digital Twin", "Hello!")
    ai_service.generate_twin_reply("I always answer in one short line", learn_from_user=True)
    assert learned == ["I always answer in one short line"]


def _site(monkeypatch, tmp_path):
    import twin_memory
    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(twin_memory, "MEMORY_PATH", tmp_path / "twin_memory.json")
    at = AppTest.from_file("../app.py", default_timeout=30)
    at.run()
    assert not at.exception
    return at


def test_p1_p2_visitors_see_no_learning_or_teaching_controls(monkeypatch, tmp_path):
    at = _site(monkeypatch, tmp_path)
    assert [t.label for t in at.toggle] == []
    assert not any("Teach how I reply" in e.label for e in at.expander)
    assert not any(b.key == "reset_twin_memory" for b in at.button)


def test_p1_p2_owner_mode_shows_them_with_learning_off(monkeypatch, tmp_path, settings):
    settings["SITE_OWNER_MODE"] = "1"
    at = _site(monkeypatch, tmp_path)
    assert [t.label for t in at.toggle] == ["Learn my style"]
    assert at.toggle[0].value is False
    assert any("Teach how I reply" in e.label for e in at.expander)
