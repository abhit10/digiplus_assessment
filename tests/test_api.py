import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from cellwatch import api
from cellwatch.__main__ import run


@pytest.fixture(scope="module")
def client():
    with TestClient(api.app) as c:
        yield c


@pytest.fixture
def published(feed, monkeypatch):
    path = feed / "test.db"
    run(feed, path, 1, 4)
    monkeypatch.setattr(api, "DATABASE", path)
    return path


def test_missing_database(client, tmp_path, monkeypatch):
    path = tmp_path / "none.db"
    monkeypatch.setattr(api, "DATABASE", path)
    response = client.get("/api/ready")
    assert response.status_code == 503
    assert str(path) not in response.text and not path.exists()


def test_api(client, published):
    assert client.get("/api/ready").json() == {"ready": True}
    assert client.get("/api/summary").json()["A1"] == 6
    assert client.get("/api/diagnostics").json()["duplicates"] == 2
    assert client.get("/api/incidents?kind=planned").json()[0]["ticket"] == "T-1"
    assert not client.get("/api/incidents?kind=unplanned").json()
    assert not client.get("/api/suspects").json()
    assert [r["state"] for r in client.get("/api/snapshot?slot=1").json()] == [
        "Planned",
        "Missing",
    ]
    assert client.get("/api/snapshot?slot=4").json()[1]["state"] == "Retired"
    assert client.get("/api/cells/AA-1?start=2&end=3").json()[0]["volume"] == 200
    assert client.get("/api/cells/ZZ-9").status_code == 404
    assert len(client.get("/api/traffic").json()) == 4
    with api.connect() as db, pytest.raises(sqlite3.OperationalError):
        db.execute("DELETE FROM cells")
    with closing(sqlite3.connect(published)) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


@pytest.mark.parametrize(
    "route",
    [
        "snapshot?slot=-1",
        "snapshot?slot=576",
        "snapshot?slot=1%20OR%201=1",
        "incidents?limit=101",
        "incidents?offset=-1",
        "incidents?kind=bad",
        "suspects?limit=0",
        "traffic?start=2&end=2",
        "cells/AA-1?end=577",
        "cells/AA-1%27%20OR%201=1",
    ],
)
def test_invalid(client, route):
    response = client.get("/api/" + route)
    assert response.status_code == 422
    assert "OR" not in response.text


def test_security(client):
    assert client.get("/api/ready", headers={"Host": "bad.example"}).status_code == 400
    response = client.post("/api/ready", headers={"Origin": "https://bad.example"})
    assert response.status_code == 405
    assert "access-control-allow-origin" not in response.headers
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    for path in [
        "/data/kpi_5min.csv",
        "/assessment/MASTER_PROMPT.md",
        "/outputs/baseline.db",
        "/.git/config",
    ]:
        assert client.get(path).status_code == 404
