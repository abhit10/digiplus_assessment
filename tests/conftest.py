import csv
from datetime import timedelta
import pytest

from cellwatch.ingest import START, HEADERS


def write(root, name, records):
    with (root / (name + ".csv")).open("w", encoding="utf8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(HEADERS[name].split(","))
        writer.writerows(records)


def kpi(seq, i, total, raw="", avail=300, cell="AA-1"):
    return [
        seq,
        (START + timedelta(minutes=i * 5)).isoformat(),
        cell,
        total,
        raw,
        0,
        0,
        0,
        avail,
    ]


@pytest.fixture
def feed(tmp_path):
    write(
        tmp_path,
        "cells",
        [
            ["AA-1", "AA", "CL-01", "ALPHA", 700, "active", ""],
            [
                "AA-2",
                "AA",
                "CL-01",
                "CHARLIE",
                1800,
                "decommissioned",
                "2026-12-07T00:20:00Z",
            ],
        ],
    )
    write(
        tmp_path,
        "maintenance",
        [["T-1", "AA", "Power", "2026-12-07 05:35", "2026-12-07 05:45"]],
    )
    write(
        tmp_path,
        "kpi_5min",
        [
            kpi(3, 2, 200, "", 0),
            kpi(1, 0, 1000, 0),
            kpi(9, 1, 1499, 50, 0),
            kpi(8, 1, 1, 70),
            kpi(9, 1, 1500, 50, 0),
            kpi(4, 3, 350, 100),
            kpi(7, 0, 800, cell="AA-2"),
            kpi(10, 2, 900, cell="AA-2"),
        ],
    )
    return tmp_path
