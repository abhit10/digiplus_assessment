"""Publish a corrected snapshot without opening the original KPI feed."""

import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing
from itertools import batched
from pathlib import Path
from tempfile import NamedTemporaryFile

from .analysis import Thresholds, rebuild
from .ingest import UPSERT, parse, rows


def apply_rows(db, directory, offset, batch=256):
    """Apply strictly newer versions under the caller's transaction."""
    if not 1 <= batch <= 10000:
        raise ValueError("Invalid batch size")
    vendors = dict(db.execute("SELECT cell,vendor FROM cells"))
    sites = dict(db.execute("SELECT cell,site FROM cells"))
    counts = dict(processed=0, inserted=0, replaced=0, ignored=0, rejected=0)
    affected = set()
    errors = Counter()
    for chunk in batched(rows(directory, "kpi_late"), batch):
        _, valid, invalid = parse(chunk, vendors)
        counts["processed"] += len(chunk)
        counts["rejected"] += invalid.total()
        errors.update(invalid)
        for cell, slot, seq, pos, *fields in valid:
            old = db.execute(
                "SELECT seq FROM readings WHERE cell=? AND slot=?", (cell, slot)
            ).fetchone()
            if old is not None and seq <= old[0]:
                counts["ignored"] += 1
                continue
            db.execute(UPSERT, (cell, slot, seq, offset + pos, *fields))
            counts["inserted" if old is None else "replaced"] += 1
            affected.add(cell)
    return dict(
        counts,
        errors=dict(errors),
        cells=sorted(affected),
        sites=sorted({sites[cell] for cell in affected}),
    )


def update(db, directory, min_down=3):
    db.row_factory = sqlite3.Row
    with db:
        db.execute("BEGIN IMMEDIATE")
        # Original databases have a tie trigger that also fires on derived-only
        # updates. Late ties are skipped explicitly before any write.
        db.execute("DROP TRIGGER IF EXISTS ties")
        original, diagnostics = db.execute(
            "SELECT summary,diagnostics FROM report"
        ).fetchone()
        stats = json.loads(diagnostics)
        # Older baseline snapshots logged the derived updates after all genuine
        # conflicts. The ingestion report was finalized before those updates.
        db.execute("DELETE FROM conflicts WHERE rowid > ?", (stats["ties"],))
        late = apply_rows(db, directory, stats["raw"])
        if "late" in stats and not late["cells"] and stats["min_down"] == min_down:
            # A replay on an already updated connection leaves its report intact.
            summary = json.loads(original)
            return {"A6": summary["A2"], "A7": summary["A3"]}, stats
        stats["late"] = late
        stats["canonical"] += late["inserted"]
        stats["raw"] += late["processed"]
        stats["accepted"] += late["processed"] - late["rejected"]
        stats["rejected"] += late["rejected"]
        stats["duplicates"] += late["ignored"] + late["replaced"]
        stats["errors"] = dict(Counter(stats["errors"]) + Counter(late["errors"]))
        limits = Thresholds(**stats.get("sleep_limits", {}))
        summary = rebuild(db, stats, limits, min_down, set(late["cells"]))
        db.execute(
            "UPDATE report SET summary=?,diagnostics=?",
            (json.dumps(summary), json.dumps(stats)),
        )
    return {"A6": summary["A2"], "A7": summary["A3"]}, stats


def publish(baseline, target, directory, min_down=3):
    if baseline.resolve() == target.resolve() or target.suffix != ".db":
        raise ValueError("Choose a separate .db for the changed results")
    if target.exists():
        uri = target.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as prior:
            if not prior.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='report'"
            ).fetchone():
                raise ValueError("Refusing to overwrite an unrelated database")
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, suffix=".db", delete=False) as tmp:
        staging = Path(tmp.name)
    try:
        with closing(sqlite3.connect(staging)) as db:
            uri = baseline.resolve().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True)) as source:
                source.backup(db)
            answers, stats = update(db, directory, min_down)
        staging.replace(target)
    finally:
        staging.unlink(missing_ok=True)
    target.with_suffix(".answers.json").write_text(
        json.dumps(answers, indent=2) + "\n", encoding="utf8"
    )
    return answers, stats


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--min-down", type=int, default=3)
    args = parser.parse_args()
    answers, stats = publish(
        Path("outputs/baseline.db"),
        Path("outputs/change.db"),
        Path("data"),
        args.min_down,
    )
    print(json.dumps(answers))
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
