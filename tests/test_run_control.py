import threading
import time
from datetime import timedelta

import pytest

from app import contracts as c
from app.api import main
from app.db.models import Run, now
from app.db.session import get_db
from app.graph import RUN_ID, AgentTimeout, build, run_agent
from tests.test_api import client, signin  # noqa: F401  (client is a fixture)


def start(client, auth, key=None, **body):  # noqa: F811
    with open("data/sample.csv", "rb") as f:
        data = client.post("/v1/datasets", files={"file": ("s.csv", f)}, headers=auth).json()
    url = f"/v1/datasets/{data['id']}/runs"
    headers = {**auth, "Idempotency-Key": key} if key else auth
    return url, headers, client.post(url, json=body, headers=headers).json()


def slow(seconds):
    def agent(inp):
        time.sleep(seconds)
        return c.ResearchOutput(sources=[], research_note="late")
    return agent


def test_slow_optional_agent_is_skipped_over(monkeypatch):
    monkeypatch.setenv("AGENT_TIMEOUT_SECONDS", "0.05")
    node = run_agent("research", slow(0.5), c.ResearchInput, optional=True)
    out = node({"facts": {}})
    assert "research_note" not in out
    assert out["trace"][-1]["error"] == "AgentTimeout"


def test_slow_required_agent_stops_the_run(monkeypatch):
    monkeypatch.setenv("AGENT_TIMEOUT_SECONDS", "0.05")
    node = run_agent("writer", slow(0.5), c.ResearchInput)
    with pytest.raises(AgentTimeout, match="writer"):
        node({"facts": {}})


def test_run_id_reaches_the_agent_thread():
    seen = []

    def agent(inp):
        seen.append((RUN_ID.get(), threading.current_thread() is threading.main_thread()))
        return c.ResearchOutput(sources=[])
    token = RUN_ID.set("77")
    run_agent("research", agent, c.ResearchInput)({"facts": {}})
    RUN_ID.reset(token)
    assert seen == [("77", False)]


def test_graph_has_a_step_limit():
    assert build().config["recursion_limit"] == 20


def test_same_key_returns_the_same_run(client):  # noqa: F811
    auth = signin(client, "ida")
    url, headers, first = start(client, auth, "key-12345678")
    again = client.post(url, json={}, headers=headers).json()
    assert again["id"] == first["id"]
    assert len(client.get("/v1/runs", headers=auth).json()) == 1
    other = client.post(url, json={"question": "Which region?"}, headers=headers)
    assert other.status_code == 409
    without = client.post(url, json={}, headers=auth).json()
    assert without["id"] != first["id"]


def test_keys_are_private_to_each_user(client):  # noqa: F811
    _, _, a = start(client, signin(client, "kim"), "shared-key-1")
    _, _, b = start(client, signin(client, "lee"), "shared-key-1")
    assert a["id"] != b["id"] and b["status"] == "done"


def test_human_decision_is_recorded_once(client):  # noqa: F811
    auth = signin(client, "hari")
    _, _, run = start(client, auth)
    assert run["decision"] == "pending"
    assert "Not yet reviewed by a person" in run["result"]["report"]
    url = f"/v1/runs/{run['id']}/decision"
    stranger = signin(client, "mallory")
    body = {"decision": "rejected", "comment": "Stock figures look wrong"}
    assert client.post(url, json=body, headers=stranger).status_code == 404
    assert client.post(url, json={"decision": "maybe"}, headers=auth).status_code == 422
    done = client.post(url, json=body, headers=auth).json()
    assert done["decision"] == "rejected" and done["decided_at"]
    assert "Do not act on" in done["result"]["report"]
    assert "Stock figures look wrong" in done["result"]["report"]
    assert client.post(url, json={"decision": "approved"}, headers=auth).status_code == 409


def test_nothing_to_decide_on_a_failed_run(client):  # noqa: F811
    auth = signin(client, "nora")
    _, _, run = start(client, auth, mapping={"date": "nope"})
    assert run["decision"] == "not_required"
    url = f"/v1/runs/{run['id']}/decision"
    assert client.post(url, json={"decision": "approved"}, headers=auth).status_code == 409


def test_interrupted_runs_are_closed(client):  # noqa: F811
    auth = signin(client, "otto")
    _, _, run = start(client, auth)
    sessions = main.app.dependency_overrides[get_db]()
    db = next(sessions)
    old = db.get(Run, run["id"])
    long_ago, recent = timedelta(hours=2), timedelta(minutes=5)
    cases = [(recent, recent, "running"), (long_ago, long_ago, "failed"),
             (long_ago, recent, "running")]  # waited long in the queue, only just started
    for queued_for, running_for, expected in cases:
        old.status = "running"
        old.created_at, old.started_at = now() - queued_for, now() - running_for
        db.commit()
        client.get("/v1/runs", headers=auth)
        db.refresh(old)
        assert old.status == expected
    sessions.close()
