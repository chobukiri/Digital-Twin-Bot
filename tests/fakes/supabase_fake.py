"""An in-memory stand-in for the supabase-py client. No network.

Covers the query-builder calls the bot uses: select / insert / update / upsert, with eq, neq,
ilike, lt, lte, gt, gte, in_, not_.in_, not_.is_, order, limit, then execute() -> .data.

Two roles share one FakeDB, like the real project:
  * FakeClient(db, "service") - the bot's secret key: sees and writes everything.
  * FakeClient(db, "anon")    - the publishable key: row-level security as written in sql/01-07.
    Reads of a table with no policy return [] (like Postgres RLS); disallowed writes raise.
Database functions (rpc) are in RPCS, copied from sql/08 and later.
"""
from __future__ import annotations

import copy
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Callable


class FakeAPIError(Exception):
    """Raised where the real client raises postgrest.exceptions.APIError."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


# Column defaults the SQL files set (only the ones the code relies on).
def _defaults(table: str) -> dict[str, Callable[[], Any]]:
    now = lambda: _iso(_now())  # noqa: E731
    return {
        "facts": {"visibility": lambda: "owner_only", "status": lambda: "active", "source": lambda: "owner",
                  "supersedes_id": lambda: None, "category_id": lambda: None, "created_at": now},
        "proposals": {"status": lambda: "pending", "created_at": now, "resolved_at": lambda: None,
                      "expires_at": lambda: _iso(_now() + timedelta(hours=48))},
        "unknown_terms": {"seen_count": lambda: 1, "status": lambda: "pending", "mapped_to": lambda: None,
                          "source": lambda: "owner", "created_at": now, "updated_at": now,
                          "review_message_id": lambda: None, "posted_seen_count": lambda: None,
                          "suggestion": lambda: None, "example_question": lambda: None},
        "term_aliases": {"status": lambda: "active", "created_by": lambda: "owner", "created_at": now},
        "custom_keywords": {"status": lambda: "active", "created_at": now},
        "categories": {"status": lambda: "active", "parent_id": lambda: None, "created_at": now},
        "visitor_questions": {"status": lambda: "new", "source": lambda: "visitor", "kind": lambda: None,
                              "proposal_id": lambda: None, "handled_at": lambda: None, "created_at": now},
        "chat_usage": {"used": lambda: 0, "extra": lambda: 0, "unlimited": lambda: False, "visitor_no": lambda: None,
                       "recent": lambda: [], "card_message_id": lambda: None, "ping_message_id": lambda: None,
                       "taken_over": lambda: False, "last_owner_at": lambda: None, "thread_id": lambda: None,
                       "chat_state": lambda: "open", "ended_at": lambda: None, "page_seen_at": lambda: None,
                       "job_matches": lambda: 0, "job_matches_noted": lambda: 0, "job_offers": lambda: 0,
                       "feedback": lambda: 0,
                       "call_state": lambda: None, "call_at": lambda: None, "call_count": lambda: 0},
        "chat_messages": {"posted": lambda: None, "created_at": now},
        "chat_usage_daily": {"used": lambda: 0, "extra": lambda: 0},
        "chat_limit_settings": {"per_session_daily": lambda: 20, "global_daily": lambda: 200,
                                "monthly_budget": lambda: 3000, "max_open_requests": lambda: 10,
                                "site_mode": lambda: "normal", "mode_set_by": lambda: "owner",
                                "mode_until": lambda: None, "mode_reason": lambda: None,
                                "idle_minutes": lambda: 10, "background_daily": lambda: 20},
        "usage_alerts": {"posted": lambda: None, "created_at": now},
        "limit_requests": {"status": lambda: "pending", "review_message_id": lambda: None,
                           "decided_at": lambda: None, "created_at": now},
        "bot_status": {"state": lambda: "quit", "last_seen": lambda: None, "note": lambda: None, "host": lambda: None,
                       "start_requested_at": lambda: None, "updated_at": now},
    }.get(table, {"created_at": now})


# Row-level security for the publishable ("anon") key, copied from sql/01-07.
# read: row -> visible?   insert: row -> allowed?   Missing = no access.
ANON_POLICIES: dict[str, dict[str, Callable[[dict], bool]]] = {
    "facts": {"read": lambda r: r.get("visibility") == "public" and r.get("status") == "active"},
    "term_aliases": {"read": lambda r: r.get("status") == "active"},
    "custom_keywords": {"read": lambda r: r.get("status") == "active"},
    "code_vault": {"read": lambda r: True},
    "engineering_journal": {"read": lambda r: True},
    # sql/09: insert only, and only these columns (column grant); the rest take their defaults.
    "visitor_questions": {"insert": lambda r: set(r) <= {"question", "kind"}
                          and 1 <= len(str(r.get("question", "")).strip()) <= 500
                          and r.get("kind") in (None, "no_info", "not_understood")},
    # analytics_log (sql/18), categories, proposals, unknown_terms, bot_status, chat_* and limit_requests (sql/11): no policies.
}


SQL10_RUN = True  # tests may set False to act as if sql/10 had not been run yet


class FakeDB:
    """Tables shared by every client, plus a log of every query (for leak tests)."""

    def __init__(self) -> None:
        self.tables: dict[str, list[dict[str, Any]]] = {}
        self._next_id: dict[str, int] = {}
        self.log: list[tuple[str, str, str]] = []  # (role, table, operation)
        self.fail: Callable[[str, str, str], bool] | None = None  # (role, table, op) -> raise?

    def rows(self, table: str) -> list[dict[str, Any]]:
        return self.tables.setdefault(table, [])

    def seed(self, table: str, *rows: dict[str, Any]) -> list[dict[str, Any]]:
        """Insert rows directly (service role, defaults applied). Returns copies."""
        return [self._insert(table, dict(r)) for r in rows]

    def _insert(self, table: str, row: dict[str, Any]) -> dict[str, Any]:
        for col, make in _defaults(table).items():
            row.setdefault(col, make())
        if "id" not in row:
            self._next_id[table] = self._next_id.get(table, 0) + 1
            row["id"] = self._next_id[table]
        else:
            self._next_id[table] = max(self._next_id.get(table, 0), int(row["id"]))
        self.rows(table).append(row)
        return copy.deepcopy(row)


class _Result:
    def __init__(self, data: list[dict[str, Any]]) -> None:
        self.data = data


class _Not:
    def __init__(self, query: "FakeQuery") -> None:
        self._q = query

    def in_(self, col: str, values) -> "FakeQuery":
        values = list(values)
        return self._q._filter(lambda r: r.get(col) not in values)

    def is_(self, col: str, value: str) -> "FakeQuery":
        if value == "null":
            return self._q._filter(lambda r: r.get(col) is not None)
        raise NotImplementedError(value)


def _like(pattern: str) -> re.Pattern:
    return re.compile("^" + ".*".join(re.escape(p) for p in str(pattern).split("%")) + "$", re.IGNORECASE)


class FakeQuery:
    def __init__(self, client: "FakeClient", table: str) -> None:
        self._client = client
        self._table = table
        self._op = "select"
        self._columns: list[str] | None = None
        self._values: dict[str, Any] | None = None
        self._filters: list[Callable[[dict], bool]] = []
        self._order: list[tuple[str, bool]] = []
        self._limit: int | None = None

    # --- operations -------------------------------------------------------------------------
    def select(self, columns: str = "*") -> "FakeQuery":
        self._op = "select"
        cols = [c.strip() for c in columns.split(",")]
        self._columns = None if cols == ["*"] else cols
        return self

    def insert(self, values: dict[str, Any], returning: str = "representation") -> "FakeQuery":
        self._returning = getattr(returning, "value", returning)
        # A list is one batch insert: all rows or none, like PostgREST.
        self._op, self._values = "insert", [dict(v) for v in values] if isinstance(values, list) else dict(values)
        return self

    def update(self, values: dict[str, Any]) -> "FakeQuery":
        self._op, self._values = "update", dict(values)
        return self

    def upsert(self, values: dict[str, Any]) -> "FakeQuery":
        self._op, self._values = "upsert", dict(values)
        return self

    # --- filters ----------------------------------------------------------------------------
    def _filter(self, fn: Callable[[dict], bool]) -> "FakeQuery":
        self._filters.append(fn)
        return self

    def eq(self, col: str, value: Any) -> "FakeQuery":
        return self._filter(lambda r: r.get(col) == value)

    def neq(self, col: str, value: Any) -> "FakeQuery":
        return self._filter(lambda r: r.get(col) != value)

    def ilike(self, col: str, pattern: str) -> "FakeQuery":
        rx = _like(pattern)
        return self._filter(lambda r: r.get(col) is not None and bool(rx.match(str(r.get(col)))))

    def lt(self, col: str, value: Any) -> "FakeQuery":
        return self._filter(lambda r: r.get(col) is not None and r.get(col) < value)

    def lte(self, col: str, value: Any) -> "FakeQuery":
        return self._filter(lambda r: r.get(col) is not None and r.get(col) <= value)

    def gt(self, col: str, value: Any) -> "FakeQuery":
        return self._filter(lambda r: r.get(col) is not None and r.get(col) > value)

    def gte(self, col: str, value: Any) -> "FakeQuery":
        return self._filter(lambda r: r.get(col) is not None and r.get(col) >= value)

    def is_(self, col: str, value: str) -> "FakeQuery":
        if value == "null":
            return self._filter(lambda r: r.get(col) is None)
        raise NotImplementedError(value)

    def in_(self, col: str, values) -> "FakeQuery":
        values = list(values)
        return self._filter(lambda r: r.get(col) in values)

    @property
    def not_(self) -> _Not:
        return _Not(self)

    def order(self, col: str, desc: bool = False) -> "FakeQuery":
        self._order.append((col, desc))
        return self

    def limit(self, n: int) -> "FakeQuery":
        self._limit = n
        return self

    # --- execution --------------------------------------------------------------------------
    def _visible(self, row: dict) -> bool:
        if self._client.role == "service":
            return True
        policy = ANON_POLICIES.get(self._table, {}).get("read")
        return bool(policy and policy(row))

    def _matches(self, row: dict) -> bool:
        return self._visible(row) and all(f(row) for f in self._filters)

    def _project(self, row: dict) -> dict:
        row = copy.deepcopy(row)
        if self._columns is None:
            return row
        missing = [c for c in self._columns if c not in row and c not in _defaults(self._table)]
        if missing and self._table in self._client.db.tables and self._client.db.tables[self._table]:
            raise FakeAPIError(f"column {missing[0]} does not exist")
        return {c: row.get(c) for c in self._columns}

    def execute(self) -> _Result:
        db, role = self._client.db, self._client.role
        db.log.append((role, self._table, self._op))
        if db.fail is not None and db.fail(role, self._table, self._op):
            raise FakeAPIError(f"simulated failure: {role} {self._op} {self._table}")
        rows = db.rows(self._table)

        if self._op == "select":
            out = [r for r in rows if self._matches(r)]
            for col, desc in reversed(self._order):
                out.sort(key=lambda r: (r.get(col) is None, r.get(col)), reverse=desc)
            if self._limit is not None:
                out = out[: self._limit]
            return _Result([self._project(r) for r in out])

        if self._op == "insert" and isinstance(self._values, list):
            batch, made = self._values, []
            for values in batch:  # check every row first, so a failure inserts none
                self._values = values
                if role != "service" and not (ANON_POLICIES.get(self._table, {}).get("insert") or (lambda r: False))(values):
                    raise FakeAPIError(f"new row violates row-level security policy for table {self._table}")
                self._check_unique(values)
                for other in made:
                    if self._table == "custom_keywords" and (other["keyword"], other["topic"]) == (values["keyword"], values["topic"]):
                        raise FakeAPIError("duplicate key value violates unique constraint")
                made.append(values)
            if self._table == "custom_keywords" and not SQL10_RUN and len({v["keyword"].lower() for v in batch}) < len(batch):
                raise FakeAPIError("duplicate key value violates unique constraint (custom_keywords.keyword)")
            rows = [db._insert(self._table, dict(v)) for v in batch]
            return _Result([] if self._returning == "minimal" else rows)

        if self._op == "insert":
            if role != "service":
                policy = ANON_POLICIES.get(self._table, {}).get("insert")
                if not (policy and policy(self._values)):
                    raise FakeAPIError(f"new row violates row-level security policy for table {self._table}")
            self._check_unique(self._values)
            row = db._insert(self._table, dict(self._values))
            if self._returning == "minimal":
                return _Result([])
            if role != "service" and not self._visible(row):
                # PostgREST reads the new row back by default; without read access that fails.
                raise FakeAPIError(f"new row violates row-level security policy for table {self._table}")
            return _Result([row])

        if self._op == "update":
            if role != "service":
                return _Result([])  # no update policies anywhere: RLS hides every row
            changed = []
            for r in rows:
                if all(f(r) for f in self._filters):
                    r.update(copy.deepcopy(self._values))
                    changed.append(copy.deepcopy(r))
            return _Result(changed)

        if self._op == "upsert":
            if role != "service":
                raise FakeAPIError(f"new row violates row-level security policy for table {self._table}")
            for r in rows:
                key = {"github_repos": "repo", "background_jobs": "name"}.get(self._table, "id")  # the primary key
                if r.get(key) == self._values.get(key):
                    r.update(copy.deepcopy(self._values))
                    return _Result([copy.deepcopy(r)])
            return _Result([db._insert(self._table, dict(self._values))])

        raise NotImplementedError(self._op)

    def _check_unique(self, values: dict) -> None:
        """The partial unique indexes from sql/03, 04 and 06."""
        rows = self._client.db.rows(self._table)
        key = {"term_aliases": "alias", "unknown_terms": "term", "custom_keywords": "keyword"}.get(self._table)
        want = {"term_aliases": "active", "unknown_terms": "pending", "custom_keywords": "active"}.get(self._table)
        if key and values.get("status", want) == want:
            for r in rows:
                if r.get("status") == want and str(r.get(key, "")).lower() == str(values.get(key, "")).lower():
                    if self._table == "custom_keywords" and SQL10_RUN and r.get("topic") != values.get("topic"):
                        continue  # sql/10: unique per keyword AND topic
                    raise FakeAPIError(f"duplicate key value violates unique constraint ({self._table}.{key})")
        if self._table == "categories" and values.get("status", "active") == "active":
            for r in rows:
                if (r.get("status") == "active" and r.get("parent_id") == values.get("parent_id")
                        and r["name"].lower() == values["name"].lower()):
                    raise FakeAPIError("duplicate key value violates unique constraint (categories)")


class FakeClient:
    def __init__(self, db: FakeDB, role: str) -> None:
        assert role in ("service", "anon")
        self.db = db
        self.role = role

    def table(self, name: str) -> FakeQuery:
        return FakeQuery(self, name)


# --- database functions (rpc), copied from sql/ -------------------------------------------------
def _public_category_tree(db: FakeDB) -> list[dict[str, Any]]:
    """sql/08: the categories on the path of public active facts, and nothing else."""
    by_id = {c["id"]: c for c in db.rows("categories") if c.get("status") == "active"}
    out: dict[int, dict[str, Any]] = {}
    for f in db.rows("facts"):
        if f.get("visibility") != "public" or f.get("status") != "active":
            continue
        cat_id = f.get("category_id")
        while cat_id in by_id and cat_id not in out:
            c = by_id[cat_id]
            out[cat_id] = {"id": c["id"], "name": c["name"], "parent_id": c.get("parent_id")}
            cat_id = c.get("parent_id")
    return [out[k] for k in sorted(out)]


_SESSION_RE = re.compile(r"[A-Za-z0-9-]{8,64}")


class _Desk:
    """sql/12 (which replaced sql/11's use_chat_message), function by function. Keep them in step."""

    def __init__(self, db: FakeDB, session: Any) -> None:
        import limits_store
        if not isinstance(session, str) or not _SESSION_RE.fullmatch(session):
            raise FakeAPIError("invalid session id")
        self.db, self.session, self.d = db, session, limits_store.today().isoformat()
        rows = [r for r in db.rows("chat_limit_settings") if r.get("id") == 1]
        self.s = rows[0] if rows else db.rows("chat_limit_settings")[db._insert("chat_limit_settings", {"id": 1}) and -1]

    def daily(self, create: bool) -> dict | None:
        row = next((r for r in self.db.rows("chat_usage_daily") if r["day"] == self.d), None)
        if row is None and create:
            self.db._insert("chat_usage_daily", {"day": self.d})
            row = self.db.rows("chat_usage_daily")[-1]
        return row

    def usage(self, create: bool) -> dict | None:  # desk_usage_row
        row = next((r for r in self.db.rows("chat_usage") if r["session_id"] == self.session and r["day"] == self.d), None)
        if row is None and create:
            self.db._insert("chat_usage", {"session_id": self.session, "day": self.d})
            row = self.db.rows("chat_usage")[-1]
            row["visitor_no"] = sum(r["day"] == self.d for r in self.db.rows("chat_usage"))
        return row

    def check(self) -> tuple[str, int, int, bool]:  # desk_check
        u, g = self.usage(False) or {}, self.daily(False) or {}
        used, extra, unl = u.get("used", 0), u.get("extra", 0), u.get("unlimited", False)
        allowed = self.s["per_session_daily"] + extra
        month = sum(r["used"] for r in self.db.rows("chat_usage_daily") if self.d[:8] + "01" <= r["day"] <= self.d)
        if month >= self.s["monthly_budget"]:
            return "monthly_budget", used, allowed, unl
        if g.get("used", 0) >= self.s["global_daily"] + g.get("extra", 0):
            return "global_limit", used, allowed, unl
        if not unl and used >= allowed:
            return "session_limit", used, allowed, unl
        return "ok", used, allowed, unl

    def state(self, kind: str, session: str | None) -> str:  # desk_request_state
        mine = [r for r in self.db.rows("limit_requests")
                if r["kind"] == kind and (r.get("session_id") or "") == (session or "") and r["day"] == self.d]
        if any(r["status"] == "pending" for r in mine):
            return "pending"
        return "denied" if any(r["status"] == "denied" for r in mine) else "none"

    def ask(self, kind: str, session: str | None, used: int) -> str:  # desk_ask
        state = self.state(kind, session)
        if state != "none":
            return state
        if kind == "session" and sum(r["status"] == "pending" and r["day"] == self.d
                                     for r in self.db.rows("limit_requests")) >= self.s["max_open_requests"]:
            return "none"
        self.db._insert("limit_requests", {"kind": kind, "session_id": session, "day": self.d, "used": used})
        return "pending"


def _expire_takeover(db: FakeDB, u: dict, d: str) -> None:  # sql/17 live_expire_takeover: idle_minutes
    from datetime import datetime as _dt
    times = [m["created_at"] for m in db.rows("chat_messages")
             if m["session_id"] == u["session_id"] and m["day"] == d and m["role"] in ("visitor", "bot", "owner")]
    times += [u["last_owner_at"]] if u.get("last_owner_at") else []
    last = max(times) if times else None
    settings = next((r for r in db.rows("chat_limit_settings") if r.get("id") == 1), {})
    idle = 60 * (settings.get("idle_minutes") or 10)  # sql/17: a setting, 10 minutes by default
    quiet = last is None or (_now() - _dt.fromisoformat(str(last).replace("Z", "+00:00"))).total_seconds() > idle
    if u.get("taken_over") and quiet:
        u["taken_over"] = False
        db._insert("chat_messages", {"session_id": u["session_id"], "day": d, "role": "system",
                                     "text": "Gui has left the chat. The assistant is answering again."})


def _desk_mode(db: FakeDB, s: dict) -> str:  # sql/15 desk_mode
    from datetime import datetime as _dt
    until = s.get("mode_until")
    if (s.get("mode_set_by") == "auto" and s.get("site_mode") != "normal" and until
            and _dt.fromisoformat(str(until).replace("Z", "+00:00")) <= _now()):
        s.update(site_mode="normal", mode_set_by="owner", mode_until=None, mode_reason=None)
    return s.get("site_mode") or "normal"


def _alert(db: FakeDB, kind: str, period: str, text: str) -> bool:  # sql/15 desk_alert
    if any(a["kind"] == kind and a["period"] == period for a in db.rows("usage_alerts")):
        return False
    db._insert("usage_alerts", {"kind": kind, "period": period, "text": text[:1800]})
    return True


def _auto_low(s: dict, reason: str, until) -> bool:  # sql/15 desk_auto_low
    if s.get("site_mode") == "normal" or s.get("mode_set_by") == "auto":
        s.update(site_mode="low", mode_set_by="auto", mode_until=_iso(until), mode_reason=reason)
        return True
    return False


def _check_usage(desk: "_Desk") -> None:  # sql/15 desk_check_usage
    import math
    from datetime import date as _date, timedelta as _td
    s, g, d = desk.s, desk.daily(False), desk.d
    cap = s["global_daily"] + g["extra"]
    day = _date.fromisoformat(d)
    myt = timezone(timedelta(hours=8))
    tomorrow = datetime.combine(day + _td(days=1), datetime.min.time(), myt)
    first_next = (day.replace(day=1) + _td(days=32)).replace(day=1)
    next_month = datetime.combine(first_next, datetime.min.time(), myt)
    month = sum(r["used"] for r in desk.db.rows("chat_usage_daily") if d[:8] + "01" <= r["day"] <= d)
    if g["used"] >= cap:
        if _alert(desk.db, "daily_100", d, f"🛑 **Today's chat cap is used up** ({g['used']} of {cap} messages for all visitors). "):
            switched = _auto_low(s, "today's cap is used up", tomorrow)
            desk.db.rows("usage_alerts")[-1]["text"] += "The site switched itself to **low usage mode**" if switched else "The site stays in the mode you chose."
    elif g["used"] >= math.ceil(cap * 0.8):
        _alert(desk.db, "daily_80", d, f"⚠️ **20% of today's chat cap is left**: {g['used']} of {cap} messages used by all visitors.")
    if month >= s["monthly_budget"]:
        if _alert(desk.db, "month_100", d[:7], f"🛑 **This month's budget is used up** ({month} of {s['monthly_budget']} messages). "):
            switched = _auto_low(s, "this month's budget is used up", next_month)
            desk.db.rows("usage_alerts")[-1]["text"] += "The site switched itself to **low usage mode**" if switched else "The site stays in the mode you chose."
    elif month >= math.ceil(s["monthly_budget"] * 0.8):
        _alert(desk.db, "month_80", d[:7], f"⚠️ **20% of this month's budget is left**: {month} of {s['monthly_budget']} messages used.")


def _report_model_problem(db: FakeDB, params: dict[str, Any]) -> str:  # sql/15
    rows = [r for r in db.rows("chat_limit_settings") if r.get("id") == 1]
    s = rows[0] if rows else db.rows("chat_limit_settings")[db._insert("chat_limit_settings", {"id": 1}) and -1]
    if params.get("p_kind") != "quota":
        return _desk_mode(db, s)
    hour = _now().astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H")
    if _alert(db, "model_quota", hour, "🛑 **Gemini is out of quota** (HTTP 429), so visitors can't get AI answers. "):
        switched = _auto_low(s, "Gemini is out of quota", _now() + timedelta(hours=1))
        db.rows("usage_alerts")[-1]["text"] += "The site switched itself to **low usage mode** for an hour" if switched else "The site stays in the mode you chose."
    return _desk_mode(db, s)


def _use_chat_message(db: FakeDB, params: dict[str, Any]) -> list[dict[str, Any]]:
    desk = _Desk(db, params.get("p_session"))
    g = desk.daily(True)
    u = desk.usage(True)
    _expire_takeover(db, u, desk.d)
    if u["taken_over"]:  # sql/14: nothing is counted while the owner answers
        return [{"status": "taken_over", "request": "none", "used": u["used"],
                 "allowed": None if u["unlimited"] else desk.s["per_session_daily"] + u["extra"]}]
    mode = _desk_mode(db, desk.s)
    if mode != "normal":  # sql/15: nothing is counted in low or off mode
        return [{"status": "off" if mode == "off" else "low_mode", "request": "none", "used": u["used"],
                 "allowed": None if u["unlimited"] else desk.s["per_session_daily"] + u["extra"]}]
    status, used, allowed, unl = desk.check()
    req = "none"
    if status == "global_limit":
        req = desk.ask("global", None, g["used"])
    elif status == "session_limit":
        req = desk.ask("session", desk.session, u["used"])
    shown = None if u["unlimited"] else desk.s["per_session_daily"] + u["extra"]
    if status != "ok":
        return [{"status": status, "request": req, "used": u["used"], "allowed": shown}]
    question = re.sub(r"\s+", " ", params.get("p_question") or "")[:200]
    u["used"] += 1
    if question:
        u["recent"] = ([question] + list(u.get("recent") or []))[:5]
    g["used"] += 1
    _check_usage(desk)
    return [{"status": "ok", "request": desk.state("session", desk.session), "used": u["used"], "allowed": shown}]


def _chat_status(db: FakeDB, params: dict[str, Any]) -> list[dict[str, Any]]:
    from datetime import datetime as _dt
    desk = _Desk(db, params.get("p_session"))
    status, used, allowed, unl = desk.check()
    bot = next((r for r in db.rows("bot_status") if r.get("id") == 1), {})
    seen = bot.get("owner_presence_at")
    fresh = bool(seen) and (_now() - _dt.fromisoformat(str(seen).replace("Z", "+00:00"))).total_seconds() < 90
    request = desk.state("global", None) if status == "global_limit" else desk.state("session", desk.session)
    return [{"status": status, "request": request, "used": used, "allowed": None if unl else allowed,
             "owner_online": bool(fresh and bot.get("owner_presence") == "online"), "mode": _desk_mode(db, desk.s)}]


def _chat_reply(db: FakeDB, params: dict[str, Any]) -> bool:  # sql/14
    desk = _Desk(db, params.get("p_session"))
    u = desk.usage(False)
    question, answer = params.get("p_question") or "", params.get("p_answer")
    if u is None or not question.strip():
        return False
    mine = [m for m in db.rows("chat_messages") if m["session_id"] == desk.session and m["day"] == desk.d]
    mode = _desk_mode(db, desk.s)
    bots = sum(m["role"] == "bot" for m in mine)
    if answer is not None and bots < u["used"]:
        pass  # a counted message and its AI answer: logged as usual, whatever the mode is now
    elif mode != "normal" and not u["taken_over"]:  # sql/15: messages in low/off mode reach the owner
        if len(mine) >= 60:
            return False
        word = "off" if mode == "off" else "low usage"
        _alert(db, "relay", f"{desk.session}:{desk.d}",
               f"📨 **Visitor {u.get('visitor_no') or '?'} left a message** while the site is in {word} mode.")
    elif answer is None:
        if not u["taken_over"]:
            return False
    else:
        return False  # an AI answer for a message that was never counted
    db._insert("chat_messages", {"session_id": desk.session, "day": desk.d, "role": "visitor", "text": question[:500]})
    if answer is not None and answer.strip():
        db._insert("chat_messages", {"session_id": desk.session, "day": desk.d, "role": "bot", "text": answer[:2000]})
    return True


def _chat_updates(db: FakeDB, params: dict[str, Any]) -> list[dict[str, Any]]:  # sql/16
    desk = _Desk(db, params.get("p_session"))
    u = desk.usage(False)
    if u is not None:
        u["page_seen_at"] = _iso(_now())
        _expire_takeover(db, u, desk.d)
    taken = bool(u and u["taken_over"])
    after = params.get("p_after") or 0
    rows = [{"id": m["id"], "role": m["role"], "text": m["text"], "taken_over": taken}
            for m in db.rows("chat_messages")
            if m["session_id"] == desk.session and m["day"] == desk.d and m["id"] > after
            and m["role"] in ("owner", "system")][:20]
    return rows or [{"id": 0, "role": "", "text": "", "taken_over": taken}]


def _live_owner_typed(db: FakeDB, params: dict[str, Any]) -> str:  # sql/16
    import limits_store
    u = next((r for r in db.rows("chat_usage") if r.get("thread_id") == params.get("p_thread")), None)
    if u is None:
        return "no chat"
    if u["day"] != limits_store.today().isoformat():
        return "expired"
    text = (params.get("p_text") or "").strip()
    if not text:
        return "bad"
    if not u["taken_over"]:
        db._insert("chat_messages", {"session_id": u["session_id"], "day": u["day"], "role": "system",
                                     "text": "Gui has joined the chat."})
    u["taken_over"], u["last_owner_at"] = True, _iso(_now())
    db._insert("chat_messages", {"session_id": u["session_id"], "day": u["day"], "role": "owner",
                                 "text": text[:1500], "posted": params.get("p_message") or "typed"})
    return "ok"


def _owner_online(db: FakeDB) -> bool:  # the 90-second rule shared by chat_status and call_gui
    from datetime import datetime as _dt
    bot = next((r for r in db.rows("bot_status") if r.get("id") == 1), {})
    seen = bot.get("owner_presence_at")
    fresh = bool(seen) and (_now() - _dt.fromisoformat(str(seen).replace("Z", "+00:00"))).total_seconds() < 90
    return bool(fresh and bot.get("owner_presence") == "online")


def _call_gui(db: FakeDB, params: dict[str, Any]) -> str:  # sql/19
    from datetime import datetime as _dt
    desk = _Desk(db, params.get("p_session"))
    if not _owner_online(db):
        return "offline"
    u = desk.usage(True)
    _expire_takeover(db, u, desk.d)
    if u["taken_over"]:
        return "chatting"
    if u.get("call_at"):
        age = (_now() - _dt.fromisoformat(str(u["call_at"]).replace("Z", "+00:00"))).total_seconds()
        if age < 600:
            return "pending" if u.get("call_state") == "pending" else "wait"
    if u.get("call_count", 0) >= 5:
        return "limit"
    if u.get("chat_state") == "ended":  # live_reopen
        u["chat_state"], u["ended_at"] = "open", None
        db._insert("chat_messages", {"session_id": desk.session, "day": desk.d, "role": "note",
                                     "text": "▶️ The visitor is back, so this chat is open again."})
    u["call_state"], u["call_at"], u["call_count"] = "pending", _iso(_now()), u.get("call_count", 0) + 1
    db._insert("chat_messages", {"session_id": desk.session, "day": desk.d, "role": "system",
                                 "text": "You asked to chat with Gui. Waiting for an answer…"})
    return "sent"


def _call_answer(db: FakeDB, params: dict[str, Any]) -> str:  # sql/19
    import limits_store
    action = params.get("p_action")
    if action not in ("accept", "decline"):
        return "bad"
    if params.get("p_day") != limits_store.today().isoformat():
        return "expired"
    u = next((r for r in db.rows("chat_usage")
              if r["session_id"] == params.get("p_session") and r["day"] == params.get("p_day")), None)
    if u is None:
        return "bad"
    if u.get("call_state") != "pending":
        return "already"
    if action == "accept":
        u["call_state"] = "accepted"
        if not u["taken_over"]:  # live_owner 'take'
            db._insert("chat_messages", {"session_id": u["session_id"], "day": u["day"], "role": "system",
                                         "text": "Gui has joined the chat."})
        u["taken_over"], u["last_owner_at"] = True, _iso(_now())
    else:
        u["call_state"] = "declined"
        db._insert("chat_messages", {"session_id": u["session_id"], "day": u["day"], "role": "system",
                                     "text": "Gui can't chat right now. The assistant is still here to help."})
    return "ok"


def _call_info(db: FakeDB, params: dict[str, Any]) -> dict[str, Any] | None:  # sql/19
    import limits_store
    u = next((r for r in db.rows("chat_usage")
              if r["session_id"] == params.get("p_session") and r["day"] == params.get("p_day")), None)
    if u is None:
        return None
    desk_cfg = next((r for r in db.rows("desk_config") if r.get("id") == 1), {})
    recent = u.get("recent") or []
    return {"session_id": u["session_id"], "day": u["day"], "visitor_no": u.get("visitor_no"),
            "last_question": recent[0] if recent else None, "call_state": u.get("call_state"),
            "is_today": u["day"] == limits_store.today().isoformat(),
            "live_channel_id": desk_cfg.get("live_channel_id")}


def _call_status(db: FakeDB, params: dict[str, Any]) -> list[dict[str, Any]]:  # sql/20
    import math
    from datetime import datetime as _dt
    desk = _Desk(db, params.get("p_session"))
    u = desk.usage(False) or {}
    wait = 0
    if u.get("call_at"):
        left = 600 - (_now() - _dt.fromisoformat(str(u["call_at"]).replace("Z", "+00:00"))).total_seconds()
        wait = max(0, math.ceil(left))
    ids = [m["id"] for m in db.rows("chat_messages") if m["session_id"] == desk.session and m["day"] == desk.d
           and m["role"] in ("owner", "system")]
    return [{"call_state": u.get("call_state"), "wait_seconds": wait, "calls_left": max(0, 5 - u.get("call_count", 0)),
             "taken_over": bool(u.get("taken_over")), "last_line_id": max(ids, default=0)}]


def _visitor_introduce(db: FakeDB, params: dict[str, Any]) -> str:  # sql/22
    desk = _Desk(db, params.get("p_session"))
    if desk.usage(False) is None:
        return "no_chat"
    row = next((v for v in db.rows("visitors") if v["session_id"] == desk.session), None)
    if row is None:
        db._insert("visitors", {"session_id": desk.session, "intro_day": None, "intro_count": 0})
        row = db.rows("visitors")[-1]
    if row["intro_day"] == desk.d and row["intro_count"] >= 5:
        return "limit"
    clean = lambda t: " ".join((t or "").split())[:60] or None  # noqa: E731
    row["intro_count"] = row["intro_count"] + 1 if row["intro_day"] == desk.d else 1
    row.update(name=clean(params.get("p_name")), company=clean(params.get("p_company")), intro_day=desk.d)
    return "saved"


def _visitor_me(db: FakeDB, params: dict[str, Any]) -> list[dict[str, Any]]:  # sql/22
    desk = _Desk(db, params.get("p_session"))
    return [{"name": v.get("name"), "company": v.get("company")} for v in db.rows("visitors") if v["session_id"] == desk.session]


def _use_job_match(db: FakeDB, params: dict[str, Any]) -> list[dict[str, Any]]:  # sql/23
    desk = _Desk(db, params.get("p_session"))
    g, u = desk.daily(True), desk.usage(True)
    _expire_takeover(db, u, desk.d)
    lim = None if u["unlimited"] else desk.s["per_session_daily"] + u["extra"]
    mode = _desk_mode(db, desk.s)
    month = sum(r["used"] for r in db.rows("chat_usage_daily") if desk.d[:8] + "01" <= r["day"] <= desk.d)
    status = ("taken_over" if u["taken_over"] else "off" if mode == "off" else "low_mode" if mode != "normal"
              else "match_limit" if u.get("job_matches", 0) >= 2
              else "monthly_budget" if month + 3 > desk.s["monthly_budget"]
              else "global_limit" if g["used"] + 3 > desk.s["global_daily"] + g["extra"]
              else "session_limit" if lim is not None and u["used"] + 3 > lim else "ok")
    if status == "ok":
        u["used"] += 3
        u["job_matches"] = u.get("job_matches", 0) + 1
        u["recent"] = (["📋 Job match: " + re.sub(r"\s+", " ", params.get("p_text") or "")[:150]] + list(u.get("recent") or []))[:5]
        g["used"] += 3
        _check_usage(desk)
    return [{"status": status, "used": u["used"], "allowed": lim}]


def _job_match_log(db: FakeDB, params: dict[str, Any]) -> bool:  # sql/23
    desk = _Desk(db, params.get("p_session"))
    u, text = desk.usage(False), (params.get("p_text") or "").strip()[:4000]
    if not u or not text or u.get("job_matches_logged", 0) >= u.get("job_matches", 0):
        return False
    u["job_matches_logged"] = u.get("job_matches_logged", 0) + 1
    text = "📋 Job match: " + text
    for i in range(0, len(text), 1800):
        if text[i:i + 1800].strip():
            db._insert("chat_messages", {"session_id": desk.session, "day": desk.d, "role": "visitor", "text": text[i:i + 1800]})
    if (params.get("p_answer") or "").strip():
        db._insert("chat_messages", {"session_id": desk.session, "day": desk.d, "role": "bot", "text": params["p_answer"][:1900]})
    return True


def _job_match_note(db: FakeDB, params: dict[str, Any]) -> bool:  # sql/25
    desk = _Desk(db, params.get("p_session"))
    u, items = desk.usage(False), params.get("p_items")
    if not isinstance(items, list) or not u or u.get("job_matches_noted", 0) >= u.get("job_matches", 0):
        return False
    u["job_matches_noted"] = u.get("job_matches_noted", 0) + 1
    for item in items[:12]:
        req = " ".join(str(item.get("requirement") or "").split()) if isinstance(item, dict) else ""
        if 2 <= len(req) <= 140 and item.get("status") in ("supported", "partly", "no_info"):
            db._insert("match_requirements", {"day": desk.d, "requirement": req, "status": item["status"]})
    return True


def _send_job_offer(db: FakeDB, params: dict[str, Any]) -> str:  # sql/23
    desk = _Desk(db, params.get("p_session"))
    if not (params.get("p_scope") or "").strip():
        return "empty"
    g = desk.daily(True)
    if g.get("job_offers", 0) >= 20:
        return "full"
    u = desk.usage(True)
    if u.get("job_offers", 0) >= 3:
        return "limit"
    one = lambda t, n: " ".join((t or "").split())[:n] or None  # noqa: E731
    db._insert("job_offers", {
        "session_id": desk.session, "day": desk.d, "scope": params["p_scope"].strip()[:4000],
        "company": one(params.get("p_company"), 100), "role": one(params.get("p_role"), 100),
        "kind": params.get("p_kind") if params.get("p_kind") in ("internship", "job") else None,
        "contact": one(params.get("p_contact"), 200), "status": "new", "message_id": None})
    u["job_offers"], g["job_offers"] = u.get("job_offers", 0) + 1, g.get("job_offers", 0) + 1
    db._insert("chat_messages", {"session_id": desk.session, "day": desk.d, "role": "note",
                                 "text": "📋 The visitor sent you a job scope: its card is in #twin-review."})
    return "sent"


def _delete_row(db: FakeDB, table: str, params: dict[str, Any]) -> str | None:
    """job_delete / feedback_delete: the card's message id ('' without one), or None if the row was gone."""
    rows = db.rows(table)
    row = next((r for r in rows if r["id"] == params.get("p_id")), None)
    if row is None:
        return None
    rows.remove(row)
    return row.get("message_id") or ""


def _send_feedback(db: FakeDB, params: dict[str, Any]) -> str:  # sql/26
    desk = _Desk(db, params.get("p_session"))
    if not (params.get("p_text") or "").strip():
        return "empty"
    g = desk.daily(True)
    if g.get("feedback", 0) >= 20:
        return "full"
    u = desk.usage(True)
    if u.get("feedback", 0) >= 3:
        return "limit"
    db._insert("bot_feedback", {
        "session_id": desk.session, "day": desk.d, "kind": "idea" if params.get("p_kind") == "idea" else "problem",
        "text": params["p_text"].strip()[:2000],
        "contact": " ".join((params.get("p_contact") or "").split())[:200] or None,
        "status": "new", "message_id": None})
    u["feedback"], g["feedback"] = u.get("feedback", 0) + 1, g.get("feedback", 0) + 1
    db._insert("chat_messages", {"session_id": desk.session, "day": desk.d, "role": "note",
                                 "text": "🛠️ The visitor sent feedback about the bot: its card is in #twin-review."})
    return "sent"


def _request_more(db: FakeDB, params: dict[str, Any]) -> str:
    desk = _Desk(db, params.get("p_session"))
    u = desk.usage(True)
    return desk.ask("session", desk.session, u["used"])


# name -> (function(db, params), roles allowed to call it)
def _use_background_call(db: FakeDB, params: dict) -> str:  # sql/24
    import limits_store
    s = next((r for r in db.rows("chat_limit_settings") if r.get("id") == 1), {})
    if s.get("site_mode", "normal") != "normal":
        return "paused"
    day = limits_store.today().isoformat()
    row = next((r for r in db.rows("background_usage") if r["day"] == day), None)
    if row is None:
        db._insert("background_usage", {"day": day, "used": 0})
        row = db.rows("background_usage")[-1]
    if row["used"] >= s.get("background_daily", 20):
        return "limit"
    row["used"] += 1
    return "ok"


RPCS: dict[str, tuple[Callable[..., list[dict[str, Any]]], set[str]]] = {
    "public_category_tree": (lambda db, params: _public_category_tree(db), {"anon", "service"}),
    "use_chat_message": (_use_chat_message, {"anon", "service"}),
    "chat_status": (_chat_status, {"anon", "service"}),
    "request_more": (_request_more, {"anon", "service"}),
    "chat_reply": (_chat_reply, {"anon", "service"}),
    "chat_updates": (_chat_updates, {"anon", "service"}),
    "report_model_problem": (_report_model_problem, {"anon", "service"}),
    "live_owner_typed": (_live_owner_typed, {"service"}),
    "call_gui": (_call_gui, {"anon", "service"}),     # sql/19
    "call_answer": (_call_answer, {"service"}),
    "call_info": (_call_info, {"service"}),
    "call_status": (_call_status, {"anon", "service"}),  # sql/20
    "visitor_introduce": (_visitor_introduce, {"anon", "service"}),  # sql/22
    "visitor_me": (_visitor_me, {"anon", "service"}),
    "job_match_note": (_job_match_note, {"anon", "service"}),  # sql/25
    "use_background_call": (_use_background_call, {"service"}),  # sql/24
    "use_job_match": (_use_job_match, {"anon", "service"}),  # sql/23
    "job_match_log": (_job_match_log, {"anon", "service"}),
    "send_job_offer": (_send_job_offer, {"anon", "service"}),
    "send_feedback": (_send_feedback, {"anon", "service"}),  # sql/26
    "job_delete": (lambda db, p: _delete_row(db, "job_offers", p), {"service"}),  # sql/23
    "feedback_delete": (lambda db, p: _delete_row(db, "bot_feedback", p), {"service"}),  # sql/26
}


class _RpcCall:
    def __init__(self, client: FakeClient, name: str, params: dict[str, Any] | None) -> None:
        self._client, self._name, self._params = client, name, params or {}

    def execute(self) -> _Result:
        db, role = self._client.db, self._client.role
        db.log.append((role, self._name, "rpc"))
        if db.fail is not None and db.fail(role, self._name, "rpc"):
            raise FakeAPIError(f"simulated failure: {role} rpc {self._name}")
        if self._name not in RPCS or role not in RPCS[self._name][1]:
            raise FakeAPIError(f"Could not find the function public.{self._name}")
        out = RPCS[self._name][0](db, self._params)
        return _Result(copy.deepcopy(out))  # a scalar result comes back as itself, like PostgREST


def _rpc(self: FakeClient, name: str, params: dict[str, Any] | None = None) -> _RpcCall:
    return _RpcCall(self, name, params)


FakeClient.rpc = _rpc
