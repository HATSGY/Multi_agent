from app import research

FACTS = {"PROD1": {"name": "Kettle"}}


def test_no_key_is_reported(monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    assert "no search key" in "\n".join(research.research_section(FACTS))


def test_only_safe_links_are_listed(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "x")
    monkeypatch.setattr(research, "search", lambda q: [
        {"title": "Kettle [news]", "url": "https://example.com/a"},
        {"title": "bad", "url": "javascript:alert(1)"}])
    text = "\n".join(research.research_section(FACTS))
    assert "[Kettle news](<https://example.com/a>)" in text and "javascript" not in text