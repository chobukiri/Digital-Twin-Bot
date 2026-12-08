# ai_service.py
"""The public site's chat and small site helpers.

The chat answers ONLY from the facts the owner marked public, through the same path the bot's
`!askpublic` preview uses: twin_core.answer_question(audience="public"). Code picks the facts and the
label; the model only phrases the reply (PLAN.md decision rules, section A). Nothing here can write
facts: the site has no admin key (TWIN_PUBLIC_SITE, audit P3).
"""
import logging
import time
from typing import Any

import requests

import limits_store
import live_chat
import twin_core
import untrusted
import visitor_questions
from database import get_setting

logger = logging.getLogger(__name__)

_GITHUB_CACHE_TTL_SEC = 600
_REPO_LIST_CACHE: dict[str, Any] = {"ts": 0.0, "repos": None}

MAX_QUESTION_CHARS = untrusted.MAX_VISITOR_CHARS  # the chat box's limit

GREETING = "Hi! I'm Gui's Digital Twin. Ask me about Gui's projects, skills, education or internship availability."


def site_owner_mode() -> bool:
    """True only where the OWNER runs the site (SITE_OWNER_MODE=1 in .env).

    It only decides whether the chat status shows technical details. Never set it where the site
    is public.
    """
    return (get_setting("SITE_OWNER_MODE") or "").lower() in ("1", "true", "yes")


def get_gemini_api_key() -> str | None:
    """Return the configured Gemini API key from .env."""
    return get_setting("GEMINI_API_KEY")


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
    """Number of public non-fork project repos, or None if GitHub is unreachable."""
    repos = fetch_public_repos()
    if repos is None:
        return None
    return sum(not str(r.get("name") or "").lower().endswith(".md") for r in repos)  # "README.md" is a page, not a project


OFF_REPLY = "Gui has switched the assistant off for now, so I can't answer."
MESSAGE_PASSED = "Your message has been passed on to Gui."
FORWARDED_NOTE = "I've passed your question on to Gui, so the answer may be here next time."


def visitor_turns(messages: list[dict]) -> list[dict[str, str]]:
    """The visitor's recent conversation with the BOT, for follow-ups. Anything Gui typed starts it
    afresh: Gui's own messages never go into a prompt, and a "yes" after one is meant for Gui."""
    turns: list[dict[str, str]] = []
    for msg in messages:
        if msg.get("role") in ("gui", "job", "match"):  # a job match carries pasted text: never in a prompt again
            turns = []
        elif msg.get("role") in ("user", "assistant"):
            turns.append({"role": msg["role"], "content": str(msg.get("content") or "")})
    return turns[-2:]


def _labelled(label: str | None, text: str) -> str:
    """On the site every answer comes from public facts, so "Public info:" told visitors nothing and
    looked odd (owner, 2026-12-08): it is left out here. Discord keeps its labels. Any other label
    (which the site should never get) would still show."""
    return f"**{label}**\n\n{text}" if label and label != twin_core.LABEL_PUBLIC else text


def generate_twin_reply(question: str, session_id: str, turns: list[dict[str, str]] | None = None) -> str:
    """The site chat's reply to one visitor message, as markdown, with its source label.

    Public facts only. `turns` = this visitor's own last exchange with the bot (visitor_turns), so a
    follow-up like "yes" makes sense; the owner's chat history never gets here. A question the public facts can't answer is forwarded to the
    owner (M2.3: sql/09, then a card in #twin-review); the reply says so only if that worked. The
    reply is the same whether or not a word was understood (audit P6).

    `session_id` = this browser session (random, made by the site). Every message is counted in
    Supabase first (M2.4, sql/11); over a limit, the visitor gets the limit message and nothing else
    runs: no model call, no forwarding. If the limits can't be checked, the chat doesn't answer.
    """
    question = untrusted.clean(question)
    usage = limits_store.use_message(session_id, question)  # the owner's live card shows the question
    if usage.status == "taken_over":  # Gui is answering this visitor personally (sql/14): no model call
        live_chat.log_turn(session_id, question, None)
        return live_chat.TAKEN_OVER_NOTE
    if usage.status == "off":  # the owner switched the chat off (sql/15): no answer, the message reaches Gui
        passed = live_chat.log_turn(session_id, question, None)
        return OFF_REPLY + (" " + MESSAGE_PASSED if passed else "") + " " + limits_store.GITHUB_HINT
    if usage.status == "low_mode":  # low usage mode: Gui's notes as written, no model call
        basic = twin_core.basic_answer(question)
        text = _labelled(basic.label, basic.text)
        if live_chat.log_turn(session_id, question, text):
            text += "\n\n" + MESSAGE_PASSED
        return text
    if not usage.ok:
        return limits_store.visitor_text(usage)
    reply = twin_core.answer_question(question, audience="public", record_unknown=False, visitor_turns=turns)
    if reply.kind == "unavailable" and "429" in (reply.error or ""):
        limits_store.report_model_problem("quota")  # warns Gui, and the site goes to low mode for an hour
    unanswered = reply.kind in visitor_questions.KINDS or reply.unanswered
    text = reply.text if reply.unanswered else _labelled(reply.label, reply.text)
    kind = reply.kind if reply.kind in visitor_questions.KINDS else "no_info"
    if unanswered and visitor_questions.submit(question, kind):
        text += "\n\n" + FORWARDED_NOTE
    live_chat.log_turn(session_id, question, text)  # the owner watches it in #twin-live
    return text
