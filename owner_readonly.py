# owner_readonly.py
"""The two locks of the owner dashboard (owner_dashboard.py).

    guard(address, host) - it runs on this computer only: refuse any other address
    lock()               - the database clients of this process can only read, whatever code asks

The dashboard shows private notes, so it needs the secret key. It must never be deployed. Discord stays
the only place to change anything.
"""
from __future__ import annotations

from typing import Any

import database

LOCAL = {"127.0.0.1", "localhost", "::1"}


class ReadOnlyError(RuntimeError):
    """Something in the dashboard tried to change the database."""


def _refuse(name: str) -> None:
    if name.startswith("__"):
        raise AttributeError(name)  # Python's own questions (copying, printing)
    raise ReadOnlyError(f"The dashboard only reads ({name} is not allowed). Change things in Discord.")


class _Table:
    def __init__(self, query: Any) -> None:
        self.__query = query

    def select(self, *columns: str, **options: Any) -> Any:
        return self.__query.select(*columns, **options)

    def __getattr__(self, name: str) -> Any:
        _refuse(name)


class ReadOnly:
    """A database client with one ability: table(...).select(...)."""

    def __init__(self, client: Any) -> None:
        self.__client = client

    def table(self, name: str) -> _Table:
        return _Table(self.__client.table(name))

    def __getattr__(self, name: str) -> Any:
        _refuse(name)


def lock() -> None:
    """Call it before any other project module is imported: they all take their client from `database`."""
    for name in ("supabase", "supabase_admin"):
        client = getattr(database, name)
        if client is not None and not isinstance(client, ReadOnly):
            setattr(database, name, ReadOnly(client))


def _name(host: str | None) -> str:
    host = (host or "").strip().lower()
    if host.startswith("["):
        return host[1:].split("]", 1)[0]
    return host.rsplit(":", 1)[0] if host.count(":") == 1 else host


def guard(address: str | None, host: str | None) -> str:
    """'' when the page may be shown, else why not. `address` = what Streamlit listens on (None = every
    network card), `host` = the address in the browser (stops a web page from reaching it under another name)."""
    if getattr(database, "PUBLIC_SITE", False):
        return "This is the public site's process. The dashboard never runs there."
    if _name(address) not in LOCAL:
        return "Start it with start_dashboard.bat: without it, other computers in the network could open this page."
    if _name(host) not in LOCAL:
        return "Open it at http://localhost:8765 on this computer."
    return ""
