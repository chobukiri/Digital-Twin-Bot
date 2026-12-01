"""The visitor desk, Python side (sql/12 mirrored in the fake; the cards themselves are tested in
tests/deno/desk_test.ts).

Site: messages left, "Request more", a browser-kept visitor id, the owner's online status.
Bot: the owner's presence in bot_status, !limits, and no PC-posted limit cards once Supabase posts them.
"""
import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

import limits_store
import status_store
from fakes import supabase_fake
from fakes.llm_fake import ANSWER
from helpers import run, say, site_reply

V = "visitor-desk-0001"


@pytest.fixture
def world(db, llm):
    db.seed("facts", {"id": 1, "topic": "projects", "text": "Built FPS-Mutation with a five-person team.",
                      "visibility": "public"})
    llm.on(ANSWER, {"reply": "Gui built FPS-Mutation.", "used_fact_ids": [1]})
    return db


# --- what the owner's card gets -------------------------------------------------------------------------
def test_the_last_five_questions_are_kept_newest_first(world):
    for i in range(7):
        site_reply(f"What is FPS-Mutation? ({i})", V)
    row = world.rows("chat_usage")[0]
    assert row["recent"] == [f"What is FPS-Mutation? ({i})" for i in (6, 5, 4, 3, 2)]


def test_visitors_are_numbered_in_order_each_day(world):
    for v in ("visitor-desk-000a", "visitor-desk-000b", "visitor-desk-000a"):
        site_reply("What is FPS-Mutation?", v)
    assert [r["visitor_no"] for r in world.rows("chat_usage")] == [1, 2]


def test_the_card_never_gets_hidden_characters(world):
    site_reply("What is FPS-Mutation?‮​", V)
    assert world.rows("chat_usage")[0]["recent"] == ["What is FPS-Mutation?"]


def test_before_sql_12_the_question_is_simply_not_sent(world, monkeypatch):
    original = supabase_fake.RPCS["use_chat_message"]

    def sql_11_only(db, params):
        if "p_question" in params:
            raise supabase_fake.FakeAPIError("Could not find the function public.use_chat_message(p_question, p_session)")
        return original[0](db, params)
    monkeypatch.setitem(supabase_fake.RPCS, "use_chat_message", (sql_11_only, original[1]))
    assert "FPS-Mutation" in site_reply("What is FPS-Mutation?", V)
    assert world.rows("chat_usage")[0]["used"] == 1


# --- what the visitor sees -------------------------------------------------------------------------------
def test_messages_left_without_counting(world):
    site_reply("What is FPS-Mutation?", V)
    usage = limits_store.status(V)
    assert (usage.used, usage.allowed, usage.left) == (1, 20, 19)
    assert world.rows("chat_usage")[0]["used"] == 1  # reading didn't count
    assert limits_store.left_text(usage).startswith("19 of 20 messages left today.")
    assert "Reloading the page clears the conversation, not this count." in limits_store.left_text(usage)


def test_unlimited_today_shows_as_unlimited(world):
    site_reply("What is FPS-Mutation?", V)
    world.rows("chat_usage")[0]["unlimited"] = True
    usage = limits_store.status(V)
    assert usage.allowed is None and usage.left is None and "Unlimited" in limits_store.left_text(usage)


def test_request_more_before_the_limit(world):
    site_reply("What is FPS-Mutation?", V)
    assert limits_store.request_more(V) == "pending"
    assert limits_store.request_more(V) == "pending"  # still one request
    assert [(r["kind"], r["status"], r["used"]) for r in world.rows("limit_requests")] == [("session", "pending", 1)]
    assert limits_store.status(V).request == "pending"


def test_after_no_the_visitor_cannot_ask_again_today(world):
    world.seed("limit_requests", {"kind": "session", "session_id": V, "day": limits_store.today().isoformat(),
                                  "used": 20, "status": "denied"})
    assert limits_store.request_more(V) == "denied"
    assert len(world.rows("limit_requests")) == 1


def test_request_more_fails_softly(world):
    world.fail = lambda role, name, op: name == "request_more"
    assert limits_store.request_more(V) == "unavailable"


@pytest.mark.parametrize("presence, seconds_ago, online", [
    ("online", 10, True), ("idle", 10, False), ("dnd", 10, False), ("online", 200, False), (None, None, False),
])
def test_owner_online_only_when_freshly_seen_online(world, presence, seconds_ago, online):
    seen = None if seconds_ago is None else (datetime.now(timezone.utc) - timedelta(seconds=seconds_ago)).isoformat()
    world.seed("bot_status", {"id": 1, "state": "on", "owner_presence": presence, "owner_presence_at": seen})
    assert limits_store.status(V).owner_online is online


def test_the_public_key_cannot_read_the_owners_status(world):
    from database import supabase
    world.seed("bot_status", {"id": 1, "state": "on", "owner_presence": "online"})
    assert supabase.table("bot_status").select("*").execute().data == []


def _page(monkeypatch, tmp_path):
    from streamlit.testing.v1 import AppTest
    return AppTest.from_file("../app.py", default_timeout=30)


def test_the_page_shows_messages_left_and_the_request_button(world, monkeypatch, tmp_path):
    at = _page(monkeypatch, tmp_path).run()
    captions = " ".join(c.value for c in at.caption)
    assert "20 of 20 messages left today" in captions
    assert "Gui can read these chats." in captions  # visible; the full sentence is in its tooltip
    footnote = next(c for c in at.caption if "Gui can read these chats." in c.value)
    assert "Gui can read the questions asked here" in footnote.proto.help
    assert "Reloading the page clears the conversation, not the count" in footnote.proto.help
    assert "Gui is away" in captions
    [button] = [b for b in at.button if b.key == "request_more_btn"]
    button.click().run()
    assert world.rows("limit_requests")[0]["status"] == "pending"
    assert "Your request for more messages has been sent to Gui." in " ".join(c.value for c in at.caption)
    assert not [b for b in at.button if b.key == "request_more_btn"]


def test_the_page_counts_down_after_a_message(world, monkeypatch, tmp_path):
    at = _page(monkeypatch, tmp_path)
    at.session_state["pending_twin_query"] = "What is FPS-Mutation?"
    at.run()
    assert "19 of 20 messages left today" in " ".join(c.value for c in at.caption)


# --- the bot side ------------------------------------------------------------------------------------------
def test_heartbeat_stores_the_owners_presence(db):
    assert status_store.heartbeat("on", "online")
    row = db.rows("bot_status")[0]
    assert row["owner_presence"] == "online" and row["owner_presence_at"]


def test_heartbeat_still_works_before_sql_12(db, monkeypatch):
    real = status_store._write
    monkeypatch.setattr(status_store, "_presence_after", 0.0)
    monkeypatch.setattr(status_store, "_write", lambda row: False if "owner_presence" in row else real(row))
    assert status_store.heartbeat("on", "online")
    assert db.rows("bot_status")[0]["state"] == "on" and "owner_presence" not in db.rows("bot_status")[0]


def test_one_network_blip_does_not_stop_the_owners_status(db, monkeypatch):
    """Live bug (2026-12-01): after one failed write the site said "away" until the bot was restarted."""
    clock = [1000.0]
    monkeypatch.setattr(status_store.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(status_store, "_presence_after", 0.0)
    db.fail = lambda role, table, op: True
    assert not status_store.heartbeat("on", "online")
    db.fail = None
    clock[0] += 15
    assert status_store.heartbeat("on", "online") and "owner_presence" not in db.rows("bot_status")[0]
    clock[0] += status_store.PRESENCE_RETRY_SEC
    assert status_store.heartbeat("on", "online") and db.rows("bot_status")[0]["owner_presence"] == "online"


def test_presence_is_off_unless_switched_on(bot):
    assert bot.state.TRACK_PRESENCE is False
    assert bot.state.intents.presences is False  # else Discord refuses the login without the portal toggle
    assert bot.console_power.owner_presence() is None


def test_presence_comes_from_the_owners_member(bot, monkeypatch):
    member = SimpleNamespace(status="online")
    guild = SimpleNamespace(get_member=lambda uid: member if uid == bot.state.OWNER_DISCORD_ID else None)
    monkeypatch.setattr(bot.state, "TRACK_PRESENCE", True)
    monkeypatch.setattr(bot.client, "guilds", [guild], raising=False)
    assert bot.console_power.owner_presence() == "online"


def test_the_pc_bot_posts_no_limit_cards_once_supabase_does(bot, db, monkeypatch):
    import console_limits
    monkeypatch.setattr(console_limits, "_lock", asyncio.Lock())
    db.seed("desk_config", {"id": 1, "function_url": "https://x.supabase.co/functions/v1/power-switch",
                            "channel_id": "333"})
    db.seed("limit_requests", {"kind": "session", "session_id": V, "day": limits_store.today().isoformat(), "used": 20})
    assert run(console_limits.sync(bot.state.client, bot.state.REVIEW_CHANNEL_ID)) == 0
    assert not [m for m in bot.review.sent if "🚦" in (m.content or "")]


def test_limits_shows_and_changes_the_defaults(bot, db):
    db.seed("chat_limit_settings", {"id": 1})  # sql/11 inserts this row
    say(bot, "!limits")
    assert "per visitor per day: **20**" in bot.console.texts[-1]
    say(bot, "!limits visitor 30")
    assert "✅ Changed." in bot.console.texts[-1] and "per visitor per day: **30**" in bot.console.texts[-1]
    assert db.rows("chat_limit_settings")[0]["per_session_daily"] == 30
    say(bot, "!limits month 5000")
    assert db.rows("chat_limit_settings")[0]["monthly_budget"] == 5000


@pytest.mark.parametrize("bad", ["visitor", "visitor x", "weekly 5", "visitor 0", "visitor 99999999"])
def test_limits_refuses_bad_input(bot, db, bad):
    db.seed("chat_limit_settings", {"id": 1})
    say(bot, f"!limits {bad}")
    assert bot.console.texts[-1].startswith("⚠️")
    assert db.rows("chat_limit_settings")[0]["per_session_daily"] == 20


def test_the_visitor_id_component_is_v2_and_valid():
    import visitor_id
    assert "export default function" in visitor_id._JS and "localStorage" in visitor_id._JS
    assert "Streamlit.setComponentValue" not in visitor_id._JS  # v1 API must not appear


def test_the_one_file_dashboard_function_is_up_to_date():
    """supabase/dashboard/power-switch.ts must match the sources (run tools/build_power_switch.py)."""
    import importlib.util
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location("build_power_switch", root / "tools" / "build_power_switch.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    built = (root / "supabase" / "dashboard" / "power-switch.ts").read_text(encoding="utf-8")
    assert built.replace("\r\n", "\n") == module.build().replace("\r\n", "\n"), "rebuild it"
    assert 'from "./desk.ts"' not in built
