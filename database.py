# database.py
import logging
import os
from pathlib import Path
from dotenv import load_dotenv
from supabase import Client, create_client

logger = logging.getLogger(__name__)

ENV_PATH = Path(__file__).resolve().parent / ".env"
load_dotenv(dotenv_path=ENV_PATH, override=True)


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


# Admin client: uses the secret service key. Used ONLY by the Discord bot (main_bot.py).
# Never import this from app.py or any code the public site runs.
# Falls back to the public client until SUPABASE_SERVICE_KEY is set, so nothing breaks
# before RLS is turned on.
def _init_admin() -> Client | None:
    service_key = get_setting("SUPABASE_SERVICE_KEY")
    if service_key:
        return _make_client(get_setting("SUPABASE_URL"), service_key, "SUPABASE_SERVICE_KEY")
    logger.warning(
        "SUPABASE_SERVICE_KEY not set; bot writes use the public key. "
        "Set it before enabling row-level security."
    )
    return supabase


supabase_admin: Client | None = _init_admin()
