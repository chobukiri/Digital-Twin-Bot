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


CONSOLE_MODULES = ("console_power", "console_chat", "console_interview", "console_cards",
                   "console_review", "console_menu", "console_commands", "launcher")


@pytest.fixture
def bot(monkeypatch, tmp_path):
    """The bot with a fake Discord client, fresh state, and the crash marker in a temp folder.

    bot.on_message / bot.on_interaction are the real event handlers; bot.state is console_state;
    bot.console_power, bot.console_chat, ... are the modules; bot.console / bot.review are channels.
    """
    import importlib
    from types import SimpleNamespace

    import console_state as state
    import main_bot
    import review_board
    import status_store
    from fakes.discord_fake import FakeChannel, FakeClient as FakeDiscord

    console, review = FakeChannel(CONSOLE_ID), FakeChannel(REVIEW_ID)
    fake = FakeDiscord(console, review)
    fresh = {"client": fake, "mode": "on", "interview": None, "stopping": False, "restart_requested": False,
             "db_failures": 0, "db_down_since": None, "db_notified": False,  # database-health notices (B8)
             "chat_lock": asyncio.Lock(), "chat_history": [], "chat_last_used": 0.0,
             "confirming": set(), "card_text": {}}
    for name, value in fresh.items():
        monkeypatch.setattr(state, name, value)
    monkeypatch.setattr(review_board, "_lock", asyncio.Lock())
    monkeypatch.setattr(status_store, "MARKER", tmp_path / ".bot_running")
    yield SimpleNamespace(
        on_message=main_bot.on_message, on_interaction=main_bot.on_interaction,
        console=console, review=review, client=fake, state=state,
        **{name: importlib.import_module(name) for name in CONSOLE_MODULES},
    )
