# owner_data.py
"""What the owner dashboard shows: reads the tables and counts. No writing, no model calls, no Streamlit.

Visitors stay anonymous here: names and companies are read only to leave the owner's own test visits out,
and no session id, job scope or contact detail is returned.
"""
from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

import database
import categories_store
import facts_store
import freshness
import limits_store
import proposals_store
import twin_core
import twin_write
import vocab
import weekly_report

logger = logging.getLogger(__name__)

PAGE = 1000
FEW = 2                  # a topic with at most this many facts is a gap
NOT_FILED = "Not filed"
VIS = {"public": "Public", "owner_only": "Owner only"}


@dataclass
class Snapshot:
    """Every table once. A table that can't be read is empty, and named in `missing`."""
    facts: list[dict[str, Any]] = field(default_factory=list)
    categories: dict[int, dict[str, Any]] = field(default_factory=dict)
    words: list[dict[str, Any]] = field(default_factory=list)
    cards: list[dict[str, Any]] = field(default_factory=list)
    questions: list[dict[str, Any]] = field(default_factory=list)
    messages: list[dict[str, Any]] = field(default_factory=list)  # visitors' own, without tests and job texts
    requirements: list[dict[str, Any]] = field(default_factory=list)
    calls: list[dict[str, Any]] = field(default_factory=list)
    matches: int = 0
    offers: int = 0
    feedback: int = 0        # sent in the period (sql/26); the text and contact are never read here
    feedback_open: int = 0   # any period, not marked Done
    missing: list[str] = field(default_factory=list)


def _table(name: str) -> Any:
    return database.supabase_admin.table(name)


def _rows(table: str, columns: str, narrow=lambda q: q) -> list[dict[str, Any]]:
    """All matching rows, a page at a time (the database returns at most 1,000 at once)."""
    out: list[dict[str, Any]] = []
    last = 0
    while True:
        page = narrow(_table(table).select(columns)).gt("id", last).order("id").limit(PAGE).execute().data or []
        out += page
        if len(page) < PAGE:
            return out
        last = page[-1]["id"]


def load(days: int = 30) -> Snapshot:
    if database.supabase_admin is None:
        raise RuntimeError("SUPABASE_SERVICE_KEY is missing in .env.")
    snap = Snapshot()
    first = limits_store.today() - timedelta(days=days - 1)
    since = first.isoformat()

    def read(name: str, fn) -> Any:
        try:
            return fn()
        except Exception as exc:
            logger.warning("Dashboard: %s could not be read (%s)", name, type(exc).__name__)
            snap.missing.append(name)
            return []

    def by_day(table: str, columns: str) -> list[dict[str, Any]]:
        return _rows(table, columns, lambda q: q.gte("day", since))

    snap.facts = read("facts", lambda: _rows(
        "facts", "id, text, topic, visibility, status, created_at, supersedes_id, category_id"))
    tree = read("categories", lambda: _rows("categories", "id, name, parent_id, status"))
    snap.categories = {c["id"]: c for c in tree if c["status"] == "active"}
    snap.words = read("unknown words", lambda: _rows(
        "unknown_terms", "id, term, seen_count, status, example_question, updated_at"))
    snap.cards = read("cards", lambda: _rows(
        "proposals", "id, kind, payload, status, created_at, expires_at, resolved_at"))
    snap.questions = read("visitor questions", lambda: _rows(
        "visitor_questions", "id, question, status, proposal_id, created_at",
        lambda q: q.gte("created_at", weekly_report._edge(first))))
    snap.requirements = read("requirements", lambda: by_day("match_requirements", "id, day, requirement, status"))
    people = read("visitors", lambda: _table("visitors").select("session_id, name, company").limit(PAGE).execute().data or [])
    tests = {p["session_id"] for p in people
             if any((p.get(k) or "").strip().lower() in weekly_report._TEST_NAMES for k in ("name", "company"))}

    rows = read("chat messages", lambda: by_day("chat_messages", "id, session_id, day, role, text, created_at"))
    rows = [r for r in rows if r["role"] == "visitor" and r["session_id"] not in tests]
    jobs = {(r["session_id"], r["created_at"]) for r in rows if r["text"].startswith(weekly_report._JOB_MARK)}
    numbers: dict[str, int] = {}  # a number instead of the session id
    for r in rows:
        if (r["session_id"], r["created_at"]) not in jobs and not weekly_report._is_test(r["text"]):
            number = numbers.setdefault(r["session_id"], len(numbers) + 1)
            snap.messages.append({"visitor": number, "day": str(r["day"]), "text": r["text"]})

    usage = read("chat usage", lambda: _table("chat_usage").select("session_id, day, job_matches, job_offers")
                 .gte("day", since).limit(PAGE).execute().data or [])
    usage = [u for u in usage if u["session_id"] not in tests]
    snap.matches = sum(u.get("job_matches") or 0 for u in usage)
    snap.offers = sum(u.get("job_offers") or 0 for u in usage)
    notes = read("feedback", lambda: weekly_report.feedback(tests))
    snap.feedback = sum(str(f["day"]) >= since for f in notes)
    snap.feedback_open = sum(f["status"] != "done" for f in notes)
    snap.calls = read("background calls", lambda: _table("background_usage").select("day, used")
                      .gte("day", since).limit(PAGE).execute().data or [])
    return snap


def _day(stamp: Any) -> date:
    return datetime.fromisoformat(str(stamp).replace("Z", "+00:00")).astimezone(limits_store.MALAYSIA).date()


def _line(text: str, limit: int = 200) -> str:
    return " ".join((text or "").split())[:limit]


def active(snap: Snapshot) -> list[dict[str, Any]]:
    return [f for f in snap.facts if f["status"] == "active"]


# --- facts ----------------------------------------------------------------------------------------------
def by_topic(snap: Snapshot) -> list[dict[str, Any]]:
    """Every topic, also the empty ones; the most facts first."""
    counts = Counter((f["topic"], f["visibility"]) for f in active(snap))
    out = [{"Topic": t, "Public": counts[(t, "public")], "Owner only": counts[(t, "owner_only")]}
           for t in facts_store.TOPICS]
    return sorted(out, key=lambda r: -(r["Public"] + r["Owner only"]))


def gaps(snap: Snapshot) -> list[str]:
    counts = Counter(f["topic"] for f in active(snap))
    return [f"{t} ({counts[t]})" for t in sorted(facts_store.TOPICS, key=lambda t: counts[t]) if counts[t] <= FEW]


def growth(snap: Snapshot) -> list[dict[str, Any]]:
    """Facts saved per week, new ones and new versions of older ones; quiet weeks count as 0."""
    saved = [f for f in snap.facts if f["status"] in ("active", "superseded")]
    if not saved:
        return []
    weeks = Counter((weekly_report.monday(_day(f["created_at"])), f.get("supersedes_id") is not None) for f in saved)
    week, end = min(w for w, _ in weeks), weekly_report.monday(limits_store.today())
    out = []
    while week <= end:
        out.append({"Week": f"{week.day} {week:%b %Y}", "New": weeks[(week, False)], "New version": weeks[(week, True)]})
        week += timedelta(days=7)
    return out


def path_of(snap: Snapshot, fact: dict[str, Any]) -> list[str]:
    """['Food & Drink', 'Food', 'Dessert'], or ['Not filed', topic]."""
    names = categories_store.names_for(snap.categories, fact["category_id"]) if fact.get("category_id") else []
    return names or [NOT_FILED, fact["topic"]]


def category_tree(snap: Snapshot) -> list[dict[str, Any]]:
    """Nested {name, value, children}, sized by active facts."""
    root: dict[str, Any] = {}
    for f in active(snap):
        level = root
        for name in path_of(snap, f):
            entry = level.setdefault(name, {"n": 0, "kids": {}})
            entry["n"] += 1
            level = entry["kids"]

    def build(level: dict[str, Any]) -> list[dict[str, Any]]:
        rows = []
        for name, entry in sorted(level.items(), key=lambda kv: (kv[0] == NOT_FILED, -kv[1]["n"], kv[0])):
            row: dict[str, Any] = {"name": name, "value": entry["n"]}
            if entry["kids"]:
                row["children"] = build(entry["kids"])
            rows.append(row)
        return rows
    return build(root)


def all_paths(snap: Snapshot) -> list[str]:
    """Every category on the map, whole branches too."""
    out = set()
    for f in active(snap):
        names = path_of(snap, f)
        out |= {categories_store.SEP.join(names[:i]) for i in range(1, len(names) + 1)}
    return sorted(out)


def fact_table(snap: Snapshot, topics=(), visibility: str | None = None, status: str = "active",
               path: str = "", words: str = "") -> list[dict[str, Any]]:
    """Newest number first. `words`: words in the text, or fact numbers (18 or #18)."""
    out = []
    for f in snap.facts:
        where = categories_store.SEP.join(path_of(snap, f))
        text = " ".join(f["text"].split())
        if status != "all" and f["status"] != status:
            continue
        if (topics and f["topic"] not in topics) or (visibility and f["visibility"] != visibility):
            continue
        if path and where != path and not where.startswith(path + categories_store.SEP):
            continue
        if not all(w in text.lower() or w.lstrip("#") == str(f["id"]) for w in words.lower().split()):
            continue
        out.append({"#": f["id"], "Fact": text, "Topic": f["topic"], "Who": VIS.get(f["visibility"], f["visibility"]),
                    "Category": where, "Status": f["status"], "Saved": _day(f["created_at"])})
    return sorted(out, key=lambda r: -r["#"])


def to_check(snap: Snapshot) -> list[dict[str, Any]]:
    """Facts the monthly check (M3.6) would ask about now."""
    said: dict[int, date] = {}
    for c in snap.cards:
        p = c.get("payload") or {}
        if p.get("action") == "fresh" and c["status"] == "approved" and c.get("resolved_at"):
            said[p["target_id"]] = max(said.get(p["target_id"], date.min), _day(c["resolved_at"]))
    items = [freshness.judge(f, max(_day(f["created_at"]), said.get(f["id"], date.min))) for f in active(snap)]
    items = sorted(filter(None, items), key=lambda i: (i.rank, i.checked))
    return [{"#": i.fact["id"], "Fact": i.fact["text"], "Why": i.why} for i in items]


# --- review ---------------------------------------------------------------------------------------------
def waiting_cards(snap: Snapshot) -> list[dict[str, Any]]:
    return [{"Card": twin_write._pending_line(c).replace("**", "").replace("`", ""),
             "Asked": _day(c["created_at"]), "Closes": _day(c["expires_at"])}
            for c in snap.cards if c["status"] == "pending" and not proposals_store.is_expired(c)]


def decided(snap: Snapshot) -> dict[str, int]:
    counts = Counter(c["status"] for c in snap.cards)
    return {"Saved or confirmed": counts["approved"], "Cancelled": counts["cancelled"],
            "Ignored by itself": counts["expired"]}


def word_table(snap: Snapshot, status: str) -> list[dict[str, Any]]:
    return [{"Word": w["term"], "Seen": w["seen_count"], "Asked in": _line(w.get("example_question") or ""),
             "Last": _day(w["updated_at"])}
            for w in sorted(snap.words, key=lambda w: -(w["seen_count"] or 0)) if w["status"] == status]


# --- visitors -------------------------------------------------------------------------------------------
def visitors(snap: Snapshot) -> int:
    return len({m["visitor"] for m in snap.messages})


def calls_today(snap: Snapshot) -> int:
    return sum(c["used"] for c in snap.calls if str(c["day"]) == limits_store.today().isoformat())


def per_day(snap: Snapshot, days: int) -> list[dict[str, Any]]:
    counts = Counter(m["day"] for m in snap.messages)
    start = limits_store.today() - timedelta(days=days - 1)
    return [{"Day": f"{d.day} {d:%b}", "Messages": counts[d.isoformat()]}
            for d in (start + timedelta(days=i) for i in range(days))]


def asked_topics(snap: Snapshot) -> list[dict[str, Any]]:
    """What the questions were about; one question may be about several topics."""
    counts: Counter[str] = Counter()
    for m in snap.messages:
        if weekly_report._worth_counting(m["text"]):
            counts.update(vocab.analyze(m["text"], "owner").topics or {"no topic found"})
    return [{"Topic": t, "Questions": n} for t, n in counts.most_common()]


def asked_most(snap: Snapshot) -> list[dict[str, Any]]:
    counts: Counter[str] = Counter()
    wording: dict[str, str] = {}
    for m in snap.messages:
        key = twin_core.visitor_question_key(m["text"])
        if key and weekly_report._worth_counting(m["text"]):
            counts[key] += 1
            wording.setdefault(key, _line(m["text"]))
    return [{"Question": wording[k], "Times": n} for k, n in counts.most_common(50)]


def unanswered(snap: Snapshot) -> list[dict[str, Any]]:
    """Questions the site had no fact for, and what became of their card."""
    state = {"approved": "answered", "cancelled": "you ignored it", "expired": "not decided in time",
             "pending": "card still open"}
    cards = {c["id"]: c for c in snap.cards}
    out: dict[str, dict[str, Any]] = {}
    for q in snap.questions:
        if q["status"] == "skipped" or not weekly_report._worth_counting(q["question"]):
            continue
        card = cards.get(q.get("proposal_id"))
        row = out.setdefault(twin_core.visitor_question_key(q["question"]),
                             {"Question": _line(q["question"]), "Times": 0, "State": "", "Last": date.min})
        row["Times"] += 1
        row["Last"] = max(row["Last"], _day(q["created_at"]))
        row["State"] = state.get(card["status"], "") if card else "no card yet"
    return sorted(out.values(), key=lambda r: -r["Times"])


def looked_for(snap: Snapshot) -> list[dict[str, Any]]:
    """What interviewers looked for with A good fit?, and how it matched the notes."""
    names = {"supported": "In the notes", "partly": "Close", "no_info": "Not mentioned"}
    rows: dict[str, dict[str, Any]] = {}
    for r in snap.requirements:
        row = rows.setdefault(r["requirement"].lower(), {"Requirement": r["requirement"], **dict.fromkeys(names.values(), 0)})
        row[names[r["status"]]] += 1
    return sorted(rows.values(), key=lambda r: (-r["Not mentioned"], -r["Close"], r["Requirement"].lower()))
