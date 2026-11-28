# ai_service.py
from concurrent.futures import ThreadPoolExecutor
import json
import logging
import threading
import time
from typing import Any
import requests
from database import get_setting, supabase
import twin_memory

logger = logging.getLogger(__name__)

PORTFOLIO_CONTEXT = """
Owner: Gui Shi Jun (Malaysia)
Role: Final-semester student focusing on Interactive Game Development, AR/VR Engineering, and iOS / Full-Stack development.
Internship Availability: Seeking a 12-week to 6-month internship starting February 2027.
GitHub Profile: https://github.com/chobukiri

Core Projects:
1. Digital-Twin-Bot (https://github.com/chobukiri/Digital-Twin-Bot): Python Discord bot + Streamlit web hub connected to Supabase (code_vault, analytics_log, engineering_journal).
2. AR-iOS-Automotive-Application (https://github.com/chobukiri/AR-iOS-Automotive-Application): iOS AR automotive customization app using Swift, SwiftUI, ARKit, RealityKit, Blender USDZ assets, live budget/customization logic, and Unity exploration.
3. FPS-Mutation (https://github.com/chobukiri/FPS-Mutation): Three-level Unreal Engine 5 lab-escape game built with a five-person team featuring combat, resource management, parry/dodge mechanics, and boss encounters.
4. Expenses-Tracker- (https://github.com/chobukiri/Expenses-Tracker-): Flutter/Dart mobile expense app with SQLite (sqflite + path) local storage, OpenStreetMap (flutter_map + latlong2) location picking, category/monthly views, and audio feedback.
5. Unity VR & Driving Builds: Unity/C# simulation work including Logitech G29 steering wheel integration.
"""

CANDIDATE_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-flash-lite-latest",
    "gemini-3.8-flash",
    "gemini-flash-latest",
]

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"
GEMINI_REQUEST_TIMEOUT_SEC = 15
GEMINI_TOTAL_BUDGET_SEC = 30
_GEMINI_MIN_ATTEMPT_SEC = 3
# Errors that will fail identically on every model (bad/missing key, bad request).
_GEMINI_FATAL_STATUS = {400, 401, 403}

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


def _discover_generate_model(
    api_key: str,
    skip_models: set[str] | None = None,
    timeout: float = 10,
) -> str | None:
    """Query available text-chat Gemini models for this API key if defaults fail."""
    skip = skip_models or set()
    try:
        resp = requests.get(
            GEMINI_BASE_URL,
            headers={"x-goog-api-key": api_key},
            params={"pageSize": 1000},
            timeout=timeout,
        )
        resp.raise_for_status()
        models = resp.json().get("models") or []
        excluded = (
            "embedding",
            "tts",
            "image",
            "robotics",
            "computer-use",
            "transcribe",
            "lyria",
            "nano-banana",
            "deep-research",
            "antigravity",
            "omni",
        )
        chat_candidates: list[str] = []
        for m in models:
            name = (m.get("name") or "").replace("models/", "")
            methods = m.get("supportedGenerationMethods") or []
            if (
                name not in skip
                and "generateContent" in methods
                and "gemini" in name
                and not any(tag in name for tag in excluded)
            ):
                chat_candidates.append(name)

        for name in reversed(chat_candidates):
            if "flash" in name:
                return name
        if chat_candidates:
            return chat_candidates[-1]
    except Exception as exc:
        logger.warning("Gemini model discovery failed: %s", exc)
    return None


def _build_gemini_contents(
    question: str,
    chat_history: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    """Format chat history so turns start with 'user' and strictly alternate."""
    contents: list[dict[str, Any]] = []
    if chat_history:
        for msg in chat_history[-16:]:
            role = "user" if msg.get("role") == "user" else "model"
            txt = (msg.get("content") or "").strip()
            if not txt:
                continue
            if not contents and role == "model":
                continue
            if contents and contents[-1]["role"] == role:
                contents[-1]["parts"].append({"text": txt})
            else:
                contents.append({"role": role, "parts": [{"text": txt}]})

    cleaned_question = question.strip()
    if contents and contents[-1]["role"] == "user":
        contents[-1]["parts"].append({"text": cleaned_question})
    else:
        contents.append({"role": "user", "parts": [{"text": cleaned_question}]})
    return contents


def _call_gemini(
    model_name: str,
    api_key: str,
    payload: dict[str, Any],
    timeout: float = GEMINI_REQUEST_TIMEOUT_SEC,
) -> tuple[str | None, int | None, str]:
    """Send a single generateContent request without exposing the API key in URLs."""
    url = f"{GEMINI_BASE_URL}/{model_name}:generateContent"
    try:
        resp = requests.post(
            url,
            headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
            json=payload,
            timeout=timeout,
        )
        if resp.status_code != 200:
            return None, resp.status_code, f"HTTP {resp.status_code} for {model_name}"

        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            block_reason = (data.get("promptFeedback") or {}).get("blockReason", "no candidates")
            return None, 200, f"Empty Gemini response ({block_reason})"

        parts = (candidates[0].get("content") or {}).get("parts") or []
        text_out = "".join(
            p.get("text", "") for p in parts if not p.get("thought")
        ).strip()
        if text_out:
            return text_out, 200, ""
        return None, 200, f"Empty text from {model_name}"
    except requests.RequestException as exc:
        return None, None, f"Network error for {model_name}: {type(exc).__name__}"
    except Exception as exc:
        return None, None, f"Unexpected error for {model_name}: {type(exc).__name__}"


def _learn_from_message_sync(user_message: str, api_key: str, model_name: str) -> None:
    """Analyze a user message to capture reply style traits and preferences."""
    extraction_prompt = (
        "Analyze this message written by Gui so his AI Digital Twin can mirror how he replies and remember his preferences.\n"
        "Return strict JSON with keys:\n"
        '- "style_trait": string or null (a short observation about his tone, phrasing, sentence length, or reply preference if clearly shown; otherwise null)\n'
        '- "fact": string or null (only if he states a concrete personal preference, habit, or fact about himself; otherwise null)\n'
        "Do NOT record transient questions unless they state a clear style rule (e.g. 'reply shorter') or personal fact.\n\n"
        f"Message: {user_message}"
    )
    payload = {
        "contents": [{"role": "user", "parts": [{"text": extraction_prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
            "maxOutputTokens": 200,
            "responseMimeType": "application/json",
        },
    }
    text_out, _, _ = _call_gemini(model_name, api_key, payload)
    if not text_out:
        return
    try:
        parsed = json.loads(text_out)
        if isinstance(parsed, dict):
            trait = parsed.get("style_trait")
            fact = parsed.get("fact")
            if isinstance(trait, str) and trait.strip():
                twin_memory.add_style_trait(trait.strip(), sync_supabase=False)
            if isinstance(fact, str) and fact.strip():
                twin_memory.add_learned_fact("User Note", fact.strip(), sync_supabase=False)
    except Exception as exc:
        logger.debug("Style extraction parse skipped: %s", exc)


def schedule_style_learning(user_message: str, api_key: str, model_name: str) -> None:
    """Run style/fact extraction in a daemon thread so chat replies stay fast."""
    cleaned = user_message.strip()
    if len(cleaned.split()) < 3:
        return
    thread = threading.Thread(
        target=_learn_from_message_sync,
        args=(cleaned, api_key, model_name),
        daemon=True,
    )
    thread.start()


def _synthesized_reply(
    question: str,
    live_context: str,
    github_context: str = "",
    err_detail: str = "",
) -> str:
    """Fallback reply when Gemini API is unavailable."""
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
    if any(w in ql for w in ["intern", "feb", "2027", "hire"]):
        highlights.append(
            "He is available for a **February 2027 internship** (12 weeks to 6 months)."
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
    api_key = get_gemini_api_key()

    if not api_key:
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

    payload = {
        "systemInstruction": {"parts": [{"text": "\n\n".join(instruction_parts)}]},
        "contents": _build_gemini_contents(question, chat_history),
        "generationConfig": {"temperature": 0.75, "maxOutputTokens": 1024},
    }

    models_to_try: list[str] = []
    if model_cache and model_cache.get("model"):
        models_to_try.append(model_cache["model"])
    for m in CANDIDATE_MODELS:
        if m not in models_to_try:
            models_to_try.append(m)

    # Overall time budget so a Gemini outage can't stall the visitor for minutes.
    deadline = time.monotonic() + GEMINI_TOTAL_BUDGET_SEC
    last_error = ""
    fatal = False

    def _try(model_name: str) -> str | None:
        nonlocal last_error, fatal
        remaining = deadline - time.monotonic()
        if remaining < _GEMINI_MIN_ATTEMPT_SEC:
            last_error = "Gemini did not respond in time"
            return None
        text_out, status, err = _call_gemini(
            model_name, api_key, payload, timeout=min(GEMINI_REQUEST_TIMEOUT_SEC, remaining)
        )
        if text_out:
            if model_cache is not None:
                model_cache["model"] = model_name
            if learn_from_user:
                schedule_style_learning(question, api_key, model_name)
            return text_out
        last_error = err
        if status in _GEMINI_FATAL_STATUS:
            fatal = True
        return None

    for model_name in models_to_try:
        reply = _try(model_name)
        if reply:
            return reply, True
        if fatal or deadline - time.monotonic() < _GEMINI_MIN_ATTEMPT_SEC:
            break

    remaining = deadline - time.monotonic()
    if not fatal and remaining >= _GEMINI_MIN_ATTEMPT_SEC * 2:
        discovered = _discover_generate_model(
            api_key, skip_models=set(models_to_try), timeout=min(10, remaining / 2)
        )
        if discovered:
            reply = _try(discovered)
            if reply:
                return reply, True

    return _synthesized_reply(question, live_context, github_context, last_error), False
