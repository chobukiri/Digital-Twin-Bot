"""Redraw the #twin-live header (and its buttons) of every chat from today and yesterday.

    python tools/refresh_live_headers.py

Headers are only redrawn when something happens in their chat, so after deploying a new version
of the power-switch function, older headers still show the old buttons. This asks the function to
redraw each one, the same way the database trigger does (with the desk secret, never printed).
Nothing else changes: no lines are posted twice (each line is posted once).
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from database import supabase_admin  # noqa: E402


def main() -> int:
    if supabase_admin is None:
        print("SUPABASE_SERVICE_KEY missing in .env")
        return 1
    config = supabase_admin.table("desk_config").select("function_url, secret").eq("id", 1).execute().data
    if not config or not config[0].get("function_url"):
        print("The visitor desk isn't set up (run tools/setup_visitor_desk.py --apply).")
        return 1
    url, secret = config[0]["function_url"], config[0]["secret"]
    since = (date.today() - timedelta(days=1)).isoformat()
    rows = (supabase_admin.table("chat_usage").select("session_id, day, visitor_no, thread_id")
            .gte("day", since).not_.is_("thread_id", "null").execute().data or [])
    done = 0
    for row in rows:
        resp = requests.post(url, headers={"x-desk-secret": secret}, timeout=30,
                             json={"desk": "live", "session_id": row["session_id"], "day": row["day"]})
        ok = resp.status_code == 200
        done += ok
        print(f"{'OK  ' if ok else 'FAIL'}  Visitor {row.get('visitor_no') or '?'} ({row['day']}): {resp.text[:60]}")
    print(f"Redrew {done} of {len(rows)} header(s).")
    return 0 if done == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
