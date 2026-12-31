import os
import subprocess
import sys

import pytest
from sqlalchemy import create_engine, text

from app import research
from tests.test_api import client, signin, upload  # noqa: F401  (client is a fixture)


def add(client, admin, name, role):  # noqa: F811
    body = {"username": name, "password": "password123", "role": role}
    made = client.post("/v1/members", json=body, headers=admin)
    assert made.status_code == 201, made.text
    login = client.post("/v1/auth/login", data=body)
    return made.json()["id"], {"Authorization": f"Bearer {login.json()['access_token']}"}


def analyse(client, auth):  # noqa: F811
    data = upload(client, auth).json()
    return data["id"], client.post(f"/v1/datasets/{data['id']}/runs", json={}, headers=auth).json()


def test_nothing_crosses_between_organisations(client, monkeypatch):  # noqa: F811
    monkeypatch.setenv("TAVILY_API_KEY", "x")
    monkeypatch.setattr(research, "search", lambda q: [
        {"title": q, "url": "https://example.com/a", "content": q}])
    ours, theirs = signin(client, "acme"), signin(client, "rival")
    dataset, run = analyse(client, ours)
    other_member, _ = add(client, ours, "acme-analyst", "analyst")
    for path in ("/v1/runs", "/v1/recommendations", "/v1/sources"):
        assert client.get(path, headers=ours).json()
        assert client.get(path, headers=theirs).json() == []
    assert client.get("/v1/metrics", headers=theirs).json()["runs"] == 0
    assert client.get(f"/v1/runs/{run['id']}", headers=theirs).status_code == 404
    assert client.post(f"/v1/datasets/{dataset}/runs", json={}, headers=theirs).status_code == 404
    decision = client.post(f"/v1/runs/{run['id']}/decision", json={"decision": "approved"},
                           headers=theirs)
    assert decision.status_code == 404
    assert client.patch(f"/v1/members/{other_member}", json={"role": "admin"},
                        headers=theirs).status_code == 404
    assert "acme-analyst" not in str(client.get("/v1/members", headers=theirs).json())
    assert all("run." not in a["action"] for a in
               client.get("/v1/audit", headers=theirs).json())


def test_each_role_can_do_only_its_part(client):  # noqa: F811
    admin = signin(client, "boss")
    _, analyst = add(client, admin, "ann", "analyst")
    _, viewer = add(client, admin, "vic", "viewer")
    _, run = analyse(client, analyst)
    url = f"/v1/runs/{run['id']}"
    assert client.get(url, headers=viewer).status_code == 200
    assert upload(client, viewer).status_code == 403
    assert client.post("/v1/datasets/1/runs", json={}, headers=viewer).status_code == 403
    for auth in (viewer, analyst):
        body = {"decision": "approved"}
        assert client.post(url + "/decision", json=body, headers=auth).status_code == 403
        assert client.get("/v1/members", headers=auth).status_code == 403
        assert client.get("/v1/audit", headers=auth).status_code == 403
    done = client.post(url + "/decision", json={"decision": "approved"}, headers=admin)
    assert done.json()["decision"] == "approved"
    actions = [a["action"] for a in client.get("/v1/audit", headers=admin).json()]
    assert {"organisation.create", "member.add", "dataset.upload", "run.start",
            "run.approved", "login"} <= set(actions)
    assert "password123" not in str(client.get("/v1/audit", headers=admin).json())


def test_role_change_and_removal_apply_to_open_sessions(client):  # noqa: F811
    admin = signin(client, "carl")
    member, auth = add(client, admin, "dot", "analyst")
    client.patch(f"/v1/members/{member}", json={"role": "viewer"}, headers=admin)
    assert upload(client, auth).status_code == 403
    client.patch(f"/v1/members/{member}", json={"active": False}, headers=admin)
    assert client.get("/v1/runs", headers=auth).status_code == 401
    login = {"username": "dot", "password": "password123"}
    assert client.post("/v1/auth/login", data=login).status_code == 401
    client.patch(f"/v1/members/{member}", json={"active": True}, headers=admin)
    assert client.get("/v1/runs", headers=auth).status_code == 401  # old token stays dead


def test_last_admin_cannot_be_lost(client):  # noqa: F811
    admin = signin(client, "solo")
    me = client.get("/v1/me", headers=admin).json()
    assert (me["role"], me["organisation"]) == ("admin", "solo")
    for change in ({"role": "viewer"}, {"active": False}):
        url = f"/v1/members/{me['id']}"
        assert client.patch(url, json=change, headers=admin).status_code == 409


def test_password_change_ends_other_sessions(client):  # noqa: F811
    old = signin(client, "pat")
    wrong = {"current": "nope", "new": "another-password"}
    assert client.post("/v1/me/password", json=wrong, headers=old).status_code == 403
    body = {"current": "password123", "new": "another-password"}
    fresh = client.post("/v1/me/password", json=body, headers=old).json()["access_token"]
    assert client.get("/v1/me", headers=old).status_code == 401
    new = {"Authorization": f"Bearer {fresh}"}
    assert client.get("/v1/me", headers=new).status_code == 200


def test_members_work_when_sign_up_is_closed(client, monkeypatch):  # noqa: F811
    admin = signin(client, "shut")
    monkeypatch.setattr("app.core.config.ALLOW_REGISTRATION", False)
    add(client, admin, "newbie", "viewer")


def test_pagination_and_readiness(client):  # noqa: F811
    auth = signin(client, "page")
    for _ in range(3):
        analyse(client, auth)
    first = client.get("/v1/runs?limit=2", headers=auth)
    rest = client.get("/v1/runs?limit=2&offset=2", headers=auth)
    assert first.headers["X-Total-Count"] == "3"
    assert len(first.json()) == 2 and len(rest.json()) == 1
    assert client.get("/v1/runs?limit=101", headers=auth).status_code == 422
    assert client.get("/v1/ready").json() == {"status": "ready"}


@pytest.mark.parametrize("target", ["head"])
def test_migration_keeps_existing_data(tmp_path, target):
    url = f"sqlite:///{tmp_path}/m.db"
    env = {**os.environ, "DATABASE_URL": url}

    def alembic(*args):
        subprocess.run([sys.executable, "-m", "alembic", *args], env=env, check=True,
                       capture_output=True)
    alembic("upgrade", "0003")
    engine = create_engine(url)
    result = ('{"approved": true, "report": "r", "sources": [{"fact_id": "REG1", '
              '"url": "https://e.com", "title": "t", "domain": "e.com", "published": null, '
              '"retrieved": "2026-01-01", "relevance": "x", "score": null}], '
              '"recommendations": [{"priority": "high", "confidence": "low"}]}')
    with engine.begin() as db:
        db.execute(text("insert into users(username,password_hash) values('a','x'),('b','x')"))
        db.execute(text("insert into datasets(user_id,filename,content,created_at) "
                        "values(2,'f','x','2026-01-01')"))
        db.execute(text("insert into runs(user_id,dataset_id,question,status,error,result,"
                        "tokens,created_at,decision) values(2,1,'q','done','',:r,0,"
                        "'2026-01-01','approved')"), {"r": result})
    alembic("upgrade", target)
    with engine.connect() as db:
        def rows(sql):
            return [tuple(r) for r in db.execute(text(sql))]
        orgs = dict(rows("select username, org_id from users"))
        assert orgs["a"] != orgs["b"]
        assert rows("select org_id, decided_by from runs") == [(orgs["b"], 2)]
        assert rows("select org_id from datasets") == [(orgs["b"],)]
        assert rows("select org_id, url from research_sources") == [(orgs["b"], "https://e.com")]
        assert rows("select priority from recommendations") == [("high",)]
        assert rows("select distinct role from users") == [("admin",)]
    alembic("downgrade", "0003")
    alembic("upgrade", target)
