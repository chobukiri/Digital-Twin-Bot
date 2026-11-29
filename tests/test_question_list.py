"""Step 7, offline half of the question list: every question reaches the facts it needs.

The model is scripted here, so this checks routing (words -> topics -> facts in the prompt), not
wording. tools/run_question_list.py checks the real replies against the real model.
"""
import pytest

import twin_core
from fakes.llm_fake import ANSWER, SMALL_TALK
from step7_questions import CATEGORIES, FACTS, QUESTIONS


@pytest.fixture
def public_facts(db):
    for cat_id, name, parent in CATEGORIES:
        db.seed("categories", {"id": cat_id, "name": name, "parent_id": parent})
    for fact_id, topic, text, cat_id in FACTS:
        db.seed("facts", {"id": fact_id, "topic": topic, "text": text, "visibility": "public",
                          "status": "active", "category_id": cat_id})
    return db


def facts_sent(llm) -> str:
    """The facts part of every answer prompt (not the instructions, whose examples mention food)."""
    return "\n".join(c["system"].partition("\nFacts:\n")[2] for c in llm.calls_for(ANSWER))


def ask(llm, question):
    llm.on(ANSWER, {"reply": "scripted", "used_fact_ids": []})
    llm.on(SMALL_TALK, "Hello!")
    return twin_core.answer_question(question.question, audience="public", record_unknown=False)


def test_the_list_has_the_planned_shape():
    answered = [q for q in QUESTIONS if q.expect == "answer"]
    assert 15 <= len(QUESTIONS) <= 20 + 2
    assert len(QUESTIONS) - len(answered) >= 4  # several must get "I don't have that"
    assert len({q.id for q in QUESTIONS}) == len(QUESTIONS)


@pytest.mark.parametrize("question", [q for q in QUESTIONS if q.expect == "answer"], ids=lambda q: q.id)
def test_answerable_questions_reach_their_facts(public_facts, llm, question):
    reply = ask(llm, question)
    assert reply.kind == "answer", f"{question.question!r} was not routed to any facts ({reply.kind})"
    sent = facts_sent(llm)
    missing = [needed for needed in question.prompt_has if needed not in sent]
    assert not missing, f"{question.question!r}: the prompt lacks {missing}"
    assert reply.label == twin_core.LABEL_PUBLIC


@pytest.mark.parametrize("question", [q for q in QUESTIONS if q.expect == "no_info"], ids=lambda q: q.id)
def test_unanswerable_questions_get_no_matching_fact(public_facts, llm, question):
    reply = ask(llm, question)
    if llm.calls_for(ANSWER):
        sent = facts_sent(llm).lower()
        assert not [bad for bad in question.reply_not if bad.lower() in sent]
    else:
        assert reply.text == twin_core.PUBLIC_NO_INFO
