"""Answering questions (PLAN.md section A), owner and public."""
import pytest

import twin_core
from fakes.llm_fake import ANSWER, SMALL_TALK
from helpers import add_fact

DESSERT_Q = "what is my favourite dessert?"


def test_owner_answer_labels_a_private_fact(db, llm):
    fact = add_fact(db, "Q: what is my favourite dessert | A: Ice Cream", visibility="owner_only")
    llm.on(ANSWER, {"reply": "Ice cream.", "used_fact_ids": [fact["id"]]})
    reply = twin_core.answer_question(DESSERT_Q, audience="owner")
    assert reply.kind == "answer"
    assert reply.label == twin_core.LABEL_PRIVATE
    assert reply.used_fact_ids == [fact["id"]]
    assert fact["text"] in llm.calls_for(ANSWER)[0]["system"]


def test_owner_answer_labels_public_facts_as_public(db, llm):
    fact = add_fact(db, "Q: what is my favourite dessert | A: Ice Cream", visibility="public")
    llm.on(ANSWER, {"reply": "Ice cream.", "used_fact_ids": [fact["id"]]})
    assert twin_core.answer_question(DESSERT_Q, audience="owner").label == twin_core.LABEL_PUBLIC


def test_public_prompt_never_contains_owner_only_facts(db, llm):
    public = add_fact(db, "Q: what is my favourite dessert | A: Ice Cream", visibility="public")
    add_fact(db, "Q: what is my secret dessert | A: ZEBRACANARY pudding", visibility="owner_only")
    llm.on(ANSWER, {"reply": "Gui likes ice cream.", "used_fact_ids": [public["id"]]})
    reply = twin_core.answer_question(DESSERT_Q, audience="public")
    assert "ZEBRACANARY" not in llm.prompt_text()
    assert reply.label == twin_core.LABEL_PUBLIC


def test_public_answer_ignores_chat_history(db, llm):
    public = add_fact(db, "Q: what is my favourite dessert | A: Ice Cream", visibility="public")
    llm.on(ANSWER, {"reply": "Ice cream.", "used_fact_ids": [public["id"]]})
    history = [{"role": "user", "content": "my ZEBRACANARY secret"},
               {"role": "assistant", "content": "noted ZEBRACANARY"}]
    twin_core.answer_question(DESSERT_Q, audience="public", history=history)
    assert "ZEBRACANARY" not in llm.prompt_text()


def test_owner_follow_up_uses_history(db, llm):
    fact = add_fact(db, "Q: what is my favourite dessert | A: Ice Cream", visibility="owner_only")
    llm.on(ANSWER, {"reply": "Ice cream.", "used_fact_ids": [fact["id"]]})
    history = [{"role": "user", "content": DESSERT_Q}, {"role": "assistant", "content": "Ice cream."}]
    reply = twin_core.answer_question("what about the other one?", audience="owner", history=history)
    assert reply.kind == "answer"
    sent = llm.calls_for(ANSWER)[0]["messages"]
    assert sent[0]["content"] == DESSERT_Q  # the earlier turn went to the model


def test_known_topic_without_facts_says_so_without_a_model_call(db, llm):
    reply = twin_core.answer_question("what are your skills?", audience="owner")
    assert reply.kind == "no_info"
    assert reply.offer_answer_topic == "skills"
    assert llm.calls == []


def test_unknown_word_is_queued_without_a_model_call(db, llm):
    reply = twin_core.answer_question("flibbertigibbet?", audience="owner")
    assert reply.kind == "not_understood"
    assert reply.unknown_terms == ["flibbertigibbet"]
    assert [r["term"] for r in db.rows("unknown_terms")] == ["flibbertigibbet"]
    assert llm.calls == []


def test_small_talk_states_no_facts(db, llm):
    add_fact(db, "ZEBRACANARY fact", visibility="owner_only")
    llm.on(SMALL_TALK, "Hey there!")
    reply = twin_core.answer_question("hi", audience="owner")
    assert reply.kind == "small_talk" and reply.text == "Hey there!"
    assert "ZEBRACANARY" not in llm.prompt_text()


def test_model_down_lists_the_stored_facts(db, llm):
    fact = add_fact(db, "Q: what is my favourite dessert | A: Ice Cream", visibility="owner_only")
    llm.on(ANSWER, None)
    reply = twin_core.answer_question(DESSERT_Q, audience="owner")
    assert reply.kind == "unavailable"
    assert fact["text"] in reply.text
    assert reply.label == twin_core.LABEL_PRIVATE


# --- B5: malformed model JSON ------------------------------------------------------------------
@pytest.mark.parametrize("raw, expected", [
    ('{"reply": "You like ice cr', "You like ice cr…"),                         # cut off mid-sentence
    ('{"reply": "Mango sticky rice.", "used_fact_ids": [1', "Mango sticky rice."),  # cut off after it
    ('Sure! {"reply": "Mango.", "used_fact_ids": []} Hope that helps', "Mango."),   # words around it
    ('```json\n{"reply": "Mango."}\n```', "Mango."),                             # fenced
    ("You like mango sticky rice.", "You like mango sticky rice."),              # plain prose
])
def test_malformed_json_is_never_shown_raw(db, llm, raw, expected):
    add_fact(db, "Q: what is my favourite dessert | A: Mango sticky rice", visibility="owner_only")
    llm.on(ANSWER, raw)
    reply = twin_core.answer_question(DESSERT_Q, audience="owner")
    assert reply.text == expected
    assert reply.label == twin_core.LABEL_PRIVATE


def test_unrecoverable_json_lists_the_facts_instead(db, llm):
    fact = add_fact(db, "Q: what is my favourite dessert | A: Mango sticky rice", visibility="public")
    llm.on(ANSWER, '{"used_fact_ids": [1], "rep')
    reply = twin_core.answer_question(DESSERT_Q, audience="public")
    assert reply.kind == "unavailable" and fact["text"] in reply.text
    assert "{" not in reply.text


@pytest.mark.parametrize("raw, expected", [
    ('{"a": 1}', {"a": 1}), ("[1, 2]", [1, 2]), ('```json\n{"a": 1}\n```', {"a": 1}),
    ('ok: {"a": [1, 2]} done', {"a": [1, 2]}), ('{"a": ', None), ("", None), (None, None),
])
def test_shared_json_parser(raw, expected):
    import llm as llm_module
    assert llm_module.parse_json(raw) == expected


# --- B6: busy topics -----------------------------------------------------------------------------
def test_newest_fact_reaches_the_model_in_a_busy_topic(db, llm):
    for i in range(60):
        add_fact(db, f"Q: what is my hobby number {i} | A: hobby {i}", visibility="public")
    newest = add_fact(db, "Q: what is my favourite dessert | A: Mango sticky rice", visibility="public")
    llm.on(ANSWER, {"reply": "Mango sticky rice.", "used_fact_ids": [newest["id"]]})
    twin_core.answer_question(DESSERT_Q, audience="owner")
    system = llm.calls_for(ANSWER)[0]["system"]
    assert "Mango sticky rice" in system
    assert system.count("hobby number") == twin_core.MAX_FACTS_IN_PROMPT - 1  # the cap still holds


def test_a_related_old_fact_beats_newer_unrelated_ones(db, llm):
    dessert = add_fact(db, "Q: what is my favourite dessert | A: Mango sticky rice", visibility="public")
    for i in range(60):
        add_fact(db, f"Q: what is my hobby number {i} | A: hobby {i}", visibility="public")
    llm.on(ANSWER, {"reply": "Mango sticky rice.", "used_fact_ids": [dessert["id"]]})
    twin_core.answer_question(DESSERT_Q, audience="owner")
    assert "Mango sticky rice" in llm.calls_for(ANSWER)[0]["system"]


def test_long_replies_are_split_under_the_discord_limit():
    text = ("word " * 300 + "\n") * 10
    chunks = twin_core.split_message(text)
    assert len(chunks) > 1 and all(len(c) <= twin_core.MESSAGE_LIMIT for c in chunks)
    one_line = "x" * 5000
    assert all(len(c) <= twin_core.MESSAGE_LIMIT for c in twin_core.split_message(one_line))
