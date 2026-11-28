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
    question = bot.state.interview.message
    _press(bot, f"tw:iv:done:{len(bot.state.interview.asked)}", question)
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


def test_stop_with_answers_asks_first_then_discards(bot, db, llm):
    start(bot, llm, TWO_ANSWERS)
    _say(bot, "stop")
    question = bot.state.interview.message
    assert "Stop and discard your 2 answer(s)" in question.content
    keep = next(c for c in custom_ids(question.view) if ":resume:" in c)
    _press(bot, keep, question)
    assert bot.state.interview is not None  # Keep going
    _say(bot, "stop")
    yes = next(c for c in custom_ids(question.view) if ":stopyes:" in c)
    _press(bot, yes, question)
    assert bot.state.interview is None
    assert "Interview stopped" in bot.console.texts[-1]
    assert db.rows("proposals") == [] and db.rows("facts") == []


def test_stop_with_no_answers_stops_at_once(bot, db, llm):
    start(bot, llm, [])
    _say(bot, "stop")
    assert bot.state.interview is None and "Interview stopped" in bot.console.texts[-1]


def test_skip_and_an_answer_without_a_fact(bot, db, llm):
    start(bot, llm, [])
    llm.rules = [r for r in llm.rules if r[0] != EXTRACT]  # start() scripted "model down"
    llm.on(EXTRACT, {"facts": []})
    _say(bot, "skip")
    _say(bot, "lol nothing")
    session = bot.state.interview
    assert session.skipped == 2 and session.answered == 0
    assert any("couldn't find a fact" in m.content for m in bot.console.sent)


def test_typed_done_goes_to_the_review(bot, db, llm):
    start(bot, llm, TWO_ANSWERS)
    _say(bot, "done")
    assert bot.state.interview is None
    assert len(_with_ids(bot, "tw:ivr:own:")) == 2


def test_discard_all_saves_nothing(bot, db, llm):
    start(bot, llm, TWO_ANSWERS)
    summary, items = finish(bot)
    cancel = next(c for c in custom_ids(summary.view) if ":cancel:" in c)
    _press(bot, cancel, summary)
    assert db.rows("facts") == []
    assert {r["status"] for r in db.rows("proposals")} == {"cancelled"}
    assert all("Discarded" in m.content and m.view is None for m in items)


def test_dont_save_and_mixed_choices(bot, db, llm):
    start(bot, llm, TWO_ANSWERS)
    summary, items = finish(bot)
    first, second = (custom_ids(m.view)[0].rsplit(":", 1)[1] for m in items)
    _press(bot, f"tw:ivr:pub:{first}", items[0])
    _press(bot, f"tw:ivr:skip:{second}", items[1])
    _press(bot, confirm_id(summary), summary)
    saved = db.rows("facts")
    assert len(saved) == 1 and saved[0]["visibility"] == "public"
    assert "🗑️ 1 not saved." in summary.content


def test_a_known_fact_is_left_out_of_the_review(bot, db, llm):
    from helpers import add_fact
    add_fact(db, "I live in Kuala Lumpur.", visibility="owner_only")
    start(bot, llm, TWO_ANSWERS)
    _summary, items = finish(bot)
    assert len(items) == 1
    assert any("Already saved as fact" in m.content for m in bot.console.sent)


def test_old_question_buttons_after_the_interview_are_harmless(bot, db, llm):
    start(bot, llm, TWO_ANSWERS)
    question = bot.state.interview.message
    n = len(bot.state.interview.asked)
    finish(bot)
    late = _press(bot, f"tw:iv:skip:{n}", question)
    assert "already handled" in late.replies[0]


def test_the_review_survives_a_restart(bot, db, llm):
    """The review lives in the database: buttons still work with no interview in memory."""
    start(bot, llm, TWO_ANSWERS)
    summary, items = finish(bot)
    bot.state.interview = None
    choose_all(bot, items)
    _press(bot, confirm_id(summary), summary)
    assert len(db.rows("facts")) == 2
