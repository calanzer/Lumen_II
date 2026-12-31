"""User accounts and the session-signing key, kept in config/auth_config.yaml (not committed).

There is no default account. The file is created on first run with a random signing key and
no users; add people with `python manage.py add-user`.
"""

import fcntl
import os
import secrets
import tempfile
from contextlib import contextmanager
from pathlib import Path

import bcrypt
import yaml

# ABA_AUTH_CONFIG points a test or demo at a different file
AUTH_CONFIG_PATH = Path(os.environ.get("ABA_AUTH_CONFIG") or Path(__file__).parent / "config" / "auth_config.yaml")

ROLES = ("admin", "clinician")
MIN_PASSWORD = 12
MAX_PASSWORD_BYTES = 72  # bcrypt ignores or refuses anything longer

# Shipped in earlier versions of this file, so anyone could know them
_PUBLISHED_KEY = "aba_auth_agent_signature_key"
_PUBLISHED_PASSWORD = b"changeme"
_MIN_KEY = 32


class UnsafeConfig(RuntimeError):
    """The app would be open to anyone who has read its source."""


def is_production() -> bool:
    """ABA_PRODUCTION=1 on the real server: secure cookies, two-step sign-in, no shortcuts."""
    return os.environ.get("ABA_PRODUCTION", "").lower() in ("1", "true", "yes")


def _read() -> dict:
    if not AUTH_CONFIG_PATH.exists():
        return {}
    with open(AUTH_CONFIG_PATH) as f:
        return yaml.safe_load(f) or {}


def _write(config: dict) -> None:
    """Replace the file in one step, so a crash or a reader never sees half of it. Owner-only."""
    fd, temporary = tempfile.mkstemp(dir=AUTH_CONFIG_PATH.parent, prefix=".auth_config")  # mode 0600
    try:
        with os.fdopen(fd, "w") as f:
            yaml.safe_dump(config, f)
        os.replace(temporary, AUTH_CONFIG_PATH)
    except BaseException:
        os.unlink(temporary)
        raise


@contextmanager
def edit_auth_config():
    """Change the config: yields it, then saves. The lock covers the server and manage.py both."""
    AUTH_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(AUTH_CONFIG_PATH.with_suffix(".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        config = _read()
        config.setdefault("credentials", {}).setdefault("usernames", {})
        yield config
        _write(config)


def load_auth_config() -> dict:
    """The config, first creating it (or replacing the old published signing key) if needed."""
    config = _read()
    if (config.get("cookie") or {}).get("key") in (None, "", _PUBLISHED_KEY):
        with edit_auth_config() as config:
            cookie = config.setdefault("cookie", {})
            if cookie.get("key") in (None, "", _PUBLISHED_KEY):
                cookie["key"] = secrets.token_hex(32)
    return config


def get_user(username: str) -> dict | None:
    return load_auth_config()["credentials"]["usernames"].get(username)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def password_matches(password: str, stored: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), stored.encode())
    except ValueError:  # not a bcrypt hash, or a password longer than bcrypt takes
        return False


def password_problem(password: str) -> str | None:
    """Why a new password can't be used, or None."""
    if len(password) < MIN_PASSWORD:
        return f"Use at least {MIN_PASSWORD} characters."
    if len(password.encode()) > MAX_PASSWORD_BYTES:
        return f"Use at most {MAX_PASSWORD_BYTES} characters."
    return None


def check_production_config() -> None:
    """Refuse to start a production server that has weak secrets or a way around sign-in."""
    if not is_production():
        return
    if os.environ.get("ABA_LOCAL_NO_LOGIN"):
        raise UnsafeConfig("ABA_LOCAL_NO_LOGIN must not be set together with ABA_PRODUCTION.")
    config = load_auth_config()
    if len(config["cookie"]["key"]) < _MIN_KEY:
        raise UnsafeConfig(f"The signing key in {AUTH_CONFIG_PATH} is too short. Remove it and a new one is made.")
    for username, user in config["credentials"]["usernames"].items():
        if password_matches(_PUBLISHED_PASSWORD.decode(), user.get("password") or ""):
            raise UnsafeConfig(
                f"{username} still has the old default password. Run: python manage.py reset-password {username}"
            )
