# ruff: noqa: F811  (client is a pytest fixture)
from tests.test_api import client, signin, upload  # noqa: F401


def test_metrics_need_their_own_token(client, monkeypatch):
    assert client.get("/ops/metrics").status_code == 404  # off until a token is set
    monkeypatch.setenv("METRICS_TOKEN", "m" * 32)
    assert client.get("/ops/metrics").status_code == 401
    auth = signin(client, "ops")
    assert client.get("/ops/metrics", headers=auth).status_code == 401
    url = f"/v1/datasets/{upload(client, auth).json()['id']}/runs"
    client.post(url, json={}, headers=auth)
    text = client.get("/ops/metrics", headers={"Authorization": "Bearer " + "m" * 32}).text
    assert 'bi_runs{status="done"} 1' in text
    assert 'bi_http_requests_total{status="201"}' in text


def test_every_reply_has_a_request_id(client):
    assert client.get("/health", headers={"X-Request-ID": "abc-123"}).headers[
        "X-Request-ID"] == "abc-123"
    unsafe = client.get("/health", headers={"X-Request-ID": "bad id\"}"}).headers["X-Request-ID"]
    assert unsafe.isalnum() and len(unsafe) == 32
