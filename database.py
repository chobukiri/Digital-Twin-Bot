# database.py
import logging
import os
from pathlib import Path
from dotenv import load_dotenv
from supabase import Client, create_client

logger = logging.getLogger(__name__)

ENV_PATH = Path(__file__).resolve().parent / ".env"
load_dotenv(dotenv_path=ENV_PATH, override=True)

try:
    import config as _app_config
except ImportError:
    _app_config = None


def get_setting(name: str) -> str | None:
    """Resolve a configuration value from environment variables or optional config.py."""
    env_val = os.getenv(name)
    if env_val and env_val.strip():
        return env_val.strip().strip('"').strip("'")
    if _app_config is not None:
        cfg_val = getattr(_app_config, name, None)
        if isinstance(cfg_val, str) and cfg_val.strip():
            return cfg_val.strip().strip('"').strip("'")
    return None


def _init_supabase() -> Client | None:
    url = get_setting("SUPABASE_URL")
    key = get_setting("SUPABASE_KEY")
    if not url or not key:
        logger.warning("SUPABASE_URL or SUPABASE_KEY not configured; Supabase features disabled.")
        return None
    try:
        return create_client(url, key)
    except Exception as exc:
        logger.warning("Failed to initialize Supabase client: %s", exc)
        return None


supabase: Client | None = _init_supabase()
