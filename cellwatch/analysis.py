"""Chronological analysis in five-minute slots. All ranges are half-open."""

import json
from dataclasses import dataclass

from .ingest import DAY, SLOTS


@dataclass(frozen=True)
class Thresholds:
    slots: int = 6
    baseline: int = 1_000_000_000
    coverage: float = 0.9


def deltas(rows):
    previous = None
    for row in rows:
        reset = previous is not None and row["total"] < previous["total"]
        gap = previous is not None and row["slot"] > previous["slot"] + 1
        volume = (
            0
            if previous is None
            else row["total"]
            if reset
            else row["total"] - previous["total"]
        )
        yield row["slot"], dict(row, volume=volume, reset=int(reset), gap=int(gap))
        previous = row


def consecutive(indices):
    """Convert sorted slot indices to half-open ranges in a single pass."""
    start = end = None
    for index in indices:
        if index != end:
            if start is not None:
                yield start, end
            start = index
        end = index + 1
    if start is not None:
        yield start, end


def merge(runs):
    # Input ordered by start within a single site.
    current = None
    for cell, a, b in runs:
        if current is None or a >= current["end"]:
            if current:
                yield current
            current = dict(start=a, end=b, runs=[])
        current["end"] = max(current["end"], b)
        current["runs"].append(dict(cell=cell, start=a, end=b))
    if current:
        yield current


def planned(incident, windows):
    return next(
        (
            w["ticket"]
            for w in windows
            if w["start"] <= incident["start"] and incident["end"] <= w["end"]
        ),
        None,
    )


def sleeping(series, retired, windows, limits):
    def usable(i):
        return (
            i in series
            and i > 0
            and i < retired
            and series[i]["avail"] == 300
            and not series[i]["gap"]
            and not series[i]["reset"]
            and i - 1 in series
            and not any(w["start"] < i + 1 and i < w["end"] for w in windows)
        )

    silent = (i for i in range(DAY, SLOTS) if usable(i) and series[i]["volume"] == 0)
    for a, b in consecutive(silent):
        if b - a < limits.slots:
            continue
        base = [series[i]["volume"] for i in range(a - DAY, b - DAY) if usable(i)]
        coverage = len(base) / (b - a)
        if (
            coverage < limits.coverage
            or sum(base) < limits.baseline
            or sum(x > 0 for x in base) < len(base) * 0.8
        ):
            continue
        now = [series[i] for i in range(a, b)]
        prb = [r["prb"] for r in now if r["prb"] is not None]
        yield (
            a,
            b,
            sum(base),
            sum(r["volume"] for r in now),
            coverage,
            min(r["avail"] for r in now),
            max(r["rrc"] for r in now),
            sum(r["calls"] for r in now),
            sum(prb) / len(prb) if prb else None,
        )


def analyze(db, stats, limits, min_down=2):
    db.executescript("""
    CREATE TABLE runs(site TEXT,cell TEXT,start INTEGER,end INTEGER);
    CREATE INDEX site_runs ON runs(site,start,cell);
    CREATE TABLE incidents(site TEXT,start INTEGER,end INTEGER,ticket TEXT,runs TEXT);
    CREATE INDEX site_incidents ON incidents(site,start);
    CREATE TABLE suspects(cell TEXT,start INTEGER,end INTEGER,baseline INTEGER,
        observed INTEGER,coverage REAL,availability INTEGER,peak_rrc INTEGER,
        calls INTEGER,mean_prb REAL,PRIMARY KEY(cell,start));
    CREATE TABLE report(summary TEXT,diagnostics TEXT);
    """)
    db.execute("CREATE INDEX timeline ON readings(slot,cell)")
    return rebuild(db, stats, limits, min_down)


def rebuild(db, stats, limits, min_down, affected=None):
    """Refresh site events globally and repair counters only for changed cells."""
    if not 1 <= min_down <= SLOTS:
        raise ValueError("Invalid outage threshold")
    db.execute("DELETE FROM runs")
    db.execute("DELETE FROM incidents")
    db.execute("DELETE FROM suspects")
    missing = retired_slots = unexpected = 0
    for (site,) in db.execute("SELECT DISTINCT site FROM cells ORDER BY site"):
        windows = db.execute(
            "SELECT * FROM windows WHERE site=? ORDER BY start,ticket", (site,)
        ).fetchall()
        for cell, end in db.execute(
            "SELECT cell,retired FROM cells WHERE site=? ORDER BY cell", (site,)
        ):
            end = SLOTS if end is None else end
            history = db.execute(
                "SELECT * FROM readings WHERE cell=? ORDER BY slot", (cell,)
            )
            repair = affected is None or cell in affected
            series = (
                dict(deltas(history)) if repair else {r["slot"]: r for r in history}
            )
            late = sum(i >= end for i in series)
            unexpected += late
            missing += end - len(series) + late
            retired_slots += SLOTS - end - late
            if repair:
                db.executemany(
                    "UPDATE readings SET volume=?,reset=?,gap=? WHERE cell=? AND slot=?",
                    (
                        (r["volume"], r["reset"], r["gap"], cell, i)
                        for i, r in series.items()
                    ),
                )
            down = (i for i, r in series.items() if r["avail"] == 0)
            db.executemany(
                "INSERT INTO runs VALUES(?,?,?,?)",
                ((site, cell, a, b) for a, b in consecutive(down) if b - a >= min_down),
            )
            db.executemany(
                "INSERT INTO suspects VALUES(?,?,?,?,?,?,?,?,?,?)",
                ((cell, *s) for s in sleeping(series, end, windows, limits)),
            )
        runs = db.execute(
            "SELECT cell,start,end FROM runs WHERE site=? ORDER BY start,cell", (site,)
        )
        for event in merge(runs):
            db.execute(
                "INSERT INTO incidents VALUES(?,?,?,?,?)",
                (
                    site,
                    event["start"],
                    event["end"],
                    planned(event, windows),
                    json.dumps(event["runs"]),
                ),
            )
        if affected is None:
            db.commit()
    volume, prb, resets, gaps, nulls = db.execute(
        """
        SELECT sum(volume),avg(prb),sum(reset),sum(gap),sum(prb IS NULL) FROM readings"""
    ).fetchone()
    incidents, planned_count = db.execute(
        "SELECT count(*),count(ticket) FROM incidents"
    ).fetchone()
    suspects = [
        r[0] for r in db.execute("SELECT DISTINCT cell FROM suspects ORDER BY cell")
    ]
    stats.update(
        min_down=min_down,
        bytes=volume,
        missing=missing,
        retired_silence=retired_slots,
        after_retirement=unexpected,
        resets=resets,
        gaps=gaps,
        null_prb=nulls,
        runs=db.execute("SELECT count(*) FROM runs").fetchone()[0],
        incidents=incidents,
        planned=planned_count,
    )
    return dict(
        A1=stats["canonical"],
        A2=f"{volume / 1e9:.2f}",
        A3=incidents - planned_count,
        A4=f"{prb:.2f}" if prb is not None else None,
        A5=",".join(suspects),
    )
