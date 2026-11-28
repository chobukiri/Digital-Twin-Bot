"""Small stand-ins for the discord.py objects main_bot touches. No network, no gateway.

Every message the bot sends is recorded on its channel (channel.sent), with its view, so tests
can read the text and the button custom_ids.
"""
from __future__ import annotations

import itertools
from types import SimpleNamespace
from typing import Any

_ids = itertools.count(10_000)


def custom_ids(view) -> list[str]:
    """Every custom_id in a discord.ui.View (buttons and selects), in order."""
    return [getattr(item, "custom_id", None) for item in (view.children if view else [])]


class FakeMessage:
    def __init__(self, channel: "FakeChannel", content: str | None, view=None, author=None) -> None:
        self.id = next(_ids)
        self.channel = channel
        self.content = content or ""
        self.view = view
        self.author = author or SimpleNamespace(id=0, bot=True)
        self.guild = None
        self.deleted = False
        self.edits: list[dict[str, Any]] = []
        self.reactions: list[str] = []

    async def edit(self, **kwargs) -> "FakeMessage":
        if "content" in kwargs:
            content = kwargs["content"]
            if content is not None and len(content) > 2000:
                raise AssertionError(f"message edit is {len(content)} characters (> 2000)")
            self.content = content or ""
        if "view" in kwargs:
            self.view = kwargs["view"]
        self.edits.append(kwargs)
        return self

    async def delete(self) -> None:
        self.deleted = True

    async def add_reaction(self, emoji: str) -> None:
        self.reactions.append(emoji)


class _Typing:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class FakeChannel:
    def __init__(self, channel_id: int) -> None:
        self.id = channel_id
        self.sent: list[FakeMessage] = []

    async def send(self, content: str | None = None, view=None, **kwargs) -> FakeMessage:
        if content is not None and len(content) > 2000:
            raise AssertionError(f"message is {len(content)} characters (> 2000)")
        message = FakeMessage(self, content, view)
        message.kwargs = kwargs
        self.sent.append(message)
        return message

    def typing(self) -> _Typing:
        return _Typing()

    async def fetch_message(self, message_id: int) -> FakeMessage:
        for m in self.sent:
            if m.id == message_id and not m.deleted:
                return m
        import discord
        raise discord.NotFound(SimpleNamespace(status=404, reason="Not Found"), "Unknown Message")

    @property
    def texts(self) -> list[str]:
        return [m.content for m in self.sent]


class FakeClient:
    """Enough of discord.Client for main_bot and review_board."""

    def __init__(self, *channels: FakeChannel) -> None:
        self.channels = {c.id: c for c in channels}
        self.presence: list[dict[str, Any]] = []
        self.closed = False
        self.user = SimpleNamespace(id=1, name="twin-bot")

    def get_channel(self, channel_id: int):
        return self.channels.get(channel_id)

    async def fetch_channel(self, channel_id: int):
        return self.channels[channel_id]

    async def change_presence(self, **kwargs) -> None:
        self.presence.append(kwargs)

    async def close(self) -> None:
        self.closed = True


class _Response:
    def __init__(self) -> None:
        self._done = False
        self.deferred = False
        self.modal = None
        self.messages: list[dict[str, Any]] = []

    def is_done(self) -> bool:
        return self._done

    def _mark(self) -> None:
        if self._done:
            raise AssertionError("an interaction can only be responded to once")
        self._done = True

    async def defer(self, **kwargs) -> None:
        self._mark()
        self.deferred = True

    async def send_modal(self, modal) -> None:
        self._mark()
        self.modal = modal

    async def send_message(self, content: str | None = None, **kwargs) -> None:
        self._mark()
        self.messages.append({"content": content, **kwargs})


class _Followup:
    def __init__(self) -> None:
        self.messages: list[dict[str, Any]] = []

    async def send(self, content: str | None = None, **kwargs) -> None:
        self.messages.append({"content": content, **kwargs})


class FakeInteraction:
    """A button press, menu choice or form submission."""

    def __init__(self, user_id: int, channel: FakeChannel, custom_id: str, *,
                 message: FakeMessage | None = None, values: list[str] | None = None,
                 fields: dict[str, str] | None = None, guild=None) -> None:
        data: dict[str, Any] = {"custom_id": custom_id}
        if values is not None:
            data["values"] = values
        if fields is not None:  # modal submission: components -> rows -> text inputs
            data["components"] = [
                {"type": 1, "components": [{"type": 4, "custom_id": k, "value": v}]} for k, v in fields.items()
            ]
        self.data = data
        self.user = SimpleNamespace(id=user_id, bot=False)
        self.channel = channel
        self.channel_id = channel.id
        self.message = message
        self.guild = guild
        self.response = _Response()
        self.followup = _Followup()

    @property
    def replies(self) -> list[str]:
        """Everything said back to the presser (ephemeral or not), in order."""
        return [m["content"] for m in self.response.messages + self.followup.messages if m.get("content")]


def fake_message(author_id: int, channel: FakeChannel, content: str, bot: bool = False) -> FakeMessage:
    """An incoming message from someone."""
    return FakeMessage(channel, content, author=SimpleNamespace(id=author_id, bot=bot))
