# twin_core.py
"""The Digital Twin's brain, independent of Discord (PLAN.md decision rules).

Code decides WHAT can be said (facts by audience, label, unknown handling).
The language model only decides HOW to say it (section F).
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any

import facts_store
import llm
import proposals_store
import vocab
from database import get_setting

logger = logging.getLogger(__name__)

AUDIENCES = ("owner", "public")
LABEL_PUBLIC = get_setting("LABEL_PUBLIC") or "Public info:"
LABEL_PRIVATE = get_setting("LABEL_PRIVATE") or "From your private notes:"
ANSWER_TEMPERATURE = 0.5
MAX_FACTS_IN_PROMPT = 30
MESSAGE_LIMIT = 1900


@dataclass
class TwinReply:
    kind: str  # answer | no_info | not_understood | small_talk | unavailable
    text: str
    label: str | None = None
    used_fact_ids: list[int] = field(default_factory=list)
    topics: list[str] = field(default_factory=list)
    unknown_terms: list[str] = field(default_factory=list)

    def render(self) -> str:
        return f"**{self.label}**\n{self.text}" if self.label else self.text


def _audience_line(audience: str) -> str:
    if audience == "owner":
        return "You are talking with Gui, the owner, in a private console. Address Gui as 'you'."
    return "You are talking with a visitor to Gui Shi Jun's public portfolio. Refer to Gui by name."


def _label_for(facts: list[dict[str, Any]]) -> str | None:
    """Computed in code from the facts actually used; the model never chooses it."""
    if not facts:
        return None
    if any(f.get("visibility", "public") != "public" for f in facts):
        return LABEL_PRIVATE
    return LABEL_PUBLIC


def _facts_for(audience: str, topics: set[str]) -> list[dict[str, Any]]:
    if audience == "owner":
        rows = facts_store.list_facts(status="active")
    else:
        # Public view: publishable key + RLS. Never touches owner_only rows.
        rows = [dict(r, visibility="public") for r in facts_store.list_public_facts()]
    return [r for r in rows if r.get("topic") in topics][:MAX_FACTS_IN_PROMPT]


def _parse_json_reply(text: str) -> dict[str, Any] | None:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        data = json.loads(cleaned)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        return None


def _human_list(items: list[str]) -> str:
    quoted = [f"'{i}'" for i in items]
    if len(quoted) <= 1:
        return "".join(quoted)
    return ", ".join(quoted[:-1]) + " and " + quoted[-1]


def answer_question(
    question: str,
    audience: str = "owner",
    record_unknown: bool = True,
    source: str = "owner",
) -> TwinReply:
    if audience not in AUDIENCES:
        raise ValueError(f"Unknown audience {audience!r}")
    analysis = vocab.analyze(question, audience)

    # 1. Small talk: friendly, no facts, never queued.
    if analysis.small_talk:
        result = llm.generate(
            "You are the Digital Twin assistant for Gui Shi Jun. " + _audience_line(audience) +
            " Reply briefly and warmly to this small talk, and offer to answer questions about "
            "Gui's projects, skills, education or availability. Do not state any facts about Gui.",
            [{"role": "user", "content": question}],
            temperature=0.8, max_tokens=150,
        )
        text = result.text if result.ok else (
            "Hey! Ask me anything about Gui's projects, skills, education or availability."
        )
        return TwinReply("small_talk", text)

    # 2. Nothing understood: queue the words for owner review, no model call.
    if not analysis.topics:
        if analysis.unknown:
            if record_unknown:
                vocab.record_unknown_terms(analysis.unknown, question, source)
            where = (
                "I've added it to the `!unknown` review list."
                if audience == "owner" else "I've passed it on for review."
            )
            return TwinReply(
                "not_understood",
                f"I don't understand {_human_list(analysis.unknown)} yet. {where}",
                unknown_terms=analysis.unknown,
            )
        return TwinReply("not_understood", "I'm not sure what you're asking. Could you rephrase it?")

    topics = sorted(analysis.topics)

    # 3. Understood, but no facts stored: say so, no model call.
    facts = _facts_for(audience, analysis.topics)
    if not facts:
        tail = " Tell me and I can save it." if audience == "owner" else ""
        return TwinReply(
            "no_info",
            f"I don't have any information about {', '.join(topics)} yet.{tail}",
            topics=topics,
        )

    # 4. Answer from the selected facts only.
    fact_lines = "\n".join(f"[{f['id']}] ({f['topic']}) {f['text']}" for f in facts)
    system = (
        "You are the Digital Twin assistant for Gui Shi Jun. " + _audience_line(audience) + "\n"
        "Answer the message using ONLY the facts listed below.\n"
        "- Be conversational, friendly and explanatory. You may rephrase the facts and add short "
        "general context that helps the reader understand them (for example what a tool is for).\n"
        "- Never add new claims about Gui: no extra projects, dates, numbers, opinions or experience "
        "that the facts do not state.\n"
        "- If the facts only partly answer the question, answer that part and say clearly what you "
        "don't have information about. If they don't answer it at all, say you don't have that information.\n"
        "- Keep it reasonably short.\n"
        'Return JSON only: {"reply": "<answer>", "used_fact_ids": [<ids of the facts you relied on>]}\n\n'
        f"Facts:\n{fact_lines}"
    )
    result = llm.generate(
        system, [{"role": "user", "content": question}],
        temperature=ANSWER_TEMPERATURE, max_tokens=1024, json_mode=True,
    )
    by_id = {f["id"]: f for f in facts}

    if not result.ok:
        # Model unavailable: show the stored facts verbatim rather than nothing.
        listing = "\n".join(f"- {f['text']}" for f in facts)
        return TwinReply(
            "unavailable",
            f"I couldn't reach the language model ({result.error}), so here are the matching facts as stored:\n{listing}",
            label=_label_for(facts), used_fact_ids=list(by_id), topics=topics,
        )

    parsed = _parse_json_reply(result.text)
    if parsed and isinstance(parsed.get("reply"), str) and parsed["reply"].strip():
        raw_ids = parsed.get("used_fact_ids") or []
        used = [by_id[i] for i in raw_ids if isinstance(i, int) and i in by_id]
        return TwinReply(
            "answer", parsed["reply"].strip(),
            label=_label_for(used), used_fact_ids=[f["id"] for f in used], topics=topics,
        )

    # Unparseable JSON: keep the text, label conservatively from every fact supplied.
    logger.warning("Answer was not valid JSON; using raw text.")
    return TwinReply(
        "answer", result.text.strip(),
        label=_label_for(facts), used_fact_ids=list(by_id), topics=topics,
    )


def split_message(text: str, limit: int = MESSAGE_LIMIT) -> list[str]:
    """Split on line breaks so each chunk fits a Discord message (design choice 3)."""
    chunks: list[str] = []
    current = ""
    for line in text.splitlines(keepends=True):
        while len(line) > limit:  # a single very long line
            if current:
                chunks.append(current)
                current = ""
            chunks.append(line[:limit])
            line = line[limit:]
        if len(current) + len(line) > limit:
            chunks.append(current)
            current = ""
        current += line
    if current.strip():
        chunks.append(current)
    return [c.rstrip("\n") for c in chunks] or [""]


# ---------------------------------------------------------------------------
# Alias proposals (D) and unknown-term review (E)
# ---------------------------------------------------------------------------
def propose_alias(alias: str, canonical: str) -> tuple[dict[str, Any] | None, str]:
    """Create a pending proposal. Returns (proposal, error)."""
    norm_alias, err = vocab.validate_alias(alias)
    if not norm_alias:
        return None, err
    norm_canonical = vocab.validate_canonical(canonical)
    if not norm_canonical:
        return None, (
            f"'{canonical.strip()}' isn't a topic or known keyword yet. "
            f"Topics: {', '.join(facts_store.TOPICS)}."
        )
    replaces = vocab.load_aliases("owner").get(norm_alias)
    proposal = proposals_store.create(
        "alias", {"alias": norm_alias, "canonical": norm_canonical, "replaces": replaces}
    )
    return proposal, ""


def describe_alias_proposal(proposal: dict[str, Any]) -> str:
    p = proposal["payload"]
    topics = ", ".join(sorted(vocab.topics_for_term(p["canonical"])))
    text = (
        f"🧠 **Learn a new word?**\n"
        f"When someone says **{p['alias']}**, I'll understand it as **{p['canonical']}** "
        f"(topic: {topics})."
    )
    if p.get("replaces"):
        text += f"\nThis replaces the current meaning: **{p['replaces']}**."
    return text + "\n_Expires in 48 hours._"


def apply_proposal(proposal_id: int) -> str:
    row = proposals_store.get(proposal_id)
    if row is None:
        return "That proposal no longer exists."
    if row["status"] != "pending":
        return f"This proposal was already {row['status']}."
    if proposals_store.is_expired(row):
        proposals_store.claim(proposal_id, "expired")
        return "⌛ This proposal expired after 48 hours. Send it again if you still want it."
    if not proposals_store.claim(proposal_id, "approved"):
        return "This proposal was already handled."
    try:
        if row["kind"] == "alias":
            p = row["payload"]
            vocab.add_alias(p["alias"], p["canonical"], created_by="owner")
            return f"✅ Learned: **{p['alias']}** → **{p['canonical']}**."
        raise ValueError(f"Proposal kind {row['kind']!r} is not supported yet.")
    except Exception as exc:
        proposals_store.reopen(proposal_id)
        logger.exception("Applying proposal %s failed", proposal_id)
        return f"❌ Couldn't save it ({exc}). The proposal is still open, so you can retry."


def cancel_proposal(proposal_id: int) -> str:
    if proposals_store.claim(proposal_id, "cancelled"):
        return "Cancelled. Nothing was saved."
    return "This proposal was already handled."


def map_unknown(term_id: int, canonical: str) -> str:
    row = vocab.get_unknown(term_id)
    if row is None or row["status"] != "pending":
        return "That word was already reviewed."
    norm_canonical = vocab.validate_canonical(canonical)
    if not norm_canonical:
        return (
            f"'{canonical.strip()}' isn't a topic or known keyword. "
            f"Topics: {', '.join(facts_store.TOPICS)}."
        )
    try:
        vocab.add_alias(row["term"], norm_canonical, created_by="owner")
    except ValueError as exc:
        return f"Can't map '{row['term']}': {exc} You can press Ignore instead."
    vocab.resolve_unknown(term_id, "mapped", norm_canonical)
    return f"✅ Learned: **{row['term']}** → **{norm_canonical}**."


def ignore_unknown(term_id: int) -> str:
    if vocab.resolve_unknown(term_id, "ignored"):
        return "Ignored. I won't ask about this word again unless it comes up again later."
    return "That word was already reviewed."
