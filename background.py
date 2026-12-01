# background.py
"""Work the bot does by itself (PLAN.md M3.4-M3.6, sql/24): its own small daily count of model calls,
and which day each job last finished. Service key only; Discord-free.
"""
from __future__ import annotations

import limits_store
from database import supabase_admin

CALLS_TEXT = {
    "limit": "today's background calls to the model are used up (`!limits background <number>` changes it)",
    "paused": "the site is in low or off mode, so background work is paused",
}


def _client():
    if supabase_admin is None:
        raise RuntimeError("Supabase admin client is not configured.")
    return supabase_admin


def use_call() -> str:
    """Count one model call BEFORE making it: ok | limit | paused. Raises if sql/24 has not been run."""
    data = _client().rpc("use_background_call", {}).execute().data
    return str(data[0] if isinstance(data, list) else data)


def done_today(job: str) -> bool:
    rows = _client().table("background_jobs").select("last_day").eq("name", job).execute().data
    return bool(rows) and str(rows[0]["last_day"]) == limits_store.today().isoformat()


def mark_done(job: str) -> None:
    _client().table("background_jobs").upsert({"name": job, "last_day": limits_store.today().isoformat()}).execute()
