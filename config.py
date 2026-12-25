"""Application configuration for Student Expense & Budget Tracker.

Uses relative paths so the application remains fully portable across
Windows folders, USB drives, and extracted ZIP archives.
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / "instance"
ENV_FILE = BASE_DIR / ".env"

# Load local .env if present (never override explicit process variables).
if ENV_FILE.exists():
    load_dotenv(ENV_FILE, override=False)


def _ensure_local_secret() -> str:
    """Return SECRET_KEY from environment or persist a generated key in instance/."""
    env_key = os.environ.get("SECRET_KEY", "").strip()
    if env_key:
        return env_key

    INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
    secret_file = INSTANCE_DIR / ".secret_key"
    if secret_file.exists():
        stored = secret_file.read_text(encoding="utf-8").strip()
        if len(stored) >= 32:
            return stored

    generated = secrets.token_hex(32)
    try:
        secret_file.write_text(generated, encoding="utf-8")
    except OSError:
        # Read-only fallback should still work for a single session.
        pass
    return generated


def _resolve_db_path() -> str:
    raw = os.environ.get("DATABASE_PATH", "").strip()
    if not raw:
        return str(INSTANCE_DIR / "expense_tracker.db")
    path = Path(raw)
    if not path.is_absolute():
        return str((BASE_DIR / path).resolve())
    return str(path)


def _resolve_port() -> int:
    raw = os.environ.get("PORT", "5050").strip()
    try:
        port = int(raw)
        if 1024 <= port <= 65535:
            return port
    except ValueError:
        pass
    return 5050


class Config:
    """Default configuration class for the Flask application."""

    APP_NAME = "Student Expense Tracker"
    APP_HOST = os.environ.get("HOST", "127.0.0.1").strip() or "127.0.0.1"
    APP_PORT = _resolve_port()
    SECRET_KEY = _ensure_local_secret()
    DATABASE_PATH = _resolve_db_path()
    DEBUG = False
    TESTING = False

    SESSION_COOKIE_NAME = "set_session"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = False
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 12  # 12 hours

    MAX_CONTENT_LENGTH = 2 * 1024 * 1024  # 2 MB form payload limit
    DEMO_EMAIL = "demo@example.com"
    DEMO_PASSWORD = "Demo@12345"
