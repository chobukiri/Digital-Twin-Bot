"""Settings for the hosted site (Streamlit Community Cloud), M2.5.

On the host there is no .env: the keys are in the app's Secrets box, which Streamlit reads as
`st.secrets`. Streamlit copies every root-level secret into os.environ, but only when `st.secrets`
is first read, and `database` reads the environment as soon as it is imported. So app.py calls
`load()` before importing `database`.

Only ALLOWED names are kept. Any other root-level secret (the service key, SITE_OWNER_MODE, a
Discord or Twin Power token pasted by mistake) is removed from the environment again, so the
public site can never use it. Locally, with no secrets file, this does nothing and .env is used.
"""
from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)

ALLOWED = ("SUPABASE_URL", "SUPABASE_KEY", "GEMINI_API_KEY", "GITHUB_USERNAME", "LLM_PROVIDER", "LLM_MODEL")


def load(secrets=None) -> list[str]:
    """Put the allowed secrets in os.environ and drop the rest. Returns the names it dropped."""
    if secrets is None:
        import streamlit as st
        secrets = st.secrets
    try:
        names = list(secrets.keys())
    except Exception:  # no secrets file: running locally on .env
        return []
    dropped = []
    for name in names:
        value = secrets[name]
        if name in ALLOWED and isinstance(value, str) and value.strip():
            os.environ.setdefault(name, value.strip())
        elif name not in ALLOWED:
            if isinstance(value, str):  # a [section] is not copied into the environment
                os.environ.pop(name, None)
            dropped.append(name)
    if dropped:
        logger.warning("Ignored secrets the public site must not hold: %s", ", ".join(sorted(dropped)))
    return dropped
