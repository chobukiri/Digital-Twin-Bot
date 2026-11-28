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


def add_fact(db, text: str, topic: str = "personal", visibility: str = "public",
             status: str = "active", **extra: Any) -> dict[str, Any]:
    """Seed one fact directly into the fake database."""
    return db.seed("facts", {"text": text, "topic": topic, "visibility": visibility,
                             "status": status, **extra})[0]
