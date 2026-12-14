"""Ordered, bounded CSV ingestion. Only the parent owns SQLite."""

import csv
import math
import os
import re
from collections import Counter, deque
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime, timedelta, timezone
from itertools import batched
from multiprocessing import get_context
from time import perf_counter

START = datetime(2026, 12, 7, tzinfo=UTC)
IST = timezone(timedelta(hours=5, minutes=30))
DAY = 288
SLOTS = 2 * DAY
HEADERS = {
    "cells": "cell_id,site_id,cluster,vendor,band_mhz,status,decommissioned_at",
    "maintenance": "ticket,site_id,activity,start_ist,end_ist",
    "kpi_5min": "ingest_seq,ts,cell_id,dl_bytes_total,prb_util,rrc_conn,drop_calls,call_attempts,avail_sec",
}
HEADERS["kpi_late"] = HEADERS["kpi_5min"]
SCHEMA = """
CREATE TABLE cells(cell TEXT PRIMARY KEY,site TEXT,cluster TEXT,vendor TEXT,
                   band INTEGER,retired INTEGER);
CREATE TABLE windows(ticket TEXT PRIMARY KEY,site TEXT,activity TEXT,start REAL,end REAL);
CREATE TABLE readings(cell TEXT,slot INTEGER,seq INTEGER,pos INTEGER,total INTEGER,
 raw REAL,prb REAL,rrc INTEGER,drops INTEGER,calls INTEGER,avail INTEGER,
 volume INTEGER,reset INTEGER,gap INTEGER,PRIMARY KEY(cell,slot)) WITHOUT ROWID;
CREATE TABLE conflicts(cell TEXT,slot INTEGER,seq INTEGER,pos INTEGER,changed INTEGER);
CREATE TRIGGER ties BEFORE UPDATE OF seq ON readings WHEN new.seq=old.seq BEGIN
 INSERT INTO conflicts VALUES(new.cell,new.slot,new.seq,new.pos,
 (old.total,old.raw,old.rrc,old.drops,old.calls,old.avail)
 IS NOT (new.total,new.raw,new.rrc,new.drops,new.calls,new.avail));
END;
"""
UPSERT = """
INSERT INTO readings(cell,slot,seq,pos,total,raw,prb,rrc,drops,calls,avail)
VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(cell,slot) DO UPDATE SET
 seq=excluded.seq,pos=excluded.pos,total=excluded.total,raw=excluded.raw,
 prb=excluded.prb,rrc=excluded.rrc,drops=excluded.drops,calls=excluded.calls,
 avail=excluded.avail
WHERE (excluded.seq,excluded.pos)>(readings.seq,readings.pos)
"""


def rows(directory, name):
    with (directory / (name + ".csv")).open(encoding="utf-8-sig", newline="") as file:
        # None of the three input schemas permits embedded newlines.
        def records():
            while line := file.readline(1025):
                if len(line) > 1024:
                    raise ValueError(f"Oversized {name} record")
                yield next(csv.reader([line], strict=True))

        reader = records()
        if next(reader, None) != HEADERS[name].split(","):
            raise ValueError(f"Invalid {name} header")
        yield from enumerate(reader, 1)


def time_index(value, zone=UTC):
    if not re.fullmatch(
        r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d)?(?:Z|[+-]\d\d:\d\d)?", value
    ):
        raise ValueError("timestamp")
    date = datetime.fromisoformat(value)
    if date.tzinfo is None:
        date = date.replace(tzinfo=zone)
    return (date - START).total_seconds() / 300


def slot(value, upper=SLOTS - 1):
    index = time_index(value)
    if not index.is_integer() or not 0 <= index <= upper:
        raise ValueError("timestamp")
    return int(index)


def number(value, maximum=2**63 - 1):
    if (
        not value.isascii()
        or not value.isdigit()
        or len(value) > 19
        or int(value) > maximum
    ):
        raise ValueError("integer")
    return int(value)


def metadata(db, directory):
    vendors = {}
    sites = {}
    for _, (cell, site, cluster, vendor, band, status, end) in rows(directory, "cells"):
        if not (
            re.fullmatch(r"[A-Z0-9]{1,16}", site)
            and re.fullmatch(site + r"-[1-9]\d?", cell)
            and re.fullmatch(r"[A-Z0-9-]{1,24}", cluster)
            and sites.setdefault(site, cluster) == cluster
            and vendor in {"ALPHA", "BRAVO", "CHARLIE"}
            and status == ("decommissioned" if end else "active")
            and number(band, 100000) > 0
        ):
            raise ValueError("Invalid inventory")
        vendors[cell] = vendor
        db.execute(
            "INSERT INTO cells VALUES (?,?,?,?,?,?)",
            (cell, site, cluster, vendor, int(band), slot(end, SLOTS) if end else None),
        )
    if not vendors:
        raise ValueError("Empty inventory")
    for _, (ticket, site, activity, start, end) in rows(directory, "maintenance"):
        a, b = time_index(start, IST), time_index(end, IST)
        if (
            site not in sites
            or a >= b
            or not re.fullmatch("[A-Z0-9-]{1,32}", ticket)
            or not 0 < len(activity) <= 120
            or not activity.isprintable()
        ):
            raise ValueError("Invalid maintenance")
        db.execute(
            "INSERT INTO windows VALUES (?,?,?,?,?)", (ticket, site, activity, a, b)
        )
    return vendors


def parse(batch, vendors):
    valid, rejected = [], Counter()
    for pos, fields in batch:
        if len(fields) != 9:
            rejected["columns"] += 1
            continue
        seq, ts, cell, total, raw, rrc, drops, calls, avail = fields
        if cell not in vendors:
            rejected["unknown cell"] += 1
            continue
        try:
            index = slot(ts)
            if raw and not re.fullmatch(r"[0-9]+(?:[.][0-9]+)?", raw):
                raise ValueError("prb")
            value = None if raw == "" else float(raw)
            prb = (
                None
                if value is None
                else value * (100 if vendors[cell] == "CHARLIE" else 1)
            )
            if prb is not None and (not math.isfinite(prb) or not 0 <= prb <= 100):
                raise ValueError("prb")
            valid.append(
                (
                    cell,
                    index,
                    number(seq),
                    pos,
                    number(total),
                    value,
                    prb,
                    number(rrc),
                    number(drops),
                    number(calls),
                    number(avail, 300),
                )
            )
        except (ValueError, OverflowError) as error:
            reason = str(error)
            rejected[
                reason if reason in {"integer", "prb", "timestamp"} else "format"
            ] += 1
    return os.getpid(), valid, rejected


def ingest(db, directory, workers, size):
    db.executescript(SCHEMA)
    vendors = metadata(db, directory)
    db.commit()
    pids, errors = set(), Counter()
    accepted = 0
    pending = deque()

    write_seconds = wait_seconds = 0.0

    def write_next():
        nonlocal write_seconds, wait_seconds
        before = perf_counter()
        pid, valid, rejected = pending.popleft().result()
        wait_seconds += perf_counter() - before
        pids.add(pid)
        errors.update(rejected)
        before = perf_counter()
        with db:
            db.executemany(UPSERT, valid)
        write_seconds += perf_counter() - before
        return len(valid)

    with ProcessPoolExecutor(workers, mp_context=get_context("spawn")) as pool:
        for batch in batched(rows(directory, "kpi_5min"), size):
            pending.append(pool.submit(parse, batch, vendors))
            if len(pending) >= 2 * workers:
                accepted += write_next()
        while pending:
            accepted += write_next()
    canonical = db.execute("SELECT count(*) FROM readings").fetchone()[0]
    if not canonical:
        raise ValueError(f"No valid readings. Rejections by reason: {dict(errors)}")
    ties, changed = db.execute(
        "SELECT count(*),coalesce(sum(changed),0) FROM conflicts"
    ).fetchone()
    return dict(
        write_seconds=round(write_seconds, 4),
        wait_seconds=round(wait_seconds, 4),
        raw=accepted + errors.total(),
        accepted=accepted,
        rejected=errors.total(),
        errors=dict(errors),
        canonical=canonical,
        duplicates=accepted - canonical,
        ties=ties,
        conflicting_ties=changed,
        processes=len(pids),
        cells=len(vendors),
        windows=db.execute("SELECT count(*) FROM windows").fetchone()[0],
    )
