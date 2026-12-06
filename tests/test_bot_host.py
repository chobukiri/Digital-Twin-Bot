"""Never two copies of the bot on two computers (the move to the old laptop, PLAN.md "Later")."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import launcher
import status_store

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(status_store, "HOST", "MAIN-PC")
    monkeypatch.setattr(status_store, "_host_after", 0.0)
    monkeypatch.setattr(status_store, "_quit_recorded", False)


def _row(db, **values):
    db.seed("bot_status", {"id": 1, **values})


def _ago(seconds):
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat()


def test_a_heartbeat_says_which_computer(db):
    assert status_store.heartbeat("on")
    row = db.rows("bot_status")[0]
    assert row["host"] == "MAIN-PC" and row["state"] == "on"


def test_without_sql27_the_heartbeat_still_works(monkeypatch):
    calls = []

    def write(row):
        calls.append(dict(row))
        return "host" not in row  # the column is missing: a write with it fails

    monkeypatch.setattr(status_store, "_write", write)
    assert status_store.heartbeat("on") and status_store.heartbeat("on")
    assert ["host" in c for c in calls] == [True, False, False]  # tried once, then left out for a while


@pytest.mark.parametrize("values, expected", [
    ({"state": "on", "host": "BOT-LAPTOP", "last_seen": _ago(20)}, "BOT-LAPTOP"),
    ({"state": "off", "host": "BOT-LAPTOP", "last_seen": _ago(20)}, "BOT-LAPTOP"),  # turned off, still running
    ({"state": "on", "host": "main-pc", "last_seen": _ago(20)}, None),  # this computer: the local lock decides
    ({"state": "quit", "host": "BOT-LAPTOP", "last_seen": _ago(5)}, None),
    ({"state": "on", "host": "BOT-LAPTOP", "last_seen": _ago(120)}, None),  # switched off without quitting
    ({"state": "on", "host": None, "last_seen": _ago(5)}, None),  # sql/27 just run, no name yet
    ({"state": "on", "host": "BOT-LAPTOP", "last_seen": None}, None),
])
def test_running_elsewhere(db, values, expected):
    _row(db, **values)
    assert status_store.running_elsewhere() == expected


def test_no_database_answer_lets_it_start(db):
    _row(db, state="on", host="BOT-LAPTOP", last_seen=_ago(5))
    db.fail = lambda role, table, op: table == "bot_status"
    assert status_store.running_elsewhere() is None


def test_the_bot_refuses_to_start_beside_another_computer(db, monkeypatch, capsys):
    _row(db, state="on", host="BOT-LAPTOP", last_seen=_ago(10))
    monkeypatch.setattr(sys, "argv", ["main_bot.py", "--foreground"])
    monkeypatch.setattr(launcher, "setup_logging", lambda: None)
    monkeypatch.setattr(launcher, "acquire_single_instance_lock", lambda: object())
    monkeypatch.setattr(launcher.state.client, "run", lambda *a, **k: pytest.fail("must not start"))
    with pytest.raises(SystemExit) as stop:
        launcher.main()
    assert stop.value.code == 1
    err = capsys.readouterr().err
    assert "already running on another computer (BOT-LAPTOP)" in err and "Quit completely" in err


def test_sql27_only_adds_the_column():
    sql = (ROOT / "sql" / "27_bot_host.sql").read_text(encoding="utf-8").lower()
    assert "add column if not exists host text" in sql and "policy" not in sql.replace("no policies", "")


def test_update_bot_only_pulls_and_never_pushes():
    bat = (ROOT / "update_bot.bat").read_bytes()
    assert b"\r\n" in bat and b"\n" not in bat.replace(b"\r\n", b"")  # Windows line endings
    text = bat.decode("ascii").lower()
    assert "git pull --ff-only" in text and "git push" not in text and "git commit" not in text
    assert text.index("git diff --quiet") < text.index("git pull")  # local changes stop it first
    assert "python main_bot.py" in text and "restart" in text
