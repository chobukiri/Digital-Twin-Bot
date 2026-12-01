# fact_browser.py
"""The fact browser's logic (no Discord code): which facts a screen shows, and what it says.

The browser is two screens on ONE message that is edited in place:
  * the list: a topic menu, a menu to open a fact, Previous / Next, a public/private filter, Search,
    Add a fact, Close;
  * one fact: Edit, Make public / Make owner only, Delete, Change category, Back.

Nothing is remembered on the server: the screen's state (topic, filter, page, search) is written into
every button's custom_id, so the browser keeps working after a restart. The changes themselves are
made through the existing cards (twin_write), with their confirm steps and history.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

import categories_store
import facts_store
import twin_core

PAGE_SIZE = 8
TOPIC_CHOICES = ("all", *facts_store.TOPICS)
VIS_CYCLE = ("a", "p", "o")  # all -> public only -> owner only -> all
VIS_FILTER = {"a": None, "p": "public", "o": "owner_only"}
VIS_WORD = {"a": "all facts", "p": "public only", "o": "owner only"}
MAX_QUERY = 30
_QUERY_OK = re.compile(r"[^a-z0-9 ]+")


def clean_query(text: str | None) -> str:
    """A search word as it is kept in a button id: letters, digits and single spaces, 30 at most."""
    return " ".join(_QUERY_OK.sub(" ", (text or "").lower()).split())[:MAX_QUERY].strip()


@dataclass(frozen=True)
class Screen:
    topic: str = "all"
    vis: str = "a"
    page: int = 0
    query: str = ""

    def encode(self) -> str:
        """e.g. '3.p.1.pizza+topping'. No ':' or '|', so it fits in a custom_id."""
        return f"{TOPIC_CHOICES.index(self.topic)}.{self.vis}.{self.page}.{self.query.replace(' ', '+')}"

    @classmethod
    def decode(cls, text: str | None) -> "Screen":
        """Tolerant: anything unreadable becomes the default screen."""
        parts = (text or "").split(".", 3)
        try:
            topic = TOPIC_CHOICES[int(parts[0])]
            vis = parts[1] if parts[1] in VIS_CYCLE else "a"
            page = max(0, int(parts[2]))
            query = clean_query(parts[3].replace("+", " ")) if len(parts) > 3 else ""
        except (ValueError, IndexError):
            return cls()
        return cls(topic, vis, page, query)

    def with_(self, **changes: Any) -> "Screen":
        values = {"topic": self.topic, "vis": self.vis, "page": self.page, "query": self.query, **changes}
        return Screen(**values)

    def next_filter(self) -> "Screen":
        return self.with_(vis=VIS_CYCLE[(VIS_CYCLE.index(self.vis) + 1) % len(VIS_CYCLE)], page=0)


def plain(text: str) -> str:
    """One line: 'Q: favourite dessert | A: Ice Cream' reads as 'favourite dessert: Ice Cream'."""
    text = " ".join((text or "").split())
    question = twin_core.question_of(text)
    return f"{question}: {text.split('| A:', 1)[-1].strip()}" if question else text


def short(text: str, limit: int) -> str:
    text = plain(text)
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


@dataclass
class Page:
    rows: list[dict[str, Any]]
    total: int      # facts matching the screen's filters
    all_total: int  # active facts in all
    page: int       # the page shown (0-based, clamped)
    pages: int


def load(screen: Screen) -> Page:
    """The facts for a screen: filtered, sorted by topic then number, and cut into pages."""
    rows = facts_store.list_facts(status="active", visibility=VIS_FILTER[screen.vis],
                                  topic=None if screen.topic == "all" else screen.topic)
    everything = len(rows) if screen.vis == "a" and screen.topic == "all" else None
    if screen.query:
        words = screen.query.split()
        rows = [r for r in rows if all(w in plain(r["text"]).lower() or w == str(r["id"]) for w in words)]  # a word or its number
    rows = sorted(rows, key=lambda r: (r["topic"], r["id"]))
    pages = max(1, -(-len(rows) // PAGE_SIZE))
    page = min(screen.page, pages - 1)
    shown = rows[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]
    if everything is None:
        everything = len(facts_store.list_facts(status="active"))
    return Page(shown, len(rows), everything, page, pages)


def get_active(fact_id: int) -> dict[str, Any] | None:
    fact = facts_store.get_fact(fact_id)
    return fact if fact and fact.get("status") == "active" else None


def category_path(fact: dict[str, Any]) -> str | None:
    """The fact's category as 'Genre › Sub-genre › Item', or None (no category, or table missing)."""
    if not fact.get("category_id"):
        return None
    try:
        return categories_store.all_paths("owner").get(fact["category_id"])
    except Exception:
        return None


def icon(fact: dict[str, Any]) -> str:
    return "🌐" if fact.get("visibility") == "public" else "🔒"


def list_text(screen: Screen, page: Page) -> str:
    where = "all topics" if screen.topic == "all" else screen.topic
    head = (f"📚 **Fact browser** · {where} · {VIS_WORD[screen.vis]}"
            + (f" · matching “{screen.query}”" if screen.query else ""))
    if not page.rows:
        none = "No facts match. Change the topic or filter, or press **Add a fact**."
        return f"{head}\n{none}\n_{page.all_total} active fact(s) in all._"
    lines = [head, f"{page.total} fact(s) · page {page.page + 1} of {page.pages} · 🌐 public · 🔒 owner only", ""]
    for f in page.rows:
        topic = "" if screen.topic != "all" else f" _{f['topic']}_"
        lines.append(f"{icon(f)} `#{f['id']}`{topic} {short(f['text'], 120)}")
    lines.append("\n_Open one with the menu below to edit, hide, share, delete or file it._")
    return "\n".join(lines)[:1990]


def detail_text(fact: dict[str, Any]) -> str:
    path = category_path(fact)
    where = "public (visitors can see it)" if fact["visibility"] == "public" else "owner only (visitors can't see it)"
    text = " ".join((fact["text"] or "").split())
    lines = [
        f"{icon(fact)} **Fact #{fact['id']}** · {fact['topic']} · {where}",
        f"> {text[:1400] + '…' if len(text) > 1400 else text}",
        f"📂 {path}" if path else "📂 no category yet (use **Change category**)",
    ]
    if fact.get("created_at"):
        lines.append(f"Saved {str(fact['created_at'])[:10]}" + (f" · replaces #{fact['supersedes_id']}"
                                                                if fact.get("supersedes_id") else ""))
    return "\n".join(lines)[:1990]
