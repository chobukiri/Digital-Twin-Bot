# database.py
import logging
import os
from pathlib import Path
from dotenv import load_dotenv
from supabase import Client, create_client

logger = logging.getLogger(__name__)

ENV_PATH = Path(__file__).resolve().parent / ".env"
load_dotenv(dotenv_path=ENV_PATH, override=True)

# The public site (app.py) sets TWIN_PUBLIC_SITE=1 before importing this module. Then the secret
# service key is removed from its environment straight away and no admin client exists, so nothing
# a visitor can reach could ever write with it or read owner-only rows (audit P3).
PUBLIC_SITE = os.getenv("TWIN_PUBLIC_SITE") == "1"
if PUBLIC_SITE:
    os.environ.pop("SUPABASE_SERVICE_KEY", None)


def get_setting(name: str) -> str | None:
    """Resolve a configuration value from environment variables (loaded from .env)."""
    env_val = os.getenv(name)
    if env_val and env_val.strip():
        return env_val.strip().strip('"').strip("'")
    return None


def _make_client(url: str | None, key: str | None, label: str) -> Client | None:
    if not url or not key:
        logger.warning("%s not configured; related Supabase features disabled.", label)
        return None
    try:
        return create_client(url, key)
    except Exception as exc:
        logger.warning("Failed to initialize %s client: %s", label, exc)
        return None


# Public client: uses the publishable (anon) key. Used by the Streamlit site.
# Once row-level security is on, this client is read-only for most tables.
supabase: Client | None = _make_client(
    get_setting("SUPABASE_URL"), get_setting("SUPABASE_KEY"), "SUPABASE_URL/SUPABASE_KEY"
)


# Admin client: uses the secret service key. Used ONLY by the Discord bot (main_bot.py) and tools/.
# None on the public site, and None when the key is missing: it no longer falls back to the public
# key, which used to hide a missing key (the bot then saw only public facts). The bot refuses to
# start without it.
def _init_admin() -> Client | None:
    if PUBLIC_SITE:
        return None
    service_key = get_setting("SUPABASE_SERVICE_KEY")
    if service_key:
        return _make_client(get_setting("SUPABASE_URL"), service_key, "SUPABASE_SERVICE_KEY")
    logger.warning("SUPABASE_SERVICE_KEY not set; the bot and the tools can't read or save facts.")
    return None


supabase_admin: Client | None = _init_admin()
