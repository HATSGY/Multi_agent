from contextlib import contextmanager
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app import worker
from app.api import main
from app.db.models import (
    AgentStep,
    AuditLog,
    Dataset,
    RecommendationRecord,
    Run,
    now,
)
from app.db.session import get_db
from app.services.maintenance import purge_expired
from tests.test_api import client, signin, upload  # noqa: F401  (client is a fixture)
from tests.test_tenancy import add


@contextmanager
def sessions():
    """The same test database the API is using."""
    source = main.app.dependency_overrides[get_db]()
    try:
        yield next(source)
    finally:
        source.close()


def count(model):
    with sessions() as db:
        return db.scalar(select(func.count()).select_from(model))


def submit(client, auth, **headers):  # noqa: F811
    dataset = upload(client, auth).json()["id"]
    url = f"/v1/datasets/{dataset}/runs"
    return dataset, url, client.post(url, json={}, headers={**auth, **headers})


@pytest.fixture
def queued(monkeypatch):
    monkeypatch.setenv("RUN_MODE", "worker")


def test_worker_completes_a_queued_run(client, queued):  # noqa: F811
    auth = signin(client, "quinn")
    _, _, response = submit(client, auth)
    assert response.status_code == 202 and response.json()["status"] == "queued"
    assert count(AgentStep) == 0
    assert worker.work_once(sessions) is True
    run = client.get(f"/v1/runs/{response.json()['id']}", headers=auth).json()
    assert run["status"] == "done" and len(run["steps"]) == 7
    assert run["result"]["recommendations"] and count(RecommendationRecord) > 0
    assert worker.work_once(sessions) is False


def test_a_run_is_claimed_once(client, queued):  # noqa: F811
    submit(client, signin(client, "cleo"))
    with sessions() as first, sessions() as second:
        assert worker.claim(first) is not None
        assert worker.claim(second) is None


def test_repeating_a_queued_request_does_not_queue_twice(client, queued):  # noqa: F811
    auth = signin(client, "remy")
    _, url, first = submit(client, auth, **{"Idempotency-Key": "queued-key-1"})
    again = client.post(url, json={}, headers={**auth, "Idempotency-Key": "queued-key-1"})
    assert again.json()["id"] == first.json()["id"] and count(Run) == 1


def test_worker_records_why_a_run_failed(client, queued):  # noqa: F811
    auth = signin(client, "fay")
    dataset = upload(client, auth).json()["id"]
    body = {"mapping": {"date": "nope"}}
    run = client.post(f"/v1/datasets/{dataset}/runs", json=body, headers=auth).json()
    worker.work_once(sessions)
    done = client.get(f"/v1/runs/{run['id']}", headers=auth).json()
    assert (done["status"], done["error"]) == ("failed", "Choose the date column")


def test_delete_removes_everything_made_from_the_file(client):  # noqa: F811
    auth = signin(client, "del")
    dataset, _, response = submit(client, auth)
    keep, _, _ = submit(client, auth)
    assert client.delete(f"/v1/datasets/{dataset}", headers=auth).status_code == 204
    assert client.get(f"/v1/runs/{response.json()['id']}", headers=auth).status_code == 404
    assert [d["id"] for d in client.get("/v1/datasets", headers=auth).json()] == [keep]
    assert count(Run) == 1 and count(Dataset) == 1 and count(AgentStep) == 7
    assert all(r["run_id"] != response.json()["id"]
               for r in client.get("/v1/recommendations", headers=auth).json())
    assert "dataset.delete" in str(client.get("/v1/audit", headers=auth).json())


def test_only_an_admin_of_the_same_organisation_may_delete(client):  # noqa: F811
    admin = signin(client, "owner")
    _, analyst = add(client, admin, "worker-bee", "analyst")
    dataset = upload(client, analyst).json()["id"]
    assert client.delete(f"/v1/datasets/{dataset}", headers=analyst).status_code == 403
    stranger = signin(client, "thief")
    assert client.delete(f"/v1/datasets/{dataset}", headers=stranger).status_code == 404
    assert count(Dataset) == 1


def test_a_file_in_use_cannot_be_deleted(client, queued):  # noqa: F811
    auth = signin(client, "busy")
    dataset, _, _ = submit(client, auth)
    assert client.delete(f"/v1/datasets/{dataset}", headers=auth).status_code == 409
    worker.work_once(sessions)
    assert client.delete(f"/v1/datasets/{dataset}", headers=auth).status_code == 204


def test_retention_removes_only_old_files_and_is_off_by_default(client, monkeypatch):  # noqa: F811
    auth = signin(client, "keeper")
    old, _, _ = submit(client, auth)
    submit(client, auth)
    with sessions() as db:
        db.get(Dataset, old).created_at = now() - timedelta(days=40)
        db.commit()
        monkeypatch.delenv("DATA_RETENTION_DAYS", raising=False)
        assert purge_expired(db) == 0
        monkeypatch.setenv("DATA_RETENTION_DAYS", "30")
        assert purge_expired(db) == 1
    assert count(Dataset) == 1 and count(Run) == 1
    with sessions() as db:
        assert db.scalar(select(AuditLog.target).where(
            AuditLog.action == "dataset.expired")) == str(old)


@pytest.mark.parametrize("name, value", [
    ("RUN_MODE", "later"), ("DATA_RETENTION_DAYS", "-1")])
def test_bad_settings_are_refused(monkeypatch, name, value):
    from app.core import config
    monkeypatch.setenv(name, value)
    with pytest.raises(RuntimeError):
        config.run_mode() if name == "RUN_MODE" else config.retention_days()
