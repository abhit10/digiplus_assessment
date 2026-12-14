"""Build disposable, synthetic reports using the real ingestion pipelines."""

import csv
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from .__main__ import run
from .change import publish
from .ingest import HEADERS, START, SLOTS

STORE = Path(__file__).resolve().parents[1] / "outputs/demo"
CELLS = [f"SIM{i:02}-{j}" for i in range(1, 13) for j in range(1, 4)]


def write(folder, name, rows):
    with (folder / f"{name}.csv").open("w", newline="", encoding="utf8") as f:
        writer = csv.writer(f)
        writer.writerow(HEADERS[name].split(","))
        writer.writerows(rows)


def readings(late):
    outages = {0: (12, 16), 3: (85, 90), 4: (88, 93), 6: (160, 162),
               10: (350, 357), 14: (480, 484)}
    for n, cell in enumerate(CELLS):
        total = 0
        start, end = outages.get(n, (0, 0))
        for slot in range(SLOTS):
            down = start <= slot < end
            quiet = n in (2, 8, 19) and 390 + n <= slot < 411 + n
            load = 20 + (slot // 12 + n * 3) % 55
            if not (down or quiet):
                total += load * 5_000_000
            stamp = (START + timedelta(minutes=5 * slot)).isoformat()
            row = [1, stamp, cell, total, load, 10, 0, 4, 300]
            if down or quiet:
                row[4:] = [0, 0, 0, 0, 0 if down else 300]
            if n == 1 and slot == 51:
                late.append(row)
                continue
            if n == 5 and slot == SLOTS - 1:
                late.append([2, stamp, cell, total + 100_000_000, *row[4:]])
            yield row


def main():
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        write(folder, "cells", (
            [cell, cell.split("-")[0], f"CL-{i // 9 + 1}", "ALPHA", 1800, "active", ""]
            for i, cell in enumerate(CELLS)
        ))
        write(folder, "maintenance", [
            ["SIM-T1", "SIM01", "Power", "2026-12-07 06:30", "2026-12-07 06:55"]
        ])
        late = []
        write(folder, "kpi_5min", readings(late))
        write(folder, "kpi_late", late)
        base = STORE / "baseline.db"
        run(folder, base, workers=1, batch=1000)
        publish(base, STORE / "change.db", folder)


if __name__ == "__main__":
    main()
