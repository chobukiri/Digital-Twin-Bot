# job_offers.py
"""The job offers log (PLAN.md M3.3): a visitor sends Gui a job scope. Discord-free.

    site:  send()                - publishable key, the sql/23 function only. Can't read anything back.
    bot:   list_all() / get()    - service key, for !jobs (console_jobs.py).

It is a message to the owner, not a question: no model call anywhere, so it works in every site mode
and nothing typed here (above all the contact details) ever reaches a model. The card in #twin-review
is posted by the edge function (jobs.ts), PC on or off.
"""
from __future__ import annotations

import logging
import re
from typing import Any

import untrusted
from database import supabase, supabase_admin

logger = logging.getLogger(__name__)

MAX_SCOPE = 4000     # same caps as sql/23
MAX_FIELD = 100
MAX_CONTACT = 200
PER_DAY = 3
KINDS = {"Internship": "internship", "Job": "job"}
RESULTS = ("sent", "limit", "full", "empty")
MESSAGES = {
    "sent": "Thank you! Gui has been notified and can see your job scope.",
    "limit": f"You've sent {PER_DAY} job scopes today. Please try again tomorrow.",
    "full": "Gui's inbox for job scopes is full for today. Please try again tomorrow, or email Gui.",
    "empty": "Please describe the job first.",
    "unavailable": "Couldn't send it right now. Please try again later, or email Gui.",
}

# Words that mean "this visitor is hiring": the page then offers the form (code decides, no model).
_HIRING_RE = re.compile(
    r"\b(hir(?:e|ing)|recruit\w*|vacanc(?:y|ies)|headhunt\w*|job\s+(?:scope|offer|opening|opportunity|description|role|position)s?"
    r"|(?:internship|intern)\s+(?:offer|position|role|opening|opportunity|vacancy)s?"
    r"|(?:offer|have)\s+(?:gui|him|her|them|you)\s+an?\s+(?:job|internship|position|role|interview)"
    r"|(?:we|we're|we are|my company|our company|our team)\s+(?:is |are )?(?:have an?|looking for|need|want)\s+(?:\w+\s+){0,3}"
    r"(?:intern|developer|engineer|programmer|designer|trainee)s?"
    r"|interview\s+(?:gui|him|her|them|you))\b", re.IGNORECASE)


def about_hiring(text: str) -> bool:
    return bool(_HIRING_RE.search(text or ""))


def send(session_id: str, scope: str, company: str = "", role: str = "", kind: str = "", contact: str = "") -> str:
    """sent | limit | full | empty | unavailable."""
    scope = untrusted.clean(scope, MAX_SCOPE)
    if not scope:
        return "empty"
    if supabase is None:
        return "unavailable"
    try:
        data = supabase.rpc("send_job_offer", {
            "p_session": session_id, "p_scope": scope, "p_company": untrusted.clean(company, MAX_FIELD),
            "p_role": untrusted.clean(role, MAX_FIELD), "p_kind": kind if kind in KINDS.values() else "",
            "p_contact": untrusted.clean(contact, MAX_CONTACT)}).execute().data
        result = data[0] if isinstance(data, list) and data else data
        return result if result in RESULTS else "unavailable"
    except Exception as exc:  # sql/23 not run, database down, bad session id
        logger.warning("Job scope not sent: %s", type(exc).__name__)
        return "unavailable"


# ---------------------------------------------------------------------------
# Bot side (service key)
# ---------------------------------------------------------------------------
def _admin():
    if supabase_admin is None:
        raise RuntimeError("Supabase admin client is not configured.")
    return supabase_admin


def list_all(limit: int = 25) -> list[dict[str, Any]]:
    """The newest offers first (25: what one Discord menu holds)."""
    return _admin().table("job_offers").select("*").order("id", desc=True).limit(limit).execute().data or []


def get(offer_id: int) -> dict[str, Any] | None:
    rows = _admin().table("job_offers").select("*").eq("id", offer_id).limit(1).execute().data
    return rows[0] if rows else None


_STATUS = {"new": "🆕 new", "interested": "⭐ interested", "not_now": "💤 not now"}
def _inline(text: Any, limit: int = MAX_FIELD) -> str:
    """A typed field inside a Discord line: plain words only, nothing renders or pings."""
    return " ".join(re.sub(r"[*_~|<>@#\[\]\\/:\"`ˋ{}=()]", " ", untrusted.clean(str(text or ""), limit)).split())


def _what(row: dict[str, Any]) -> str:
    parts = [_inline(row.get("role")), _inline(row.get("company")), row.get("kind") or ""]
    return " · ".join(p for p in parts if p) or "no details"


def _line(row: dict[str, Any]) -> str:
    return f"`#{row['id']}` {row['day']} · {_what(row)} · {_STATUS.get(row.get('status'), '?')}"


def list_text(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "💼 No job scopes yet. Visitors can send one from the chat on your site."
    head = "💼 **Job scopes** (newest first). Open one in the menu to read its description and details."
    lines = [head]
    for row in rows:  # whole lines only, so a long one is never cut in the middle
        if sum(len(x) + 1 for x in lines) + len(_line(row)) > 1800:
            lines.append("… the rest are in the menu below.")
            break
        lines.append(_line(row))
    return "\n".join(lines)


def detail_text(row: dict[str, Any]) -> str:
    lines = [f"💼 **Job scope #{row['id']}** · {row['day']} · {_STATUS.get(row.get('status'), '?')}"]
    for label, value in (("Role", _inline(row.get("role"))), ("Company", _inline(row.get("company"))),
                         ("Type", row.get("kind") or "")):
        lines.append(f"{label}: " + (f"**{value}**" if value else "not given"))
    if not row.get("contact"):
        lines.append("How to reach them: not given")
    return "\n".join(lines)


def option_label(row: dict[str, Any]) -> str:
    """Discord: a menu option's label and description hold 100 characters."""
    return f"#{row['id']} · {_what(row)}"[:100]


def preview(row: dict[str, Any]) -> str:
    return (_inline(row.get("scope"), 400) or "(no readable text)")[:100]
