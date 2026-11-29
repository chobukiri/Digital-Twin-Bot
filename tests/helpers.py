"""Shared test constants and small helpers."""
from __future__ import annotations

import asyncio
from typing import Any

OWNER_ID = 111_111
OTHER_ID = 999_999
CONSOLE_ID = 222_222
REVIEW_ID = 333_333


def run(coro):
    """Run one coroutine to completion (keeps tests free of pytest-asyncio)."""
    return asyncio.run(coro)


def say(bot, text: str) -> None:
    """The owner types `text` in the console."""
    from fakes.discord_fake import fake_message
    run(bot.on_message(fake_message(OWNER_ID, bot.console, text)))


def press(bot, custom_id: str, message=None, **kwargs):
    """The owner presses a button / picks a menu option / submits a form. Returns the interaction."""
    from fakes.discord_fake import FakeInteraction
    inter = FakeInteraction(OWNER_ID, bot.console, custom_id, message=message, **kwargs)
    run(bot.on_interaction(inter))
    return inter


def with_button(bot, prefix: str):
    """Messages in the console that carry a component whose custom_id starts with `prefix`."""
    from fakes.discord_fake import custom_ids
    return [m for m in bot.console.sent if any((c or "").startswith(prefix) for c in custom_ids(m.view))]


def button_id(message, prefix: str) -> str:
    from fakes.discord_fake import custom_ids
    return next(c for c in custom_ids(message.view) if (c or "").startswith(prefix))


def add_fact(db, text: str, topic: str = "personal", visibility: str = "public",
             status: str = "active", **extra: Any) -> dict[str, Any]:
    """Seed one fact directly into the fake database."""
    return db.seed("facts", {"text": text, "topic": topic, "visibility": visibility,
                             "status": status, **extra})[0]


def site_reply(question: str, session: str | None = None) -> str:
    """The site's chat reply. Each call is a new visitor session unless `session` is given (M2.4 limits)."""
    import uuid
    import ai_service
    return ai_service.generate_twin_reply(question, session or uuid.uuid4().hex)
