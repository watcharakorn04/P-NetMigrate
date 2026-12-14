"""pytest is isolated from the developer's local `.env` and LLM/DB environment variables.

A real `LLM_API_KEY` in `.env` must never make a test talk to a real LLM endpoint.
"""

from __future__ import annotations

import os

from fastapi.testclient import TestClient

from backend.config import Settings, get_settings
from backend.main import app

ISOLATED_VARS = (
    "LLM_API_KEY",
    "LLM_API_BASE_URL",
    "LLM_MODEL",
    "LLM_TIMEOUT_SECONDS",
    "AI_COMPLEX_COMMANDS",
    "DATABASE_URL",
)


def test_llm_and_db_env_vars_are_cleared():
    for name in ISOLATED_VARS:
        assert name not in os.environ, name


def test_get_settings_ignores_local_env_file():
    s = get_settings()
    assert s.llm_api_key == ""
    assert s.llm_api_base_url == "https://api.openai.com/v1"
    assert s.llm_model == "gpt-4o-mini"
    assert s.llm_timeout_seconds == 60.0
    assert s.ai_complex_commands == ""
    assert s.database_url == "sqlite:///./netmigrate.db"


def test_env_var_set_in_one_test_does_not_leak_into_cached_settings(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "leaky-key")
    get_settings.cache_clear()
    assert get_settings().llm_api_key == "leaky-key"


def test_previous_test_env_var_did_not_leak():
    assert get_settings().llm_api_key == ""


def test_default_settings_override_has_no_api_key():
    override = app.dependency_overrides.get(get_settings)
    assert override is not None
    s = override()
    assert isinstance(s, Settings)
    assert s.llm_api_key == ""


def test_health_reports_no_ai_without_explicit_override():
    data = TestClient(app).get("/api/health").json()
    assert data["llm_api_key_configured"] is False
    assert data["ai_available"] is False
