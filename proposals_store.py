# proposals_store.py
"""Changes waiting for the owner's button press (PLAN.md design choice 2).

Stored in the database so a bot restart doesn't lose them. They expire after
48 hours (set by the table default in sql/03).
"""
from __future__ import annotations

import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Iterator

from database import supabase_admin

KINDS = ("alias", "fact", "answer")

# Payload edits are read-modify-write (read the payload, change one key, write it all back). Two
# at once lose one of them: a button pressed right after a card was posted could be overwritten by
# set_message, so the card showed the new text and saving used the old one (audit B4). Every such
# edit holds this proposal's lock. One lock per process is enough: only one copy of the bot runs.
_locks: dict[int, threading.RLock] = {}
_locks_guard = threading.Lock()


@contextmanager
def editing(proposal_id: int) -> Iterator[None]:
    """Hold while reading AND writing a proposal's payload."""
    with _locks_guard:
        lock = _locks.setdefault(int(proposal_id), threading.RLock())
    with lock:
        yield


def _client():
    if supabase_admin is None:
        raise RuntimeError("Supabase admin client is not configured.")
    return supabase_admin


def create(kind: str, payload: dict[str, Any], days: int | None = None) -> dict[str, Any]:
    """A new open card. It expires after 48 hours, or after `days`."""
    if kind not in KINDS:
        raise ValueError(f"Unknown proposal kind {kind!r}.")
    row: dict[str, Any] = {"kind": kind, "payload": payload}
    if days is not None:
        row["expires_at"] = (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()
    return _client().table("proposals").insert(row).execute().data[0]


def get(proposal_id: int) -> dict[str, Any] | None:
    rows = _client().table("proposals").select("*").eq("id", proposal_id).limit(1).execute().data
    return rows[0] if rows else None


def is_expired(row: dict[str, Any]) -> bool:
    expires = datetime.fromisoformat(str(row["expires_at"]).replace("Z", "+00:00"))
    return datetime.now(timezone.utc) >= expires


def claim(proposal_id: int, new_status: str) -> dict[str, Any] | None:
    """Atomically move a PENDING proposal to new_status.

    Returns the updated row, or None if it was not pending any more (already
    handled, e.g. a double click). This prevents applying a change twice.
    """
    rows = (
        _client().table("proposals")
        .update({"status": new_status, "resolved_at": datetime.now(timezone.utc).isoformat()})
        .eq("id", proposal_id).eq("status", "pending").execute().data
    )
    return rows[0] if rows else None


def reopen(proposal_id: int) -> None:
    """Undo a claim when applying the change failed, so the owner can retry."""
    _client().table("proposals").update({"status": "pending", "resolved_at": None}).eq(
        "id", proposal_id
    ).execute()


def set_message(proposal_id: int, channel_id: int, message_id: int) -> None:
    """Remember which Discord message shows this proposal, so it can be updated or auto-ignored."""
    with editing(proposal_id):
        row = get(proposal_id)
        if row is None:
            return
        payload = dict(row["payload"])
        payload["channel_id"] = str(channel_id)
        payload["message_id"] = str(message_id)
        _client().table("proposals").update({"payload": payload}).eq("id", proposal_id).execute()


def update_payload(proposal_id: int, payload: dict[str, Any]) -> dict[str, Any] | None:
    """Replace a PENDING proposal's payload (Edit text, topic change). None if not pending."""
    rows = (
        _client().table("proposals").update({"payload": payload})
        .eq("id", proposal_id).eq("status", "pending").execute().data
    )
    return rows[0] if rows else None


def extend(proposal_id: int, payload: dict[str, Any]) -> dict[str, Any] | None:
    """Replace a PENDING proposal's payload and restart its 48 hours (a forwarded question asked again)."""
    rows = (
        _client().table("proposals")
        .update({"payload": payload, "expires_at": (datetime.now(timezone.utc) + timedelta(hours=48)).isoformat()})
        .eq("id", proposal_id).eq("status", "pending").execute().data
    )
    return rows[0] if rows else None


def list_pending(limit: int = 50) -> list[dict[str, Any]]:
    """Open proposals that have not expired yet, oldest first."""
    now = datetime.now(timezone.utc).isoformat()
    return (
        _client().table("proposals").select("*").eq("status", "pending")
        .gt("expires_at", now).order("id").limit(limit).execute().data or []
    )


def list_due() -> list[dict[str, Any]]:
    """Pending proposals whose 48 hours have passed."""
    now = datetime.now(timezone.utc).isoformat()
    return (
        _client().table("proposals").select("*").eq("status", "pending")
        .lte("expires_at", now).limit(50).execute().data or []
    )
