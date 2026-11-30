# visitor_intro.py
"""The optional "Introduce yourself" form on the site (sql/22). Discord-free.

A visitor may type a name and company; the owner sees them on their card and thread. Unverified,
never put into a prompt, and readable only with the visitor's own random browser id. The database
accepts them only after the visitor has sent a message that day, so nobody can fill the table.
Both calls fail softly: the chat must work without them (before sql/22).
"""
from __future__ import annotations

import logging

import untrusted
from database import supabase

logger = logging.getLogger(__name__)

MAX_CHARS = 60


def me(session_id: str) -> tuple[str, str]:
    """(name, company) this browser typed before, or empty strings."""
    if supabase is None:
        return "", ""
    try:
        rows = supabase.rpc("visitor_me", {"p_session": session_id}).execute().data or []
        row = rows[0] if isinstance(rows, list) and rows else {}
        return row.get("name") or "", row.get("company") or ""
    except Exception as exc:
        logger.warning("Visitor details unavailable: %s", type(exc).__name__)
        return "", ""


def save(session_id: str, name: str, company: str) -> str:
    """saved | no_chat (no message sent yet today) | limit | unavailable. Empty fields clear them."""
    if supabase is None:
        return "unavailable"
    try:
        data = supabase.rpc("visitor_introduce", {
            "p_session": session_id, "p_name": untrusted.clean(name, MAX_CHARS),
            "p_company": untrusted.clean(company, MAX_CHARS)}).execute().data
        result = data[0] if isinstance(data, list) and data else data
        return result if result in ("saved", "no_chat", "limit") else "unavailable"
    except Exception as exc:
        logger.warning("Visitor details not saved: %s", type(exc).__name__)
        return "unavailable"
