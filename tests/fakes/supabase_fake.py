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
        "chat_usage": {"used": lambda: 0, "extra": lambda: 0, "unlimited": lambda: False},
        "chat_usage_daily": {"used": lambda: 0, "extra": lambda: 0},
        "chat_limit_settings": {"per_session_daily": lambda: 20, "global_daily": lambda: 200,
                                "monthly_budget": lambda: 3000, "max_open_requests": lambda: 10},
        "limit_requests": {"status": lambda: "pending", "review_message_id": lambda: None,
                           "decided_at": lambda: None, "created_at": now},
        "bot_status": {"state": lambda: "quit", "last_seen": lambda: None, "note": lambda: None,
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
    "analytics_log": {"read": lambda r: True, "insert": lambda r: r.get("event_type") == "Visitor Chat"},
    # sql/09: insert only, and only these columns (column grant); the rest take their defaults.
    "visitor_questions": {"insert": lambda r: set(r) <= {"question", "kind"}
                          and 1 <= len(str(r.get("question", "")).strip()) <= 500
                          and r.get("kind") in (None, "no_info", "not_understood")},
    # categories, proposals, unknown_terms, bot_status, chat_* and limit_requests (sql/11): no policies.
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
                if r.get("id") == self._values.get("id"):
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


def _use_chat_message(db: FakeDB, params: dict[str, Any]) -> list[dict[str, Any]]:
    """sql/11, line by line (keep the two in step)."""
    import limits_store
    session = params.get("p_session")
    if not isinstance(session, str) or not re.fullmatch(r"[A-Za-z0-9-]{8,64}", session):
        raise FakeAPIError("invalid session id")
    settings = next((r for r in db.rows("chat_limit_settings") if r.get("id") == 1), None)
    if settings is None:
        settings = db._insert("chat_limit_settings", {"id": 1})
        settings = db.rows("chat_limit_settings")[0]
    d = limits_store.today().isoformat()
    g = next((r for r in db.rows("chat_usage_daily") if r["day"] == d), None) or \
        db.rows("chat_usage_daily")[db._insert("chat_usage_daily", {"day": d}) and -1]
    u = next((r for r in db.rows("chat_usage") if r["session_id"] == session and r["day"] == d), None) or \
        db.rows("chat_usage")[db._insert("chat_usage", {"session_id": session, "day": d}) and -1]
    month_start = d[:8] + "01"
    month_used = sum(r["used"] for r in db.rows("chat_usage_daily") if month_start <= r["day"] <= d)
    allowed = settings["per_session_daily"] + u["extra"]

    def result(status, req="none", used=None):
        return [{"status": status, "request": req, "used": u["used"] if used is None else used, "allowed": allowed}]

    def request(kind, sess):
        mine = [r for r in db.rows("limit_requests") if r["kind"] == kind and r.get("session_id") == sess and r["day"] == d]
        if any(r["status"] == "pending" for r in mine):
            return "pending"
        if any(r["status"] == "denied" for r in mine):
            return "denied"
        if kind == "session" and sum(r["status"] == "pending" for r in db.rows("limit_requests")) >= settings["max_open_requests"]:
            return "none"
        db._insert("limit_requests", {"kind": kind, "session_id": sess, "day": d,
                                      "used": g["used"] if kind == "global" else u["used"]})
        return "pending"

    if month_used >= settings["monthly_budget"]:
        return result("monthly_budget")
    if g["used"] >= settings["global_daily"] + g["extra"]:
        return result("global_limit", request("global", None))
    if not u["unlimited"] and u["used"] >= allowed:
        return result("session_limit", request("session", session))
    u["used"] += 1
    g["used"] += 1
    return result("ok", used=u["used"])


# name -> (function(db, params), roles allowed to call it)
RPCS: dict[str, tuple[Callable[..., list[dict[str, Any]]], set[str]]] = {
    "public_category_tree": (lambda db, params: _public_category_tree(db), {"anon", "service"}),
    "use_chat_message": (_use_chat_message, {"anon", "service"}),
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
        return _Result(copy.deepcopy(RPCS[self._name][0](db, self._params)))


def _rpc(self: FakeClient, name: str, params: dict[str, Any] | None = None) -> _RpcCall:
    return _RpcCall(self, name, params)


FakeClient.rpc = _rpc
