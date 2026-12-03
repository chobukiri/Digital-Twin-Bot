"""The owner dashboard: this computer only, read-only, and what it counts."""
import re
from datetime import date, timedelta
from pathlib import Path

import pytest

import database
import limits_store
import owner_data
import owner_readonly
import proposals_store
from conftest import ADMIN, ANON
from helpers import add_fact

ROOT = Path(__file__).resolve().parent.parent
TODAY = date(2026, 12, 7)
V, W = "visitor-aaaa-1111", "visitor-bbbb-2222"


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setattr(limits_store, "today", lambda: TODAY)
    monkeypatch.setattr(database, "supabase", ANON)        # lock() replaces them; put back afterwards
    monkeypatch.setattr(database, "supabase_admin", ADMIN)


def message(db, text, session=V, day="2026-12-06", role="visitor", at=None):
    db.seed("chat_messages", {"session_id": session, "day": day, "role": role, "text": text,
                              "created_at": at or f"{day}T04:00:{len(db.rows('chat_messages')):02d}+00:00"})


# --- this computer only ------------------------------------------------------------------------------------
@pytest.mark.parametrize("address, host, shown", [
    ("127.0.0.1", "localhost:8765", True), ("localhost", "127.0.0.1:8765", True), ("::1", "[::1]:8765", True),
    (None, "localhost:8765", False), ("", "localhost", False), ("0.0.0.0", "localhost:8765", False),
    ("192.168.1.5", "192.168.1.5:8765", False), ("127.0.0.1", "evil.example:8765", False),
    ("127.0.0.1", "localhost.evil.example", False), ("127.0.0.1", None, False), ("127.0.0.1", "192.168.1.5:8765", False)])
def test_only_on_this_computer(address, host, shown):
    assert (owner_readonly.guard(address, host) == "") is shown


def test_never_in_the_public_sites_process(monkeypatch):
    monkeypatch.setattr(database, "PUBLIC_SITE", True, raising=False)
    assert owner_readonly.guard("127.0.0.1", "localhost:8765")


def test_the_start_file_listens_on_this_computer_only():
    bat = (ROOT / "start_dashboard.bat").read_text(encoding="utf-8")
    assert "--server.address 127.0.0.1" in bat and "owner_dashboard.py" in bat and "toolbarMode viewer" in bat


def test_the_public_site_never_imports_it():
    for path in ROOT.glob("*.py"):
        if not path.name.startswith("owner_"):
            assert not re.search(r"^\s*(?:import|from)\s+owner_", path.read_text(encoding="utf-8"), re.M), path.name


# --- read-only ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name", ["supabase", "supabase_admin"])
def test_the_lock_lets_nothing_be_changed(db, name):
    add_fact(db, "Gui works with Unity.")
    owner_readonly.lock()
    owner_readonly.lock()  # Streamlit runs the page again and again
    client = getattr(database, name)
    assert client.table("facts").select("id").execute().data
    for act in ("insert", "update", "upsert", "delete"):
        with pytest.raises(owner_readonly.ReadOnlyError):
            getattr(client.table("facts"), act)({})
    for act in ("rpc", "from_", "schema", "storage", "auth", "functions", "postgrest"):
        with pytest.raises(owner_readonly.ReadOnlyError):
            getattr(client, act)
    with pytest.raises((owner_readonly.ReadOnlyError, AttributeError)):
        client.client
    with pytest.raises((owner_readonly.ReadOnlyError, AttributeError)):
        client.__client


def test_the_real_client_cannot_write_after_a_select():
    from postgrest import SyncSelectRequestBuilder
    assert not any(hasattr(SyncSelectRequestBuilder, act) for act in ("insert", "update", "upsert", "delete"))


def test_the_page_locks_before_it_imports_anything_else():
    text = (ROOT / "owner_dashboard.py").read_text(encoding="utf-8")
    order = [text.index(x) for x in ("owner_readonly.guard(", "st.stop()", "owner_readonly.lock()", "import facts_store", "import owner_data")]
    assert order == sorted(order)
    for name in ("owner_dashboard.py", "owner_data.py"):
        assert not re.search(r"\.(insert|update_payload|upsert|delete|rpc)\(", (ROOT / name).read_text(encoding="utf-8")), name


def test_reading_needs_only_selects_and_no_model(db, llm):
    fill(db)
    db.log.clear()
    owner_readonly.lock()
    snap = owner_data.load(30)
    everything(snap)
    assert {op for _, _, op in db.log} == {"select"} and llm.calls == []


# --- what it counts -----------------------------------------------------------------------------------------
def fill(db):
    genre = db.seed("categories", {"name": "Food", "parent_id": None, "status": "active"})[0]
    item = db.seed("categories", {"name": "Dessert", "parent_id": genre["id"], "status": "active"})[0]
    add_fact(db, "Q: dessert | A: Ice Cream", category_id=item["id"], created_at="2026-11-24T04:00:00+00:00")
    add_fact(db, "Gui likes soup.", category_id=genre["id"], created_at="2026-12-01T04:00:00+00:00")
    add_fact(db, "Gui works with Unity.", "skills", id=18, created_at="2026-11-20T04:00:00+00:00", visibility="owner_only")
    add_fact(db, "Old text.", "skills", status="superseded", created_at="2026-11-10T04:00:00+00:00")
    add_fact(db, "Gui is currently in Malaysia.", "personal", supersedes_id=4, created_at="2026-11-01T04:00:00+00:00")
    add_fact(db, "Deleted.", "skills", status="rejected", created_at="2026-12-01T04:00:00+00:00")
    db.seed("unknown_terms", {"term": "xr", "seen_count": 3, "example_question": "What is xr?", "updated_at": "2026-12-05T00:00:00+00:00"},
            {"term": "old", "seen_count": 1, "status": "expired", "updated_at": "2026-12-01T00:00:00+00:00"})
    message(db, "What is Unity used for?")
    message(db, "what is unity used for", W, "2026-12-07")
    message(db, "hi")
    proposals_store.create("fact", {"action": "delete", "target_id": 18, "target_text": "Gui works with Unity."})


def everything(snap):
    return [owner_data.by_topic(snap), owner_data.gaps(snap), owner_data.growth(snap), owner_data.category_tree(snap), owner_data.all_paths(snap),
            owner_data.fact_table(snap, status="all"), owner_data.to_check(snap), owner_data.waiting_cards(snap), owner_data.decided(snap),
            owner_data.word_table(snap, "pending"), owner_data.per_day(snap, 30), owner_data.asked_topics(snap), owner_data.asked_most(snap),
            owner_data.unanswered(snap), owner_data.looked_for(snap), owner_data.visitors(snap), owner_data.calls_today(snap)]


def test_facts(db):
    fill(db)
    snap = owner_data.load(30)
    topics = {r["Topic"]: (r["Public"], r["Owner only"]) for r in owner_data.by_topic(snap)}
    assert topics["personal"] == (3, 0) and topics["skills"] == (0, 1) and topics["education"] == (0, 0) and len(topics) == 7
    assert "skills (1)" in owner_data.gaps(snap) and not any(g.startswith("personal") for g in owner_data.gaps(snap))
    weeks = owner_data.growth(snap)
    assert [(w["Week"], w["New"], w["New version"]) for w in weeks] == [
        ("26 Oct 2026", 0, 1), ("2 Nov 2026", 0, 0), ("9 Nov 2026", 1, 0), ("16 Nov 2026", 1, 0), ("23 Nov 2026", 1, 0),
        ("30 Nov 2026", 1, 0), ("7 Dec 2026", 0, 0)]
    assert [r["Fact"] for r in owner_data.to_check(snap)] == ["Gui is currently in Malaysia."]


def test_the_category_map(db):
    fill(db)
    snap = owner_data.load(30)
    assert owner_data.category_tree(snap) == [
        {"name": "Food", "value": 2, "children": [{"name": "Dessert", "value": 1}]},
        {"name": "Not filed", "value": 2, "children": [{"name": "personal", "value": 1}, {"name": "skills", "value": 1}]}]
    assert owner_data.all_paths(snap) == ["Food", "Food › Dessert", "Not filed", "Not filed › personal", "Not filed › skills"]
    assert [len(owner_data.fact_table(snap, path=p)) for p in ("Food", "Food › Dessert", "Not filed", "Foo")] == [2, 1, 2, 0]


def test_a_removed_category_counts_as_not_filed(db):
    gone = db.seed("categories", {"name": "Gone", "parent_id": None, "status": "rejected"})[0]
    add_fact(db, "x", "skills", category_id=gone["id"])
    assert owner_data.category_tree(owner_data.load())[0]["name"] == "Not filed"


@pytest.mark.parametrize("kw, ids", [({"words": "18"}, [18]), ({"words": "#18"}, [18]), ({"words": "unity"}, [18]), ({"words": "unity soup"}, []),
                                     ({"topics": ["skills"]}, [18]), ({"visibility": "owner_only"}, [18])])
def test_filters(db, kw, ids):
    fill(db)
    assert [r["#"] for r in owner_data.fact_table(owner_data.load(), **kw)] == ids


def test_review(db):
    fill(db)
    snap = owner_data.load()
    assert "delete #18" in owner_data.waiting_cards(snap)[0]["Card"]
    assert [w["Word"] for w in owner_data.word_table(snap, "pending")] == ["xr"]
    db.rows("proposals")[0]["expires_at"] = "2020-01-01T00:00:00+00:00"
    assert owner_data.waiting_cards(owner_data.load()) == []
    db.rows("proposals")[0]["status"] = "cancelled"
    assert owner_data.decided(owner_data.load()) == {"Saved or confirmed": 0, "Cancelled": 1, "Ignored by itself": 0}


def test_visitors(db):
    fill(db)
    snap = owner_data.load(7)
    assert owner_data.visitors(snap) == 2 and len(snap.messages) == 3
    days = {r["Day"]: r["Messages"] for r in owner_data.per_day(snap, 7)}
    assert len(days) == 7 and days["6 Dec"] == 2 and days["7 Dec"] == 1 and days["1 Dec"] == 0
    assert owner_data.asked_most(snap) == [{"Question": "What is Unity used for?", "Times": 2}]
    assert {r["Topic"] for r in owner_data.asked_topics(snap)} and sum(r["Questions"] for r in owner_data.asked_topics(snap)) >= 2


def test_only_the_chosen_days(db):
    message(db, "Too early?", day="2026-11-30")
    message(db, "Unity?", day="2026-12-01")
    assert len(owner_data.load(7).messages) == 1 and len(owner_data.load(30).messages) == 2


def test_left_out_and_anonymous(db):
    db.seed("visitors", {"session_id": V, "name": "Test", "company": None}, {"session_id": W, "name": "Aminah", "company": "SecretCorp"})
    message(db, "Does Gui ski?")                    # the owner's own test visit
    message(db, "test hello", W)
    message(db, "An answer", W, role="bot")
    same = "2026-12-06T05:00:00+00:00"
    message(db, "📋 Job match: We need Unity", W, at=same)
    message(db, "second piece SECRETSCOPE", W, at=same)
    message(db, "Which engine?", W)
    db.seed("chat_usage", {"session_id": V, "day": "2026-12-06", "job_matches": 5, "job_offers": 5},
            {"session_id": W, "day": "2026-12-06", "job_matches": 1, "job_offers": 1})
    db.seed("job_offers", {"scope": "SECRETSCOPE", "contact": "a@b.example"})
    db.seed("bot_feedback", {"session_id": V, "day": "2026-12-06", "kind": "idea", "text": "SECRETNOTE", "status": "new"},
            {"session_id": W, "day": "2026-12-06", "kind": "problem", "text": "SECRETNOTE", "contact": "c@d.example", "status": "new"},
            {"session_id": W, "day": "2026-10-01", "kind": "idea", "text": "SECRETNOTE", "status": "done"})
    snap = owner_data.load()
    assert (snap.feedback, snap.feedback_open) == (1, 1)
    assert [m["text"] for m in snap.messages] == ["Which engine?"] and (snap.matches, snap.offers) == (1, 1)
    shown = repr(snap) + repr(everything(snap))
    assert not any(x in shown for x in (V, W, "Aminah", "SecretCorp", "SECRETSCOPE", "a@b.example", "SECRETNOTE", "c@d.example"))


def test_unanswered_and_looked_for(db):
    card = proposals_store.create("answer", {"visitor": True, "question": "Does Gui ski?"})
    for text in ("Does Gui ski?", "does gui ski", "yes"):
        db.seed("visitor_questions", {"question": text, "status": "forwarded", "proposal_id": card["id"], "created_at": "2026-12-05T00:00:00+00:00"})
    db.rows("proposals")[0]["status"] = "cancelled"
    rows = owner_data.unanswered(owner_data.load())
    assert len(rows) == 1 and (rows[0]["Times"], rows[0]["State"]) == (2, "you ignored it")
    for text, status in (("Kubernetes", "no_info"), ("kubernetes", "no_info"), ("Unity", "supported")):
        db.seed("match_requirements", {"day": "2026-12-05", "requirement": text, "status": status})
    rows = owner_data.looked_for(owner_data.load())
    assert (rows[0]["Requirement"], rows[0]["Not mentioned"]) == ("Kubernetes", 2) and rows[1]["In the notes"] == 1


def test_more_rows_than_one_page(db, monkeypatch):
    monkeypatch.setattr(owner_data, "PAGE", 2)
    for i in range(5):
        add_fact(db, f"Fact {i}.")
    assert len(owner_data.load().facts) == 5


def test_a_table_that_cannot_be_read_is_named_and_the_rest_comes(db):
    fill(db)
    db.fail = lambda role, table, op: table in ("match_requirements", "visitors")
    snap = owner_data.load()
    assert snap.missing == ["requirements", "visitors"] and len(snap.facts) == 6
    everything(snap)


def test_an_empty_database(db):
    snap = owner_data.load()
    assert snap.missing == []
    everything(snap)
    assert owner_data.growth(snap) == [] and owner_data.category_tree(snap) == []


# --- the page -------------------------------------------------------------------------------------------------
def page(monkeypatch, problem=""):
    import streamlit as st
    from streamlit.testing.v1 import AppTest
    st.cache_resource.clear()
    monkeypatch.setattr(owner_readonly, "guard", lambda address, host: problem)
    return AppTest.from_file("../owner_dashboard.py", default_timeout=30).run()


def test_the_page_shows_everything(db, monkeypatch):
    fill(db)
    db.seed("match_requirements", {"day": "2026-12-05", "requirement": "Docker", "status": "no_info"})
    at = page(monkeypatch)
    assert not at.exception and [t.label for t in at.tabs] == ["Overview", "Category map", "All facts", "Review", "Visitors"]
    numbers = {m.label: m.value for m in at.metric}
    assert numbers["Active facts"] == "4" and numbers["Public / owner only"] == "3 / 1" and numbers["Cards waiting"] == "1"
    assert "Feedback, 30 days / not done" in numbers and len(numbers) == 8
    at.text_input[0].set_value("18").run()
    assert "1 fact" in [c.value for c in at.caption]
    next(s for s in at.selectbox if s.label == "Facts in").set_value("Food").run()
    assert not at.exception


def test_an_empty_page_works(db, monkeypatch):
    assert not page(monkeypatch).exception


def test_refused_means_nothing_is_read(db, monkeypatch):
    fill(db)
    db.log.clear()
    at = page(monkeypatch, "Open it on this computer.")
    assert at.error[0].value == "Open it on this computer." and not at.metric and db.log == []
    assert database.supabase_admin is ADMIN


def test_database_down(db, monkeypatch):
    monkeypatch.setattr(database, "supabase_admin", None)
    at = page(monkeypatch)
    assert "can't be read" in at.error[0].value and not at.exception
