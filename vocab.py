# vocab.py
"""Word understanding for the Digital Twin (PLAN.md sections A.2, D, E).

    question --tokenize--> words --aliases (D)--> known terms --keyword map--> topics

* TOPIC_KEYWORDS is the built-in starting vocabulary (step 3).
* term_aliases holds words the owner has taught ("job" -> "internship").
* unknown_terms holds words the bot could not place, for `!unknown` review.

Pure functions here never call the language model.
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from database import supabase, supabase_admin
from facts_store import TOPICS

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Built-in keyword map: topic -> words/phrases that point at it.
# A keyword may point at more than one topic.
# ---------------------------------------------------------------------------
TOPIC_KEYWORDS: dict[str, tuple[str, ...]] = {
    "projects": (
        "project", "projects", "app", "apps", "application", "game", "games",
        "build", "built", "made", "make", "create", "created", "portfolio",
        "repo", "repos", "repository", "repositories", "github", "ar", "vr",
        "augmented reality", "virtual reality", "unity", "unreal", "flutter",
        "fps", "mutation", "fps-mutation", "expense", "expenses", "tracker",
        "automotive", "car", "cars", "vehicle", "showroom", "digital twin",
        "twin", "bot", "discord", "simulation", "racing", "driving",
        "final year project", "fyp", "shooter",
    ),
    "experience": (
        "experience", "experiences", "worked", "work", "working", "job", "jobs",
        "internship", "internships", "team", "teamwork", "role", "responsibility",
        "workflow", "workflows",
    ),
    "education": (
        "education", "study", "studies", "studying", "student", "school",
        "university", "uni", "college", "degree", "course", "major", "semester",
        "graduate", "graduation", "final year", "diploma", "digital media",
    ),
    "skills": (
        "skill", "skills", "language", "languages", "programming", "code",
        "coding", "stack", "tech", "technology", "technologies", "tool", "tools",
        "framework", "frameworks", "engine", "engines", "sdk", "sdks", "c#",
        "c++", "python", "swift", "swiftui", "dart", "sql", "blender", "maya",
        "arkit", "realitykit", "ar foundation", "streamlit", "supabase",
        "good at", "expertise", "proficient", "usdz",
    ),
    "availability": (
        "available", "availability", "internship", "intern", "interns",
        "start", "starting", "hire", "hiring", "recruit", "duration", "months",
        "weeks", "when can", "open to",
    ),
    "contact": (
        "contact", "email", "reach", "phone number", "linkedin", "connect",
        "get in touch",
    ),
    "personal": (
        "name", "who", "yourself", "about you", "based", "location", "country",
        "live", "lives", "from", "malaysia", "hobby", "hobbies", "setup",
        "hardware", "pc", "computer", "device", "devices", "prefer",
        "preference", "preferences", "like", "likes", "personality",
        "background", "github username",
    ),
}


def _build_keyword_index() -> dict[str, set[str]]:
    index: dict[str, set[str]] = {}
    for topic, words in TOPIC_KEYWORDS.items():
        index.setdefault(topic, set()).add(topic)
        for w in words:
            index.setdefault(w, set()).add(topic)
    return index


KEYWORD_TOPICS: dict[str, set[str]] = _build_keyword_index()
MAX_PHRASE_WORDS = 3

STOPWORDS = frozenset("""
a an the and or but if of to in on at by for with about as into from up down over
is are was were be been being am do does did done have has had having can could
will would shall should may might must i me my mine we us our you your yours he him
his she her hers it its they them their this that these those there here what which
who whom whose when where why how any some all each every no not only own same so
than too very just also please tell know want wanna gonna give show let lets
gui shi jun gui's anything something thing things much many more most really
""".split())

SMALL_TALK = frozenset("""
hi hello hey hiya yo sup morning afternoon evening night good thanks thank thx ty
bye goodbye cya ok okay cool nice great awesome lol haha cheers welcome
""".split())

_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9#+]*(?:[-'][a-z0-9]+)*")


def tokenize(text: str) -> list[str]:
    words = _TOKEN_RE.findall((text or "").lower())
    return [w[:-2] if w.endswith("'s") else w for w in words]


def normalize_term(text: str) -> str:
    return " ".join(tokenize(text))


# ---------------------------------------------------------------------------
# Aliases (D)
# ---------------------------------------------------------------------------
_ALIAS_TTL_SEC = 60
_alias_cache: dict[str, tuple[float, dict[str, str]]] = {}


def invalidate_alias_cache() -> None:
    _alias_cache.clear()


def load_aliases(audience: str = "owner") -> dict[str, str]:
    """Active aliases only. The public audience reads through the publishable key."""
    cached = _alias_cache.get(audience)
    if cached and time.monotonic() - cached[0] < _ALIAS_TTL_SEC:
        return cached[1]
    client = supabase_admin if audience == "owner" else supabase
    mapping: dict[str, str] = {}
    if client is not None:
        try:
            rows = (
                client.table("term_aliases").select("alias, canonical")
                .eq("status", "active").execute().data or []
            )
            mapping = {normalize_term(r["alias"]): normalize_term(r["canonical"]) for r in rows}
        except Exception as exc:
            logger.warning("Could not load term_aliases (did you run sql/03?): %s", exc)
    _alias_cache[audience] = (time.monotonic(), mapping)
    return mapping


def topics_for_term(term: str) -> set[str]:
    """Topics a canonical term points at (a topic name points at itself)."""
    return set(KEYWORD_TOPICS.get(normalize_term(term), set()))


def validate_canonical(term: str) -> str | None:
    """A canonical term must be a topic or a built-in keyword. Returns it normalised."""
    norm = normalize_term(term)
    return norm if norm in KEYWORD_TOPICS else None


def validate_alias(alias: str) -> tuple[str | None, str]:
    """Returns (normalised alias, error message)."""
    norm = normalize_term(alias)
    if not norm:
        return None, "The word is empty."
    if len(norm.split()) > MAX_PHRASE_WORDS:
        return None, f"Use at most {MAX_PHRASE_WORDS} words."
    if norm in KEYWORD_TOPICS:
        return None, f"'{norm}' is already a built-in keyword, so it doesn't need an alias."
    if all(w in STOPWORDS for w in norm.split()):
        return None, f"'{norm}' is too common a word to use as an alias."
    return norm, ""


def add_alias(alias: str, canonical: str, created_by: str = "owner") -> dict[str, Any]:
    """Store an ACTIVE alias. Any earlier active meaning of the same word is kept as 'rejected'."""
    norm_alias, err = validate_alias(alias)
    if not norm_alias:
        raise ValueError(err)
    norm_canonical = validate_canonical(canonical)
    if not norm_canonical:
        raise ValueError(f"'{canonical}' is not a known topic or keyword.")
    if supabase_admin is None:
        raise RuntimeError("Supabase admin client is not configured.")
    supabase_admin.table("term_aliases").update({"status": "rejected"}).eq("status", "active").ilike(
        "alias", norm_alias
    ).execute()
    row = supabase_admin.table("term_aliases").insert({
        "alias": norm_alias,
        "canonical": norm_canonical,
        "status": "active",
        "created_by": created_by,
    }).execute().data[0]
    invalidate_alias_cache()
    return row


# ---------------------------------------------------------------------------
# Analysis of a question
# ---------------------------------------------------------------------------
@dataclass
class Analysis:
    topics: set[str] = field(default_factory=set)
    matched: list[tuple[str, str]] = field(default_factory=list)  # (phrase as written, canonical)
    unknown: list[str] = field(default_factory=list)              # meaningful words not understood
    small_talk: bool = False


def _is_meaningful(word: str) -> bool:
    return (
        word not in STOPWORDS
        and word not in SMALL_TALK
        and not word.isdigit()
        and (len(word) >= 3 or any(c in word for c in "#+"))
    )


def analyze(text: str, audience: str = "owner") -> Analysis:
    tokens = tokenize(text)
    result = Analysis()
    aliases = load_aliases(audience)
    leftovers: list[str] = []
    i = 0
    while i < len(tokens):
        for n in range(min(MAX_PHRASE_WORDS, len(tokens) - i), 0, -1):
            phrase = " ".join(tokens[i:i + n])
            canonical = aliases.get(phrase)
            if canonical is None and phrase in KEYWORD_TOPICS:
                canonical = phrase
            if canonical is not None:
                topics = topics_for_term(canonical)
                if topics:
                    result.topics |= topics
                    result.matched.append((phrase, canonical))
                    i += n
                    break
        else:
            leftovers.append(tokens[i])
            i += 1

    # Small talk only when nothing matched (so "what is Gui good at" is NOT small talk).
    if not result.topics and tokens and any(t in SMALL_TALK for t in tokens) and all(
        t in SMALL_TALK or t in STOPWORDS for t in tokens
    ):
        result.small_talk = True
        return result

    if not result.topics:
        seen: list[str] = []
        for w in leftovers:
            if _is_meaningful(w) and w not in seen:
                seen.append(w)
        result.unknown = seen[:3]
    return result


# ---------------------------------------------------------------------------
# Not-understood queue (E)
# ---------------------------------------------------------------------------
def record_unknown_terms(terms: list[str], question: str, source: str = "owner") -> None:
    if supabase_admin is None or not terms:
        return
    now = datetime.now(timezone.utc).isoformat()
    for term in terms:
        try:
            existing = (
                supabase_admin.table("unknown_terms").select("id, seen_count")
                .eq("status", "pending").ilike("term", term).limit(1).execute().data
            )
            if existing:
                supabase_admin.table("unknown_terms").update({
                    "seen_count": existing[0]["seen_count"] + 1,
                    "updated_at": now,
                }).eq("id", existing[0]["id"]).execute()
            else:
                supabase_admin.table("unknown_terms").insert({
                    "term": term,
                    "example_question": question[:300],
                    "source": source,
                }).execute()
        except Exception as exc:
            logger.warning("Could not record unknown term %r: %s", term, exc)


def list_pending_unknown(limit: int = 5) -> list[dict[str, Any]]:
    if supabase_admin is None:
        return []
    return (
        supabase_admin.table("unknown_terms").select("*").eq("status", "pending")
        .order("seen_count", desc=True).order("id").limit(limit).execute().data or []
    )


def get_unknown(term_id: int) -> dict[str, Any] | None:
    if supabase_admin is None:
        return None
    rows = supabase_admin.table("unknown_terms").select("*").eq("id", term_id).limit(1).execute().data
    return rows[0] if rows else None


def resolve_unknown(term_id: int, status: str, mapped_to: str | None = None) -> bool:
    """Atomically move a pending term to mapped/ignored. False if it was already resolved."""
    if supabase_admin is None:
        return False
    rows = (
        supabase_admin.table("unknown_terms")
        .update({
            "status": status,
            "mapped_to": mapped_to,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        })
        .eq("id", term_id).eq("status", "pending").execute().data
    )
    return bool(rows)
