"""Regression tests for the buffered collector delivery and global threshold."""

import json
import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient
from conftest import kpi, write

from cellwatch import api
from cellwatch.__main__ import run
from cellwatch.benchmark import fingerprint
from cellwatch.change import apply_rows, publish, update
from cellwatch.verify_change import verify


def prepare(feed, initial, late):
    base, revised = feed / "baseline.db", feed / "change.db"
    write(feed, "kpi_5min", initial)
    write(feed, "kpi_late", late)
    answers, stats = run(feed, base, 1, 4)
    # No original KPI feed or inventory CSVs are available during the change.
    for name in ("kpi_5min", "cells", "maintenance"):
        (feed / (name + ".csv")).rename(feed / (name + ".offline"))
    return base, revised, answers, stats


def query(path, sql):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute(sql).fetchall()


def history(path):
    return query(path, "SELECT slot,total,volume,reset,gap FROM readings ORDER BY slot")


def test_extremely_late_insert_repairs_next_and_first(feed):
    base, revised, original, _ = prepare(
        feed,
        [kpi(1, 1, 120), kpi(2, 3, 200), kpi(3, 575, 240)],
        [kpi(4, 2, 180), kpi(5, 0, 100)],
    )
    digest = fingerprint(base)
    answer, stats = publish(base, revised, feed)
    assert history(revised) == [
        (0, 100, 0, 0, 0),
        (1, 120, 20, 0, 0),
        (2, 180, 60, 0, 0),
        (3, 200, 20, 0, 0),
        (575, 240, 40, 0, 1),
    ]
    assert stats["bytes"] == 140 and stats["late"]["inserted"] == 2
    assert original == json.loads(query(base, "SELECT summary FROM report")[0][0])
    assert digest == fingerprint(base)
    assert answer == verify(base, feed / "kpi_late.csv", revised)


@pytest.mark.parametrize(
    "old,new,expected",
    [
        (200, 80, [(0, 100, 0, 0, 0), (1, 80, 80, 1, 0), (2, 150, 70, 0, 0)]),
        (80, 200, [(0, 100, 0, 0, 0), (1, 200, 100, 0, 0), (2, 150, 150, 1, 0)]),
        (200, 120, [(0, 100, 0, 0, 0), (1, 120, 20, 0, 0), (2, 150, 30, 0, 0)]),
    ],
)
def test_replacement_recomputes_resets(feed, old, new, expected):
    base, revised, _, _ = prepare(
        feed,
        [kpi(1, 0, 100), kpi(2, 1, old), kpi(3, 2, 150)],
        [kpi(4, 1, new), kpi(3, 1, 999), kpi(4, 1, 97)],
    )
    _, stats = publish(base, revised, feed)
    assert history(revised) == expected
    assert stats["late"]["replaced"] == 1
    assert stats["late"]["ignored"] == 2
    assert stats["resets"] == sum(row[3] for row in expected)


def test_shared_validation_and_cross_batch_duplicate(feed):
    base, revised, _, _ = prepare(
        feed,
        [kpi(1, 0, 100)],
        [
            kpi(2, 1, 20, "0.65", cell="AA-2"),
            kpi(4, 1, 30, "0.45", cell="AA-2"),
            kpi(3, 1, 40, "0.55", cell="AA-2"),
            kpi(5, 1, 30, "2.5", cell="AA-2"),
            kpi(6, 2, 50, cell="UNKNOWN-3"),
            kpi(7, 2, 10, avail=301),
        ],
    )
    with (
        closing(sqlite3.connect(base)) as db,
        closing(sqlite3.connect(revised)) as copy,
    ):
        db.backup(copy)
        late = apply_rows(copy, feed, 1, batch=1)
        assert late["processed"] == 6 and late["rejected"] == 3
        assert (late["inserted"], late["replaced"], late["ignored"]) == (1, 1, 1)
        assert late["cells"] == ["AA-2"] and late["sites"] == ["AA"]
        assert copy.execute(
            "SELECT seq,raw,prb FROM readings WHERE cell='AA-2'"
        ).fetchone() == (4, 0.45, 45)


def down(indices, cell="AA-1"):
    return [kpi(i + 1, i, 100, avail=0, cell=cell) for i in indices]


def test_threshold_is_global_even_with_no_late_rows(feed):
    base, revised, original, _ = prepare(feed, down([6, 7, 9, 10, 11]), [])
    assert original["A3"] == 2
    assert publish(base, revised, feed, min_down=3)[0]["A7"] == 1
    assert query(revised, "SELECT start,end FROM runs") == [(9, 12)]
    assert publish(base, revised, feed, min_down=4)[0]["A7"] == 0
    assert publish(base, revised, feed, min_down=2)[0]["A7"] == 2


@pytest.mark.parametrize(
    "before,late,expected",
    [
        ([6, 7, 9, 10], kpi(30, 8, 100, avail=0), [(6, 11)]),
        (range(6, 13), kpi(30, 9, 100, avail=300), [(6, 9), (10, 13)]),
        ([6, 7, 9, 10], kpi(30, 8, 100, avail=1), []),
    ],
)
def test_join_split_and_partial_availability(feed, before, late, expected):
    base, revised, _, _ = prepare(feed, down(before), [late])
    publish(base, revised, feed)
    assert query(revised, "SELECT start,end FROM runs ORDER BY start") == expected


@pytest.mark.parametrize("end,unplanned", [("06:05", 0), ("06:04", 1)])
def test_transitive_merge_and_ist_containment(feed, end, unplanned):
    write(
        feed,
        "cells",
        [[f"AA-{n}", "AA", "C", "ALPHA", 700, "active", ""] for n in (1, 2, 3)],
    )
    write(
        feed,
        "maintenance",
        [["W", "AA", "Work", "2026-12-07 05:30", "2026-12-07 " + end]],
    )
    base, revised, _, _ = prepare(
        feed,
        down([0, 1, 2]) + down([2, 4], "AA-2") + down([4, 5, 6], "AA-3"),
        [kpi(100, 3, 100, avail=0, cell="AA-2")],
    )
    answers, stats = publish(base, revised, feed)
    assert stats["runs"] == 3 and stats["incidents"] == 1
    assert answers["A7"] == unplanned
    assert query(revised, "SELECT start,end FROM incidents") == [(0, 7)]
    assert verify(base, feed / "kpi_late.csv", revised) == answers


def test_replay_and_atomic_failure(feed):
    base, revised, _, _ = prepare(feed, down([4, 5]), down([6]))
    saved = publish(base, revised, feed)
    digest = fingerprint(revised)
    assert publish(base, revised, feed) == saved
    assert fingerprint(revised) == digest
    with closing(sqlite3.connect(revised)) as db:
        assert update(db, feed) == saved
        write(feed, "kpi_late", down([7]))
        with pytest.raises(ValueError, match="threshold"):
            update(db, feed, min_down=0)
    assert fingerprint(revised) == digest
    with pytest.raises(ValueError, match="threshold"):
        publish(base, revised, feed, min_down=0)
    assert fingerprint(revised) == digest
    with pytest.raises(ValueError, match="separate"):
        publish(base, base, feed)


def test_versioned_views_and_sleep_evidence(feed, monkeypatch):
    write(feed, "maintenance", [])
    normal = [kpi(i, i, i * 250000000) for i in range(10)]
    idle = [kpi(i, i, 3000000000) for i in range(288, 295)]
    base, revised, _, _ = prepare(
        feed, normal + down([20, 21]) + idle, [kpi(999, 291, 3000000100)]
    )
    monkeypatch.setattr(api, "DATABASE", base)
    monkeypatch.setattr(api, "UPDATED", revised)
    with TestClient(api.app) as client:
        assert client.get("/api/comparison").json()["updated"] is None
        assert client.get("/api/summary?version=updated").status_code == 503
        publish(base, revised, feed)
        info = client.get("/api/comparison").json()
        assert info["baseline"]["threshold"] == 2 and info["updated"]["threshold"] == 3
        assert info["late"]["replaced"] == 1
        assert client.get("/api/summary?version=../private").status_code == 422
        for version, count, state, volume in [
            ("baseline", 1, "Sleeping", 0),
            ("updated", 0, "Available", 100),
        ]:

            def fetch(path, **params):
                return client.get(
                    "/api/" + path, params=dict(params, version=version)
                ).json()

            assert len(fetch("incidents")) == count
            assert len(fetch("suspects")) == count
            assert fetch("snapshot", slot=291)[0]["state"] == state
            assert fetch("cells/AA-1", start=291, end=292)[0]["volume"] == volume
            assert fetch("traffic", start=291, end=292)[0]["volume"] == volume
