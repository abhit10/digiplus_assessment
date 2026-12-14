"""Independent SQL replay for the official change. Never opens the original feed."""

import csv
import json
import sqlite3
from contextlib import closing
from pathlib import Path


def verify(baseline, late, changed, min_down=3):
    with closing(
        sqlite3.connect(baseline.resolve().as_uri() + "?mode=ro", uri=True)
    ) as db:
        db.execute("PRAGMA temp_store=FILE")
        db.execute(
            "ATTACH DATABASE ? AS revised", (changed.resolve().as_uri() + "?mode=ro",)
        )
        db.execute(
            "CREATE TEMP TABLE extra(cell TEXT,t INTEGER,seq INTEGER,v INTEGER,a INTEGER)"
        )
        with late.open(encoding="utf-8-sig", newline="") as f:
            db.executemany(
                """INSERT INTO extra VALUES(?,(unixepoch(?)-unixepoch('2026-12-07'))/300,?,?,?)""",
                (
                    (
                        r["cell_id"],
                        r["ts"],
                        r["ingest_seq"],
                        r["dl_bytes_total"],
                        r["avail_sec"],
                    )
                    for r in csv.DictReader(f)
                ),
            )
        db.executescript("""
        CREATE TEMP TABLE expected AS
        WITH combined AS (
          SELECT cell,slot t,seq,total v,avail a,0 priority FROM main.readings
          UNION ALL SELECT *,rowid FROM extra
        ), ranked AS (
          SELECT *,row_number() OVER (PARTITION BY cell,t ORDER BY seq DESC,priority) AS rn
          FROM combined
        ), previous AS (
          SELECT *,lag(v) OVER (PARTITION BY cell ORDER BY t) AS prev FROM ranked WHERE rn=1
        )
        SELECT cell,t,seq,v,a,CASE WHEN prev IS NULL THEN 0 WHEN prev>v THEN v ELSE v-prev END AS bytes
        FROM previous;
        """)
        volume, count = db.execute(
            "SELECT sum(bytes),count(*) FROM expected"
        ).fetchone()
        events = db.execute(
            """
        WITH blocks AS (
          SELECT cell,t,t-row_number() OVER(PARTITION BY cell ORDER BY t) AS group_id
          FROM expected WHERE a=0
        ), spans AS (
          SELECT site,cell,min(t) AS first,max(t)+1 AS finish
          FROM blocks JOIN main.cells USING(cell) GROUP BY cell,group_id HAVING count(*)>=?
        ), edges AS (
          SELECT *,max(finish) OVER (PARTITION BY site ORDER BY first,cell
            ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS prior
          FROM spans
        ), grouped AS (
          SELECT *,sum(prior IS NULL OR prior<=first) OVER (PARTITION BY site ORDER BY first,cell) AS id
          FROM edges
        ), merged AS (
          SELECT site,min(first) AS lo,max(finish) AS hi FROM grouped GROUP BY site,id
        )
        SELECT site,lo,hi,EXISTS(SELECT 1 FROM main.windows w
            WHERE w.site=m.site AND w.start<=m.lo AND w.end>=m.hi) AS planned
        FROM merged m ORDER BY site,lo
        """,
            (min_down,),
        ).fetchall()
        answers = {"A6": f"{volume / 1e9:.2f}", "A7": sum(not e[3] for e in events)}
        actual = db.execute(
            "SELECT site,start,end,ticket IS NOT NULL FROM revised.incidents ORDER BY site,start"
        ).fetchall()
        matches = db.execute("""
          SELECT count(*) FROM expected e JOIN revised.readings r
          ON r.cell=e.cell AND r.slot=e.t AND r.seq=e.seq AND r.total=e.v
          AND r.avail=e.a AND r.volume=e.bytes
        """).fetchone()[0]
        if (
            events != actual
            or matches != count
            or count
            != db.execute("SELECT count(*) FROM revised.readings").fetchone()[0]
            or answers != json.loads(changed.with_suffix(".answers.json").read_text())
        ):
            raise ValueError("Independent verification failed")
        print(answers, volume, "bytes", count, "readings", len(events), "incidents")
        return answers


if __name__ == "__main__":
    verify(
        Path("outputs/baseline.db"),
        Path("data/kpi_late.csv"),
        Path("outputs/change.db"),
    )
