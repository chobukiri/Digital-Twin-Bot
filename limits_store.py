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
    allowed: int | None = 0  # None = unlimited today (the owner said "Unlimited today")
    owner_online: bool = False
    mode: str = "normal"     # the site's mode (sql/15): normal | low | off

    @property
    def ok(self) -> bool:
        return self.status == "ok"

    @property
    def left(self) -> int | None:
        """Messages left today for this visitor (None = unlimited)."""
        return None if self.allowed is None else max(0, self.allowed - self.used)


def _usage(row: dict[str, Any]) -> Usage:
    allowed = row.get("allowed")
    return Usage(str(row["status"]), str(row.get("request") or "none"), int(row.get("used") or 0),
                 None if allowed is None else int(allowed), bool(row.get("owner_online")),
                 str(row.get("mode") or "normal"))


def _one(data: Any) -> dict[str, Any]:
    return data[0] if isinstance(data, list) else data


def use_message(session_id: str, question: str = "") -> Usage:
    """Count one visitor message. Fails CLOSED: if the limits can't be checked, don't answer.

    `question` (already cleaned, M2.2) is kept as one of the visitor's last 5 questions, which the
    owner's live card in #twin-review shows (sql/12). Before sql/12 it is simply not sent.
    """
    if supabase is None:
        return Usage("unavailable", "none")
    try:
        try:
            data = supabase.rpc("use_chat_message", {"p_session": session_id, "p_question": question}).execute().data
        except Exception as exc:
            if "p_question" not in str(exc) and "use_chat_message" not in str(exc):
                raise
            data = supabase.rpc("use_chat_message", {"p_session": session_id}).execute().data  # sql/11 only
        return _usage(_one(data))
    except Exception as exc:  # sql/11 not run, database down, bad session id
        logger.warning("Chat limit check failed (%s); not answering.", type(exc).__name__)
        return Usage("unavailable", "none")


def status(session_id: str) -> Usage | None:
    """'N left' for the site, without counting (sql/12). None if it can't be read."""
    if supabase is None:
        return None
    try:
        return _usage(_one(supabase.rpc("chat_status", {"p_session": session_id}).execute().data))
    except Exception as exc:
        logger.warning("Chat status unavailable: %s", type(exc).__name__)
        return None


def request_more(session_id: str) -> str:
    """The visitor's "Request more" button: pending | denied | none | unavailable."""
    if supabase is None:
        return "unavailable"
    try:
        data = supabase.rpc("request_more", {"p_session": session_id}).execute().data
        return str(_one(data) if not isinstance(data, str) else data)
    except Exception as exc:
        logger.warning("Request for more messages failed: %s", type(exc).__name__)
        return "unavailable"


def desk_on_supabase() -> bool:
    """True once the visitor desk (sql/12 + the edge function) is set up: then Supabase posts the
    cards, and the PC bot must not post its own."""
    try:
        rows = _admin().table("desk_config").select("function_url, channel_id").eq("id", 1).execute().data
    except Exception:
        return False
    return bool(rows and rows[0].get("function_url") and rows[0].get("channel_id"))


def set_setting(name: str, value: int) -> dict[str, Any]:
    """Change one default limit (!limits). Raises ValueError for a bad name or number."""
    if name not in SETTING_NAMES.values():
        raise ValueError("Unknown limit.")
    low, high = {"max_open_requests": (0, 1_000_000), "idle_minutes": (2, 240),
                 "background_daily": (0, 1000)}.get(name, (1, 1_000_000))
    if not low <= value <= high:
        raise ValueError(f"Use a whole number from {low} to {high:,}.")
    rows = _admin().table("chat_limit_settings").update({name: value}).eq("id", 1).execute().data
    if not rows:
        raise ValueError("The limits table is missing: run sql/11 first.")
    return rows[0]


# !limits names -> columns
SETTING_NAMES = {"visitor": "per_session_daily", "daily": "global_daily", "month": "monthly_budget",
                 "requests": "max_open_requests", "idle": "idle_minutes", "background": "background_daily"}


GITHUB_HINT = "Meanwhile, you can see Gui's work at https://github.com/chobukiri."


def report_model_problem(kind: str = "quota") -> None:
    """The model refused for quota (HTTP 429): warn the owner and go to low mode for an hour (sql/15)."""
    if supabase is None:
        return
    try:
        supabase.rpc("report_model_problem", {"p_kind": kind}).execute()
    except Exception as exc:
        logger.warning("Could not report the model problem: %s", type(exc).__name__)


MODE_BANNERS = {
    "low": "🔋 **Low usage mode.** Gui has limited the assistant for now: you get Gui's own notes as "
           "written, and your messages reach Gui.",
    "off": "⏸ **Gui has switched the assistant off for now.** You can still leave a message for Gui here.",
}


def left_text(usage: Usage, short: bool = False) -> str:
    """The small line under the chat: how many messages are left, and that refreshing won't help.
    short: without the reload note (the chat panel puts it in a tooltip)."""
    if usage.mode in MODE_BANNERS:
        return "Messages in this mode don't count towards your daily limit."
    if usage.status == "monthly_budget":
        return "The chat has reached its limit for this month."
    if usage.status == "global_limit":
        return "The chat has reached today's limit for all visitors."
    if usage.left is None:
        return "Unlimited messages today (Gui allowed more)."
    note = "" if short else " Reloading the page clears the conversation, not this count."
    return f"{usage.left} of {usage.allowed} messages left today.{note}"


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
