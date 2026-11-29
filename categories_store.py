# categories_store.py
"""The category tree for facts: Genre > Sub-genre > Item (PLAN.md section H).

    Food & Drink
      Food
        Dessert        <- fact: Q: what is my favourite dessert | A: Ice Cream
        Pizza topping

Owner-only: uses the admin client. The public key has no access to this table. The one public
read is load_public(), through the sql/08 function that returns only the categories on the path of
public active facts.
Rules enforced here: at most 3 levels, names up to 40 characters, no duplicate
names under the same parent, and a category can't be moved inside itself.
"""
from __future__ import annotations

import logging
import re
from typing import Any

from database import supabase, supabase_admin

logger = logging.getLogger(__name__)

_listeners: list = []


def add_listener(fn) -> None:
    """Call fn() whenever the tree or a fact's category changes (used to refresh cached words)."""
    _listeners.append(fn)


def _changed() -> None:
    for fn in list(_listeners):
        try:
            fn()
        except Exception:
            logger.exception("categories listener failed")

MAX_DEPTH = 3
MAX_NAME = 40
SEP = " › "
_SPLIT_RE = re.compile(r"\s*(?:>|›|»|/)\s*")


def _client():
    if supabase_admin is None:
        raise RuntimeError("Supabase admin client is not configured.")
    return supabase_admin


# ---------------------------------------------------------------------------
# Reading the tree
# ---------------------------------------------------------------------------
def load() -> dict[int, dict[str, Any]]:
    """All active categories by id."""
    rows = _client().table("categories").select("*").eq("status", "active").order("id").execute().data or []
    return {r["id"]: r for r in rows}


def load_public() -> dict[int, dict[str, Any]]:
    """Public view (publishable key): only categories on the path of PUBLIC active facts (sql/08).

    Never uses the admin key, so it works on the public site. Raises if the function is missing
    (sql/08 not run yet); callers then answer without categories.
    """
    if supabase is None:
        return {}
    rows = supabase.rpc("public_category_tree").execute().data or []
    return {r["id"]: {**r, "status": "active"} for r in rows}


def names_for(by_id: dict[int, dict[str, Any]], cat_id: int) -> list[str]:
    """Names from the top genre down to this category."""
    names: list[str] = []
    seen: set[int] = set()
    while cat_id is not None and cat_id in by_id and cat_id not in seen:
        seen.add(cat_id)
        names.append(by_id[cat_id]["name"])
        cat_id = by_id[cat_id]["parent_id"]
    return list(reversed(names))


def format_path(names: list[str]) -> str:
    return SEP.join(names)


def all_paths(audience: str) -> dict[int, str]:
    """category id -> 'Genre › Sub-genre › Item'. No default audience on purpose: "public" gets the
    public-safe tree (sql/08), "owner" the whole one."""
    by_id = load() if audience == "owner" else load_public()
    return {cid: format_path(names_for(by_id, cid)) for cid in by_id}


def _children(by_id: dict[int, dict[str, Any]]) -> dict[int | None, list[int]]:
    kids: dict[int | None, list[int]] = {}
    for cid, row in by_id.items():
        kids.setdefault(row["parent_id"], []).append(cid)
    for ids in kids.values():
        ids.sort(key=lambda i: by_id[i]["name"].lower())
    return kids


def _descendants(by_id: dict[int, dict[str, Any]], cat_id: int) -> set[int]:
    kids = _children(by_id)
    out: set[int] = set()
    stack = [cat_id]
    while stack:
        for child in kids.get(stack.pop(), []):
            if child not in out:
                out.add(child)
                stack.append(child)
    return out


def _height(by_id: dict[int, dict[str, Any]], cat_id: int) -> int:
    """Levels in the subtree rooted here (a leaf is 1)."""
    kids = _children(by_id).get(cat_id, [])
    return 1 + max((_height(by_id, k) for k in kids), default=0)


# ---------------------------------------------------------------------------
# Paths typed by a person or suggested by the model
# ---------------------------------------------------------------------------
def parse_path(text: str) -> tuple[list[str] | None, str]:
    """'Food & Drink > Food > Dessert' -> names. Returns (names, error)."""
    names = [" ".join(part.split()) for part in _SPLIT_RE.split(text or "")]
    names = [n for n in names if n]
    if not names:
        return None, "Type a category, for example: Food & Drink > Food > Dessert"
    if len(names) > MAX_DEPTH:
        return None, f"Use at most {MAX_DEPTH} levels (Genre > Sub-genre > Item)."
    for n in names:
        if len(n) > MAX_NAME:
            return None, f"'{n[:20]}…' is too long (max {MAX_NAME} characters)."
    return names, ""


def _child_named(by_id: dict[int, dict[str, Any]], parent_id: int | None, name: str) -> int | None:
    for cid, row in by_id.items():
        if row["parent_id"] == parent_id and row["name"].lower() == name.lower():
            return cid
    return None


def find_path(names: list[str]) -> int | None:
    """Exact path from the top. None if any step is missing."""
    by_id = load()
    parent: int | None = None
    for name in names:
        parent = _child_named(by_id, parent, name)
        if parent is None:
            return None
    return parent


def resolve(text: str) -> tuple[int | None, str]:
    """Find an existing category from a typed path, or from a single unique name."""
    names, err = parse_path(text)
    if names is None:
        return None, err
    cat_id = find_path(names)
    if cat_id is not None:
        return cat_id, ""
    if len(names) == 1:
        by_id = load()
        matches = [cid for cid, r in by_id.items() if r["name"].lower() == names[0].lower()]
        if len(matches) == 1:
            return matches[0], ""
        if len(matches) > 1:
            options = "; ".join(format_path(names_for(by_id, m)) for m in matches)
            return None, f"'{names[0]}' matches several categories. Type the full path: {options}"
    return None, f"I can't find the category '{format_path(names)}'. Use !categories to see the tree."


def ensure_path(names: list[str]) -> int:
    """Return the id of the deepest category on this path, creating any missing levels."""
    by_id = load()
    parent: int | None = None
    created = False
    for name in names:
        existing = _child_named(by_id, parent, name)
        if existing is None:
            row = _client().table("categories").insert(
                {"name": name, "parent_id": parent, "status": "active"}
            ).execute().data[0]
            by_id[row["id"]] = row
            existing = row["id"]
            created = True
        parent = existing
    assert parent is not None
    if created:
        _changed()
    return parent


# ---------------------------------------------------------------------------
# Editing the tree
# ---------------------------------------------------------------------------
def rename(cat_id: int, new_name: str) -> tuple[bool, str]:
    new_name = " ".join((new_name or "").split())
    if not new_name or len(new_name) > MAX_NAME:
        return False, f"The new name must be 1 to {MAX_NAME} characters."
    by_id = load()
    if cat_id not in by_id:
        return False, "That category no longer exists."
    sibling = _child_named(by_id, by_id[cat_id]["parent_id"], new_name)
    if sibling is not None and sibling != cat_id:
        return False, f"There is already a category called '{new_name}' in that place."
    old = format_path(names_for(by_id, cat_id))
    _client().table("categories").update({"name": new_name}).eq("id", cat_id).execute()
    by_id[cat_id]["name"] = new_name
    _changed()
    return True, f"✅ Renamed **{old}** → **{format_path(names_for(by_id, cat_id))}**."


def move(cat_id: int, new_parent_id: int | None) -> tuple[bool, str]:
    """Move a category (with everything under it). new_parent_id None = make it a top-level genre."""
    by_id = load()
    if cat_id not in by_id:
        return False, "That category no longer exists."
    if new_parent_id is not None:
        if new_parent_id not in by_id:
            return False, "The new parent no longer exists."
        if new_parent_id == cat_id or new_parent_id in _descendants(by_id, cat_id):
            return False, "A category can't be moved inside itself."
    depth_above = len(names_for(by_id, new_parent_id)) if new_parent_id is not None else 0
    if depth_above + _height(by_id, cat_id) > MAX_DEPTH:
        return False, f"That would make the tree deeper than {MAX_DEPTH} levels."
    clash = _child_named(by_id, new_parent_id, by_id[cat_id]["name"])
    if clash is not None and clash != cat_id:
        return False, f"'{by_id[cat_id]['name']}' already exists in that place."
    old = format_path(names_for(by_id, cat_id))
    _client().table("categories").update({"parent_id": new_parent_id}).eq("id", cat_id).execute()
    by_id[cat_id]["parent_id"] = new_parent_id
    _changed()
    return True, f"✅ Moved **{old}** → **{format_path(names_for(by_id, cat_id))}**."


# ---------------------------------------------------------------------------
# Putting facts in categories
# ---------------------------------------------------------------------------
def set_fact_category(fact_id: int, cat_id: int | None) -> None:
    _client().table("facts").update({"category_id": cat_id}).eq("id", fact_id).execute()
    _changed()


def assign_by_text(fact_id: int, text: str) -> tuple[bool, str, str | None]:
    """Owner typed a path for a fact; create missing levels. Returns (ok, message, path)."""
    names, err = parse_path(text)
    if names is None:
        return False, err, None
    rows = _client().table("facts").select("id").eq("id", fact_id).limit(1).execute().data
    if not rows:
        return False, f"I can't find fact #{fact_id}.", None
    cat_id = ensure_path(names)
    set_fact_category(fact_id, cat_id)
    path = format_path(names_for(load(), cat_id))
    return True, f"✅ Fact #{fact_id} is now filed under **{path}**.", path


# ---------------------------------------------------------------------------
# Showing the tree
# ---------------------------------------------------------------------------
_QA_ANSWER_RE = re.compile(r"\|\s*A:\s*(.+)$", re.DOTALL)


def _short(fact_text: str, limit: int = 40) -> str:
    match = _QA_ANSWER_RE.search(fact_text or "")
    text = (match.group(1) if match else fact_text or "").strip().replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def render_tree(facts: list[dict[str, Any]]) -> str:
    """Text tree with the facts under each category (so fact ids are easy to find)."""
    by_id = load()
    kids = _children(by_id)
    per_cat: dict[int, list[dict[str, Any]]] = {}
    loose = 0
    for f in facts:
        cid = f.get("category_id")
        if cid in by_id:
            per_cat.setdefault(cid, []).append(f)
        else:
            loose += 1
    if not by_id:
        return (
            "📂 No categories yet. They are created automatically when you teach an answer, "
            "or file a fact yourself with `!setcat <fact id> = Genre > Sub-genre > Item`."
        )
    lines = ["📂 **Categories**"]

    def walk(parent: int | None, depth: int) -> None:
        for cid in kids.get(parent, []):
            lines.append(f"{'    ' * depth}• **{by_id[cid]['name']}**")
            for f in per_cat.get(cid, []):
                lines.append(f"{'    ' * (depth + 1)}◦ #{f['id']} {_short(f['text'])}")
            walk(cid, depth + 1)

    walk(None, 0)
    if loose:
        lines.append(f"_{loose} fact(s) have no category yet._")
    return "\n".join(lines)


def outline() -> str:
    """Compact indented list of the existing tree, for the model prompt."""
    by_id = load()
    kids = _children(by_id)
    lines: list[str] = []

    def walk(parent: int | None, depth: int) -> None:
        for cid in kids.get(parent, []):
            lines.append("  " * depth + "- " + by_id[cid]["name"])
            walk(cid, depth + 1)

    walk(None, 0)
    return "\n".join(lines) or "(empty)"
