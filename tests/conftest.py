"""Test setup: no network, no real database, no real model, no .env.

1. A fake `database` module is installed BEFORE any project module is imported. The real one
   loads .env and creates live Supabase clients at import time, which tests must never do.
2. Both Supabase clients are fakes sharing one in-memory FakeDB; the `db` fixture gives every
   test a fresh one. The "anon" client applies the same row-level security as sql/.
3. `llm.generate` is replaced by a ScriptedLLM for every test (fixture `llm`).
4. Any connection to a host other than this computer fails the test.
"""
from __future__ import annotations

import asyncio
import socket
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TESTS = Path(__file__).resolve().parent
for p in (str(ROOT), str(TESTS)):
    if p not in sys.path:
        sys.path.insert(0, p)

from fakes.supabase_fake import FakeClient, FakeDB  # noqa: E402
from helpers import CONSOLE_ID, OWNER_ID, REVIEW_ID  # noqa: E402

DEFAULT_SETTINGS = {
    "DISCORD_BOT_TOKEN": "test-token",
    "OWNER_DISCORD_ID": str(OWNER_ID),
    "TWIN_CONSOLE_CHANNEL_ID": str(CONSOLE_ID),
    "TWIN_REVIEW_CHANNEL_ID": str(REVIEW_ID),
    "GEMINI_API_KEY": "test-key",
    "LLM_PROVIDER": "gemini",
    "GITHUB_USERNAME": "test-user",
}
SETTINGS: dict[str, str] = dict(DEFAULT_SETTINGS)

_DB = FakeDB()
ADMIN = FakeClient(_DB, "service")
ANON = FakeClient(_DB, "anon")


def _install_fake_database() -> None:
    fake = types.ModuleType("database")
    fake.__file__ = str(ROOT / "database.py")
    fake.ENV_PATH = ROOT / ".env"

    def get_setting(name: str) -> str | None:
        value = SETTINGS.get(name)
        return value.strip() if value and value.strip() else None

    fake.get_setting = get_setting
    fake.supabase = ANON
    fake.supabase_admin = ADMIN
    sys.modules["database"] = fake


_install_fake_database()


# --- no network ---------------------------------------------------------------------------------
_LOCAL = {"127.0.0.1", "::1", "localhost"}
_real_connect = socket.socket.connect
_real_getaddrinfo = socket.getaddrinfo


def _guarded_connect(self, address):
    host = address[0] if isinstance(address, tuple) else address
    if host not in _LOCAL:
        raise RuntimeError(f"Tests must not use the network (tried to connect to {host!r}).")
    return _real_connect(self, address)


def _guarded_getaddrinfo(host, *args, **kwargs):
    if host not in _LOCAL and host is not None:
        raise RuntimeError(f"Tests must not use the network (tried to look up {host!r}).")
    return _real_getaddrinfo(host, *args, **kwargs)


socket.socket.connect = _guarded_connect
socket.getaddrinfo = _guarded_getaddrinfo


# --- fixtures -----------------------------------------------------------------------------------
@pytest.fixture(autouse=True)
def db() -> FakeDB:
    """A fresh, empty database for every test (shared by the service and anon clients)."""
    fresh = FakeDB()
    ADMIN.db = ANON.db = fresh
    import vocab
    vocab.invalidate_caches()
    yield fresh
    vocab.invalidate_caches()


@pytest.fixture(autouse=True)
def _reset_module_state(monkeypatch):
    """Module-level flags that would otherwise leak from one test into the next."""
    import status_store
    monkeypatch.setattr(status_store, "_quit_recorded", False)
    monkeypatch.setattr(status_store, "_warned", False)


@pytest.fixture(autouse=True)
def settings():
    """The settings get_setting() returns. Tests may change them; they are reset afterwards."""
    yield SETTINGS
    SETTINGS.clear()
    SETTINGS.update(DEFAULT_SETTINGS)


@pytest.fixture(autouse=True)
def llm(monkeypatch):
    from fakes.llm_fake import ScriptedLLM
    import llm as llm_module
    scripted = ScriptedLLM()
    monkeypatch.setattr(llm_module, "generate", scripted)
    return scripted


@pytest.fixture
def bot(monkeypatch, tmp_path):
    """main_bot with a fake Discord client, fresh state, and the crash marker in a temp folder."""
    import main_bot
    import review_board
    import status_store
    from fakes.discord_fake import FakeChannel, FakeClient as FakeDiscord

    console, review = FakeChannel(CONSOLE_ID), FakeChannel(REVIEW_ID)
    monkeypatch.setattr(main_bot, "client", FakeDiscord(console, review))
    monkeypatch.setattr(main_bot, "_mode", "on")
    monkeypatch.setattr(main_bot, "_interview", None)
    monkeypatch.setattr(main_bot, "_stopping", False)
    monkeypatch.setattr(main_bot, "_restart_requested", False)
    for name, value in (("_db_failures", 0), ("_db_down_since", None), ("_db_notified", False)):
        monkeypatch.setattr(main_bot, name, value)  # database-health notices (B8)
    monkeypatch.setattr(main_bot, "_chat_lock", asyncio.Lock())
    monkeypatch.setattr(review_board, "_lock", asyncio.Lock())
    monkeypatch.setattr(status_store, "MARKER", tmp_path / ".bot_running")
    main_bot._chat_history.clear()
    main_bot.console, main_bot.review = console, review  # handy references for tests
    yield main_bot
    main_bot._chat_history.clear()
