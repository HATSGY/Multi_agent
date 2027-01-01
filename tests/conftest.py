"""Tests never use live API keys, wherever they are set."""
import pytest

import app.core.config  # noqa: F401  loads .env now, so the keys below stay removed


@pytest.fixture(autouse=True)
def no_live_keys(monkeypatch):
    for key in ("GEMINI_API_KEY", "TAVILY_API_KEY"):
        monkeypatch.delenv(key, raising=False)
