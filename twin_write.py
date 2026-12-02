# twin_write.py
"""Step 5: adding, updating and deleting facts by chat (PLAN.md section B and the step 5 draft).

Independent of Discord. The flow for every change is:

    owner message --classify (model)--> intent --validate (code)--> proposal card
                  --button press--> apply (code) --> facts table

* The model only READS the message: what the owner wants, the fact's wording, a topic,
  and which existing fact is meant. Code checks every field and decides the rest.
* Nothing is written until a button is pressed (decision 1). Every delete waits for a
  button too (decision 2). The Save (public) warning is on every save card (decision 3).
* Visibility defaults to owner only; public needs the "Save (public)" button (B.2).
* Proposals are rows in `proposals` (kind 'fact'), so a restart loses nothing, and the
  existing 48-hour auto-ignore applies to them.

Payload of a 'fact' proposal:
    action        add | update | delete | visibility | unclear
    text, topic   the fact to save (add / update / unclear)
    target_id     the existing fact (update / delete / visibility)
    target_text, target_visibility, target_topic   snapshot shown on the card
    visibility    the new visibility (visibility action only)
    auto          True when code (not the owner) decided this is an update
    message       the owner's original message (unclear only)
    github        where a proposal from GitHub comes from: repo, url, quote, team (github_learn.py)
    cv            a proposal from the owner's CVs: key, from (which CVs; cv_facts.py)
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any

import categories_store
import facts_store
import llm
import proposals_store
import twin_core
import untrusted
import vocab

logger = logging.getLogger(__name__)

ACTIONS = ("add", "update", "delete", "question", "unclear")
MAX_ITEMS = 3
MAX_FACTS_FOR_CLASSIFIER = 120
CARD_TEXT_LIMIT = 600  # each fact shown on a card is shortened to this, so a card fits 2,000 chars
PUBLIC_WARNING = "⚠️ **Save (public)** means visitors will be able to see this fact."

# ---------------------------------------------------------------------------
# 1. Is this message obviously a question? (no model call needed)
# ---------------------------------------------------------------------------
_QUESTION_STARTS = frozenset("""
what whats what's who whos who's whom whose where wheres when why how hows which
is are am was were do does did have has can could would will should shall may might
tell list show any
""".split())
# Words that signal a change request. A message containing one always goes to the classifier.
_WRITE_WORDS = frozenset("""
add save remember note update change changed edit correct fix delete remove forget
hide share record store replace rename
""".split())


_SENTENCE_RE = re.compile(r"[^.!?\n]+[.!?]*")


def _is_small_talk(tokens: list[str]) -> bool:
    return all(t in vocab.SMALL_TALK or t in vocab.STOPWORDS for t in tokens)


def _is_question_sentence(sentence: str, tokens: list[str]) -> bool:
    rest = tokens
    while rest and rest[0] in vocab.SMALL_TALK:  # "hi, what is ..."
        rest = rest[1:]
    return sentence.rstrip().endswith("?") or bool(rest and rest[0] in _QUESTION_STARTS)


def looks_like_question(text: str) -> bool:
    """True when the message is clearly a question or small talk, so no write can be meant.

    Every sentence must be a question or small talk. "I did a hackathon in May 2026. What are my
    skills?" has a statement in it, so it goes to the classifier, which gives the fact a card and
    answers the question (it used to count as a question only, and the fact was lost).
    """
    tokens = vocab.tokenize(text)
    if not tokens:
        return True
    if any(t in _WRITE_WORDS for t in tokens):
        return False
    if _is_small_talk(tokens):
        return True  # "hi", "thanks", "ok cool"
    for sentence in _SENTENCE_RE.findall(text):
        words = vocab.tokenize(sentence)
        if words and not _is_small_talk(words) and not _is_question_sentence(sentence, words):
            return False
    return True


# ---------------------------------------------------------------------------
# 2. Classification (model) and validation (code)
# ---------------------------------------------------------------------------
@dataclass
class Intent:
    action: str
    text: str = ""
    topic: str | None = None
    target_id: int | None = None


def _classifier_prompt(facts: list[dict[str, Any]]) -> str:
    lines = "\n".join(
        f"[{f['id']}] ({f['topic']}) {f['text'][:160]}" for f in facts[:MAX_FACTS_FOR_CLASSIFIER]
    ) or "(no facts stored yet)"
    return (
        "You read one message that Gui, the owner, typed into the private console of their Digital Twin "
        "bot, and work out what Gui wants. You never store anything yourself; Gui confirms every change.\n\n"
        "Actions:\n"
        '- "question": Gui asks something, chats, or reacts ("thanks", "ok"). Nothing is stored.\n'
        '- "add": Gui states a new fact about themselves ("I also did a hackathon in May 2026", '
        '"my favourite colour is blue").\n'
        '- "update": Gui says an existing fact changed or is wrong and gives the new version '
        '("update my internship to April 2027", "actually my favourite dessert is cheesecake now").\n'
        '- "delete": Gui asks to remove or forget an existing fact ("delete the hackathon fact").\n'
        '- "unclear": you cannot tell whether it is a fact to store or a question.\n\n'
        "Rules:\n"
        f"- A message may hold up to {MAX_ITEMS} separate facts or requests: one item each, one fact per item.\n"
        '- "text" (add, update): the fact as one short standalone sentence, in Gui\'s own words, first '
        "person. Keep every detail Gui gave and add nothing. When updating a 'Q: ... | A: ...' fact, keep "
        "the Q part exactly and write the new answer: 'Q: <same question> | A: <new answer>'.\n"
        '- "text" (question): the question exactly as Gui asked it.\n'
        f'- "topic": one of {", ".join(facts_store.TOPICS)}.\n'
        '- "target_id" (update, delete): the id of the existing fact below that Gui means, or null if none '
        "clearly matches. Never invent an id.\n\n"
        f"Existing facts:\n{lines}\n\n"
        'Return JSON only: {"items": [{"action": "...", "text": "...", "topic": "...", "target_id": null}]}'
    )


def _int_or_none(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().lstrip("#").isdigit():
        return int(value.strip().lstrip("#"))
    return None


def _parse_items(text: str) -> list[Any] | None:
    """Accept {"items": [...]}, a bare [...] list, or a single {...} item."""
    data = llm.parse_json(text)
    if isinstance(data, dict):
        data = data.get("items") if "items" in data else [data]
    return data if isinstance(data, list) else None


def classify(message: str, facts: list[dict[str, Any]]) -> list[Intent] | None:
    """Ask the model what the message wants. None = model unavailable or reply unusable."""
    if not llm.is_configured():
        return None
    result = llm.generate(
        _classifier_prompt(facts), [{"role": "user", "content": message}],
        temperature=0.1, max_tokens=700, json_mode=True,
    )
    if not result.ok:
        logger.warning("Classifier unavailable: %s", result.error)
        return None
    items = _parse_items(result.text)
    if not items:
        return None
    intents: list[Intent] = []
    for item in items[:MAX_ITEMS]:
        if not isinstance(item, dict) or item.get("action") not in ACTIONS:
            continue
        text = item.get("text")
        topic = item.get("topic")
        intents.append(Intent(
            action=item["action"],
            text=facts_store.clean_text(text) if isinstance(text, str) else "",
            topic=topic if topic in facts_store.TOPICS else None,  # anything else: code guesses
            target_id=_int_or_none(item.get("target_id")),
        ))
    return intents or None


def _guess_topic(text: str) -> str:
    """Code fallback when the model gave no valid topic: the keyword map, else 'personal'."""
    topics = sorted(vocab.analyze(text, "owner").topics)
    return topics[0] if topics else "personal"


# ---------------------------------------------------------------------------
# 3. Turning a message into proposals
# ---------------------------------------------------------------------------
@dataclass
class MessagePlan:
    question: str | None = None                                  # answer this as a question
    proposals: list[dict[str, Any]] = field(default_factory=list)  # post one card each
    notes: list[str] = field(default_factory=list)               # short replies to post as well


def _snapshot(fact: dict[str, Any]) -> dict[str, Any]:
    return {
        "target_id": fact["id"],
        "target_text": fact["text"],
        "target_visibility": fact["visibility"],
        "target_topic": fact["topic"],
    }


def _fit_text(text: str) -> tuple[str | None, str]:
    text = facts_store.clean_text(text)
    if not text:
        return None, "The fact is empty."
    if len(text) > facts_store.MAX_FACT_LENGTH:
        return None, f"That fact is too long ({len(text)} > {facts_store.MAX_FACT_LENGTH} characters)."
    return text, ""


def _exact(text: str, facts: list[dict[str, Any]]) -> dict[str, Any] | None:
    lowered = facts_store.clean_text(text).lower()
    return next((f for f in facts if facts_store.clean_text(f["text"]).lower() == lowered), None)


def add_or_update(text: str, topic: str, facts: list[dict[str, Any]]) -> dict[str, Any]:
    """Section B.3: a new fact that overlaps an existing one in the same topic by >= 60%
    is proposed as an update of it; otherwise as an add."""
    same_topic = [f for f in facts if f["topic"] == topic]
    match, score = vocab.best_match(text, same_topic)
    if match is not None and score >= vocab.OVERLAP_THRESHOLD:
        return {"action": "update", "text": text, "topic": topic, "auto": True, **_snapshot(match)}
    return {"action": "add", "text": text, "topic": topic}


def _plan_intent(intent: Intent, message: str, facts: list[dict[str, Any]], plan: MessagePlan) -> None:
    by_id = {f["id"]: f for f in facts}

    if intent.action == "unclear":
        plan.proposals.append({
            "action": "unclear", "message": facts_store.clean_text(message)[:facts_store.MAX_FACT_LENGTH],
            "text": intent.text, "topic": intent.topic,
        })
        return

    if intent.action == "delete":
        target = by_id.get(intent.target_id) if intent.target_id is not None else None
        if target is None and intent.text:
            match, score = vocab.best_match(intent.text, facts)
            target = match if score >= vocab.OVERLAP_THRESHOLD else None
        if target is None:
            plan.notes.append(
                "🤷 I couldn't tell which fact to delete. Use `!facts` to find its number, "
                "then `!delete <number>`."
            )
            return
        plan.proposals.append({"action": "delete", **_snapshot(target)})
        return

    # add / update
    text, err = _fit_text(intent.text or message)
    if text is None:
        plan.notes.append(f"⚠️ {err} Nothing was saved.")
        return
    duplicate = _exact(text, facts)
    if duplicate is not None:
        plan.notes.append(f"ℹ️ That's already saved as fact #{duplicate['id']}, so there's nothing to add.")
        return

    if intent.action == "update":
        target = by_id.get(intent.target_id) if intent.target_id is not None else None
        if target is None:
            match, score = vocab.best_match(text, facts)
            target = match if score >= vocab.OVERLAP_THRESHOLD else None
        if target is not None:
            topic = intent.topic or target["topic"]
            plan.proposals.append({"action": "update", "text": text, "topic": topic, "auto": False,
                                   **_snapshot(target)})
            return
        plan.notes.append("🔎 I couldn't find the fact to update, so here it is as a new fact instead.")

    topic = intent.topic or _guess_topic(text)
    plan.proposals.append(add_or_update(text, topic, facts))


def plan_message(message: str) -> MessagePlan:
    """Decide what to do with one owner chat message. Never writes a fact."""
    if looks_like_question(message):
        return MessagePlan(question=message)
    facts = facts_store.list_facts(status="active")
    intents = classify(message, facts)
    if not intents:
        return MessagePlan(question=message)  # model unavailable: behave exactly as before step 5

    plan = MessagePlan()
    questions = [i for i in intents if i.action == "question"]
    for intent in intents:
        if intent.action != "question":
            _plan_intent(intent, message, facts, plan)
    if questions:
        # Several question items come from the same message; answer the message once.
        plan.question = message if len(questions) == len(intents) else " ".join(
            q.text for q in questions if q.text) or None
    return plan


def plan_texts(texts: list[str], topic: str, tag: int | None = None,
               seen: set[str] | None = None) -> MessagePlan:
    """Proposal payloads for facts that are already worded (interview mode). Never writes.

    Same rules as a typed statement: exact duplicates are skipped, and a fact that overlaps an
    active one in the topic by 60% or more becomes an update card.
    `tag` marks the cards of one interview. `seen` (shared between calls) skips repeats across answers.
    """
    plan = MessagePlan()
    facts = facts_store.list_facts(status="active")
    seen = set() if seen is None else seen
    for raw in texts:
        text, err = _fit_text(raw)
        if text is None:
            plan.notes.append(f"⚠️ {err} Skipped that one.")
            continue
        if text.lower() in seen:
            continue
        seen.add(text.lower())
        duplicate = _exact(text, facts)
        if duplicate is not None:
            plan.notes.append(f"ℹ️ Already saved as fact #{duplicate['id']}, so I skipped: {text[:80]}")
            continue
        payload = add_or_update(text, topic, facts)
        if tag is not None:
            payload["interview"] = tag
        plan.proposals.append(payload)
    return plan


# ---------------------------------------------------------------------------
# Interview review: every answer gets Owner only / Public / Don't save, then one Confirm saves them.
# The answers are proposals (kind 'fact') flagged review=True and tagged with the interview token, so
# they survive a restart, expire after 48 hours, and are saved by the same `apply` as any other card.
# ---------------------------------------------------------------------------
REVIEW_CHOICES = ("owner_only", "public", "skip")


def build_review(token: int, topic: str, answers: list[tuple[str, list[str]]]
                 ) -> tuple[list[dict[str, Any]], list[str]]:
    """Payloads for the review (one per fact, in order) and notes about facts skipped. Never writes."""
    payloads: list[dict[str, Any]] = []
    notes: list[str] = []
    seen: set[str] = set()
    for question, texts in answers:
        plan = plan_texts(texts, topic, token, seen)
        notes += plan.notes
        for payload in plan.proposals:
            payload.update({"review": True, "choice": None, "question": question})
            payloads.append(payload)
    for i, payload in enumerate(payloads, 1):
        payload["index"], payload["total"] = i, len(payloads)
    return payloads, notes


def review_text(payload: dict[str, Any], final: str | None = None) -> str:
    """The message for one answer in the review. `final` replaces the choice line once it is settled."""
    lines = [f"**{payload.get('index')}/{payload.get('total')}** · {_shown(payload.get('question', ''))}"]
    if payload.get("action") == "update":
        lines.append(f"✏️ Replaces #{payload['target_id']}: {_shown(payload['target_text'])}")
    lines.append(f"> {_shown(payload['text'])}")
    if final:
        lines.append(final)
    else:
        lines.append({
            None: "⏳ Choose: owner only, public, or don't save.",
            "owner_only": "🔒 Will be saved as **owner only**.",
            "public": "🌐 Will be saved as **public** (visitors can see it).",
            "skip": "🗑️ Won't be saved.",
        }[payload.get("choice")])
    return "\n".join(lines)


def _review_rows(token: int) -> list[dict[str, Any]]:
    rows = [r for r in proposals_store.list_pending(limit=500)
            if r["kind"] == "fact" and (r.get("payload") or {}).get("review")
            and r["payload"].get("interview") == token]
    return sorted(rows, key=lambda r: r["payload"].get("index", 0))


def review_counts(token: int) -> dict[str, int]:
    counts = {"owner_only": 0, "public": 0, "skip": 0, "unresolved": 0, "total": 0}
    for row in _review_rows(token):
        choice = row["payload"].get("choice")
        counts["unresolved" if choice is None else choice] += 1
        counts["total"] += 1
    return counts


def review_summary_text(counts: dict[str, int]) -> str:
    lines = [
        f"📋 **Review your answers** ({counts['total']}). Choose **Owner only**, **Public** or **Don't save** "
        "for every answer below, then press **Confirm**. Nothing is saved until you confirm.",
        f"🔒 {counts['owner_only']} owner only · 🌐 {counts['public']} public · "
        f"🗑️ {counts['skip']} not saved · ⏳ {counts['unresolved']} still to choose",
    ]
    if counts["public"]:
        lines.append("⚠️ Public answers will be visible to visitors.")
    return "\n".join(lines)


def review_choose(proposal_id: int, choice: str) -> tuple[dict[str, Any] | None, str]:
    """Set the choice for one answer. Returns (updated payload, error)."""
    if choice not in REVIEW_CHOICES:
        return None, "Unknown choice."
    with proposals_store.editing(proposal_id):  # audit B4: no lost edits
        row, problem = _open(proposal_id)
        if row is None:
            return None, problem.message
        payload = dict(row["payload"])
        if not payload.get("review"):
            return None, "That isn't an interview answer."
        payload["choice"] = choice
        if proposals_store.update_payload(proposal_id, payload) is None:
            return None, "This answer was already handled."
        return payload, ""


def review_confirm(token: int) -> dict[str, Any]:
    """Save every answer marked owner only / public; drop the ones marked don't save.

    Refuses (error set) while any answer still has no choice. Each save goes through `apply`, so
    a fact changed meanwhile, or an answer already saved, is reported instead of duplicated.
    Only answers THIS call claimed are reported: one another click already handled is left out,
    so a second Confirm can never overwrite what the first one reported (audit B3).
    """
    rows = _review_rows(token)
    result: dict[str, Any] = {"saved": [], "skipped": [], "failed": [], "error": ""}
    if any(r["payload"].get("choice") is None for r in rows):
        result["error"] = "Choose for every answer first."
        return result
    for row in rows:
        payload = row["payload"]
        ref = {"payload": payload, "channel_id": payload.get("channel_id"), "message_id": payload.get("message_id")}
        choice = payload["choice"]
        if choice == "skip":
            if proposals_store.claim(row["id"], "cancelled"):
                result["skipped"].append(ref)
            continue
        out = apply(row["id"], choice)
        if out.already_handled:
            continue
        if out.ok and out.fact_id:
            result["saved"].append({**ref, "fact_id": out.fact_id, "visibility": choice})
        elif out.ok:  # e.g. an identical fact was saved meanwhile
            result["skipped"].append({**ref, "reason": out.message})
        else:
            result["failed"].append({**ref, "reason": out.message})
    return result


def review_cancel(token: int) -> list[dict[str, Any]]:
    """Drop every answer of the review. Returns the message references to update."""
    refs = []
    for row in _review_rows(token):
        if proposals_store.claim(row["id"], "cancelled"):
            refs.append({"channel_id": row["payload"].get("channel_id"), "message_id": row["payload"].get("message_id")})
    return refs


def create_proposal(payload: dict[str, Any]) -> dict[str, Any]:
    return proposals_store.create("fact", payload)


# ---------------------------------------------------------------------------
# 4. Commands that create cards directly: !delete, !hide, !share
# ---------------------------------------------------------------------------
def _active_fact(arg: str) -> tuple[dict[str, Any] | None, str]:
    raw = (arg or "").strip().lstrip("#")
    if not raw.isdigit():
        return None, "Give the fact's number, e.g. `12`. Use `!facts` to see them."
    fact = facts_store.get_fact(int(raw))
    if fact is None:
        return None, f"I can't find fact #{raw}."
    if fact["status"] != "active":
        return None, f"Fact #{raw} isn't active (it is {fact['status']})."
    return fact, ""


def propose_delete(arg: str) -> tuple[dict[str, Any] | None, str]:
    fact, err = _active_fact(arg)
    if fact is None:
        return None, err
    return create_proposal({"action": "delete", **_snapshot(fact)}), ""


def propose_visibility(arg: str, visibility: str) -> tuple[dict[str, Any] | None, str]:
    fact, err = _active_fact(arg)
    if fact is None:
        return None, err
    if fact["visibility"] == visibility:
        where = "public" if visibility == "public" else "owner only"
        return None, f"Fact #{fact['id']} is already {where}."
    return create_proposal({"action": "visibility", "visibility": visibility, **_snapshot(fact)}), ""


def propose_edit(fact_id: int, new_text: str, **extra: Any) -> tuple[dict[str, Any] | None, str]:
    """The fact browser's Edit: an update card for one fact (the old version is kept as history)."""
    fact = facts_store.get_fact(fact_id)
    if fact is None or fact["status"] != "active":
        return None, f"Fact #{fact_id} isn't active any more."
    text, err = _fit_text(new_text)
    if text is None:
        return None, err
    if facts_store.clean_text(fact["text"]) == text:
        return None, "That is the same text, so nothing to change."
    twin = _exact(text, [f for f in facts_store.list_facts(status="active") if f["id"] != fact_id])
    if twin is not None:
        return None, f"Fact #{twin['id']} already says exactly that."
    return create_proposal({"action": "update", "text": text, "topic": fact["topic"], **_snapshot(fact), **extra}), ""


def propose_new(new_text: str, topic: str | None) -> tuple[dict[str, Any] | None, str]:
    """The fact browser's Add a fact: an add (or, if it overlaps a fact by 60%, an update) card."""
    text, err = _fit_text(new_text)
    if text is None:
        return None, err
    facts = facts_store.list_facts(status="active")
    twin = _exact(text, facts)
    if twin is not None:
        return None, f"Fact #{twin['id']} already says exactly that."
    chosen = topic if topic in facts_store.TOPICS else _guess_topic(text)
    return create_proposal(add_or_update(text, chosen, facts)), ""


# ---------------------------------------------------------------------------
# 5. Card text
# ---------------------------------------------------------------------------
def _shown(text: str) -> str:
    text = (text or "").replace("\n", " ").strip()
    return text if len(text) <= CARD_TEXT_LIMIT else text[: CARD_TEXT_LIMIT - 1] + "…"


def _vis_word(visibility: str | None) -> str:
    return "public" if visibility == "public" else "owner only"


CV_NAMES = {"game": "game", "arvr": "AR / VR", "general": "general"}  # the three CVs in assets/cv


def _source_lines(payload: dict[str, Any]) -> list[str]:
    """A card from GitHub (M3.4): where it comes from. The quote is text from outside, so it is inert."""
    if payload.get("quality"):  # M3.6: suggested after a visitor's question; their words are inert
        return ["💬 Suggested wording, because a visitor asked this again or wasn't happy with the answer:",
                untrusted.for_discord(payload["quality"], 150)]
    if payload.get("cv"):  # written by hand from the owner's own CVs (cv_facts.py)
        return ["📄 From your CV (" + ", ".join(CV_NAMES.get(c, str(c)) for c in payload["cv"].get("from") or []) + ")"]
    source = payload.get("github")
    if not source:
        return []
    lines = [f"🐙 From GitHub: <{source['url']}>", untrusted.for_discord(source["quote"], 150)]
    if source.get("team"):
        lines.append("👥 A team project: check that it doesn't claim the team's work as yours.")
    return lines


def describe(payload: dict[str, Any]) -> str:
    action = payload.get("action")
    expires = "_Expires in 48 hours._"
    if action == "add":
        return "\n".join([
            "📝 **Save this fact?**",
            f"> {_shown(payload['text'])}",
            *_source_lines(payload),
            f"Topic: **{payload['topic']}** (change it below if it's wrong)",
            PUBLIC_WARNING,
            expires,
        ])
    if action == "update":
        head = (
            f"✏️ **This looks like a newer version of fact #{payload['target_id']}. Update it?**"
            if payload.get("auto") else f"✏️ **Update fact #{payload['target_id']}?**"
        )
        lines = [
            head,
            f"**Now** ({_vis_word(payload.get('target_visibility'))}):",
            f"> {_shown(payload['target_text'])}",
            "**New:**",
            f"> {_shown(payload['text'])}",
            *_source_lines(payload),
            f"Topic: **{payload['topic']}** (change it below if it's wrong)",
            "The old version is kept as history.",
        ]
        if payload.get("auto"):
            lines.append("Not the same thing? Press **Add as new instead**.")
        lines += [PUBLIC_WARNING, expires]
        return "\n".join(lines)
    if action == "delete":
        return "\n".join([
            f"🗑️ **Delete fact #{payload['target_id']}?**",
            f"> {_shown(payload['target_text'])}",
            f"({_vis_word(payload.get('target_visibility'))} · {payload.get('target_topic')})",
            "The bot stops using it. It's kept as history, not erased.",
            expires,
        ])
    if action == "visibility":
        if payload.get("visibility") == "public":
            head, tail = f"🔓 **Make fact #{payload['target_id']} public?**", (
                "⚠️ Visitors will be able to see this fact.")
        else:
            head, tail = f"🔒 **Make fact #{payload['target_id']} owner only?**", (
                "Visitors will no longer see it.")
        return "\n".join([head, f"> {_shown(payload['target_text'])}", tail, expires])
    if action == "fresh":  # M3.6: the monthly question
        return "\n".join([
            f"🗓️ **Is fact #{payload['target_id']} still right?**",
            f"> {_shown(payload['target_text'])}",
            f"({_vis_word(payload.get('target_visibility'))} · {payload.get('why')})",
            "_If you leave it, nothing changes and I ask again another month._",
        ])
    if action == "unclear":
        return "\n".join([
            "🤔 **Is that a fact to save, or a question?**",
            f"> {_shown(payload.get('message', ''))}",
            expires,
        ])
    return "Unknown proposal."


# ---------------------------------------------------------------------------
# 6. Button handlers. Each returns an Outcome; `final` means: remove the buttons.
# ---------------------------------------------------------------------------
@dataclass
class Outcome:
    ok: bool
    message: str
    final: bool = False                # the card is finished (buttons go away)
    fact_id: int | None = None         # a saved fact (gets a "Change category" button)
    payload: dict[str, Any] | None = None  # the card changed: re-render it with this
    question: str | None = None        # answer this as a question
    already_handled: bool = False      # another click got there first: nothing to report here


def _open(proposal_id: int) -> tuple[dict[str, Any] | None, Outcome | None]:
    row = proposals_store.get(proposal_id)
    if row is None or row["kind"] != "fact":
        return None, Outcome(False, "That proposal no longer exists.", final=True)
    if row["status"] != "pending":
        return None, Outcome(False, f"This proposal was already {row['status']}.", already_handled=True)
    if proposals_store.is_expired(row):
        proposals_store.claim(proposal_id, "expired")
        return None, Outcome(False, "⌛ 48 hours passed with no decision, so this proposal was auto-ignored.",
                             final=True)
    return row, None


def _file_category(fact_id: int, text: str, inherit_from: int | None) -> str | None:
    """Update: keep the old fact's category. Add (or old had none): file it automatically."""
    if inherit_from is not None:
        try:
            categories_store.set_fact_category(fact_id, inherit_from)
            return categories_store.format_path(categories_store.names_for(categories_store.load(), inherit_from))
        except Exception as exc:
            logger.warning("Copying category to fact %s failed: %s", fact_id, type(exc).__name__)
    return twin_core._auto_categorize(fact_id, text)


def _saved_message(fact: dict[str, Any], verb: str, category: str | None, old_id: int | None) -> str:
    msg = f"✅ {verb} fact #{fact['id']} ({_vis_word(fact['visibility'])}, topic: {fact['topic']})."
    if old_id is not None:
        msg += f" Fact #{old_id} is kept as history."
    if category:
        msg += f"\n📂 Filed under **{category}**. Wrong? Press **Change category**."
    return msg


def _do_add(p: dict[str, Any], visibility: str) -> Outcome:
    existing = _exact(p["text"], facts_store.list_facts(status="active"))
    if existing is not None:
        return Outcome(True, f"ℹ️ That's already saved as fact #{existing['id']}, so nothing was added.", final=True)
    fact = facts_store.add_fact(p["text"], p["topic"], visibility=visibility, source="owner")
    category = _file_category(fact["id"], fact["text"], None)
    return Outcome(True, _saved_message(fact, "Saved", category, None), final=True, fact_id=fact["id"])


def _do_update(p: dict[str, Any], visibility: str) -> Outcome:
    old = facts_store.get_fact(p["target_id"])
    if old is None or old["status"] != "active":
        state = old["status"] if old else "gone"
        return Outcome(False, f"Fact #{p['target_id']} changed since this card was made (it is {state}). "
                              "Nothing was saved. Send the change again if you still want it.", final=True)
    new = facts_store.add_fact(p["text"], p["topic"], visibility=visibility, source="owner",
                               supersedes_id=old["id"])
    try:
        replaced = facts_store.set_status(old["id"], "superseded", expected="active")
    except Exception:
        _withdraw(new["id"])  # audit B16: the card reopens, so a retry must not make a duplicate
        raise
    if not replaced:
        facts_store.set_status(new["id"], "rejected", expected="active")  # undo: the old one changed meanwhile
        return Outcome(False, f"Fact #{old['id']} changed while saving. Nothing was saved.", final=True)
    category = _file_category(new["id"], new["text"], old.get("category_id"))
    return Outcome(True, _saved_message(new, "Updated: saved", category, old["id"]), final=True, fact_id=new["id"])


def _withdraw(fact_id: int) -> None:
    """Best effort: take back a row inserted by a change that then failed."""
    try:
        facts_store.set_status(fact_id, "rejected", expected="active")
    except Exception:
        logger.exception("Could not withdraw fact %s after a failed update", fact_id)


def _do_delete(p: dict[str, Any]) -> Outcome:
    if facts_store.set_status(p["target_id"], "rejected", expected="active"):
        return Outcome(True, f"🗑️ Deleted fact #{p['target_id']}. It's kept as history.", final=True)
    return Outcome(True, f"Fact #{p['target_id']} was already inactive, so nothing changed.", final=True)


def _do_visibility(p: dict[str, Any]) -> Outcome:
    fact = facts_store.get_fact(p["target_id"])
    if fact is None or fact["status"] != "active":
        return Outcome(True, f"Fact #{p['target_id']} isn't active any more, so nothing changed.", final=True)
    if fact["visibility"] == p["visibility"]:
        return Outcome(True, f"Fact #{fact['id']} is already {_vis_word(p['visibility'])}.", final=True)
    facts_store.set_visibility(fact["id"], p["visibility"])
    return Outcome(True, f"✅ Fact #{fact['id']} is now **{_vis_word(p['visibility'])}**.", final=True)


def apply(proposal_id: int, choice: str) -> Outcome:
    """choice: 'owner_only' / 'public' for add and update, 'confirm' for delete and visibility."""
    row, problem = _open(proposal_id)
    if row is None:
        return problem
    p = dict(row["payload"])
    action = p.get("action")
    if action in ("add", "update") and choice not in facts_store.VISIBILITIES:
        return Outcome(False, "Pick Save (owner only) or Save (public).")
    if action in ("delete", "visibility") and choice != "confirm":
        return Outcome(False, "Press the confirm button to go ahead.")
    if action not in ("add", "update", "delete", "visibility"):
        return Outcome(False, "Answer the question on this card first.")
    if not proposals_store.claim(proposal_id, "approved"):
        return Outcome(False, "This proposal was already handled.", already_handled=True)
    try:
        if action == "add":
            return _do_add(p, choice)
        if action == "update":
            return _do_update(p, choice)
        if action == "delete":
            return _do_delete(p)
        return _do_visibility(p)
    except Exception as exc:
        proposals_store.reopen(proposal_id)  # nothing (or nothing lasting) was written: let the owner retry
        logger.exception("Applying fact proposal %s failed", proposal_id)
        detail = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        return Outcome(False, f"❌ Couldn't save it ({detail}). The card is still open, so you can retry.")


def cancel(proposal_id: int) -> Outcome:
    row, problem = _open(proposal_id)
    if row is None:
        return problem
    if proposals_store.claim(proposal_id, "cancelled"):
        return Outcome(True, "Cancelled. Nothing was changed.", final=True)
    return Outcome(False, "This proposal was already handled.")


def _change(proposal_id: int, allowed: tuple[str, ...], edit) -> Outcome:
    """Edit a pending card's payload. `edit(payload)` returns an error string or ''."""
    with proposals_store.editing(proposal_id):  # audit B4: no lost edits
        row, problem = _open(proposal_id)
        if row is None:
            return problem
        payload = dict(row["payload"])
        if payload.get("action") not in allowed:
            return Outcome(False, "That can't be changed on this card.")
        err = edit(payload)
        if err:
            return Outcome(False, err)
        if proposals_store.update_payload(proposal_id, payload) is None:
            return Outcome(False, "This proposal was already handled.")
        return Outcome(True, "", payload=payload)


def edit_text(proposal_id: int, text: str) -> Outcome:
    def edit(payload: dict[str, Any]) -> str:
        cleaned, err = _fit_text(text)
        if cleaned is None:
            return f"⚠️ {err}"
        payload["text"] = cleaned
        return ""
    return _change(proposal_id, ("add", "update"), edit)


def set_topic(proposal_id: int, topic: str) -> Outcome:
    def edit(payload: dict[str, Any]) -> str:
        if topic not in facts_store.TOPICS:
            return f"Unknown topic '{topic}'."
        payload["topic"] = topic
        return ""
    return _change(proposal_id, ("add", "update"), edit)


def as_new(proposal_id: int) -> Outcome:
    """An automatically detected update was wrong: keep the old fact and add this one beside it."""
    def edit(payload: dict[str, Any]) -> str:
        for key in ("target_id", "target_text", "target_visibility", "target_topic", "auto"):
            payload.pop(key, None)
        payload["action"] = "add"
        return ""
    return _change(proposal_id, ("update",), edit)


def unclear_is_fact(proposal_id: int) -> Outcome:
    """'It's a fact' on an unclear card: turn it into a normal add (or update) card."""
    def edit(payload: dict[str, Any]) -> str:
        text, err = _fit_text(payload.get("text") or payload.get("message") or "")
        if text is None:
            return f"⚠️ {err}"
        facts = facts_store.list_facts(status="active")
        duplicate = _exact(text, facts)
        if duplicate is not None:
            return f"ℹ️ That's already saved as fact #{duplicate['id']}. Press **It's a question** or ignore this."
        topic = payload.get("topic") if payload.get("topic") in facts_store.TOPICS else _guess_topic(text)
        message = payload.get("message")
        payload.clear()
        payload.update(add_or_update(text, topic, facts), message=message)
        return ""
    return _change(proposal_id, ("unclear",), edit)


def unclear_is_question(proposal_id: int) -> Outcome:
    row, problem = _open(proposal_id)
    if row is None:
        return problem
    if row["payload"].get("action") != "unclear":
        return Outcome(False, "That can't be changed on this card.")
    if not proposals_store.claim(proposal_id, "cancelled"):
        return Outcome(False, "This proposal was already handled.")
    return Outcome(True, "💬 Answered as a question below.", final=True,
                   question=row["payload"].get("message") or "")


# ---------------------------------------------------------------------------
# 7. Listing: !facts and !pending
# ---------------------------------------------------------------------------
def cmd_facts(arg: str) -> str:
    """`!facts`, `!facts <topic>`, `!facts public`, `!facts private`."""
    arg = (arg or "").strip().lower()
    visibility = {"public": "public", "private": "owner_only", "owner": "owner_only",
                  "owner_only": "owner_only"}.get(arg)
    topic = arg if arg in facts_store.TOPICS else None
    if arg and not (visibility or topic):
        return (f"⚠️ Use `!facts`, `!facts public`, `!facts private` or `!facts <topic>`. "
                f"Topics: {', '.join(facts_store.TOPICS)}.")
    facts = facts_store.list_facts(status="active", visibility=visibility, topic=topic)
    if not facts:
        return "No active facts match that."
    lines = [f"📚 **{len(facts)} active fact(s)**  ·  🌐 public  ·  🔒 owner only"]
    current = None
    for f in sorted(facts, key=lambda f: (f["topic"], f["id"])):
        if f["topic"] != current:
            current = f["topic"]
            lines.append(f"\n**{current}**")
        icon = "🌐" if f["visibility"] == "public" else "🔒"
        text = f["text"].replace("\n", " ")
        lines.append(f"{icon} `#{f['id']}` {text[:150] + '…' if len(text) > 150 else text}")
    lines.append("\n_Change one: `!hide <id>`, `!share <id>`, `!delete <id>`, or just tell me the new version._")
    return "\n".join(lines)


def _pending_line(row: dict[str, Any]) -> str:
    p = row.get("payload") or {}
    kind = row["kind"]
    if kind == "alias":
        return f"🧠 learn word **{p.get('alias')}** → **{p.get('canonical')}**"
    if kind == "answer" and p.get("visitor"):  # a visitor's words: inert inline code (M2.2)
        shown = untrusted.clean(str(p.get("question", "")), 80).replace("`", "ˋ").replace("\n", " ")
        return f"🌐 visitor asked: `{shown}`"
    if kind == "answer":
        return f"💡 teach an answer: {str(p.get('question', ''))[:80]}"
    action = p.get("action")
    if action in ("add", "update"):
        head = "📝 save" if action == "add" else f"✏️ update #{p.get('target_id')}"
        head = "🐙 " + head if p.get("github") else "📄 " + head if p.get("cv") else head
        return f"{head}: {str(p.get('text', ''))[:80]}"
    if action == "fresh":
        return f"🗓️ still right? #{p.get('target_id')}: {str(p.get('target_text', ''))[:60]}"
    if action == "delete":
        return f"🗑️ delete #{p.get('target_id')}: {str(p.get('target_text', ''))[:60]}"
    if action == "visibility":
        return f"{'🔓' if p.get('visibility') == 'public' else '🔒'} make #{p.get('target_id')} {_vis_word(p.get('visibility'))}"
    return f"🤔 fact or question? {str(p.get('message', ''))[:60]}"


def cmd_pending(guild_id: int | None) -> str:
    rows = proposals_store.list_pending()
    if not rows:
        return "🎉 Nothing is waiting for a decision."
    lines = [f"⏳ **{len(rows)} waiting for a decision** (auto-ignored after 48 hours; a monthly question after 14 days)"]
    for row in rows:
        p = row.get("payload") or {}
        line = f"• `{row['id']}` {_pending_line(row)}"
        if guild_id and p.get("channel_id") and p.get("message_id"):
            line += f" · [open](https://discord.com/channels/{guild_id}/{p['channel_id']}/{p['message_id']})"
        lines.append(line)
    return "\n".join(lines)
