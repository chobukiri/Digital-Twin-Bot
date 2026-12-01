"""A scripted stand-in for llm.generate. Records every call, so tests can read the prompts.

    llm.on(ANSWER, {"reply": "Ice cream.", "used_fact_ids": [3]})   # dicts are sent as JSON
    llm.on(CLASSIFY, None)                                           # None = the model is down

Rules match on text in the system prompt; the first matching rule wins. A rule given several
replies uses them in order and then repeats the last one. A call that matches no rule fails
like an unreachable model and is listed in `llm.unscripted`.
"""
from __future__ import annotations

import json
from typing import Any

import llm

# Text that identifies each kind of prompt the bot sends.
ANSWER = 'Return JSON only: {"reply"'
SMALL_TALK = "Reply briefly and warmly to this small talk"
CLASSIFY = "work out what Gui wants"
CATEGORY = "You file facts about a person into a category tree"
INTERVIEW_QUESTION = "You interview Gui"
EXTRACT = "You turn Gui's answer to an interview question into facts"
JOB_MATCH = "You compare a job description with facts about Gui Shi Jun"
GITHUB = "You read one of Gui's GitHub repositories"
GROUP = "You group short texts that mean the same"
SITE = "You compare a portfolio site's text with Gui's facts"
QUALITY = "You look at answers a portfolio assistant gave"
SUGGEST = "You help a portfolio chatbot understand words"


class ScriptedLLM:
    def __init__(self) -> None:
        self.rules: list[list[Any]] = []  # [match, replies, position]
        self.calls: list[dict[str, Any]] = []
        self.unscripted: list[dict[str, Any]] = []

    def on(self, match: str, *replies: Any) -> "ScriptedLLM":
        self.rules.append([match, list(replies) or [None], 0])
        return self

    def calls_for(self, match: str) -> list[dict[str, Any]]:
        return [c for c in self.calls if match in c["system"]]

    def prompt_text(self) -> str:
        """Everything ever sent to the model, as one string (for leak checks)."""
        parts = []
        for c in self.calls:
            parts.append(c["system"])
            parts.extend(m.get("content", "") for m in c["messages"])
        return "\n".join(parts)

    def __call__(self, system: str, messages: list[dict[str, str]], **kwargs: Any) -> llm.LLMResult:
        call = {"system": system, "messages": [dict(m) for m in messages], **kwargs}
        self.calls.append(call)
        for rule in self.rules:
            match, replies, pos = rule
            if match in system:
                reply = replies[min(pos, len(replies) - 1)]
                rule[2] = pos + 1
                if callable(reply):
                    reply = reply(system, messages)
                if reply is None:
                    return llm.LLMResult(None, error="scripted failure")
                text = reply if isinstance(reply, str) else json.dumps(reply)
                return llm.LLMResult(text, model="scripted")
        self.unscripted.append(call)
        return llm.LLMResult(None, error="unscripted call")
