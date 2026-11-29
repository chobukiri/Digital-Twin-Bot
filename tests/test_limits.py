"""M2.4 (PLAN.md step 10): usage limits with the owner's permission.

20 messages per visitor session per day, 200 per day for all visitors, 3,000 per month (a hard cap
no approval can pass). Counters live in Supabase behind one function (sql/11; mirrored in the fake).
A visitor over a limit gets the limit message and nothing else runs. The owner gets ONE pinged card
per visitor per day: Yes +10 / Yes for today / No. No answer means blocked; it expires at midnight.
"""
import asyncio
from datetime import date, timedelta

import pytest

import limits_store
from fakes.discord_fake import custom_ids
from fakes.llm_fake import ANSWER
from fakes.supabase_fake import FakeAPIError
from helpers import OWNER_ID, press, run, site_reply

VISITOR = "visitor-aaaa-1111"
LIMIT_MSG = "You've reached the chat limit. A request for more has been sent to the owner."


@pytest.fixture
def world(db, llm):
    db.seed("facts", {"id": 1, "topic": "projects", "text": "Built FPS-Mutation with a five-person team.",
                      "visibility": "public"})
    llm.on(ANSWER, {"reply": "Gui built FPS-Mutation.", "used_fact_ids": [1]})
    return db


@pytest.fixture
def cards(bot, monkeypatch):
    import console_limits
    monkeypatch.setattr(console_limits, "_lock", asyncio.Lock())

    def sync():
        run(console_limits.sync(bot.state.client, bot.state.REVIEW_CHANNEL_ID))
        return [m for m in bot.review.sent if (m.content or "").find("🚦") >= 0]
    return sync


def ask(n, session=VISITOR, question="What is FPS-Mutation?"):
    return [site_reply(question, session) for _ in range(n)]


def settings(db, **values):
    db.seed("chat_limit_settings", {"id": 1, **values})


# --- per visitor ------------------------------------------------------------------------------------
def test_twenty_messages_then_the_limit_message_and_one_request(world, llm):
    replies = ask(21)
    assert all("FPS-Mutation" in r for r in replies[:20])
    assert replies[20] == LIMIT_MSG
    assert len(llm.calls_for(ANSWER)) == 20  # the 21st never reached the model
    [req] = world.rows("limit_requests")
    assert (req["kind"], req["session_id"], req["status"], req["used"]) == ("session", VISITOR, "pending", 20)


def test_a_blocked_visitor_is_not_forwarded_or_counted_further(world, llm):
    ask(20)
    site_reply("How can I contact Gui?", VISITOR)
    site_reply("How can I contact Gui?", VISITOR)
    assert world.rows("visitor_questions") == []
    assert world.rows("chat_usage")[0]["used"] == 20 and len(world.rows("limit_requests")) == 1


def test_other_visitors_are_not_affected(world):
    ask(21)
    assert "FPS-Mutation" in site_reply("What is FPS-Mutation?", "visitor-bbbb-2222")


def test_counts_live_in_the_database_not_the_browser(world):
    """A new page load with the same session id (or a second server process) shares the count."""
    ask(10)
    ask(10)
    assert site_reply("What is FPS-Mutation?", VISITOR) == LIMIT_MSG


# --- the owner's answer ----------------------------------------------------------------------------------
def test_the_request_card_pings_the_owner_and_has_three_buttons(bot, world, cards):
    ask(21)
    [card] = cards()
    assert card.content.startswith(f"<@{OWNER_ID}> 🚦") and "This month: 20 of 3,000" in card.content
    assert card.kwargs["allowed_mentions"].users is True and card.kwargs["allowed_mentions"].everyone is False
    rid = world.rows("limit_requests")[0]["id"]
    assert custom_ids(card.view) == [f"tw:lim:plus10:{rid}", f"tw:lim:today:{rid}", f"tw:lim:denied:{rid}"]
    assert VISITOR not in card.content  # counts only, no visitor details
    assert len(cards()) == 1  # posted once


def test_yes_plus_10_gives_ten_more_then_a_new_request(bot, world, cards):
    ask(21)
    [card] = cards()
    press(bot, card.view.children[0].custom_id, card)
    assert "Allowed this visitor 10 more" in card.content and card.view is None
    replies = ask(11)
    assert all("FPS-Mutation" in r for r in replies[:10]) and replies[10] == LIMIT_MSG
    assert [r["status"] for r in world.rows("limit_requests")] == ["plus10", "pending"]


def test_yes_for_today_lifts_the_visitor_limit(bot, world, cards):
    ask(21)
    [card] = cards()
    press(bot, card.view.children[1].custom_id, card)
    assert all("FPS-Mutation" in r for r in ask(30))


def test_no_keeps_the_visitor_blocked_without_asking_again(bot, world, cards):
    ask(21)
    [card] = cards()
    press(bot, card.view.children[2].custom_id, card)
    reply = site_reply("What is FPS-Mutation?", VISITOR)
    assert "come back tomorrow" in reply
    assert [r["status"] for r in world.rows("limit_requests")] == ["denied"]


def test_no_reply_means_blocked(bot, world, cards):
    ask(21)
    cards()
    assert ask(5) == [LIMIT_MSG] * 5
    assert world.rows("chat_usage")[0]["used"] == 20


def test_an_unanswered_request_expires_at_midnight(bot, world, cards, monkeypatch):
    ask(21)
    [card] = cards()
    tomorrow = limits_store.today() + timedelta(days=1)
    monkeypatch.setattr(limits_store, "today", lambda: tomorrow)
    cards()
    assert world.rows("limit_requests")[0]["status"] == "expired"
    assert "⌛ The day ended" in card.content and card.view is None
    assert "FPS-Mutation" in site_reply("What is FPS-Mutation?", VISITOR)  # a new day, a new count


def test_pressing_a_button_twice_grants_once(bot, world, cards):
    ask(21)
    [card] = cards()
    button = card.view.children[0].custom_id
    press(bot, button, card)
    press(bot, button, card)
    assert world.rows("chat_usage")[0]["extra"] == 10


def test_only_the_owner_can_decide(bot, world, cards):
    from fakes.discord_fake import FakeInteraction
    from helpers import OTHER_ID
    ask(21)
    [card] = cards()
    inter = FakeInteraction(OTHER_ID, bot.review, card.view.children[1].custom_id, message=card)
    run(bot.on_interaction(inter))
    assert world.rows("limit_requests")[0]["status"] == "pending"


# --- all visitors together, and the month --------------------------------------------------------------
def back_to_normal(db):
    """What `/bot site mode:normal` does (sql/15 desk_set_mode)."""
    db.rows("chat_limit_settings")[0].update(site_mode="normal", mode_set_by="owner", mode_until=None)


AI_ANSWER = "Gui built FPS-Mutation."


def test_the_global_daily_limit_and_its_plus_50(bot, world, cards):
    settings(world, global_daily=5)
    replies = [site_reply("What is FPS-Mutation?", f"visitor-{i:04d}-x") for i in range(6)]
    # Since sql/15 the used-up cap switches the site to low usage mode (owner's choice 2026-11-29):
    assert "Here is what Gui has written on that" in replies[5]
    assert world.rows("chat_limit_settings")[0]["site_mode"] == "low"
    back_to_normal(world)  # the owner wants AI answers again: then the 🚦 request appears, as before
    reply = site_reply("What is FPS-Mutation?", "visitor-0006-x")
    assert "a lot of visitors today" in reply and "request for more" in reply
    [card] = cards()
    assert "all visitors" in card.content
    assert [c.label for c in card.view.children] == ["Yes, +50 today", "No"]
    press(bot, card.view.children[0].custom_id, card)
    assert AI_ANSWER in site_reply("What is FPS-Mutation?", "visitor-9999-x")
    assert world.rows("chat_usage_daily")[0]["extra"] == 50


def test_only_one_global_request_per_day(world):
    settings(world, global_daily=2)
    for i in range(3):
        site_reply("What is FPS-Mutation?", f"visitor-{i:04d}-x")
    back_to_normal(world)
    for i in range(3, 8):
        site_reply("What is FPS-Mutation?", f"visitor-{i:04d}-x")
    assert [r["kind"] for r in world.rows("limit_requests")] == ["global"]


def test_the_monthly_budget_beats_any_approval(bot, world, cards):
    settings(world, monthly_budget=25)
    ask(21)
    [card] = cards()
    press(bot, card.view.children[1].custom_id, card)  # "Yes, for today"
    replies = ask(10)
    assert sum(AI_ANSWER in r for r in replies) == 5  # 20 + 5 = the budget of 25: no more AI after that
    assert "Here is what Gui has written on that" in replies[-1]  # low usage mode (sql/15)
    back_to_normal(world)
    assert "limit for this month" in site_reply("What is FPS-Mutation?", VISITOR)  # still capped


def test_open_requests_are_capped(world):
    settings(world, per_session_daily=1, max_open_requests=3)
    for i in range(6):
        ask(2, session=f"visitor-{i:04d}-x")
    assert len(world.rows("limit_requests")) == 3
    assert "come back tomorrow" in site_reply("What is FPS-Mutation?", "visitor-0005-x")


# --- safety ---------------------------------------------------------------------------------------------
def test_the_chat_fails_closed_when_limits_cannot_be_checked(world, llm):
    world.fail = lambda role, name, op: name == "use_chat_message"  # e.g. sql/11 not run yet
    reply = site_reply("What is FPS-Mutation?")
    assert "unavailable" in reply and llm.calls_for(ANSWER) == []


@pytest.mark.parametrize("bad", ["", "short", "x" * 65, "has space here", "drop'table"])
def test_a_bad_session_id_is_refused(world, bad):
    with pytest.raises(FakeAPIError):
        from database import supabase
        supabase.rpc("use_chat_message", {"p_session": bad}).execute()


def test_the_public_key_cannot_touch_the_counters(world):
    from database import supabase
    ask(3)
    for table in ("chat_usage", "chat_usage_daily", "chat_limit_settings", "limit_requests"):
        assert supabase.table(table).select("*").execute().data == []
        with pytest.raises(FakeAPIError):
            supabase.table(table).insert({"day": date.today().isoformat()}).execute()
    supabase.table("chat_usage").update({"extra": 999}).eq("session_id", VISITOR).execute()
    assert world.rows("chat_usage")[0]["extra"] == 0


def test_the_site_page_uses_one_random_session(monkeypatch, tmp_path, world, llm):
    import twin_memory
    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(twin_memory, "MEMORY_PATH", tmp_path / "twin_memory.json")
    at = AppTest.from_file("../app.py", default_timeout=30)
    at.session_state["pending_twin_query"] = "What is FPS-Mutation?"
    at.run()
    sid = at.session_state["visitor_id"]
    assert len(sid) == 32 and world.rows("chat_usage")[0]["session_id"] == sid


def test_the_count_is_looked_up_again_when_the_browser_id_arrives(monkeypatch, tmp_path, world, llm):
    """Live bug (M2.5): after a reload the first run has only the per-session fallback id; the
    browser's kept id arrives on the next run. The box must then show that browser's real count."""
    import twin_memory
    import visitor_id
    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(twin_memory, "MEMORY_PATH", tmp_path / "twin_memory.json")
    ask(2, session="browser-kept-id-1")  # this browser asked twice before the reload
    ids = iter(["0" * 32, "browser-kept-id-1"])  # run 1: fallback; run 2: the browser has answered
    monkeypatch.setattr(visitor_id, "current", lambda: next(ids))
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    assert any(c.value.startswith("20 of 20") for c in at.caption)
    at.run()
    assert not at.exception
    assert any(c.value.startswith("18 of 20") for c in at.caption)
