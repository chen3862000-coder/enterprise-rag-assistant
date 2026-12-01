"""Load only evaluation-required DeepSeek settings from the ignored repository .env file."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy.engine import URL

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
_LOCAL_EVALUATION_SETTINGS = ("DEEPSEEK_API_KEY", "CHAT_MODEL_PROVIDER", "DEEPSEEK_MODEL")


def load_deepseek_api_key(env_file: Path | None = None, include_database: bool = False) -> None:
    """Reuse selected local DeepSeek settings and optionally build the Python PostgreSQL URL."""

    values = dotenv_values(env_file or REPOSITORY_ROOT / ".env")
    for name in _LOCAL_EVALUATION_SETTINGS:
        if os.environ.get(name, "").strip():
            continue
        value = values.get(name)
        if isinstance(value, str) and value.strip():
            os.environ[name] = value.strip()
    if include_database:
        _load_python_database_url(values)


def _load_python_database_url(values: dict[str, str | None]) -> None:
    """Build a host-side SQLAlchemy URL from Compose's PostgreSQL fields, not its JDBC URL."""

    configured_url = os.environ.get("DATABASE_URL", "").strip()
    if configured_url.startswith(("postgresql://", "postgresql+psycopg://")):
        return
    url = URL.create(
        "postgresql+psycopg",
        username=values.get("POSTGRES_USER") or "enterprise_rag",
        password=values.get("POSTGRES_PASSWORD") or "local-rag-password",
        host="127.0.0.1",
        port=5432,
        database=values.get("POSTGRES_DB") or "enterprise_rag",
    )
    os.environ["DATABASE_URL"] = url.render_as_string(hide_password=False)
