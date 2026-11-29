"""Usage warnings and site modes (sql/15 mirrored in the fake; /bot site and the posting of
warnings are tested in tests/deno/modes_test.ts).

Warnings: 20% left and used up (today's cap, the monthly budget), Gemini out of quota (once an
hour), a visitor's message while not in normal mode (once per visitor per day). Automatic low mode
when something runs out, never over the owner's own choice. Low mode: Gui's notes as written, no
AI, messages reach Gui. Off: a notice, messages still reach Gui. Nothing counted in either.
"""
from datetime import timedelta

import pytest

import ai_service
import limits_store
import twin_core
from fakes.llm_fake import ANSWER
from helpers import say, site_reply

V = "visitor-mode-0001"
AI = "Gui built FPS-Mutation."


@pytest.fixture
def world(db, llm):
    db.seed("facts",
            {"id": 1, "topic": "projects", "text": "Built FPS-Mutation with a five-person team.", "visibility": "public"},
            {"id": 2, "topic": "contact", "text": "Q: what is my email | A: gui@example.com", "visibility": "public"},
            {"id": 3, "topic": "projects", "text": "ZQX7 secret side project.", "visibility": "owner_only"})
    db.seed("chat_limit_settings", {"id": 1})
    llm.on(ANSWER, {"reply": AI, "used_fact_ids": [1]})
    return db


def settings(db):
    return db.rows("chat_limit_settings")[0]


def alerts(db):
    return [a["kind"] for a in db.rows("usage_alerts")]


def set_mode(db, mode, by="owner", until=None):
    settings(db).update(site_mode=mode, mode_set_by=by, mode_until=until)


# --- warnings ---------------------------------------------------------------------------------------------
def test_20_percent_left_then_used_up_today(world):
    settings(world)["global_daily"] = 10
    for i in range(7):
        site_reply("What is FPS-Mutation?", f"visitor-mode-{i:04d}")
    assert alerts(world) == []
    site_reply("What is FPS-Mutation?", "visitor-mode-0007")  # 8 of 10 = 20% left
    assert alerts(world) == ["daily_80"]
    site_reply("What is FPS-Mutation?", "visitor-mode-0008")
    assert alerts(world) == ["daily_80"]  # once a day
    site_reply("What is FPS-Mutation?", "visitor-mode-0009")  # 10 of 10
    assert alerts(world) == ["daily_80", "daily_100"]
    assert "switched itself to **low usage mode**" in world.rows("usage_alerts")[-1]["text"]
    assert settings(world)["site_mode"] == "low" and settings(world)["mode_set_by"] == "auto"


def test_the_monthly_budget_warnings(world):
    settings(world).update(monthly_budget=5)
    for i in range(5):
        site_reply("What is FPS-Mutation?", f"visitor-mode-{i:04d}")
    assert alerts(world) == ["month_80", "month_100"]


def test_used_up_switches_to_low_mode_and_then_nothing_is_counted(world, llm):
    settings(world)["global_daily"] = 2
    site_reply("What is FPS-Mutation?", V)
    site_reply("What is FPS-Mutation?", V)
    reply = site_reply("What is FPS-Mutation?", V)
    assert "Here is what Gui has written on that" in reply
    assert len(llm.calls_for(ANSWER)) == 2
    assert world.rows("chat_usage_daily")[0]["used"] == 2


def test_the_automatic_mode_ends_by_itself(world):
    set_mode(world, "low", by="auto", until="2000-01-01T00:00:00+00:00")
    assert AI in site_reply("What is FPS-Mutation?", V)
    assert settings(world)["site_mode"] == "normal"


def test_the_owners_choice_is_never_overridden(world):
    settings(world)["global_daily"] = 1
    set_mode(world, "off")
    site_reply("What is FPS-Mutation?", V)
    set_mode(world, "normal")
    site_reply("What is FPS-Mutation?", V)  # used up now
    set_mode(world, "off")                  # the owner chose off meanwhile
    limits_store.report_model_problem("quota")
    assert settings(world)["site_mode"] == "off"
    assert "stays in the mode you chose" in world.rows("usage_alerts")[-1]["text"]


def test_gemini_out_of_quota_warns_once_an_hour_and_goes_low(world, llm):
    llm.rules.clear()
    llm.on(ANSWER, None)  # the model fails...
    import llm as llm_module
    scripted = llm_module.generate

    def quota(system, messages, **kw):  # ...with Gemini's quota error
        result = scripted(system, messages, **kw)
        return result if result.ok else llm_module.LLMResult(None, error="HTTP 429 for gemini-x")
    llm_module.generate = quota
    try:
        first = site_reply("What is FPS-Mutation?", V)
        assert "a bit busy" in first and "429" not in first
        assert alerts(world) == ["model_quota"]
        assert settings(world)["site_mode"] == "low"
        second = site_reply("What is FPS-Mutation?", V)
        assert "Here is what Gui has written on that" in second  # low mode now: no model call
        assert alerts(world).count("model_quota") == 1
    finally:
        llm_module.generate = scripted


# --- low usage mode -----------------------------------------------------------------------------------------
def test_low_mode_answers_from_notes_without_ai_and_relays(world, llm):
    set_mode(world, "low")
    reply = site_reply("How can I email Gui?", V)
    assert "what is my email: gui@example.com" in reply
    assert ai_service.MESSAGE_PASSED in reply
    assert llm.calls == []  # no model at all
    assert world.rows("chat_usage")[0]["used"] == 0
    assert [m["role"] for m in world.rows("chat_messages")] == ["visitor", "bot"]
    site_reply("And your projects?", V)
    assert alerts(world) == ["relay"]  # one ping per visitor per day


def test_low_mode_never_shows_private_notes(world):
    set_mode(world, "low")
    reply = site_reply("Tell me about Gui's projects", V)
    assert "FPS-Mutation" in reply and "ZQX7" not in reply


def test_basic_answers():
    assert twin_core._plain_fact("Q: what is my favourite dessert | A: Ice Cream") == "what is my favourite dessert: Ice Cream"
    assert twin_core.basic_answer("hi").kind == "small_talk"


def test_low_mode_relay_is_capped(world):
    set_mode(world, "low")
    for i in range(40):
        site_reply(f"message {i} about projects", V)
    assert len(world.rows("chat_messages")) == 60  # 30 visitor + 30 bot lines, then nothing more


# --- off -------------------------------------------------------------------------------------------------------
def test_off_mode_gives_a_notice_and_relays(world, llm):
    set_mode(world, "off")
    reply = site_reply("Is Gui available for an internship?", V)
    assert reply.startswith(ai_service.OFF_REPLY) and ai_service.MESSAGE_PASSED in reply
    assert "github.com" in reply
    assert llm.calls == []
    assert [m["role"] for m in world.rows("chat_messages")] == ["visitor"]
    assert alerts(world) == ["relay"]


def test_takeover_still_works_in_off_mode(world):
    site_reply("What is FPS-Mutation?", V)
    world.rows("chat_usage")[0].update(taken_over=True, last_owner_at=limits_store.datetime.now(
        limits_store.timezone.utc).isoformat())
    set_mode(world, "off")
    from live_chat import TAKEN_OVER_NOTE
    assert site_reply("Hello Gui?", V) == TAKEN_OVER_NOTE


# --- what the visitor and the owner see ------------------------------------------------------------------------
def test_the_page_shows_the_mode(world, monkeypatch, tmp_path):
    import twin_memory
    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(twin_memory, "MEMORY_PATH", tmp_path / "twin_memory.json")
    set_mode(world, "low")
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    assert any("Low usage mode" in i.value for i in at.info)
    assert not [b for b in at.button if b.key == "request_more_btn"]
    assert "don't count towards your daily limit" in " ".join(c.value for c in at.caption)


def test_status_reports_the_mode(world):
    set_mode(world, "off")
    assert limits_store.status(V).mode == "off"


def test_limits_shows_the_mode(bot, world):
    set_mode(world, "low", by="auto", until=(limits_store.datetime.now(limits_store.timezone.utc)
                                              + timedelta(hours=1)).isoformat())
    say(bot, "!limits")
    assert "site mode: **low** (switched by itself)" in bot.console.texts[-1]
