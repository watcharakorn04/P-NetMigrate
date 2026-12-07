"""Every test gets its own throw-away SQLite file — the real netmigrate.db is never touched.

The file is created lazily (only by tests that actually reach the database).

Every test is also isolated from the developer's local `.env` and LLM/DB environment
variables, and the app gets a safe default `get_settings` override with no API key, so a
test can never reach a real LLM endpoint unless it explicitly injects a (fake) translator.
"""

from __future__ import annotations

import pytest

from backend.config import Settings, get_settings
from backend.db import Database
from backend.deps import get_db
from backend.main import app
from backend.services import deploy_service


ISOLATED_ENV_VARS = (
    "LLM_API_KEY",
    "LLM_API_BASE_URL",
    "LLM_MODEL",
    "LLM_TIMEOUT_SECONDS",
    "AI_COMPLEX_COMMANDS",
    "DATABASE_URL",
)


def safe_settings() -> Settings:
    """Defaults only: no API key, never read from `.env`."""
    return Settings(llm_api_key="", _env_file=None)


@pytest.fixture(autouse=True)
def _isolated_env(monkeypatch):
    for name in ISOLATED_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    # Direct get_settings() calls must not read the local .env file either.
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    get_settings.cache_clear()
    app.dependency_overrides[get_settings] = safe_settings
    yield
    get_settings.cache_clear()
    app.dependency_overrides.pop(get_settings, None)


@pytest.fixture
def db(tmp_path) -> Database:
    return Database(tmp_path / "test.db")


@pytest.fixture(autouse=True)
def _isolated_db(request, monkeypatch):
    holder: dict[str, Database] = {}

    def lazy_db() -> Database:
        if "db" not in holder:
            holder["db"] = request.getfixturevalue("db")
        return holder["db"]

    app.dependency_overrides[get_db] = lazy_db
    monkeypatch.setattr(deploy_service, "SIM_DELAY", 0.0)
    yield
    app.dependency_overrides.pop(get_db, None)
