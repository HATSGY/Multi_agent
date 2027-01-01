"""Finds background reading for the falling product and region. Never proof of cause.

Only the segment name and market are sent to the search service, never sales figures.
Every source comes from the service's reply; nothing is written or guessed here.
"""
import json
import logging
import urllib.request
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

from app.core import config, deadline
from app.schemas import Source

log = logging.getLogger("ops")
TARGETS = (("PROD1", "product"), ("REG1", "region"))


def search(query: str) -> list[dict]:
    request = urllib.request.Request(
        "https://api.tavily.com/search",
        data=json.dumps({"query": query, "max_results": 5, "search_depth": "basic"}).encode(),
        headers={"Authorization": f"Bearer {config.search_key()}",
                 "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=deadline.remaining(15)) as response:
        return json.load(response).get("results", [])


def clean(title: str) -> str:
    # web text is untrusted: strip characters that could form links or HTML
    return " ".join("".join(c for c in title if c not in "[]()<>|`*_#!").split())[:100]


def published(value) -> str | None:
    """The date the service states, as YYYY-MM-DD. None when absent or unreadable."""
    text = str(value or "")
    for parse in (lambda t: date.fromisoformat(t[:10]), lambda t: parsedate_to_datetime(t).date()):
        try:
            return parse(text).isoformat()
        except (ValueError, TypeError):
            continue
    return None


def address(url: str) -> tuple[str, str] | None:
    """(key for spotting duplicates, domain), or None if the link is unsafe."""
    if not url.startswith("https://") or len(url) > 500 or set(url) & set('<>" \n\t\\'):
        return None
    try:
        parts = urlsplit(url)
        domain = (parts.hostname or "").removeprefix("www.")
    except ValueError:
        return None
    if not domain or "@" in parts.netloc:
        return None
    query = "&".join(p for p in parts.query.split("&") if p and not p.startswith("utm_"))
    return f"{domain}{parts.path.rstrip('/')}?{query}", domain


def find_sources(facts: dict) -> tuple[list[Source], str]:
    """Sources linked to a finding, and a note saying why there are none."""
    targets = [(key, kind, facts[key]["name"]) for key, kind in TARGETS
               if facts.get(key, {}).get("name") not in (None, "", "All", "Unknown")]
    if not config.search_key():
        return [], "Not performed: no search key configured."
    if not targets:
        return [], "Not performed: no falling product or region in this view."
    today = datetime.now(timezone.utc).date().isoformat()
    found: list[Source] = []
    seen: set[str] = set()
    failures = 0
    for fact_id, kind, name in targets:
        try:
            results = search(f"{name} retail demand trends {config.research_market()}")
        except Exception as e:
            log.warning("Research failed: %s", type(e).__name__)
            failures += 1
            continue
        kept = 0
        for r in results:
            url, title = str(r.get("url", "")), clean(str(r.get("title", "")))
            where = address(url)
            # relevance test: the page must actually mention what the finding is about
            if not where or name.lower() not in f"{title} {r.get('content', '')}".lower():
                continue
            key, domain = where
            if key in seen or (title and title.lower() in seen):
                continue
            seen.update({key, title.lower()} if title else {key})
            score = r.get("score")
            found.append(Source(
                fact_id=fact_id, url=url, title=title or domain, domain=domain,
                published=published(r.get("published_date")), retrieved=today,
                relevance=f"mentions the {kind} {name!r}",
                score=round(float(score), 3) if isinstance(score, (int, float)) else None))
            kept += 1
            if kept == 3:
                break
    if found:
        return found, ""
    if failures == len(targets):
        return [], "Not performed: the search service failed."
    return [], "No relevant sources found."


def source_lines(sources: list[Source], note: str) -> list[str]:
    head = ["", "## External reading", ""]
    if not sources:
        return head + [note]
    lines = [f"- {s.fact_id}: [{s.title}](<{s.url}>) ({s.domain}; published "
             f"{s.published or 'date not stated'}; retrieved {s.retrieved}; {s.relevance})"
             for s in sources]
    return head + lines + [
        "", "These pages were matched by name only. Their claims are not verified, were not used "
            "in the recommendations, and do not show why sales fell."]
