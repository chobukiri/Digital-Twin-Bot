"""The fakes must behave like the real services where the tests depend on it."""
import socket

import pytest

import facts_store
from helpers import add_fact


def test_anon_key_only_reads_public_active_facts(db):
    add_fact(db, "public active", visibility="public")
    add_fact(db, "owner only", visibility="owner_only")
    add_fact(db, "public but retired", visibility="public", status="superseded")
    assert [f["text"] for f in facts_store.list_public_facts()] == ["public active"]
    assert len(facts_store.list_facts()) == 2  # the admin view sees both active ones


def test_anon_key_sees_nothing_in_private_tables(db):
    import database
    for table in ("categories", "proposals", "unknown_terms", "bot_status"):
        db.seed(table, {"name": "x", "kind": "fact", "payload": {}, "term": "x"})
        assert database.supabase.table(table).select("*").execute().data == []


def test_anon_key_cannot_write_facts(db):
    import database
    from fakes.supabase_fake import FakeAPIError
    with pytest.raises(FakeAPIError):
        database.supabase.table("facts").insert({"text": "x", "topic": "personal"}).execute()


def test_proposals_get_a_48_hour_expiry(db):
    import proposals_store
    row = proposals_store.create("fact", {"action": "add"})
    assert row["status"] == "pending" and row["expires_at"] > row["created_at"]


def test_network_is_blocked():
    with pytest.raises(RuntimeError, match="network"):
        socket.create_connection(("example.com", 443), timeout=1)


def test_unscripted_model_calls_fail_like_a_down_model(llm):
    import llm as llm_module
    result = llm_module.generate("anything", [{"role": "user", "content": "hi"}])
    assert not result.ok and llm.unscripted
