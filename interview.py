# interview.py
"""Step 6: interview mode (PLAN.md). `!interview <topic>` -> the bot asks one question at a time
and proposes facts from each answer. No Discord code here.

    question (model, or a built-in list) --owner answers--> facts (model) --> proposal cards (step 5)

Code decides everything that matters:
  * the topic is fixed by the owner's command, so every proposed fact gets that topic;
  * the model only phrases a question or splits an answer into short facts;
  * nothing is stored: each fact becomes a normal proposal card (owner presses Save);
  * the owner's visibility is chosen by the Save buttons, never by the model.
"""
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any

import facts_store
import llm
import twin_core
import vocab

logger = logging.getLogger(__name__)

MAX_QUESTIONS = 15          # one interview round; start another to keep going
IDLE_SEC = 30 * 60          # an interview idle this long ends by itself
MAX_FACTS_PER_ANSWER = 3
MAX_QUESTION_CHARS = 200

_SKIP = frozenset({"skip", "pass", "next", "idk", "i dont know", "dont know", "no idea", "none", "na", "n a"})
_STOP = frozenset({"stop", "done", "finish", "finished", "end", "quit", "exit", "stop interview",
                   "end interview", "finish interview", "that is all", "thats all", "enough"})

# Used when the model is unavailable, and as a backup when it repeats itself.
FALLBACK_QUESTIONS: dict[str, tuple[str, ...]] = {
    "projects": (
        "Which project are you proudest of, and why?",
        "Which tools or engines did you use in your latest project?",
        "What was your role in your most recent team project?",
        "What was the hardest problem you solved in a project?",
        "Which project would you like visitors to look at first?",
    ),
    "experience": (
        "Have you done any internship, job or freelance work?",
        "Have you joined any hackathon or game jam?",
        "What was your role in your most recent team?",
        "What is the biggest responsibility you have had in a team?",
    ),
    "education": (
        "What are you studying, and at which university?",
        "When do you graduate?",
        "Which course or module did you enjoy most?",
        "Have you earned any awards or certificates?",
    ),
    "skills": (
        "Which programming languages are you strongest in?",
        "Which engines or tools do you use most, such as Unity, Unreal or Blender?",
        "What skill are you learning right now?",
        "Which skill would you most like to use in an internship?",
    ),
    "availability": (
        "When can you start an internship?",
        "How long can the internship last?",
        "Are you open to remote work, or only on-site?",
        "Which city or country can you work in?",
    ),
    "contact": (
        "What is the best way for a recruiter to contact you?",
        "Do you have a LinkedIn or portfolio link to share?",
        "Which hours are you usually reachable?",
    ),
    "personal": (
        "Where are you based?",
        "What are your hobbies outside coding?",
        "What is your hardware setup?",
        "What kind of team or workplace do you enjoy?",
    ),
}


@dataclass
class Session:
    topic: str
    asked: list[str] = field(default_factory=list)
    current: str | None = None      # the question waiting for an answer
    answered: int = 0
    skipped: int = 0
    # Answers held in memory until the review: [(question, [fact texts])]. Nothing is stored before Confirm.
    answers: list[tuple[str, list[str]]] = field(default_factory=list)
    token: int = field(default_factory=lambda: int(time.time() * 1000))  # tags this interview's review
    message: Any = None             # the Discord message of the current question (for its buttons)
    question_text: str = ""          # what that message says, to restore it after 'Keep going'
    last_used: float = field(default_factory=time.monotonic)

    def touch(self) -> None:
        self.last_used = time.monotonic()

    @property
    def idle(self) -> bool:
        return time.monotonic() - self.last_used > IDLE_SEC

    @property
    def finished(self) -> bool:
        return len(self.asked) >= MAX_QUESTIONS


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", (text or "").lower().replace("'", "")).strip()


def is_skip(answer: str) -> bool:
    return " ".join(_norm(answer).split()) in _SKIP


def is_stop(answer: str) -> bool:
    return " ".join(_norm(answer).split()) in _STOP


_DONE = frozenset({"done", "finish", "finished", "that is all", "thats all", "enough"})


def is_done(answer: str) -> bool:
    """A stop word that means 'I'm finished' (as opposed to 'stop')."""
    return " ".join(_norm(answer).split()) in _DONE


def parse_topic(arg: str) -> str | None:
    topic = (arg or "").strip().lower()
    return topic if topic in facts_store.TOPICS else None


def _json(text: str) -> Any:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip())
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        return None


# ---------------------------------------------------------------------------
# Asking
# ---------------------------------------------------------------------------
def _is_repeat(question: str, asked: list[str]) -> bool:
    return any(_norm(question) == _norm(a) or vocab.overlap(question, a) >= vocab.OVERLAP_THRESHOLD
               for a in asked)


def _valid_question(question: Any, asked: list[str]) -> str | None:
    if not isinstance(question, str):
        return None
    q = facts_store.clean_text(question)
    if not (5 <= len(q) <= MAX_QUESTION_CHARS) or _is_repeat(q, asked):
        return None
    return q


def _model_question(topic: str, asked: list[str], facts: list[dict[str, Any]],
                    others: list[dict[str, Any]]) -> str | None:
    if not llm.is_configured():
        return None
    known = "\n".join(f"- {f['text'][:150]}" for f in facts[:40]) or "(nothing stored yet)"
    background = "\n".join(f"- {f['text'][:120]}" for f in others[:25]) or "(nothing)"
    done = "\n".join(f"- {q}" for q in asked) or "(none yet)"
    system = (
        "You interview Gui, the owner of a portfolio Digital Twin bot, to learn facts about them. "
        f"The topic is: {topic}. Talk to Gui as 'you'.\n"
        "Ask ONE short, specific, friendly question whose answer would be a NEW fact for the topic. "
        "Do not ask about anything the stored facts already cover, and never repeat a question already asked.\n"
        "Gui is a final-semester digital media student looking for an internship. Stay close to what the "
        "background facts show about Gui. Never assume tools, jobs or experience Gui has not mentioned "
        "(for example CI/CD, cloud hosting or machine learning). Prefer questions that deepen or clarify "
        "what is already known, or that cover basics of the topic that are still missing.\n\n"
        f"Facts already stored on this topic:\n{known}\n\n"
        f"Background facts about Gui from other topics:\n{background}\n\n"
        f"Questions already asked in this interview:\n{done}\n\n"
        'Return JSON only: {"question": "<one question>"}, or {"question": null} if nothing useful is left to ask.'
    )
    result = llm.generate(
        system, [{"role": "user", "content": f"Next question about {topic}."}],
        temperature=0.7, max_tokens=120, json_mode=True,
    )
    if not result.ok:
        return None
    data = _json(result.text)
    if isinstance(data, list) and data:
        data = data[0]
    value = data.get("question") if isinstance(data, dict) else None
    return _valid_question(value, asked)


def next_question(session: Session) -> str | None:
    """The next question, or None when the interview is over (limit reached / nothing left)."""
    if session.finished:
        return None
    everything = facts_store.list_facts(status="active")
    facts = [f for f in everything if f["topic"] == session.topic]
    others = [f for f in everything if f["topic"] != session.topic]
    question = _model_question(session.topic, session.asked, facts, others)
    if question is None:
        for candidate in FALLBACK_QUESTIONS.get(session.topic, ()):
            if not _is_repeat(candidate, session.asked):
                question = candidate
                break
    if question is None:
        return None
    session.asked.append(question)
    session.current = question
    session.touch()
    return question


# ---------------------------------------------------------------------------
# Turning an answer into facts
# ---------------------------------------------------------------------------
def extract_facts(question: str, answer: str) -> list[str]:
    """Split an answer into up to 3 short standalone facts. Never raises.

    If the model is unavailable, the raw answer is kept as one 'Q: ... | A: ...' fact, so
    nothing the owner said is lost and the fact still makes sense on its own.
    """
    answer = facts_store.clean_text(answer)
    if not answer:
        return []
    fallback = [twin_core.format_qa(question, answer)]
    if not llm.is_configured():
        return fallback
    system = (
        "You turn Gui's answer to an interview question into facts for a portfolio chatbot.\n"
        "Rules:\n"
        "- Each fact is ONE short standalone sentence in the first person ('I ...'), so it makes sense "
        "without the question.\n"
        "- Keep every detail Gui gave (names, dates, numbers) and add NOTHING Gui did not say.\n"
        f"- At most {MAX_FACTS_PER_ANSWER} facts. If the answer contains no real fact, return an empty list.\n"
        'Return JSON only: {"facts": ["...", "..."]}'
    )
    result = llm.generate(
        system, [{"role": "user", "content": f"Question: {question}\nAnswer: {answer}"}],
        temperature=0.1, max_tokens=400, json_mode=True,
    )
    if not result.ok:
        return fallback
    data = _json(result.text)
    items = data.get("facts") if isinstance(data, dict) else data
    if not isinstance(items, list):
        return fallback
    out: list[str] = []
    for item in items:
        text = facts_store.clean_text(item) if isinstance(item, str) else ""
        if text and text.lower() not in {o.lower() for o in out}:
            out.append(text)
    return out[:MAX_FACTS_PER_ANSWER]
