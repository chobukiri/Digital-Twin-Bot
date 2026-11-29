# visitor_questions.py
"""Questions the public site couldn't answer, on their way to the owner (PLAN.md step 8, M2.3).

    site:  submit()   - publishable key, INSERT only (sql/09). Can't read anything back.
    bot:   list_new() / mark() - service key; review_board turns new rows into #twin-review cards.

Visitor text is untrusted (M2.2): it is cleaned before it is stored and only ever shown inert.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

import untrusted
from database import supabase, supabase_admin

logger = logging.getLogger(__name__)

KINDS = ("no_info", "not_understood")  # the replies that mean "the site couldn't answer this"


def submit(question: str, kind: str) -> bool:
    """Store a visitor's unanswered question for the owner. True if it was stored.

    `returning="minimal"`: the public key may insert but not read, so it must not ask for the row back.
    """
    text = untrusted.clean(question)
    if supabase is None or not text or kind not in KINDS:
        return False
    try:
        supabase.table("visitor_questions").insert({"question": text, "kind": kind}, returning="minimal").execute()
        return True
    except Exception as exc:  # table missing until sql/09 is run, or the database is down
        logger.warning("Could not forward a visitor question: %s", type(exc).__name__)
        return False


def _admin():
    if supabase_admin is None:
        raise RuntimeError("Supabase admin client is not configured.")
    return supabase_admin


def list_new(limit: int = 25) -> list[dict[str, Any]]:
    """Questions the bot hasn't handled yet, oldest first."""
    return (
        _admin().table("visitor_questions").select("*").eq("status", "new")
        .order("id").limit(limit).execute().data or []
    )


def mark(row_id: int, status: str, proposal_id: int | None = None) -> None:
    """forwarded (a new card), merged (counted on an existing card) or skipped (nothing left after cleaning)."""
    _admin().table("visitor_questions").update({
        "status": status, "proposal_id": proposal_id, "handled_at": datetime.now(timezone.utc).isoformat(),
    }).eq("id", row_id).eq("status", "new").execute()
