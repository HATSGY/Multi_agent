"""Finds background reading for the falling product. Links only, never proof of cause."""
import json
import logging
import os
import urllib.request

log = logging.getLogger("ops")


def search(query: str) -> list[dict]:
    request = urllib.request.Request(
        "https://api.tavily.com/search",
        data=json.dumps({"query": query, "max_results": 3, "search_depth": "basic"}).encode(),
        headers={"Authorization": f"Bearer {os.environ['TAVILY_API_KEY']}",
                 "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.load(response).get("results", [])


def clean(title: str) -> str:
    # web text is untrusted: strip characters that could form links or HTML
    return " ".join("".join(c for c in title if c not in "[]()<>|`*_#!").split())[:100]


def research_section(facts: dict) -> list[str]:
    head = ["", "## External reading", ""]
    product = facts.get("PROD1", {}).get("name")
    if not os.getenv("TAVILY_API_KEY"):
        return head + ["Not performed: no search key configured."]
    if not product:
        return head + ["Not performed: no falling product in this view."]
    market = os.getenv("RESEARCH_MARKET", "India")
    try:
        results = search(f"{product} retail demand trends {market}")  # no sales figures sent
    except Exception as e:
        log.warning("Research failed: %s", type(e).__name__)
        return head + ["Not performed: the search service failed."]
    links = [f"- [{clean(r.get('title', '')) or 'Source'}](<{r['url']}>)" for r in results
             if str(r.get("url", "")).startswith("https://")
             and not set(r["url"]) & set("<> \n")]
    if not links:
        return head + ["No usable sources found."]
    return head + links + ["", "These links were not verified or used in the recommendations. "
                           "They do not show why sales fell."]