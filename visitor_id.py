# visitor_id.py
"""One random id per BROWSER, kept in localStorage, so reloading the page keeps the same chat
count (M2.4 follow-up). Site only.

A tiny invisible CCv2 component reads the id from localStorage (or makes one) and hands it to
Python. Until it has answered (the first moments of a visit), or if the browser blocks storage,
the site falls back to a random id per session, which is what it used before.

Not a login: a visitor can still clear their storage or use another browser; the site-wide daily
limit and the monthly budget are the backstop for that.
"""
from __future__ import annotations

import re
import uuid

import streamlit as st

STORAGE_KEY = "gui_twin_visitor_id"
_VALID = re.compile(r"[A-Za-z0-9-]{8,64}")

_JS = """
export default function (component) {
  const { data, setStateValue } = component
  const KEY = "gui_twin_visitor_id"
  let id = null
  try {
    id = window.localStorage.getItem(KEY)
    if (!id || !/^[A-Za-z0-9-]{8,64}$/.test(id)) {
      const fresh = (window.crypto && crypto.randomUUID) ? crypto.randomUUID()
        : Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 12)
      id = fresh.replace(/[^A-Za-z0-9-]/g, "")
      window.localStorage.setItem(KEY, id)
    }
  } catch (e) {
    return  // storage blocked: the page keeps its per-session id
  }
  if (!data || data.current !== id) setStateValue("visitor_id", id)
}
"""

_COMPONENT = st.components.v2.component("gui_twin_visitor_id", html="<span></span>", js=_JS)


def current() -> str:
    """This browser's id (or this session's, until the browser has answered)."""
    stored = st.session_state.get("visitor_id_store")
    from_browser = stored.get("visitor_id") if hasattr(stored, "get") else None
    result = _COMPONENT(key="visitor_id_store", data={"current": from_browser},
                        on_visitor_id_change=lambda: None, height="content")
    value = getattr(result, "visitor_id", None) or from_browser
    if isinstance(value, str) and _VALID.fullmatch(value):
        return value
    if "visitor_session_id" not in st.session_state:
        st.session_state.visitor_session_id = uuid.uuid4().hex
    return st.session_state.visitor_session_id
