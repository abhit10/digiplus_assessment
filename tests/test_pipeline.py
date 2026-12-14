import sqlite3
from contextlib import closing

import pytest
from conftest import write, kpi

from cellwatch.__main__ import run
from cellwatch.analysis import Thresholds, consecutive, deltas, merge, planned, sleeping
from cellwatch.benchmark import fingerprint
from cellwatch.ingest import IST, DAY, SLOTS, parse, slot, time_index
from cellwatch.verify import verify


def test_order_ties_resets_gaps_and_parity(feed):
    hashes = []
    for workers in (1, 4):
        path = feed / f"{workers}.db"
        answer, stats = run(feed, path, workers, 1)
        hashes.append(fingerprint(path))
        assert stats["duplicates"] == 2
        assert stats["conflicting_ties"] == stats["ties"] == 1
        assert (stats["bytes"], stats["resets"], stats["gaps"]) == (950, 1, 1)
        assert (stats["retired_silence"], stats["missing"]) == (572, 574)
        assert stats["planned"] == 1 and answer["A3"] == 0
        assert answer["A4"] == "50.00" and stats["null_prb"] == 3
        with closing(sqlite3.connect(path)) as db:
            rows = db.execute(
                "SELECT volume FROM readings WHERE cell='AA-1' ORDER BY slot"
            )
            values = [r[0] for r in rows]
            assert values == [0, 500, 200, 150] and sum(values) == 850
            assert verify(db, feed / "kpi_5min.csv") == answer
    assert hashes[0] == hashes[1]


def test_atomic_failure(feed):
    path = feed / "previous.db"
    run(feed, path, 1, 10)
    before = fingerprint(path)
    write(feed, "kpi_5min", [kpi(0, 0, 0), kpi(1, 1, -1)])
    with pytest.raises(ValueError, match="Rejected"):
        run(feed, path, 1, 10)
    assert fingerprint(path) == before


def test_empty_and_bad_schema(feed):
    write(feed, "kpi_5min", [])
    with pytest.raises(ValueError, match="No valid"):
        run(feed, feed / "new.db", 1, 1)
    (feed / "cells.csv").write_text("bad header\n")
    with pytest.raises(ValueError, match="header"):
        run(feed, feed / "new.db", 1, 1)


def test_vendor_validation():
    invalid = [
        kpi(1, 0, 0, "NaN"),
        kpi(1, 0, 0, "1.2"),
        kpi(1, 0, 0, avail=301),
        kpi(1, -1, 0),
        kpi(1, 0, 0, cell="XX-1"),
        kpi(2, 1, 2)[:-1],
    ]
    batch = [kpi(2, 0, 100, "0.51"), *invalid]
    _, valid, errors = parse(
        enumerate([[str(x) for x in r] for r in batch]), {"AA-1": "CHARLIE"}
    )
    assert errors.total() == len(invalid)
    assert valid[0][6] == 51


def test_time_boundaries():
    assert time_index("2026-12-08 01:00", IST) == 234
    assert time_index("2026-12-08T01:00+05:30", IST) == 234
    assert time_index("2026-12-08T01:00Z", IST) == 300
    for t in ("2026-12-07T00:01Z", "2026-12-09T00:00Z", "bad"):
        with pytest.raises(ValueError):
            slot(t)


def test_runs_and_transitive_merge():
    assert list(consecutive([1, 2, 4, 6, 7])) == [(1, 3), (4, 5), (6, 8)]
    events = list(merge([("A", 1, 4), ("B", 3, 6), ("C", 5, 8), ("D", 8, 10)]))
    assert [(e["start"], e["end"]) for e in events] == [(1, 8), (8, 10)]
    assert len(events[0]["runs"]) == 3
    assert planned(events[0], [dict(start=1, end=8, ticket="T")]) == "T"
    assert planned(events[0], [dict(start=1, end=6), dict(start=5, end=8)]) is None


def test_missing_partial_and_sites(feed):
    write(
        feed,
        "cells",
        [[f"{s}-1", s, "C", "BRAVO", 700, "active", ""] for s in ["AA", "BB"]],
    )
    write(
        feed,
        "kpi_5min",
        [
            kpi(i, i, 0, "", 0 if i != 4 else 1, c)
            for c in ["AA-1", "BB-1"]
            for i in (1, 2, 3, 4, 5, 7)
        ],
    )
    answer, stats = run(feed, feed / "out.db", 1, 10)
    assert stats["runs"] == stats["incidents"] == answer["A3"] == 2
    assert answer["A4"] is None


def test_sleep_requires_normal_demand_and_complete_observations():
    rows = [
        dict(
            slot=i,
            total=min(i, DAY - 1) * 300000000,
            avail=300,
            rrc=0,
            calls=0,
            prb=None,
        )
        for i in [*range(12), DAY - 1, *range(DAY, DAY + 7)]
    ]
    series = dict(deltas(rows))

    def check(end=SLOTS, windows=()):
        return list(sleeping(series, end, windows, Thresholds()))

    assert not check()  # first baseline interval has no preceding observation
    series[DAY + 7] = dict(series[DAY])
    series[DAY + 8] = dict(series[DAY])
    series[DAY + 9] = dict(series[DAY])
    assert check()[0][:5] == (DAY, DAY + 10, 2700000000, 0, 0.9)
    assert not check(DAY + 5)
    assert not check(windows=[dict(start=DAY + 4, end=DAY + 5)])
    for key, value in (("gap", 1), ("reset", 1), ("avail", 299), ("volume", 1)):
        before = series[DAY + 4][key]
        series[DAY + 4][key] = value
        assert not check()
        series[DAY + 4][key] = before
    for i in range(10):
        series[i]["volume"] = 0
    assert not check()


def test_rejects_short_feed_and_unrelated_db(feed):
    path = feed / "output.db"
    with pytest.raises(ValueError, match="Expected 9"):
        run(feed, path, 1, 4, expected_rows=9)
    assert not path.exists()
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE important(name TEXT)")
    with pytest.raises(ValueError, match="unrelated"):
        run(feed, path, 1, 4)


def test_late_correction_changes_next_interval(feed):
    write(
        feed,
        "kpi_5min",
        [
            kpi(1, 0, 100),
            kpi(2, 1, 300),
            kpi(3, 2, 250),
            kpi(4, 24, 270),
            kpi(5, 1, 200),
        ],
    )
    path = feed / "correction.db"
    answer, stats = run(feed, path, 2, 1)
    assert stats["resets"] == 0 and stats["bytes"] == 170
    assert answer["A1"] == 4 and stats["duplicates"] == 1
    assert run(feed, path, 1, 4)[0] == answer


def test_unexpected_reading_after_retirement(feed):
    write(feed, "kpi_5min", [kpi(1, 4, 50, cell="AA-2")])
    answer, stats = run(feed, feed / "retired.db", 1, 5)
    assert answer["A1"] == 1
    assert stats["after_retirement"] == 1 and stats["retired_silence"] == 571


def test_bad_metadata_and_large_record(feed):
    write(
        feed, "maintenance", [["T", "AA", "A", "2026-12-08 00:00", "2026-12-07 23:59"]]
    )
    with pytest.raises(ValueError, match="maintenance"):
        run(feed, feed / "bad.db", 1, 1)
    write(feed, "maintenance", [])
    write(feed, "kpi_5min", [["A" * 2048]])
    with pytest.raises(ValueError, match="Oversized"):
        run(feed, feed / "bad.db", 1, 1)
