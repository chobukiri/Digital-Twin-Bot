# vocab.py
"""Word understanding for the Digital Twin (PLAN.md sections A.2, D, E, E2).

    question --tokenize--> words --aliases (D)--> known terms --keyword map--> topics

* TOPIC_KEYWORDS is the built-in starting vocabulary.
* custom_keywords are new keywords the owner taught (E2).
* term_aliases hold words the owner mapped ("job" -> "internship").
* unknown_terms hold phrases the bot could not place, for review cards.

Functions here never call the language model.
"""
from __future__ import annotations

import logging
import re
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import categories_store
import facts_store
import untrusted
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
        "workflow", "workflows", "tutor", "tutoring", "taught", "teach", "teaching",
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
        "good at", "expertise", "proficient", "usdz", "speak", "speaks", "spoken",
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


def _build_builtin_index() -> dict[str, set[str]]:
    index: dict[str, set[str]] = {}
    for topic, words in TOPIC_KEYWORDS.items():
        index.setdefault(topic, set()).add(topic)
        for w in words:
            index.setdefault(w, set()).add(topic)
    return index


BUILTIN_KEYWORD_TOPICS: dict[str, set[str]] = _build_builtin_index()
MAX_PHRASE_WORDS = 3

STOPWORDS = frozenset("""
a an the and or but if of to in on at by for with about as into from up down over
is are was were be been being am do does did done have has had having can could
will would shall should may might must i me my mine we us our you your yours he him
his she her hers it its they them their this that these those there here what which
who whom whose when where why how any some all each every no not only own same so
than too very just also please tell know want wanna gonna give show let lets
think thinks say says mean means meant use uses used using
then next after before now well anyway actually basically maybe perhaps okay yes yeah yep nope
still even only quite rather kind sort lot lots bit already always never ever first second third
last finally together instead though although however because since while until unless
other another others one ones either neither both
gui shi jun gui's anything something thing things much many more most really
""".split())

SMALL_TALK = frozenset("""
hi hello hey hiya yo sup morning afternoon evening night good thanks thank thx ty
bye goodbye cya ok okay cool nice great awesome lol haha cheers welcome
""".split())

# Connecting phrases that carry no meaning of their own ("other than that", "by the way").
# Removed before matching so they never become review words. Longest first.
_GLUE_PHRASES = sorted([
    ("other", "than", "that"), ("other", "than"), ("such", "as"), ("by", "the", "way"),
    ("as", "well", "as"), ("as", "well"), ("for", "example"), ("for", "instance"),
    ("in", "addition"), ("on", "top", "of", "that"), ("and", "then"), ("after", "that"),
    ("the", "other", "one"), ("the", "other", "ones"), ("other", "one"), ("other", "ones"),
    ("another", "one"), ("that", "one"), ("this", "one"), ("what", "about"), ("how", "about"),
    ("so", "far"), ("in", "general"), ("at", "all"),
], key=len, reverse=True)


def _strip_glue(tokens: list[str]) -> list[str]:
    out: list[str] = []
    i = 0
    while i < len(tokens):
        for phrase in _GLUE_PHRASES:
            if tuple(tokens[i:i + len(phrase)]) == phrase:
                i += len(phrase)
                break
        else:
            out.append(tokens[i])
            i += 1
    return out


_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9#+]*(?:[-'][a-z0-9]+)*")


def _fold(text: str) -> str:
    """Accents to plain letters (résumé -> resume, café -> cafe) and curly apostrophes to straight ones
    (Gui’s -> Gui's), so the word lists below still match; other non-Latin letters are left alone."""
    text = (text or "").replace("’", "'").replace("‘", "'")
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def tokenize(text: str) -> list[str]:
    words = _TOKEN_RE.findall(_fold(text).lower())
    return [w[:-2] if w.endswith("'s") else w for w in words]


def normalize_term(text: str) -> str:
    return " ".join(tokenize(text))


# ---------------------------------------------------------------------------
# Cached reads of owner-taught vocabulary
# ---------------------------------------------------------------------------
_CACHE_TTL_SEC = 60
_alias_cache: dict[str, tuple[float, dict[str, str]]] = {}
_custom_cache: dict[str, tuple[float, dict[str, str]]] = {}
_category_cache: dict[str, tuple[float, dict[str, set[str]]]] = {}
_fact_word_cache: dict[str, tuple[float, dict[str, set[str]]]] = {}


def invalidate_caches() -> None:
    _alias_cache.clear()
    _custom_cache.clear()
    _category_cache.clear()
    _fact_word_cache.clear()


def _client_for(audience: str):
    return supabase_admin if audience == "owner" else supabase


def load_aliases(audience: str = "owner") -> dict[str, str]:
    """Active aliases only. The public audience reads through the publishable key."""
    cached = _alias_cache.get(audience)
    if cached and time.monotonic() - cached[0] < _CACHE_TTL_SEC:
        return cached[1]
    mapping: dict[str, str] = {}
    client = _client_for(audience)
    if client is not None:
        try:
            rows = (
                client.table("term_aliases").select("alias, canonical")
                .eq("status", "active").execute().data or []
            )
            mapping = {normalize_term(r["alias"]): normalize_term(r["canonical"]) for r in rows}
        except Exception as exc:
            logger.warning("Could not load term_aliases (did you run sql/03?): %s", exc)
            mapping = cached[1] if cached else {}  # audit B7: keep the last good copy
    _alias_cache[audience] = (time.monotonic(), mapping)
    return mapping


def load_custom_keywords(audience: str = "owner") -> dict[str, set[str]]:
    """Owner-taught keywords: keyword -> topics (one row per topic since sql/10)."""
    cached = _custom_cache.get(audience)
    if cached and time.monotonic() - cached[0] < _CACHE_TTL_SEC:
        return cached[1]
    mapping: dict[str, set[str]] = {}
    client = _client_for(audience)
    if client is not None:
        try:
            rows = (
                client.table("custom_keywords").select("keyword, topic")
                .eq("status", "active").execute().data or []
            )
            for r in rows:
                mapping.setdefault(normalize_term(r["keyword"]), set()).add(r["topic"])
        except Exception as exc:
            logger.warning("Could not load custom_keywords (did you run sql/04?): %s", exc)
            mapping = cached[1] if cached else {}  # audit B7: keep the last good copy
    _custom_cache[audience] = (time.monotonic(), mapping)
    return mapping


def load_category_keywords(audience: str = "owner") -> dict[str, set[str]]:
    """Category names (at every level) as known words, mapped to the topics of the facts under them.

    The public audience only learns names on the path of PUBLIC facts, so a category that
    holds only owner-only facts is never recognised (or revealed) for visitors.
    """
    cached = _category_cache.get(audience)
    if cached and time.monotonic() - cached[0] < _CACHE_TTL_SEC:
        return cached[1]
    result: dict[str, set[str]] = {}
    try:
        # The public audience reads the public-safe tree (sql/08), never the admin one.
        by_id = categories_store.load() if audience == "owner" else categories_store.load_public()
        if by_id:
            facts = facts_store.list_facts() if audience == "owner" else facts_store.list_public_facts()
            for fact in facts:
                cat_id, seen = fact.get("category_id"), set()
                while cat_id in by_id and cat_id not in seen:
                    seen.add(cat_id)
                    raw = by_id[cat_id]["name"]
                    # "Food & Drink" is known as a whole AND as "food" and "drink" separately.
                    pieces = [raw] + re.split(r"\s*(?:&|\band\b|,|/)\s*", raw)
                    for piece in pieces:
                        name = normalize_term(piece)
                        words = name.split()
                        if name and len(words) <= MAX_PHRASE_WORDS and not all(w in STOPWORDS for w in words):
                            result.setdefault(name, set()).add(fact["topic"])
                            if len(words) > 1:
                                for word in words:
                                    if _is_meaningful(word):
                                        result.setdefault(word, set()).add(fact["topic"])
                    cat_id = by_id[cat_id]["parent_id"]
    except Exception as exc:  # no admin key / tables missing: just no category words
        logger.warning("Could not load category words: %s", type(exc).__name__)
        result = cached[1] if cached else {}  # audit B7: keep the last good copy
    _category_cache[audience] = (time.monotonic(), result)
    return result


def load_fact_words(audience: str = "owner") -> dict[str, set[str]]:
    """Every meaningful word in the stored facts, mapped to that fact's topic.

    Words the owner has already taught (ice, cream, chicken, cheese...) are therefore never
    'unknown'. Visitors only get words from PUBLIC facts, so owner-only words stay unrecognised.
    """
    cached = _fact_word_cache.get(audience)
    if cached and time.monotonic() - cached[0] < _CACHE_TTL_SEC:
        return cached[1]
    result: dict[str, set[str]] = {}
    try:
        facts = facts_store.list_facts() if audience == "owner" else facts_store.list_public_facts()
        for fact in facts:
            for token in tokenize(fact["text"]):
                if _is_meaningful(token):
                    for form in {token, _singular(token)}:
                        result.setdefault(form, set()).add(fact["topic"])
    except Exception as exc:
        logger.warning("Could not load fact words: %s", type(exc).__name__)
        result = cached[1] if cached else {}  # audit B7: keep the last good copy
    _fact_word_cache[audience] = (time.monotonic(), result)
    return result


def keyword_topics(audience: str = "owner") -> dict[str, set[str]]:
    """Built-in keywords plus the owner's custom keywords."""
    merged = dict(BUILTIN_KEYWORD_TOPICS)
    for keyword, topics in load_custom_keywords(audience).items():
        merged[keyword] = merged.get(keyword, set()) | topics
    for keyword, topics in load_category_keywords(audience).items():
        merged[keyword] = merged.get(keyword, set()) | topics
    return merged


def topics_for_term(term: str, audience: str = "owner") -> set[str]:
    """Topics a canonical term points at (a topic name points at itself)."""
    return set(keyword_topics(audience).get(normalize_term(term), set()))


def validate_canonical(term: str, audience: str = "owner") -> str | None:
    """A canonical term must be a topic or a known keyword. Returns it normalised."""
    norm = normalize_term(term)
    return norm if norm in keyword_topics(audience) else None


def validate_new_phrase(text: str) -> tuple[str | None, str]:
    """Checks shared by alias words and new custom keywords. Returns (normalised, error)."""
    norm = normalize_term(text)
    if not norm:
        return None, "The word is empty."
    if len(norm.split()) > MAX_PHRASE_WORDS:
        return None, f"Use at most {MAX_PHRASE_WORDS} words."
    if all(w in STOPWORDS for w in norm.split()):
        return None, f"'{norm}' is too common a word to use."
    return norm, ""


def validate_alias(alias: str) -> tuple[str | None, str]:
    norm, err = validate_new_phrase(alias)
    if not norm:
        return None, err
    if norm in keyword_topics("owner"):
        return None, f"'{norm}' is already a known keyword, so it doesn't need an alias."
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
    invalidate_caches()
    return row


def add_custom_keyword(keyword: str, topics: list[str] | str) -> list[str]:
    """Teach the bot a brand-new keyword for one or more topics. Returns the topics saved.

    One row per topic (sql/10). Before sql/10 only one row per keyword is allowed, so then only
    the first topic is saved; the caller sees that from the returned list.
    """
    topics = [topics] if isinstance(topics, str) else list(dict.fromkeys(topics))
    norm, err = validate_new_phrase(keyword)
    if not norm:
        raise ValueError(err)
    if not topics:
        raise ValueError("Pick at least one topic.")
    bad = [t for t in topics if t not in TOPICS]
    if bad:
        raise ValueError(f"Unknown topic '{bad[0]}'.")
    if norm in keyword_topics("owner"):
        raise ValueError(f"'{norm}' is already a known keyword.")
    if supabase_admin is None:
        raise RuntimeError("Supabase admin client is not configured.")
    table = supabase_admin.table("custom_keywords")
    try:
        table.insert([{"keyword": norm, "topic": t, "status": "active"} for t in topics]).execute()
        saved = topics
    except Exception:
        if len(topics) == 1:
            raise
        # sql/10 not run yet: one topic per keyword. The batch insert is all-or-nothing, so retry one.
        logger.warning("Saving %d topics for a keyword failed; saving the first only (run sql/10).", len(topics))
        supabase_admin.table("custom_keywords").insert({"keyword": norm, "topic": topics[0], "status": "active"}).execute()
        saved = topics[:1]
    invalidate_caches()
    return saved


# ---------------------------------------------------------------------------
# Analysis of a question
# ---------------------------------------------------------------------------
@dataclass
class Analysis:
    topics: set[str] = field(default_factory=set)
    matched: list[tuple[str, str]] = field(default_factory=list)  # (phrase as written, canonical)
    unknown: list[str] = field(default_factory=list)              # unknown PHRASES (up to 3 words each)
    small_talk: bool = False


def _singular(word: str) -> str:
    """Very light plural handling: 'drinks' -> 'drink', 'toppings' -> 'topping', 'berries' -> 'berry'."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def _is_meaningful(word: str) -> bool:
    return (
        word not in STOPWORDS
        and word not in SMALL_TALK
        and not word.isdigit()
        and (len(word) >= 3 or any(c in word for c in "#+"))
    )


def _group_unknown_phrases(runs: list[list[str]]) -> list[str]:
    """Neighbouring unknown words become one phrase (max 3 words); longer runs are split."""
    phrases: list[str] = []
    for run in runs:
        # Split long runs into near-equal pieces (4 words -> 2+2, not 3+1).
        pieces = -(-len(run) // MAX_PHRASE_WORDS)
        size = -(-len(run) // pieces)
        for start in range(0, len(run), size):
            phrase = " ".join(run[start:start + size])
            if phrase and phrase not in phrases:
                phrases.append(phrase)
    return phrases[:3]


def analyze(text: str, audience: str = "owner") -> Analysis:
    tokens = _strip_glue(tokenize(text))
    result = Analysis()
    aliases = load_aliases(audience)
    index = keyword_topics(audience)

    fact_words = load_fact_words(audience)
    fact_topics: set[str] = set()  # topics of known-from-facts words, used only as a fallback
    runs: list[list[str]] = []     # runs of consecutive unmatched meaningful words
    current: list[str] = []
    i = 0
    while i < len(tokens):
        matched_here = False
        for n in range(min(MAX_PHRASE_WORDS, len(tokens) - i), 0, -1):
            phrase = " ".join(tokens[i:i + n])
            # Also try the singular of the last word, so "drinks" matches the word "drink".
            singular = " ".join(tokens[i:i + n - 1] + [_singular(tokens[i + n - 1])])
            canonical = aliases.get(phrase) or aliases.get(singular)
            if canonical is None:
                if phrase in index:
                    canonical = phrase
                elif singular in index:
                    canonical = singular
            if canonical is not None:
                topics = set(index.get(canonical, set()))
                if topics:
                    result.topics |= topics
                    result.matched.append((phrase, canonical))
                    if current:
                        runs.append(current)
                        current = []
                    i += n
                    matched_here = True
                    break
        if matched_here:
            continue
        word = tokens[i]
        known_from_facts = fact_words.get(word) or fact_words.get(_singular(word))
        if known_from_facts:  # a word already in the stored facts is never a review word
            fact_topics |= known_from_facts
            if current:
                runs.append(current)
                current = []
        elif _is_meaningful(word):
            current.append(word)
        elif current:
            runs.append(current)
            current = []
        i += 1
    if current:
        runs.append(current)

    # Nothing matched a keyword, but the question uses words from the stored facts: route by those.
    if not result.topics and fact_topics:
        result.topics = set(fact_topics)

    # Small talk only when nothing matched (so "what is Gui good at" is NOT small talk).
    if not result.topics and tokens and any(t in SMALL_TALK for t in tokens) and all(
        t in SMALL_TALK or t in STOPWORDS for t in tokens
    ):
        result.small_talk = True
        return result

    # Unknown phrases are queued even when the question matched a topic, so every
    # word the bot can't place reaches review (PLAN.md E). Stopwords already filter noise.
    result.unknown = _group_unknown_phrases(runs)
    return result


# ---------------------------------------------------------------------------
# Overlap between two facts (PLAN.md section G)
# ---------------------------------------------------------------------------
OVERLAP_THRESHOLD = 0.6


def meaningful_words(text: str, audience: str = "owner") -> set[str]:
    """Words that carry meaning, after aliases and light plural handling.

    Numbers count here ("May 2026" vs "May 2027" are different facts), unlike in questions.
    """
    aliases = load_aliases(audience)
    out: set[str] = set()
    for token in tokenize(text):
        token = aliases.get(token) or aliases.get(_singular(token)) or token
        if token.isdigit() or _is_meaningful(token):
            out.add(_singular(token))
    return out


def overlap(a: str, b: str) -> float:
    """Shared meaningful words / all distinct meaningful words across both texts."""
    wa, wb = meaningful_words(a), meaningful_words(b)
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / len(wa | wb)


def best_match(text: str, facts: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, float]:
    """The fact with the highest overlap, and its score."""
    best, score = None, 0.0
    for fact in facts:
        s = overlap(text, fact["text"])
        if s > score:
            best, score = fact, s
    return best, score


# ---------------------------------------------------------------------------
# Not-understood queue (E) and its review cards (E2)
# ---------------------------------------------------------------------------
def record_unknown_terms(terms: list[str], question: str, source: str = "owner") -> None:
    if supabase_admin is None or not terms:
        return
    question = untrusted.clean(question, 300)  # may be a visitor's: no hidden characters stored (M2.2)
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
                    "example_question": question,
                    "source": source,
                }).execute()
        except Exception as exc:
            logger.warning("Could not record unknown term %r: %s", term, exc)


def list_pending_unknown(limit: int = 25) -> list[dict[str, Any]]:
    """Pending phrases, oldest first (so cards keep a stable order)."""
    if supabase_admin is None:
        return []
    return (
        supabase_admin.table("unknown_terms").select("*").eq("status", "pending")
        .order("id").limit(limit).execute().data or []
    )


def get_unknown(term_id: int) -> dict[str, Any] | None:
    if supabase_admin is None:
        return None
    rows = supabase_admin.table("unknown_terms").select("*").eq("id", term_id).limit(1).execute().data
    return rows[0] if rows else None


def set_suggestion(term_id: int, suggestion: str) -> None:
    """Store the suggestion ('' means: tried, nothing suitable)."""
    if supabase_admin is not None:
        supabase_admin.table("unknown_terms").update({"suggestion": suggestion}).eq("id", term_id).execute()


def set_card(term_id: int, message_id: str, seen_count: int) -> None:
    if supabase_admin is not None:
        supabase_admin.table("unknown_terms").update(
            {"review_message_id": message_id, "posted_seen_count": seen_count}
        ).eq("id", term_id).execute()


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


def list_expired_unknown(hours: int = 48) -> list[dict[str, Any]]:
    """Pending phrases nobody has decided on (or seen again) for `hours` hours."""
    if supabase_admin is None:
        return []
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
    return (
        supabase_admin.table("unknown_terms").select("*").eq("status", "pending")
        .lte("updated_at", cutoff).limit(50).execute().data or []
    )


categories_store.add_listener(invalidate_caches)
facts_store.add_listener(invalidate_caches)
