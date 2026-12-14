import argparse
import json
import sqlite3
from contextlib import closing
from dataclasses import asdict
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import perf_counter

from .analysis import Thresholds, analyze
from .ingest import ingest

DEFAULT_LIMITS = Thresholds()


def run(
    data, path, workers, batch, limits=DEFAULT_LIMITS, expected_rows=None, min_down=2
):
    if path.suffix not in {".db", ".sqlite", ".sqlite3"}:
        raise ValueError("Choose a SQLite output filename")
    if path.exists():
        with closing(
            sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        ) as old:
            if not old.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='report'"
            ).fetchone():
                raise ValueError("Refusing to replace an unrelated database")
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False, suffix=".db") as tmp:
        staging = Path(tmp.name)
    start = perf_counter()
    try:
        with closing(sqlite3.connect(staging)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA cache_size=-8192")
            stats = ingest(db, data, workers, batch)
            elapsed = perf_counter() - start
            if stats["rejected"]:
                raise ValueError(f"Rejected rows, database not published: {stats}")
            if expected_rows is not None and stats["raw"] != expected_rows:
                raise ValueError(
                    f"Expected {expected_rows} input rows, received {stats['raw']}"
                )
            print("A1", stats["canonical"], flush=True)
            answers = analyze(db, stats, limits, min_down)
            stats.update(
                sleep_limits=asdict(limits),
                batch=batch,
                workers=workers,
                ingest_seconds=round(elapsed, 4),
                rows_per_second=round(stats["raw"] / elapsed),
            )
            db.execute(
                "INSERT INTO report VALUES(?,?)",
                (json.dumps(answers), json.dumps(stats)),
            )
            db.commit()
            db.execute("PRAGMA journal_mode=DELETE")
        staging.replace(path)
    finally:
        staging.unlink(missing_ok=True)
    return answers, stats


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--db", type=Path, default=Path("outputs/baseline.db"))
    parser.add_argument("--workers", type=int, choices=range(1, 17), default=4)
    parser.add_argument(
        "--expected-rows",
        type=int,
        help="Require this many raw records before publishing",
    )
    parser.add_argument("--batch", type=int, default=2000)
    parser.add_argument("--min-down", type=int, default=2)
    parser.add_argument("--min-slots", type=int, default=6)
    parser.add_argument("--baseline-gb", type=float, default=1)
    parser.add_argument("--coverage", type=float, default=0.9)
    args = parser.parse_args()
    if not (
        1 <= args.min_down <= 576
        and 1 <= args.batch <= 10000
        and 1 <= args.min_slots <= 288
        and 0 < args.baseline_gb <= 1000000
        and 0 < args.coverage <= 1
    ):
        parser.error("Invalid batch or detection thresholds")
    start = perf_counter()
    answers, stats = run(
        args.data,
        args.db,
        args.workers,
        args.batch,
        Thresholds(args.min_slots, round(args.baseline_gb * 1e9), args.coverage),
        args.expected_rows,
        args.min_down,
    )
    result = json.dumps(answers, indent=2)
    destination = (
        Path("answers.json")
        if args.db == Path("outputs/baseline.db")
        else args.db.with_suffix(".answers.json")
    )
    destination.write_text(result + "\n", encoding="utf8")
    print(result)
    print(
        json.dumps(
            dict(stats, total_seconds=round(perf_counter() - start, 4)), indent=2
        )
    )


if __name__ == "__main__":
    main()
