# llm.py
"""The ONE place that talks to a language model (PLAN.md step 3).

Everything else calls `generate()` and never sees provider details.

Settings (.env):
    LLM_PROVIDER   gemini (default). Add a new provider by writing one
                   `_<provider>_generate()` function and registering it in _PROVIDERS.
    LLM_MODEL      optional preferred model name. If unset or failing, the
                   provider's fallback list and model discovery are used.

Message format (provider-neutral):
    [{"role": "user" | "assistant", "content": "..."}]
"""
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass
from typing import Any, Callable

import requests

from database import get_setting

logger = logging.getLogger(__name__)

DEFAULT_TIME_BUDGET_SEC = 30
_PER_REQUEST_TIMEOUT_SEC = 15
_MIN_ATTEMPT_SEC = 3


@dataclass
class LLMResult:
    text: str | None          # None means every attempt failed
    model: str | None = None  # which model produced the text
    error: str = ""           # last error, for logging / UI notices

    @property
    def ok(self) -> bool:
        return bool(self.text)


def provider_name() -> str:
    return (get_setting("LLM_PROVIDER") or "gemini").lower()


def is_configured() -> bool:
    """True if the active provider has an API key."""
    if provider_name() == "gemini":
        return bool(get_setting("GEMINI_API_KEY"))
    return False


def generate(
    system: str,
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.5,
    max_tokens: int = 1024,
    json_mode: bool = False,
    time_budget: float = DEFAULT_TIME_BUDGET_SEC,
) -> LLMResult:
    """Send one request to the configured provider. Never raises."""
    impl = _PROVIDERS.get(provider_name())
    if impl is None:
        return LLMResult(None, error=f"Unknown LLM_PROVIDER '{provider_name()}'")
    try:
        return impl(system, messages, temperature, max_tokens, json_mode, time_budget)
    except Exception as exc:  # defensive: callers rely on "never raises"
        logger.exception("LLM provider crashed")
        return LLMResult(None, error=f"{type(exc).__name__}")


_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$")


def parse_json(text: str | None) -> Any:
    """The JSON value in a model reply, or None. Never raises.

    Accepts a bare value, one wrapped in ``` fences, or one with a few words around it
    ("Here you go: {...}"). Anything that still isn't valid JSON (for example a reply cut off
    by the token limit) gives None, so callers fall back instead of showing raw text.
    """
    cleaned = _FENCE_RE.sub("", (text or "").strip())
    if not cleaned:
        return None
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    for opener, closer in (("{", "}"), ("[", "]")):
        start, end = cleaned.find(opener), cleaned.rfind(closer)
        if 0 <= start < end:
            try:
                return json.loads(cleaned[start:end + 1])
            except json.JSONDecodeError:
                continue
    return None


# ===========================================================================
# Gemini
# ===========================================================================
_GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"
_GEMINI_FALLBACK_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-flash-lite-latest",
    "gemini-3.8-flash",
    "gemini-flash-latest",
]
# Errors that fail identically on every model (bad/missing key, bad request).
_GEMINI_FATAL_STATUS = {400, 401, 403}
_GEMINI_DISCOVERY_EXCLUDE = (
    "embedding", "tts", "image", "robotics", "computer-use", "transcribe",
    "lyria", "nano-banana", "deep-research", "antigravity", "omni",
)
_gemini_last_good_model: str | None = None


def _gemini_contents(messages: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Gemini needs turns that start with 'user' and strictly alternate."""
    contents: list[dict[str, Any]] = []
    for msg in messages:
        role = "user" if msg.get("role") == "user" else "model"
        text = (msg.get("content") or "").strip()
        if not text:
            continue
        if not contents and role == "model":
            continue
        if contents and contents[-1]["role"] == role:
            contents[-1]["parts"].append({"text": text})
        else:
            contents.append({"role": role, "parts": [{"text": text}]})
    return contents


def _gemini_call(model: str, key: str, payload: dict, timeout: float) -> tuple[str | None, int | None, str]:
    try:
        resp = requests.post(
            f"{_GEMINI_BASE_URL}/{model}:generateContent",
            headers={"x-goog-api-key": key, "Content-Type": "application/json"},
            json=payload,
            timeout=timeout,
        )
        if resp.status_code != 200:
            return None, resp.status_code, f"HTTP {resp.status_code} for {model}"
        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            reason = (data.get("promptFeedback") or {}).get("blockReason", "no candidates")
            return None, 200, f"Empty Gemini response ({reason})"
        parts = (candidates[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
        return (text, 200, "") if text else (None, 200, f"Empty text from {model}")
    except requests.RequestException as exc:
        return None, None, f"Network error for {model}: {type(exc).__name__}"


def _gemini_discover(key: str, skip: set[str], timeout: float) -> str | None:
    try:
        resp = requests.get(
            _GEMINI_BASE_URL, headers={"x-goog-api-key": key},
            params={"pageSize": 1000}, timeout=timeout,
        )
        resp.raise_for_status()
        names = []
        for m in resp.json().get("models") or []:
            name = (m.get("name") or "").replace("models/", "")
            if (
                name not in skip
                and "generateContent" in (m.get("supportedGenerationMethods") or [])
                and "gemini" in name
                and not any(tag in name for tag in _GEMINI_DISCOVERY_EXCLUDE)
            ):
                names.append(name)
        for name in reversed(names):
            if "flash" in name:
                return name
        return names[-1] if names else None
    except Exception as exc:
        logger.warning("Gemini model discovery failed: %s", exc)
        return None


def _gemini_generate(
    system: str,
    messages: list[dict[str, str]],
    temperature: float,
    max_tokens: int,
    json_mode: bool,
    time_budget: float,
) -> LLMResult:
    global _gemini_last_good_model
    key = get_setting("GEMINI_API_KEY")
    if not key:
        return LLMResult(None, error="GEMINI_API_KEY not found in .env")

    config: dict[str, Any] = {"temperature": temperature, "maxOutputTokens": max_tokens}
    if json_mode:
        config["responseMimeType"] = "application/json"
    payload: dict[str, Any] = {"contents": _gemini_contents(messages), "generationConfig": config}
    if system.strip():
        payload["systemInstruction"] = {"parts": [{"text": system}]}

    order: list[str] = []
    for m in (get_setting("LLM_MODEL"), _gemini_last_good_model, *_GEMINI_FALLBACK_MODELS):
        if m and m not in order:
            order.append(m)

    deadline = time.monotonic() + time_budget
    last_error = ""

    def attempt(model: str) -> tuple[str | None, bool]:
        nonlocal last_error
        remaining = deadline - time.monotonic()
        if remaining < _MIN_ATTEMPT_SEC:
            last_error = "Model did not respond in time"
            return None, True
        text, status, err = _gemini_call(model, key, payload, min(_PER_REQUEST_TIMEOUT_SEC, remaining))
        if text:
            return text, False
        last_error = err
        return None, status in _GEMINI_FATAL_STATUS

    for model in order:
        text, stop = attempt(model)
        if text:
            _gemini_last_good_model = model
            return LLMResult(text, model)
        if stop:
            return LLMResult(None, error=last_error)

    remaining = deadline - time.monotonic()
    if remaining >= _MIN_ATTEMPT_SEC * 2:
        found = _gemini_discover(key, set(order), min(10, remaining / 2))
        if found:
            text, _ = attempt(found)
            if text:
                _gemini_last_good_model = found
                return LLMResult(text, found)
    return LLMResult(None, error=last_error)


_PROVIDERS: dict[str, Callable[..., LLMResult]] = {
    "gemini": _gemini_generate,
}
