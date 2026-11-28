"""Interview mode (step 6): questions, answers, the review and Confirm."""
import asyncio

import twin_write
from fakes.discord_fake import FakeInteraction, custom_ids, fake_message
from fakes.llm_fake import CATEGORY, EXTRACT, INTERVIEW_QUESTION
from helpers import OWNER_ID, run

QUESTIONS = ["Where are you based right now?", "What hobbies do you enjoy most?",
             "Which hardware setup do you use daily?"]


def _say(bot, text):
    run(bot.on_message(fake_message(OWNER_ID, bot.console, text)))


def _press(bot, custom_id, message=None):
    inter = FakeInteraction(OWNER_ID, bot.console, custom_id, message=message)
    run(bot.on_interaction(inter))
    return inter


def _with_ids(bot, prefix):
    return [m for m in bot.console.sent if any((c or "").startswith(prefix) for c in custom_ids(m.view))]


def start(bot, llm, facts_per_answer):
    llm.on(INTERVIEW_QUESTION, *[{"question": q} for q in QUESTIONS])
    llm.on(EXTRACT, *[{"facts": f} for f in facts_per_answer])
    llm.on(CATEGORY, {"path": None})
    _say(bot, "!interview personal")
    for i in range(len(facts_per_answer)):
        _say(bot, f"answer {i}")


def finish(bot):
    """Press Done under the current question. Returns (summary message, review item messages)."""
    question = bot._interview.message
    _press(bot, f"tw:iv:done:{len(bot._interview.asked)}", question)
    summary = next(m for m in bot.console.sent if "Review your answers" in m.content)
    return summary, _with_ids(bot, "tw:ivr:own:")


def choose_all(bot, items, action="own"):
    for item in items:
        proposal_id = custom_ids(item.view)[0].rsplit(":", 1)[1]
        _press(bot, f"tw:ivr:{action}:{proposal_id}", item)


def confirm_id(summary):
    return next(c for c in custom_ids(summary.view) if ":confirm:" in c)


TWO_ANSWERS = [["I live in Kuala Lumpur."], ["I enjoy sim racing with a G29 wheel."]]


def test_answers_are_held_until_confirm(bot, db, llm):
    start(bot, llm, TWO_ANSWERS)
    assert db.rows("facts") == []  # nothing saved while interviewing
    summary, items = finish(bot)
    assert len(items) == 2 and db.rows("facts") == []
    assert summary.view.children[0].disabled  # Confirm is disabled until every answer has a choice

    choose_all(bot, items)
    assert not summary.view.children[0].disabled
    _press(bot, confirm_id(summary), summary)

    saved = db.rows("facts")
    assert sorted(f["text"] for f in saved) == ["I enjoy sim racing with a G29 wheel.", "I live in Kuala Lumpur."]
    assert {f["visibility"] for f in saved} == {"owner_only"} and {f["topic"] for f in saved} == {"personal"}
    assert all("✅ Saved as fact" in m.content for m in items)
    assert summary.content.startswith("✅ **Saved 2 answer(s).**")


def test_b3_double_confirm_saves_once_and_reports_once(bot, db, llm):
    start(bot, llm, TWO_ANSWERS)
    summary, items = finish(bot)
    choose_all(bot, items, "pub")
    first = FakeInteraction(OWNER_ID, bot.console, confirm_id(summary), message=summary)
    second = FakeInteraction(OWNER_ID, bot.console, confirm_id(summary), message=summary)

    async def double_click():
        await asyncio.gather(bot.on_interaction(first), bot.on_interaction(second))
    run(double_click())

    assert len(db.rows("facts")) == 2
    assert all("✅ Saved as fact" in m.content for m in items)  # not overwritten by the second click
    assert summary.content.startswith("✅ **Saved 2 answer(s).**")
    assert "⏳ Already saving these answers." in first.replies + second.replies


def test_b3_a_second_confirm_reports_nothing(bot, db, llm):
    start(bot, llm, TWO_ANSWERS)
    _summary, items = finish(bot)
    choose_all(bot, items)
    token = next(r for r in db.rows("proposals"))["payload"]["interview"]
    first = twin_write.review_confirm(token)
    again = twin_write.review_confirm(token)
    assert len(first["saved"]) == 2
    assert again == {"saved": [], "skipped": [], "failed": [], "error": ""}
