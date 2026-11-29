"""M2.5: the hosted site takes only the allowed keys from Streamlit's Secrets box (host_secrets.py)."""
import os
import subprocess
import sys
from pathlib import Path

import host_secrets

ROOT = Path(__file__).resolve().parent.parent


class Secrets(dict):
    pass


class NoSecrets:
    def keys(self):
        raise FileNotFoundError("no secrets.toml")


def test_no_secrets_file_changes_nothing(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "from-dotenv")
    assert host_secrets.load(NoSecrets()) == []
    assert os.environ["GEMINI_API_KEY"] == "from-dotenv"


def test_allowed_keys_are_set_and_the_rest_removed(monkeypatch):
    for name in ("SUPABASE_URL", "SUPABASE_KEY", "GEMINI_API_KEY"):
        monkeypatch.setenv(name, "x")  # recorded, so the test's values are undone afterwards
        monkeypatch.delenv(name)
    # what Streamlit itself already did on reading st.secrets: every root key in the environment
    for name in ("SUPABASE_SERVICE_KEY", "SITE_OWNER_MODE", "DISCORD_TOKEN"):
        monkeypatch.setenv(name, "leaked")
    dropped = host_secrets.load(Secrets(
        SUPABASE_URL="https://x.supabase.co", SUPABASE_KEY=" pub ", GEMINI_API_KEY="g",
        SUPABASE_SERVICE_KEY="leaked", SITE_OWNER_MODE="1", DISCORD_TOKEN="leaked", extra={"a": "b"}))
    assert os.environ["SUPABASE_URL"] == "https://x.supabase.co"
    assert os.environ["SUPABASE_KEY"] == "pub"
    assert os.environ["GEMINI_API_KEY"] == "g"
    for name in ("SUPABASE_SERVICE_KEY", "SITE_OWNER_MODE", "DISCORD_TOKEN"):
        assert name not in os.environ
    assert sorted(dropped) == ["DISCORD_TOKEN", "SITE_OWNER_MODE", "SUPABASE_SERVICE_KEY", "extra"]


def test_a_real_secrets_file_with_streamlit(tmp_path):
    """Streamlit's own st.secrets, in a fresh process: allowed keys reach the environment before
    `database` would read it, the service key does not."""
    (tmp_path / ".streamlit").mkdir()
    (tmp_path / ".streamlit" / "secrets.toml").write_text(
        'GEMINI_API_KEY = "g"\nSUPABASE_SERVICE_KEY = "leaked"\nSITE_OWNER_MODE = "1"\n', encoding="utf-8")
    code = ("import os, sys; sys.path.insert(0, sys.argv[1]); import host_secrets; host_secrets.load(); "
            "print(os.environ.get('GEMINI_API_KEY'), os.environ.get('SUPABASE_SERVICE_KEY'), "
            "os.environ.get('SITE_OWNER_MODE'))")
    env = {k: v for k, v in os.environ.items()
           if k not in ("GEMINI_API_KEY", "SUPABASE_SERVICE_KEY", "SITE_OWNER_MODE")}
    out = subprocess.run([sys.executable, "-c", code, str(ROOT)], cwd=tmp_path, env=env,
                         capture_output=True, text=True, timeout=60)
    assert out.stdout.split() == ["g", "None", "None"], out.stderr
