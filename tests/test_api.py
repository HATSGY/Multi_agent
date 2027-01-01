import io
import zipfile

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api import main
from app.db.models import Base
from app.db.session import get_db


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "x" * 40)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    engine = create_engine(f"sqlite:///{tmp_path}/t.db")
    Base.metadata.create_all(engine)
    session = sessionmaker(engine, expire_on_commit=False)

    def db():
        with session() as s:
            yield s

    main.app.dependency_overrides[get_db] = db
    monkeypatch.setattr("app.core.config.ALLOW_REGISTRATION", True)
    yield TestClient(main.app)
    main.app.dependency_overrides.clear()


def signin(client, name):
    body = {"username": name, "password": "password123"}
    client.post("/auth/register", json=body)
    token = client.post("/auth/login", data=body).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def upload(client, auth, name="sample.csv"):
    with open("data/sample.csv", "rb") as f:
        return client.post("/datasets", files={"file": (name, f)}, headers=auth)


def test_full_flow_and_ownership(client):
    alice, bob = signin(client, "alice"), signin(client, "bob")
    data = upload(client, alice).json()
    run = client.post(f"/datasets/{data['id']}/runs", json={}, headers=alice).json()
    assert run["status"] == "done", run["error"]
    assert len(run["steps"]) == 7 and run["result"]["report"]
    assert client.get(f"/runs/{run['id']}", headers=bob).status_code == 404
    assert client.post(f"/datasets/{data['id']}/runs", json={},
                       headers=bob).status_code == 404
    assert client.get("/runs", headers=bob).json() == []


def test_auth_and_upload_limits(client, monkeypatch):
    assert client.get("/runs").status_code == 401
    auth = signin(client, "carol")
    assert upload(client, auth, "a.exe").status_code == 415
    monkeypatch.setattr("app.core.config.MAX_UPLOAD_BYTES", 10)
    assert upload(client, auth).status_code == 413
    codes = [client.post("/auth/login", data={"username": "carol", "password": "bad"})
             .status_code for _ in range(12)]
    assert codes[-1] == 429


def test_metrics_and_failed_run_trace(client, monkeypatch):
    auth = signin(client, "dana")
    data = upload(client, auth).json()
    url = f"/datasets/{data['id']}/runs"
    assert client.post(url, json={}, headers=auth).json()["steps"][1]["detail"]

    def broken(df, *args):
        raise RuntimeError("boom")

    monkeypatch.setattr("app.agents.analyst.analyse", broken)
    failed = client.post(url, json={}, headers=auth).json()
    assert failed["status"] == "failed" and failed["steps"][-1]["status"] == "failed"
    m = client.get("/metrics", headers=auth).json()
    assert m["runs"] == 2 and m["succeeded"] == 1 and m["cost"] is None
    assert next(a for a in m["agents"] if a["agent"] == "analyst")["failed"] == 1


def test_closed_registration_and_zip_limit(client, monkeypatch):
    auth = signin(client, "erin")
    monkeypatch.setattr("app.core.config.ALLOW_REGISTRATION", False)
    body = {"username": "mallory", "password": "password123"}
    assert client.post("/auth/register", json=body).status_code == 403
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("big.xml", "0" * 1000)
    monkeypatch.setattr("app.core.config.MAX_UNZIPPED_BYTES", 100)
    files = {"file": ("a.xlsx", buffer.getvalue())}
    assert client.post("/datasets", files=files, headers=auth).status_code == 413


def test_ambiguous_dates_need_a_choice(client):
    auth = signin(client, "dana")
    csv = b"date,sales\n06/01/2026,100\n07/01/2026,50\n"
    data = client.post("/datasets", files={"file": ("us.csv", csv)}, headers=auth).json()
    url = f"/datasets/{data['id']}/runs"
    run = client.post(url, json={}, headers=auth).json()
    assert run["status"] == "failed" and "date order" in run["error"]
    run = client.post(url, json={"dayfirst": False}, headers=auth).json()
    assert run["status"] == "done", run["error"]
    assert run["result"]["facts"]["REV_PCT"]["raw"] == -50


def test_versioned_routes_and_old_paths(client):
    auth = signin(client, "vera")
    assert client.get("/v1/health").status_code == client.get("/health").status_code == 200
    with open("data/sample.csv", "rb") as f:
        data = client.post("/v1/datasets", files={"file": ("s.csv", f)}, headers=auth).json()
    run = client.post(f"/v1/datasets/{data['id']}/runs", json={}, headers=auth).json()
    assert run["status"] == "done", run["error"]
    assert client.get(f"/runs/{run['id']}", headers=auth).status_code == 200
    paths = client.get("/openapi.json").json()["paths"]
    assert paths and all(p.startswith("/v1/") for p in paths)


def test_parquet_upload_and_new_result_fields(client):
    auth = signin(client, "pia")
    buffer = io.BytesIO()
    pd.read_csv("data/sample.csv").to_parquet(buffer)
    files = {"file": ("s.parquet", buffer.getvalue())}
    data = client.post("/v1/datasets", files=files, headers=auth)
    assert data.status_code == 201, data.text
    run = client.post(f"/v1/datasets/{data.json()['id']}/runs", json={}, headers=auth).json()
    assert run["status"] == "done", run["error"]
    assert run["result"]["quality"]["score"] == 90  # six months of history
    assert run["result"]["customers"] is None
    bad = {"file": ("x.parquet", b"not parquet")}
    assert client.post("/v1/datasets", files=bad, headers=auth).status_code == 422


def test_run_returns_recommendation_details(client):
    auth = signin(client, "rhea")
    with open("data/sample.csv", "rb") as file:
        data = client.post("/v1/datasets", files={"file": ("s.csv", file)}, headers=auth).json()
    result = client.post(f"/v1/datasets/{data['id']}/runs", json={}, headers=auth).json()["result"]
    assert result["recommendations"][0]["verification"]
    assert result["sources"] == [] and "no search key" in result["research_note"]
