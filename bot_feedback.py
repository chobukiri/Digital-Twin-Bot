# bot_feedback.py
"""Feedback about the bot (sql/26): a visitor reports a problem with the chat or suggests an idea. Discord-free.

    site:  send()  - publishable key, the sql/26 function only. Can't read anything back.

It is a message to the owner, not a question: no model call anywhere, so it works in every site mode
and nothing typed here (above all the contact details) ever reaches a model. The card in #twin-review
is posted by the edge function (feedback.ts), PC on or off.
"""
from __future__ import annotations

import logging

import untrusted
from database import supabase

logger = logging.getLogger(__name__)

MAX_TEXT = 2000      # same caps as sql/26
MAX_CONTACT = 200
PER_DAY = 3
KINDS = {"Report a problem": "problem", "Suggest an idea": "idea"}
RESULTS = ("sent", "limit", "full", "empty")
MESSAGES = {
    "sent": "Thank you! Gui got your feedback and will take a look.",
    "limit": f"You've sent feedback {PER_DAY} times today. Please try again tomorrow.",
    "full": "Gui's feedback inbox is full for today. Please try again tomorrow, or email Gui.",
    "empty": "Please write a few words first.",
    "unavailable": "Couldn't send it right now. Please try again later, or email Gui.",
}


def send(session_id: str, kind: str, text: str, contact: str = "") -> str:
    """sent | limit | full | empty | unavailable."""
    text = untrusted.clean(text, MAX_TEXT)
    if not text:
        return "empty"
    if supabase is None:
        return "unavailable"
    try:
        data = supabase.rpc("send_feedback", {
            "p_session": session_id, "p_kind": kind if kind in KINDS.values() else "problem",
            "p_text": text, "p_contact": untrusted.clean(contact, MAX_CONTACT)}).execute().data
        result = data[0] if isinstance(data, list) and data else data
        return result if result in RESULTS else "unavailable"
    except Exception as exc:  # sql/26 not run, database down, bad session id
        logger.warning("Feedback not sent: %s", type(exc).__name__)
        return "unavailable"
