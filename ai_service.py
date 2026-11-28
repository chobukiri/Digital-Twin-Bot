# ai_service.py
from concurrent.futures import ThreadPoolExecutor
import json
import logging
import threading
import time
from typing import Any
import requests
from database import get_setting, supabase
import llm
import twin_memory

logger = logging.getLogger(__name__)

PORTFOLIO_CONTEXT = """
Owner: Gui Shi Jun (Malaysia)
Role: Final-semester student focusing on Interactive Game Development, AR/VR Engineering, and iOS / Full-Stack development.
Internship Availability: Seeking an internship of 12 weeks or longer, starting April 2027.
GitHub Profile: https://github.com/chobukiri

Core Projects:
1. Digital-Twin-Bot (https://github.com/chobukiri/Digital-Twin-Bot): Python Discord bot + Streamlit web hub connected to Supabase (code_vault, analytics_log, engineering_journal).
2. AR-iOS-Automotive-Application (https://github.com/chobukiri/AR-iOS-Automotive-Application): iOS AR automotive customization app using Swift, SwiftUI, ARKit, RealityKit, Blender USDZ assets, live budget/customization logic, and Unity exploration.
3. FPS-Mutation (https://github.com/chobukiri/FPS-Mutation): Three-level Unreal Engine 5 lab-escape game built with a five-person team featuring combat, resource management, parry/dodge mechanics, and boss encounters.
4. Expenses-Tracker- (https://github.com/chobukiri/Expenses-Tracker-): Flutter/Dart mobile expense app with SQLite (sqflite + path) local storage, OpenStreetMap (flutter_map + latlong2) location picking, category/monthly views, and audio feedback.
5. Unity VR & Driving Builds: Unity/C# simulation work including Logitech G29 steering wheel integration.
"""

_GITHUB_CACHE: dict[str, Any] = {"ts": 0.0, "text": ""}
_GITHUB_CACHE_TTL_SEC = 600
_REPO_LIST_CACHE: dict[str, Any] = {"ts": 0.0, "repos": None}

_PORTFOLIO_KEYWORDS = (
    "gui",
    "portfolio",
    "project",
    "projects",
    "github",
    "repo",
    "repos",
    "repository",
    "repositories",
    "vault",
    "code_vault",
    "journal",
    "supabase",
    "discord",
    "intern",
    "internship",
    "resume",
    "cv",
    "stack",
    "hardware",
    "ar",
    "ios",
    "arkit",
    "realitykit",
    "usdz",
    "unity",
    "unreal",
    "fps",
    "mutation",
    "expense",
    "expenses",
    "flutter",
    "sqflite",
    "g29",
    "quest",
    "vr",
    "2027",
)


def site_owner_mode() -> bool:
    """True only where the OWNER runs the site (SITE_OWNER_MODE=1 in .env).

    Learning from chat and the "Teach how I reply" form change what every later visitor is told,
    so visitors must never reach them. Never set this where the site is public.
    """
    return (get_setting("SITE_OWNER_MODE") or "").lower() in ("1", "true", "yes")


def get_gemini_api_key() -> str | None:
    """Return the configured Gemini API key from .env or config.py."""
    return get_setting("GEMINI_API_KEY")


def _is_portfolio_query(
    question: str,
    chat_history: list[dict[str, Any]] | None = None,
) -> bool:
    """Check if the current turn (or immediate context) asks about portfolio/GitHub."""
    text = question.lower()
    if any(kw in text for kw in _PORTFOLIO_KEYWORDS):
        return True
    if any(phrase in text for phrase in ("your work", "what did you build", "about you", "who are you")):
        return True
    if chat_history:
        recent = " ".join((m.get("content") or "").lower() for m in chat_history[-2:])
        follow_up_cues = ("more", "that", "it", "tell me", "details", "link", "summarize", "summary", "explain")
        if any(kw in recent for kw in _PORTFOLIO_KEYWORDS) and any(cue in text for cue in follow_up_cues):
            return True
    return False


def _fetch_readme_excerpt(username: str, repo_name: str, headers: dict[str, str]) -> str:
    import base64

    try:
        res = requests.get(
            f"https://api.github.com/repos/{username}/{repo_name}/readme",
            headers=headers,
            timeout=4,
        )
        if res.status_code != 200:
            return ""
        encoded = (res.json() or {}).get("content") or ""
        if not encoded:
            return ""
        decoded = base64.b64decode(encoded).decode("utf-8", errors="ignore")
        cleaned_lines = [line.strip() for line in decoded.splitlines() if line.strip() and not line.strip().startswith("![")]
        return " ".join(cleaned_lines)[:260]
    except Exception:
        return ""


def _github_user_and_headers() -> tuple[str, dict[str, str]]:
    username = get_setting("GITHUB_USERNAME") or "chobukiri"
    token = get_setting("GITHUB_TOKEN")
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return username, headers


def fetch_public_repos() -> list[dict[str, Any]] | None:
    """Return cached non-fork public repos (most recently updated first), or None if unavailable."""
    now = time.monotonic()
    cached = _REPO_LIST_CACHE["repos"]
    if cached is not None and (now - _REPO_LIST_CACHE["ts"]) < _GITHUB_CACHE_TTL_SEC:
        return cached

    username, headers = _github_user_and_headers()
    try:
        resp = requests.get(
            f"https://api.github.com/users/{username}/repos",
            headers=headers,
            params={"sort": "updated", "per_page": 100},
            timeout=6,
        )
        if resp.status_code != 200:
            logger.warning("GitHub repos fetch returned HTTP %s", resp.status_code)
            return cached
        repos = [r for r in (resp.json() or []) if not r.get("fork")]
        _REPO_LIST_CACHE["ts"] = now
        _REPO_LIST_CACHE["repos"] = repos
        return repos
    except Exception as exc:
        logger.warning("Could not fetch GitHub repositories: %s", exc)
        return cached


def fetch_public_repo_count() -> int | None:
    """Number of public non-fork repos, or None if GitHub is unreachable."""
    repos = fetch_public_repos()
    return len(repos) if repos is not None else None


def fetch_github_context() -> str:
    """Fetch and cache public GitHub repository metadata and README excerpts."""
    now = time.monotonic()
    if _GITHUB_CACHE["text"] and (now - _GITHUB_CACHE["ts"]) < _GITHUB_CACHE_TTL_SEC:
        return _GITHUB_CACHE["text"]

    username, headers = _github_user_and_headers()
    try:
        repos = fetch_public_repos()
        if repos is None:
            return _GITHUB_CACHE["text"]
        repos = repos[:10]
        readme_map: dict[str, str] = {}
        if repos:
            with ThreadPoolExecutor(max_workers=min(5, len(repos))) as pool:
                futures = {
                    repo["name"]: pool.submit(_fetch_readme_excerpt, username, repo["name"], headers)
                    for repo in repos
                    if repo.get("name")
                }
                for name, fut in futures.items():
                    readme_map[name] = fut.result()

        lines = [f"Live GitHub repositories for {username}:"]
        for repo in repos:
            name = repo.get("name", "unknown")
            lang = repo.get("language") or "Multi-tech"
            desc = (repo.get("description") or "").strip()
            url = repo.get("html_url", "")
            updated = (repo.get("updated_at") or "")[:10]
            excerpt = readme_map.get(name, "")
            detail = desc or "No repo description"
            if excerpt:
                detail = f"{detail} | README: {excerpt}"
            lines.append(f"- {name} ({lang}, updated {updated}): {detail} — {url}")

        text = "\n".join(lines) if len(lines) > 1 else ""
        _GITHUB_CACHE["ts"] = now
        _GITHUB_CACHE["text"] = text
        return text
    except Exception as exc:
        logger.warning("Could not fetch GitHub repositories: %s", exc)
        return _GITHUB_CACHE["text"]


def fetch_live_supabase_context() -> str:
    """Fetch recent code_vault and engineering_journal entries for grounding."""
    if supabase is None:
        return ""

    sections: list[str] = []
    try:
        vault = (
            supabase.table("code_vault")
            .select("language, ai_summary, code_snippet, created_at")
            .order("created_at", desc=True)
            .limit(6)
            .execute()
        )
        if vault.data:
            lines = ["Recent code_vault rows:"]
            for row in vault.data:
                lines.append(
                    f"- {row.get('language', 'Update')}: {(row.get('ai_summary') or '').strip()}"
                )
            sections.append("\n".join(lines))
    except Exception as exc:
        logger.warning("Could not load code_vault context: %s", exc)

    try:
        # Exclude Twin persona rows in the query so we always get up to 8 real entries.
        journal = (
            supabase.table("engineering_journal")
            .select("development_phase, core_concept, key_learnings")
            .not_.in_("development_phase", list(twin_memory.TWIN_PHASES))
            .order("created_at", desc=True)
            .limit(8)
            .execute()
        )
        if journal.data:
            lines = ["Recent engineering_journal rows:"]
            for row in journal.data:
                phase = row.get("development_phase", "Phase")
                lines.append(
                    f"- {phase}: {row.get('core_concept', '')} ({row.get('key_learnings', '')})"
                )
            if len(lines) > 1:
                sections.append("\n".join(lines))
    except Exception as exc:
        logger.warning("Could not load engineering_journal context: %s", exc)

    return "\n\n".join(sections)


def log_visitor_question(question: str) -> None:
    """Record visitor chat prompts in Supabase analytics_log."""
    cleaned = question.strip()[:120]
    if not cleaned or supabase is None:
        return
    try:
        supabase.table("analytics_log").insert({
            "event_type": "Visitor Chat",
            "topic_tag": cleaned,
        }).execute()
    except Exception as exc:
        logger.warning("Could not log visitor question: %s", exc)


def _learn_from_message_sync(user_message: str) -> None:
    """Analyze a user message to capture reply style traits and preferences."""
    extraction_prompt = (
        "Analyze this message written by Gui so the AI Digital Twin can mirror how Gui replies and remember Gui's preferences.\n"
        "Return strict JSON with keys:\n"
        '- "style_trait": string or null (a short observation about tone, phrasing, sentence length, or reply preference if clearly shown; otherwise null)\n'
        '- "fact": string or null (only if the message states a concrete personal preference, habit, or fact; otherwise null)\n'
        "Do NOT record transient questions unless they state a clear style rule (e.g. 'reply shorter') or personal fact.\n\n"
        f"Message: {user_message}"
    )
    result = llm.generate(
        "", [{"role": "user", "content": extraction_prompt}],
        temperature=0.2, max_tokens=200, json_mode=True,
    )
    if not result.ok:
        return
    try:
        parsed = json.loads(result.text)
        if isinstance(parsed, dict):
            trait = parsed.get("style_trait")
            fact = parsed.get("fact")
            if isinstance(trait, str) and trait.strip():
                twin_memory.add_style_trait(trait.strip(), sync_supabase=False)
            if isinstance(fact, str) and fact.strip():
                twin_memory.add_learned_fact("User Note", fact.strip(), sync_supabase=False)
    except Exception as exc:
        logger.debug("Style extraction parse skipped: %s", exc)


def schedule_style_learning(user_message: str) -> None:
    """Run style/fact extraction in a daemon thread so chat replies stay fast."""
    cleaned = user_message.strip()
    if len(cleaned.split()) < 3:
        return
    threading.Thread(target=_learn_from_message_sync, args=(cleaned,), daemon=True).start()


def _synthesized_reply(
    question: str,
    live_context: str,
    github_context: str = "",
    err_detail: str = "",
) -> str:
    """Fallback reply when Gemini API is unavailable."""
    if not site_owner_mode():
        err_detail = ""  # visitors never see API errors, model names or .env hints (audit P7)
    q = question.strip()
    ql = q.lower()
    words = ql.strip("!?., ").split()

    greeting_words = {"hi", "hello", "hey", "yo", "hola", "sup", "good morning", "good afternoon", "good evening"}
    if ql.strip("!?., ") in greeting_words or (len(words) <= 2 and any(w in {"hi", "hello", "hey"} for w in words)):
        reply = "Hey! 👋 What's up? Feel free to chat or ask about Gui's projects and GitHub anytime."
        if err_detail:
            reply += f"\n\n*(Gemini API notice: {err_detail})*"
        return reply

    highlights = []
    if any(w in ql for w in ["game", "vr", "unity", "unreal", "fps", "mutation"]):
        highlights.append(
            "Gui built **FPS-Mutation** (3-level Unreal Engine 5 game) and **Unity VR / driving simulations** "
            "with Logitech G29 steering wheel support."
        )
    if any(w in ql for w in ["ar", "ios", "swift", "arkit", "realitykit", "car"]):
        highlights.append(
            "**AR-iOS-Automotive-Application** uses Swift, SwiftUI, ARKit, RealityKit, and Blender USDZ assets "
            "for real-time AR vehicle customization."
        )
    if any(w in ql for w in ["expense", "flutter", "sqlite", "map"]):
        highlights.append(
            "**Expenses-Tracker-** is a Flutter/Dart app backed by local SQLite (`sqflite`) and OpenStreetMap (`flutter_map`)."
        )
    if any(w in ql for w in ["intern", "apr", "2027", "hire", "available", "availability"]):
        highlights.append(
            "Gui is available for an internship of **12 weeks or longer, starting April 2027**."
        )
    if any(w in ql for w in ["github", "repo", "repository", "portfolio", "project", "projects", "summary"]):
        if github_context:
            highlights.append(github_context)
        else:
            highlights.append(
                "Gui Shi Jun's GitHub (`github.com/chobukiri`) features **Digital-Twin-Bot**, "
                "**AR-iOS-Automotive-Application**, **FPS-Mutation**, and **Expenses-Tracker-**."
            )

    if not highlights:
        # General / off-topic question — reply naturally without portfolio dump
        reply = (
            "I'm Gui's Digital Twin running in offline mode right now, so I can't answer general questions fully. "
            "Try asking me about Gui's GitHub projects, tech stack, or internship availability — I know those by heart! 😄"
        )
        if err_detail:
            reply += f"\n\n*(Gemini API notice: {err_detail})*"
        return reply

    if live_context and any(w in ql for w in ["vault", "journal", "database", "supabase", "commit", "recent"]):
        highlights.append(f"Live database notes:\n{live_context[:350]}")

    reply = "\n\n".join(highlights)
    if err_detail:
        reply += f"\n\n*(Gemini API notice: {err_detail})*"
    return reply


def generate_twin_reply(
    question: str,
    chat_history: list[dict[str, Any]] | None = None,
    model_cache: dict[str, str] | None = None,
    learn_from_user: bool = False,
) -> tuple[str, bool]:
    """Return `(reply_text, used_gemini)` answering strictly what the user asked."""
    is_portfolio = _is_portfolio_query(question, chat_history)
    live_context = fetch_live_supabase_context() if is_portfolio else ""
    github_context = fetch_github_context() if is_portfolio else ""
    if not llm.is_configured():
        return (
            _synthesized_reply(question, live_context, github_context, "GEMINI_API_KEY not found in .env"),
            False,
        )

    persona_block = twin_memory.format_persona_instructions()
    instruction_parts = [
        "You are a conversational AI assistant acting as Gui Shi Jun's Digital Twin.",
        "Core rules:",
        "1. Answer ONLY what the user's message asks. Keep replies focused, direct, and natural—just like talking to Gemini.",
        "2. Do NOT dump project lists, GitHub repositories, or database notes unless the user specifically asks about them.",
        "3. For normal/casual/off-topic messages (greetings, general questions, coding help, everyday chat), reply naturally without forcing portfolio info into the answer.",
        "4. Match the tone, style traits, and example phrasing learned from Gui when available.",
    ]
    if persona_block:
        instruction_parts.append(f"--- LEARNED VOICE & MEMORY ---\n{persona_block}")
    if is_portfolio:
        instruction_parts.append(
            "5. Since the user asked about Gui's portfolio/projects/GitHub, summarize only the relevant details and include accurate repo summaries/links from below.\n\n"
            f"--- PORTFOLIO CONTEXT ---\n{PORTFOLIO_CONTEXT.strip()}\n\n"
            f"--- LIVE GITHUB REPOSITORIES ---\n{github_context or 'Unavailable'}\n\n"
            f"--- LIVE SUPABASE NOTES ---\n{live_context or 'No recent rows'}"
        )

    system = "\n\n".join(instruction_parts)
    history = [m for m in (chat_history or [])[-16:] if (m.get("content") or "").strip()]
    messages = history + [{"role": "user", "content": question.strip()}]

    result = llm.generate(system, messages, temperature=0.75, max_tokens=1024)
    if result.ok:
        if model_cache is not None:
            model_cache["model"] = result.model
        if learn_from_user and site_owner_mode():  # a visitor's words must never become the persona
            schedule_style_learning(question)
        return result.text, True
    return _synthesized_reply(question, live_context, github_context, result.error), False
