# old_items.py
"""Old, finished feedback and job scopes (owner, 2026-12-03). Discord-free except one REST call.

Both may hold a visitor's email, so the Monday report offers to delete the finished ones older than
AGE_DAYS in one go: feedback marked Done and job scopes marked Not now. Open feedback and job scopes
that are new or marked Interested are always kept. Nothing is left behind: the row goes (through the
same sql/23 and sql/26 functions as the cards' own Delete...), and so does its card in #twin-review.

    find()        - what would go now: [{"table", "id", "message_id"}]
    counts(items) - (feedback, job scopes)
    delete_all()  - looks again, deletes, returns (deleted, cards Discord refused to remove)

The cards were posted by the Twin Power bot (the edge function), so they are removed with its token
(POWER_BOT_TOKEN in .env), in the channel from desk_config.
"""
from __future__ import annotations

import logging
import time
from datetime import timedelta
from typing import Any

import requests

import limits_store
from database import get_setting, supabase_admin

logger = logging.getLogger(__name__)

AGE_DAYS = 30
API = "https://discord.com/api/v10"
# table -> (the status that means finished, the database function that deletes one)
KINDS = {"bot_feedback": ("done", "feedback_delete"), "job_offers": ("not_now", "job_delete")}


def _admin():
    if supabase_admin is None:
        raise RuntimeError("Supabase admin client is not configured.")
    return supabase_admin


def find() -> list[dict[str, Any]]:
    """Finished and sent more than AGE_DAYS days ago. A table that can't be read (sql not run) is left out."""
    before = (limits_store.today() - timedelta(days=AGE_DAYS)).isoformat()
    out = []
    for table, (finished, _) in KINDS.items():
        try:
            rows = _admin().table(table).select("id, day, status, message_id").eq("status", finished) \
                .lt("day", before).order("id").limit(1000).execute().data or []
        except Exception as exc:
            logger.warning("Old items: %s unavailable (%s)", table, type(exc).__name__)
            continue
        out += [{"table": table, "id": r["id"], "message_id": r.get("message_id")} for r in rows]
    return out


def counts(items: list[dict[str, Any]]) -> tuple[int, int]:
    return (sum(i["table"] == "bot_feedback" for i in items), sum(i["table"] == "job_offers" for i in items))


def describe(items: list[dict[str, Any]]) -> str:
    """'2 feedback and 1 job scope'"""
    fb, jobs = counts(items)
    parts = ([f"{fb} feedback"] if fb else []) + ([f"{jobs} job scope{'' if jobs == 1 else 's'}"] if jobs else [])
    return " and ".join(parts) or "nothing"


def _channel() -> str | None:
    try:
        rows = _admin().table("desk_config").select("channel_id").eq("id", 1).execute().data or []
        return str(rows[0]["channel_id"]) if rows and rows[0].get("channel_id") else None
    except Exception:
        return None


def _remove_card(channel: str | None, message_id: str | None) -> bool:
    """True if the card is gone (or there never was one)."""
    if not message_id or not str(message_id).isdigit():
        return True  # no card, or it was still being posted
    token = get_setting("POWER_BOT_TOKEN")
    if not (token and channel):
        return False
    url, headers = f"{API}/channels/{channel}/messages/{message_id}", {"Authorization": f"Bot {token}"}
    try:
        for _ in range(2):
            res = requests.delete(url, headers=headers, timeout=10)
            if res.status_code == 429:  # rate limited: wait as asked, once
                time.sleep(min(5.0, float(res.json().get("retry_after", 1))))
                continue
            return res.status_code in (204, 404)  # 404: someone deleted it already
    except Exception as exc:
        logger.warning("Old items: card %s not removed (%s)", message_id, type(exc).__name__)
    return False


def delete_all() -> tuple[int, int]:
    """(rows deleted, cards Discord refused to remove). Looks again first, so only what is old now goes."""
    channel, deleted, left = _channel(), 0, 0
    for item in find():
        message = _admin().rpc(KINDS[item["table"]][1], {"p_id": item["id"]}).execute().data
        if message is None:
            continue  # deleted meanwhile, e.g. on its card
        deleted += 1
        if not _remove_card(channel, message or item.get("message_id")):
            left += 1
    return deleted, left
