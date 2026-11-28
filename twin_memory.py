# twin_memory.py
import json
import logging
import threading
import time
from pathlib import Path
from typing import Any
from database import supabase, supabase_admin

logger = logging.getLogger(__name__)

MEMORY_PATH = Path(__file__).resolve().parent / "twin_memory.json"
_FILE_LOCK = threading.Lock()
_SUPABASE_CACHE: dict[str, Any] = {"ts": 0.0, "data": None}
_SUPABASE_CACHE_TTL_SEC = 30

TWIN_PHASES = ("Twin Style", "Twin Example", "Twin Fact")
MAX_STYLE_TRAITS = 10
MAX_EXAMPLES = 10
MAX_FACTS = 12


def _empty_memory() -> dict[str, list[Any]]:
    return {
        "style_traits": [],
        "reply_examples": [],
        "learned_facts": [],
    }


def _read_local_memory() -> dict[str, list[Any]]:
    with _FILE_LOCK:
        if not MEMORY_PATH.exists():
            return _empty_memory()
        try:
            raw = json.loads(MEMORY_PATH.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return _empty_memory()
            return {
                "style_traits": list(raw.get("style_traits") or []),
                "reply_examples": list(raw.get("reply_examples") or []),
                "learned_facts": list(raw.get("learned_facts") or []),
            }
        except Exception as exc:
            logger.warning("Failed to read twin_memory.json: %s", exc)
            return _empty_memory()


def _write_local_memory(data: dict[str, list[Any]]) -> None:
    with _FILE_LOCK:
        try:
            MEMORY_PATH.write_text(
                json.dumps(data, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        except Exception as exc:
            logger.warning("Failed to write twin_memory.json: %s", exc)


def _fetch_supabase_persona() -> dict[str, list[Any]]:
    now = time.monotonic()
    if _SUPABASE_CACHE["data"] is not None and (now - _SUPABASE_CACHE["ts"]) < _SUPABASE_CACHE_TTL_SEC:
        return _SUPABASE_CACHE["data"]

    result = _empty_memory()
    if supabase is None:
        return result

    try:
        rows = (
            supabase.table("engineering_journal")
            .select("development_phase, core_concept, key_learnings")
            .in_("development_phase", list(TWIN_PHASES))
            .order("created_at", desc=False)
            .limit(30)
            .execute()
        ).data or []
        for row in rows:
            phase = row.get("development_phase")
            concept = (row.get("core_concept") or "").strip()
            learning = (row.get("key_learnings") or "").strip()
            if not learning:
                continue
            if phase == "Twin Style":
                result["style_traits"].append(learning)
            elif phase == "Twin Example" and concept:
                result["reply_examples"].append({"prompt": concept, "reply": learning})
            elif phase == "Twin Fact":
                text = f"{concept}: {learning}" if concept else learning
                result["learned_facts"].append(text)
        _SUPABASE_CACHE["ts"] = now
        _SUPABASE_CACHE["data"] = result
    except Exception as exc:
        logger.warning("Could not load Supabase persona rows: %s", exc)
    return result


def _dedupe_append(items: list[str], value: str, limit: int) -> list[str]:
    cleaned = " ".join(value.split()).strip()
    if not cleaned:
        return items
    lowered = {x.lower() for x in items}
    if cleaned.lower() not in lowered:
        items.append(cleaned)
    return items[-limit:]


def load_memory() -> dict[str, list[Any]]:
    """Return merged persona traits, reply examples, and learned facts."""
    local = _read_local_memory()
    remote = _fetch_supabase_persona()

    traits = list(local["style_traits"])
    for t in remote["style_traits"]:
        traits = _dedupe_append(traits, t, MAX_STYLE_TRAITS)

    examples = list(local["reply_examples"])
    seen_ex = {(ex.get("prompt", "").lower(), ex.get("reply", "").lower()) for ex in examples if isinstance(ex, dict)}
    for ex in remote["reply_examples"]:
        key = (ex.get("prompt", "").lower(), ex.get("reply", "").lower())
        if key not in seen_ex:
            examples.append(ex)
            seen_ex.add(key)

    facts = list(local["learned_facts"])
    for f in remote["learned_facts"]:
        facts = _dedupe_append(facts, f, MAX_FACTS)

    return {
        "style_traits": traits[-MAX_STYLE_TRAITS:],
        "reply_examples": examples[-MAX_EXAMPLES:],
        "learned_facts": facts[-MAX_FACTS:],
    }


def _sync_to_supabase(phase: str, concept: str, learning: str) -> None:
    # Writes need the admin client; on the public site (no service key) RLS blocks them.
    if supabase_admin is None:
        return
    try:
        supabase_admin.table("engineering_journal").insert({
            "development_phase": phase,
            "core_concept": concept[:120],
            "key_learnings": learning[:500],
        }).execute()
        _SUPABASE_CACHE["ts"] = 0.0
    except Exception as exc:
        logger.warning("Could not sync Twin memory to Supabase: %s", exc)


def add_style_trait(trait: str, sync_supabase: bool = False) -> None:
    cleaned = " ".join(trait.split()).strip()
    if not cleaned:
        return
    data = _read_local_memory()
    data["style_traits"] = _dedupe_append(data["style_traits"], cleaned, MAX_STYLE_TRAITS)
    _write_local_memory(data)
    if sync_supabase:
        _sync_to_supabase("Twin Style", "Reply Style", cleaned)


def add_reply_example(prompt: str, reply: str, sync_supabase: bool = False) -> None:
    p_clean = " ".join(prompt.split()).strip()
    r_clean = " ".join(reply.split()).strip()
    if not p_clean or not r_clean:
        return
    data = _read_local_memory()
    examples = [ex for ex in data["reply_examples"] if isinstance(ex, dict)]
    pair = (p_clean.lower(), r_clean.lower())
    if not any((ex.get("prompt", "").lower(), ex.get("reply", "").lower()) == pair for ex in examples):
        examples.append({"prompt": p_clean, "reply": r_clean})
    data["reply_examples"] = examples[-MAX_EXAMPLES:]
    _write_local_memory(data)
    if sync_supabase:
        _sync_to_supabase("Twin Example", p_clean, r_clean)


def add_learned_fact(topic: str, fact: str, sync_supabase: bool = False) -> None:
    t_clean = " ".join(topic.split()).strip()
    f_clean = " ".join(fact.split()).strip()
    if not f_clean:
        return
    entry = f"{t_clean}: {f_clean}" if t_clean else f_clean
    data = _read_local_memory()
    data["learned_facts"] = _dedupe_append(data["learned_facts"], entry, MAX_FACTS)
    _write_local_memory(data)
    if sync_supabase:
        _sync_to_supabase("Twin Fact", t_clean or "User Fact", f_clean)


def clear_local_memory() -> None:
    _write_local_memory(_empty_memory())


def format_persona_instructions(memory: dict[str, list[Any]] | None = None) -> str:
    """Build a concise style/memory prompt block from learned examples and traits."""
    mem = memory if memory is not None else load_memory()
    sections: list[str] = []

    if mem["style_traits"]:
        lines = ["Learned reply style traits from Gui (mirror these naturally):"]
        lines.extend(f"- {trait}" for trait in mem["style_traits"])
        sections.append("\n".join(lines))

    if mem["reply_examples"]:
        lines = ["Real examples of how Gui replies (match this tone, phrasing, and length):"]
        for ex in mem["reply_examples"][-6:]:
            lines.append(f"- Message: \"{ex.get('prompt', '')}\" -> Reply: \"{ex.get('reply', '')}\"")
        sections.append("\n".join(lines))

    if mem["learned_facts"]:
        lines = ["Personal facts & preferences learned from Gui:"]
        lines.extend(f"- {fact}" for fact in mem["learned_facts"])
        sections.append("\n".join(lines))

    return "\n\n".join(sections)
