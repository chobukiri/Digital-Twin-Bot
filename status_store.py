# status_store.py
"""Is the bot running? Two records, so it can be checked from anywhere and crashes are noticed.

1. Supabase `bot_status` (one row, sql/07): the bot writes its state and `last_seen` every few
   seconds. The `/bot` command (supabase/functions/power-switch) reads it, so it can answer
   "the PC is not on" even when the PC is off, and it sets `start_requested_at` to ask a running
   (but turned off) bot to turn on.
   It also stores which computer runs the bot (`host`, sql/27), so a second computer refuses to
   start while the first one was seen in the last minute (`running_elsewhere`; the move to the old
   laptop, PLAN.md "Later"). The local single-instance lock (launcher.py) only covers one computer.
2. A local file `.bot_running`: written while the bot runs and removed on every clean exit. If it
   is still there at the next start, the last run ended without warning (crash, power loss, the
   process was killed), and the bot says so.
"""
from __future__ import annotations

import json
import logging
import os
import socket
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from database import get_setting, supabase_admin

logger = logging.getLogger(__name__)

STATES = ("on", "sleep", "off", "quit")
MARKER = Path(__file__).resolve().parent / ".bot_running"
_warned = False
# Once the quit is recorded, no heartbeat may write "on" over it (audit B2). Writes are serialised,
# so a heartbeat that was already running finishes BEFORE mark_quit writes, never after it.
_write_lock = threading.Lock()
_quit_recorded = False


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write(row: dict[str, Any]) -> bool:
    """True if the row was written. Failures are logged once per outage, not every 15 seconds."""
    global _warned
    if supabase_admin is None:
        return False
    try:
        supabase_admin.table("bot_status").upsert({"id": 1, **row, "updated_at": _now()}).execute()
    except Exception as exc:
        if not _warned:  # e.g. sql/07 not run yet, or the database is unreachable
            logger.warning("Could not write bot_status (did you run sql/07_bot_status.sql?): %s", exc)
            _warned = True
        return False
    if _warned:
        logger.info("bot_status can be written again")
        _warned = False
    return True


# This computer's name in bot_status.host: BOT_HOST_NAME in .env (e.g. "bot laptop"), else Windows' name for it.
HOST = ((get_setting("BOT_HOST_NAME") or socket.gethostname() or "this computer").strip())[:60]
FRESH_SEC = 60  # a copy seen this recently is running (the heartbeat comes every 15 s)
HOST_RETRY_SEC = 300
_host_after = 0.0  # after a failed write with the host (sql/27 not run yet?): leave it out until then


def _write_beat(row: dict[str, Any]) -> bool:
    """A heartbeat write with this computer's name; without it if that fails (sql/27 not run yet)."""
    global _host_after
    if time.monotonic() >= _host_after:
        if _write({**row, "host": HOST}):
            return True
        _host_after = time.monotonic() + HOST_RETRY_SEC
    return _write(row)


def running_elsewhere() -> str | None:
    """The other computer's name if a bot copy there was seen in the last minute, else None.

    When it can't tell (no database, sql/27 not run, no name stored yet) it says None: the start goes
    ahead, as before this check existed."""
    if supabase_admin is None:
        return None
    try:
        rows = supabase_admin.table("bot_status").select("state,last_seen,host").eq("id", 1).execute().data
    except Exception as exc:
        logger.info("Could not check for a bot on another computer: %s", exc)
        return None
    row = rows[0] if rows else {}
    host, seen = (row.get("host") or "").strip(), row.get("last_seen")
    if row.get("state") == "quit" or not host or not seen or host.casefold() == HOST.casefold():
        return None
    try:
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(str(seen).replace("Z", "+00:00"))).total_seconds()
    except ValueError:
        return None
    return host if abs(age) <= FRESH_SEC else None


PRESENCE_RETRY_SEC = 60
_presence_after = 0.0  # after a failed write (the network, or sql/12 not run): leave the status out until then


def heartbeat(state: str, owner_presence: str | None = None) -> bool:
    """True if the database took it (also True while stopping, when nothing needs writing).

    `owner_presence` (online / idle / dnd / offline) is the owner's Discord status, shown on the site
    as online or away. After a failed write it is left out for a minute, then tried again: one network
    blip used to stop it until the next restart, so the site said "away" all along.
    """
    global _presence_after
    if state not in STATES:
        raise ValueError(f"Unknown state {state!r}.")
    with _write_lock:
        if _quit_recorded:
            return True  # the program is stopping: "quit" must stay
        row = {"state": state, "last_seen": _now()}
        if owner_presence and time.monotonic() >= _presence_after:
            if _write_beat({**row, "owner_presence": owner_presence, "owner_presence_at": _now()}):
                return True
            _presence_after = time.monotonic() + PRESENCE_RETRY_SEC
            logger.warning("Could not store the owner's Discord status; trying again in a minute.")
        return _write_beat(row)


def mark_quit(note: str) -> None:
    global _quit_recorded
    with _write_lock:
        _quit_recorded = True
        _write({"state": "quit", "last_seen": _now(), "note": note[:200]})


def take_start_request() -> bool:
    """True once for each `/bot start` press (clears the request so it is handled only once)."""
    if supabase_admin is None:
        return False
    try:
        rows = (
            supabase_admin.table("bot_status").update({"start_requested_at": None})
            .eq("id", 1).not_.is_("start_requested_at", "null").execute().data
        )
        return bool(rows)
    except Exception as exc:
        logger.debug("Could not check for a start request: %s", exc)
        return False


# --- local crash marker -----------------------------------------------------------------------
def read_marker() -> dict[str, Any] | None:
    """What the previous run left behind, if it did not exit cleanly."""
    try:
        return json.loads(MARKER.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except Exception:
        return {"last_seen": None}  # unreadable, but it exists: still an unclean exit


def write_marker(started: float, last_seen: float) -> None:
    try:
        MARKER.write_text(json.dumps({"pid": os.getpid(), "started": started, "last_seen": last_seen}),
                          encoding="utf-8")
    except OSError as exc:
        logger.warning("Could not write %s: %s", MARKER.name, exc)


def clear_marker() -> None:
    try:
        MARKER.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("Could not remove %s: %s", MARKER.name, exc)
