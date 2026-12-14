"""Compare detection thresholds against an existing baseline, one cell at a time."""

import sqlite3
from contextlib import closing

from .analysis import Thresholds, sleeping
from .ingest import SLOTS

VARIANTS = {
    "default": Thresholds(),
    "15 min": Thresholds(slots=3),
    "60 min": Thresholds(slots=12),
    "2 GB": Thresholds(baseline=2_000_000_000),
    "100% coverage": Thresholds(coverage=1.0),
}


def main():
    detected = {label: set() for label in VARIANTS}
    with closing(sqlite3.connect("file:outputs/baseline.db?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        for cell, site, end in db.execute("SELECT cell,site,retired FROM cells"):
            windows = db.execute(
                "SELECT * FROM windows WHERE site=?", (site,)
            ).fetchall()
            series = {
                r["slot"]: r
                for r in db.execute(
                    "SELECT * FROM readings WHERE cell=? ORDER BY slot", (cell,)
                )
            }
            for name, threshold in VARIANTS.items():
                if any(
                    sleeping(series, SLOTS if end is None else end, windows, threshold)
                ):
                    detected[name].add(cell)
    for name, cells in detected.items():
        print(name, len(cells), ",".join(sorted(cells)))


if __name__ == "__main__":
    main()
