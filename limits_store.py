# limits_store.py
"""Chat usage limits for the public site (PLAN.md step 10, M2.4). Discord-free.

    site:  use_message(session)  - publishable key, the sql/11 function only. Counts one message
                                   atomically and says whether it may be answered.
    bot:   requests, decisions   - service key. The owner's "allow more?" answers.

No reply means the visitor stays blocked (default no). The monthly budget can't be exceeded, even
by an approval: the function checks it first.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any

from database import supabase, supabase_admin

logger = logging.getLogger(__name__)

MALAYSIA = timezone(timedelta(hours=8))  # no daylight saving; the SQL uses Asia/Kuala_Lumpur too
PLUS_SESSION = 10
PLUS_GLOBAL = 50
DECISIONS = ("plus10", "today", "plus50", "denied")


def today() -> date:
    return datetime.now(MALAYSIA).date()


@dataclass
class Usage:
    status: str   # ok | session_limit | global_limit | monthly_budget | unavailable
    request: str  # none | pending | denied
    used: int = 0
    allowed: int = 0

    @property
    def ok(self) -> bool:
        return self.status == "ok"


def use_message(session_id: str) -> Usage:
    """Count one visitor message. Fails CLOSED: if the limits can't be checked, don't answer."""
    if supabase is None:
        return Usage("unavailable", "none")
    try:
        rows = supabase.rpc("use_chat_message", {"p_session": session_id}).execute().data or []
        row = rows[0] if isinstance(rows, list) else rows
        return Usage(str(row["status"]), str(row["request"]), int(row["used"]), int(row["allowed"]))
    except Exception as exc:  # sql/11 not run, database down, bad session id
        logger.warning("Chat limit check failed (%s); not answering.", type(exc).__name__)
        return Usage("unavailable", "none")


GITHUB_HINT = "Meanwhile, you can see Gui's work at https://github.com/chobukiri."


def visitor_text(usage: Usage) -> str:
    """What the visitor sees instead of an answer (PLAN.md step 10 wording)."""
    asked = usage.request == "pending"
    if usage.status == "session_limit":
        if asked:
            return "You've reached the chat limit. A request for more has been sent to the owner."
        return "You've reached today's chat limit. Please come back tomorrow. " + GITHUB_HINT
    if usage.status == "global_limit":
        if asked:
            return ("The chat has had a lot of visitors today and reached its daily limit. A request for "
                    "more has been sent to the owner; please try again a little later.")
        return "The chat has reached its daily limit. Please come back tomorrow. " + GITHUB_HINT
    if usage.status == "monthly_budget":
        return "The chat has reached its limit for this month. " + GITHUB_HINT
    return "The chat is unavailable right now. Please try again later. " + GITHUB_HINT


# ---------------------------------------------------------------------------
# Bot side (service key)
# ---------------------------------------------------------------------------
def _admin():
    if supabase_admin is None:
        raise RuntimeError("Supabase admin client is not configured.")
    return supabase_admin


def settings() -> dict[str, Any]:
    rows = _admin().table("chat_limit_settings").select("*").eq("id", 1).execute().data
    return rows[0] if rows else {"per_session_daily": 20, "global_daily": 200, "monthly_budget": 3000}


def month_used(day: date | None = None) -> int:
    day = day or today()
    rows = (_admin().table("chat_usage_daily").select("used")
            .gte("day", day.replace(day=1).isoformat()).lte("day", day.isoformat()).execute().data or [])
    return sum(int(r["used"]) for r in rows)


def new_requests(limit: int = 25) -> list[dict[str, Any]]:
    """Pending requests that have no card yet."""
    return (_admin().table("limit_requests").select("*").eq("status", "pending")
            .is_("review_message_id", "null").order("id").limit(limit).execute().data or [])


def get_request(request_id: int) -> dict[str, Any] | None:
    rows = _admin().table("limit_requests").select("*").eq("id", request_id).limit(1).execute().data
    return rows[0] if rows else None


def set_card(request_id: int, message_id: int) -> None:
    _admin().table("limit_requests").update({"review_message_id": str(message_id)}).eq("id", request_id).execute()


def _claim(request_id: int, status: str) -> dict[str, Any] | None:
    """Atomically move a PENDING request to `status` (a double click does nothing the second time)."""
    rows = (_admin().table("limit_requests")
            .update({"status": status, "decided_at": datetime.now(timezone.utc).isoformat()})
            .eq("id", request_id).eq("status", "pending").execute().data)
    return rows[0] if rows else None


def decide(request_id: int, decision: str) -> tuple[bool, str]:
    """Record the owner's answer and grant it. Returns (ok, message for the card)."""
    if decision not in DECISIONS:
        return False, "Unknown choice."
    row = get_request(request_id)
    if row is None:
        return False, "That request no longer exists."
    if decision == "plus50" and row["kind"] != "global" or decision in ("plus10", "today") and row["kind"] != "session":
        return False, "That choice doesn't fit this request."
    if row["day"] != today().isoformat() and decision != "denied":
        _claim(request_id, "expired")
        return False, "⌛ That day is over, so this request expired. The limit has reset."
    claimed = _claim(request_id, decision)
    if claimed is None:
        return False, f"This request was already handled ({row['status']})."
    db = _admin()
    try:
        if decision in ("plus10", "today"):
            usage = (db.table("chat_usage").select("extra").eq("session_id", row["session_id"])
                     .eq("day", row["day"]).limit(1).execute().data or [{"extra": 0}])[0]
            change = {"extra": int(usage["extra"]) + PLUS_SESSION} if decision == "plus10" else {"unlimited": True}
            db.table("chat_usage").update(change).eq("session_id", row["session_id"]).eq("day", row["day"]).execute()
        elif decision == "plus50":
            daily = (db.table("chat_usage_daily").select("extra").eq("day", row["day"]).limit(1)
                     .execute().data or [{"extra": 0}])[0]
            db.table("chat_usage_daily").update({"extra": int(daily["extra"]) + PLUS_GLOBAL}).eq("day", row["day"]).execute()
    except Exception:
        db.table("limit_requests").update({"status": "pending", "decided_at": None}).eq("id", request_id).execute()
        raise
    return True, {
        "plus10": f"✅ Allowed this visitor {PLUS_SESSION} more messages today.",
        "today": "✅ Allowed this visitor to chat as much as they like today (the daily and monthly caps still apply).",
        "plus50": f"✅ Allowed {PLUS_GLOBAL} more messages today for all visitors (the monthly budget still applies).",
        "denied": "🚫 Not allowed. The visitor stays blocked until tomorrow.",
    }[decision]


def expire_old() -> list[dict[str, Any]]:
    """Requests from earlier days that nobody answered: expired (the visitor stayed blocked)."""
    rows = (_admin().table("limit_requests").select("*").eq("status", "pending")
            .lt("day", today().isoformat()).limit(50).execute().data or [])
    return [r for r in rows if _claim(r["id"], "expired")]
