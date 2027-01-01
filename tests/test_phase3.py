# ruff: noqa: F811  (client is a pytest fixture)
import json

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import inspect, text

from app.db import models
from app.db.session import get_db
from tests.test_api import client, main, signin, upload  # noqa: F401  (client is a fixture)


def database():
    return next(main.app.dependency_overrides[get_db]())


def login(client, name, password="password123"):
    return client.post("/v1/auth/login", data={"username": name, "password": password})


def test_failed_logins_lock_one_account_only(client):
    signin(client, "ana")
    signin(client, "ben")
    for _ in range(5):
        assert login(client, "ana", "wrong-password").status_code == 401
    assert login(client, "ana").status_code == 429
    assert login(client, "ben").status_code == 200
    assert database().execute(text("select count(*) from rate_events")).scalar() > 0


def test_signup_limit_does_not_block_login(client):
    signin(client, "cat")
    for i in range(10):
        client.post("/v1/auth/register", json={"username": f"user{i}", "password": "password123"})
    assert login(client, "cat").status_code == 200


def test_registration_is_closed_by_default(monkeypatch):
    import importlib

    from app.core import config
    monkeypatch.delenv("ALLOW_REGISTRATION", raising=False)
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: False)
    assert importlib.reload(config).ALLOW_REGISTRATION is False


def test_first_admin_can_be_created(client):
    from app.create_admin import create
    create(database(), "root", "password123")
    assert login(client, "root").status_code == 200


def test_results_are_encrypted_and_old_rows_can_be(client, monkeypatch):
    from app.encrypt_existing import encrypt
    auth = signin(client, "dev")
    url = f"/v1/datasets/{upload(client, auth).json()['id']}/runs"
    old = client.post(url, json={}, headers=auth).json()
    monkeypatch.setenv("DATA_ENCRYPTION_KEY", Fernet.generate_key().decode())
    new = client.post(url, json={}, headers=auth).json()

    def stored(run):
        row = database().execute(text("select result from runs where id=:i"), {"i": run["id"]})
        return json.dumps(row.scalar())
    assert "report" not in stored(new) and "report" in stored(old)
    encrypt(database())
    assert "report" not in stored(old)
    for run in (old, new):
        shown = client.get(f"/v1/runs/{run['id']}", headers=auth).json()
        assert shown["result"]["report"]
    assert "Investigate" not in str(database().execute(
        text("select detail from recommendations")).all())


def test_cookie_login_needs_csrf_token(client):
    signin(client, "eve")
    client.cookies.clear()
    response = login(client, "eve")
    cookie = response.headers.get_list("set-cookie")[0].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "secure" in cookie
    client.cookies.set("session", response.json()["access_token"])
    assert client.get("/v1/me").status_code == 200
    body = {"current": "password123", "new": "password456"}
    assert client.post("/v1/me/password", json=body).status_code == 403
    client.cookies.set("session", response.json()["access_token"])
    from app.api.security import csrf_token
    headers = {"X-CSRF-Token": csrf_token(response.json()["access_token"])}
    assert client.post("/v1/me/password", json=body, headers=headers).status_code == 200


def test_network_calls_end_before_the_agent_timeout():
    from app.core import deadline
    with deadline.within(20):
        assert 0 < deadline.remaining(30) <= 18
    with deadline.within(0.5), pytest.raises(TimeoutError):
        deadline.remaining(30)


def test_dataset_index_and_aware_timestamps():
    assert any(i.columns.keys() == ["dataset_id"] for i in models.Run.__table__.indexes)
    assert models.Run.__table__.c.created_at.type.timezone
    assert inspect(models.Run)
