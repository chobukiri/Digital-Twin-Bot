# live_chat.py
"""The visitor's side of the live chat view (sql/14). Discord-free; the site uses it.

    log_turn(session, question, answer)  - after an answer: the owner sees both in #twin-live.
    log_turn(session, question, None)    - while the owner has taken over: the visitor's message only.
    updates(session, after_id)           - the owner's replies and joined/left notes, and whether
                                           the owner has taken over (polled by the page).
    call_gui(session)                    - the "Chat with Gui" button (sql/19).
    call_status(session)                 - that request's state after a reload (sql/20).
Every call fails softly: the chat itself must keep working without the live view (before sql/14).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from database import supabase

logger = logging.getLogger(__name__)

CALL_WAIT_SEC = 10 * 60  # the database allows one request per visitor per 10 minutes (sql/19)
CALL_DECLINED_TEXT = "Gui can't chat right now. The assistant is still here to help."  # same words as sql/19
CALL_WAITING_TEXT = "You asked to chat with Gui. Waiting for an answer…"                 # same words as sql/19
CALL_LINES = (CALL_WAITING_TEXT, CALL_DECLINED_TEXT)  # shown by the request's own status line, not in the chat
CALLS_PER_DAY = 5


@dataclass
class CallStatus:
    """This visitor's "Chat with Gui" request today (sql/20). Read once per page load."""
    state: str | None = None   # None | pending | accepted | declined
    wait_seconds: int = 0      # until they may ask again
    calls_left: int = CALLS_PER_DAY
    taken_over: bool = False
    last_line_id: int = 0      # newest note or reply already sent to this visitor


def call_status(session_id: str) -> CallStatus | None:
    """None if it can't be read (sql/20 not run, database down): the page then starts fresh."""
    if supabase is None:
        return None
    try:
        data = supabase.rpc("call_status", {"p_session": session_id}).execute().data
        row = data[0] if isinstance(data, list) and data else data
        if not isinstance(row, dict):
            return None
        return CallStatus(row.get("call_state"), int(row.get("wait_seconds") or 0),
                          int(row.get("calls_left") if row.get("calls_left") is not None else CALLS_PER_DAY),
                          bool(row.get("taken_over")), int(row.get("last_line_id") or 0))
    except Exception as exc:
        logger.warning("Chat with Gui status unavailable: %s", type(exc).__name__)
        return None


def call_gui(session_id: str) -> str:
    """The "Chat with Gui" button (sql/19): sent | pending | wait | limit | chatting | offline | unavailable."""
    if supabase is None:
        return "unavailable"
    try:
        data = supabase.rpc("call_gui", {"p_session": session_id}).execute().data
        result = data[0] if isinstance(data, list) and data else data
        return result if result in ("sent", "pending", "wait", "limit", "chatting", "offline") else "unavailable"
    except Exception as exc:
        logger.warning("Chat with Gui failed: %s", type(exc).__name__)
        return "unavailable"


TAKEN_OVER_NOTE = "_Gui is answering you personally now; the reply will appear here._"


@dataclass
class Updates:
    lines: list[dict[str, Any]] = field(default_factory=list)  # {"id", "role": owner|system, "text"}
    taken_over: bool = False


def log_turn(session_id: str, question: str, answer: str | None) -> bool:
    if supabase is None or not question:
        return False
    try:
        data = supabase.rpc("chat_reply", {"p_session": session_id, "p_question": question,
                                           "p_answer": answer}).execute().data
        return bool(data[0] if isinstance(data, list) else data)
    except Exception as exc:
        logger.warning("Live chat log failed: %s", type(exc).__name__)
        return False


def updates(session_id: str, after_id: int = 0) -> Updates | None:
    """None if they can't be read (sql/14 not run, database down)."""
    if supabase is None:
        return None
    try:
        rows = supabase.rpc("chat_updates", {"p_session": session_id, "p_after": after_id}).execute().data or []
    except Exception as exc:
        logger.warning("Live chat updates failed: %s", type(exc).__name__)
        return None
    taken = bool(rows[0].get("taken_over")) if rows else False
    lines = [{"id": int(r["id"]), "role": r["role"], "text": r["text"]} for r in rows if r.get("id")]
    return Updates(lines, taken)
