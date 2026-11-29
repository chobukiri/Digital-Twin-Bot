# live_chat.py
"""The visitor's side of the live chat view (sql/14). Discord-free; the site uses it.

    log_turn(session, question, answer)  - after an answer: the owner sees both in #twin-live.
    log_turn(session, question, None)    - while the owner has taken over: the visitor's message only.
    updates(session, after_id)           - the owner's replies and joined/left notes, and whether
                                           the owner has taken over (polled by the page).
Every call fails softly: the chat itself must keep working without the live view (before sql/14).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from database import supabase

logger = logging.getLogger(__name__)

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
