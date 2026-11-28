# facts_store.py
"""Read/write access to the `facts` table (PLAN.md).

Two entry points on purpose:
  * list_facts()        - owner view, uses the admin client, can see everything.
  * list_public_facts() - public view, uses the publishable client; only
                          visibility='public' AND status='active' rows can come back
                          (enforced by the query AND by row-level security).
Anything that answers a public visitor must use list_public_facts().
"""
import logging
from typing import Any

from database import supabase, supabase_admin

logger = logging.getLogger(__name__)

_listeners: list = []


def add_listener(fn) -> None:
    """Call fn() after a fact is added (used to refresh cached vocabulary)."""
    _listeners.append(fn)


def _changed() -> None:
    for fn in list(_listeners):
        try:
            fn()
        except Exception:
            logger.exception("facts listener failed")

TOPICS = ("projects", "experience", "education", "skills", "availability", "contact", "personal")
VISIBILITIES = ("owner_only", "public")
STATUSES = ("active", "pending", "superseded", "rejected")
SOURCES = ("owner", "visitor", "interviewer")

MAX_FACT_LENGTH = 1000


def clean_text(text: str) -> str:
    return " ".join((text or "").split()).strip()


def add_fact(
    text: str,
    topic: str,
    visibility: str = "owner_only",
    source: str = "owner",
    status: str = "active",
    supersedes_id: int | None = None,
) -> dict[str, Any]:
    """Insert one fact (admin client). Defaults to the safe choice: owner_only."""
    cleaned = clean_text(text)
    if not cleaned:
        raise ValueError("Fact text is empty.")
    if len(cleaned) > MAX_FACT_LENGTH:
        raise ValueError(f"Fact is too long ({len(cleaned)} > {MAX_FACT_LENGTH} characters).")
    if topic not in TOPICS:
        raise ValueError(f"Unknown topic {topic!r}. Use one of: {', '.join(TOPICS)}.")
    if visibility not in VISIBILITIES:
        raise ValueError(f"Unknown visibility {visibility!r}.")
    if status not in STATUSES:
        raise ValueError(f"Unknown status {status!r}.")
    if source not in SOURCES:
        raise ValueError(f"Unknown source {source!r}.")
    if supabase_admin is None:
        raise RuntimeError("Supabase admin client is not configured.")

    row: dict[str, Any] = {
        "text": cleaned,
        "topic": topic,
        "visibility": visibility,
        "status": status,
        "source": source,
    }
    if supersedes_id is not None:
        row["supersedes_id"] = supersedes_id
    result = supabase_admin.table("facts").insert(row).execute()
    _changed()
    return result.data[0]


def get_fact(fact_id: int) -> dict[str, Any] | None:
    """One fact by id, whatever its status (admin client)."""
    if supabase_admin is None:
        return None
    rows = supabase_admin.table("facts").select("*").eq("id", fact_id).limit(1).execute().data
    return rows[0] if rows else None


def set_status(fact_id: int, new_status: str, expected: str = "active") -> bool:
    """Move a fact from `expected` to `new_status`. False if it was not in `expected` any more.

    Rows are never physically deleted (PLAN.md B.5): deleting sets 'rejected',
    updating sets the old row to 'superseded'.
    """
    if new_status not in STATUSES:
        raise ValueError(f"Unknown status {new_status!r}.")
    if supabase_admin is None:
        raise RuntimeError("Supabase admin client is not configured.")
    rows = (
        supabase_admin.table("facts").update({"status": new_status})
        .eq("id", fact_id).eq("status", expected).execute().data
    )
    if rows:
        _changed()
    return bool(rows)


def set_visibility(fact_id: int, visibility: str) -> bool:
    """Change who can see an ACTIVE fact. False if the fact is not active."""
    if visibility not in VISIBILITIES:
        raise ValueError(f"Unknown visibility {visibility!r}.")
    if supabase_admin is None:
        raise RuntimeError("Supabase admin client is not configured.")
    rows = (
        supabase_admin.table("facts").update({"visibility": visibility})
        .eq("id", fact_id).eq("status", "active").execute().data
    )
    if rows:
        _changed()
    return bool(rows)


def list_facts(
    status: str = "active",
    visibility: str | None = None,
    topic: str | None = None,
) -> list[dict[str, Any]]:
    """Owner view (admin client). Pass visibility to narrow to one tier."""
    if supabase_admin is None:
        return []
    query = supabase_admin.table("facts").select("*").eq("status", status)
    if visibility:
        query = query.eq("visibility", visibility)
    if topic:
        query = query.eq("topic", topic)
    return query.order("id").execute().data or []


def list_public_facts(topic: str | None = None) -> list[dict[str, Any]]:
    """Public view (publishable client). Never returns owner_only or non-active rows."""
    if supabase is None:
        return []

    def run(columns: str) -> list[dict[str, Any]]:
        query = (
            supabase.table("facts").select(columns)
            .eq("visibility", "public").eq("status", "active")
        )
        if topic:
            query = query.eq("topic", topic)
        return query.order("id").execute().data or []

    try:
        return run("id, text, topic, created_at, category_id")
    except Exception:
        # category_id doesn't exist until sql/06 has been run; the public view must keep working.
        return run("id, text, topic, created_at")
