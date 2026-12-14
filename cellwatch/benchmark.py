"""Measure the complete pipeline twice, then compare deterministic content."""

import hashlib
import json
import platform
import sqlite3
from contextlib import closing
from pathlib import Path
from time import perf_counter

from .__main__ import run


def fingerprint(path):
    h = hashlib.sha256()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        for query in (
            "SELECT * FROM cells ORDER BY cell",
            "SELECT * FROM windows ORDER BY ticket",
            "SELECT * FROM readings ORDER BY cell,slot",
            "SELECT * FROM conflicts ORDER BY pos",
            "SELECT * FROM runs ORDER BY cell,start",
            "SELECT * FROM incidents ORDER BY site,start",
            "SELECT * FROM suspects ORDER BY cell,start",
            "SELECT summary FROM report",
        ):
            for row in db.execute(query):
                h.update(repr(row).encode())
                h.update(b"\n")
    return h.hexdigest()


def main():
    print(platform.platform(), platform.python_version())
    results = []
    for workers in (1, 4):
        path = Path(f"outputs/bench-{workers}.db").resolve()
        before = perf_counter()
        answers, stats = run(Path("data"), path, workers, 2000)
        total = perf_counter() - before
        if stats["processes"] != workers:
            raise RuntimeError("Expected worker count not reached")
        results.append(
            dict(
                stats,
                total_seconds=round(total, 4),
                overall_rows_per_second=round(stats["raw"] / total),
                answers=answers,
            )
        )
        print(json.dumps(results[-1]), flush=True)
    hashes = [fingerprint(Path(f"outputs/bench-{w}.db").resolve()) for w in (1, 4)]
    if hashes[0] != hashes[1]:
        raise RuntimeError("Workers disagreed")
    print("Matching SHA-256", hashes[0])
    for metric in ("ingest_seconds", "total_seconds"):
        print(metric, "speedup", round(results[0][metric] / results[1][metric], 3))


if __name__ == "__main__":
    main()
