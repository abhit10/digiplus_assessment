"""Independent disk-backed SQL cross-check for the supplied baseline feed."""

import csv
import json
import sqlite3
from contextlib import closing
from pathlib import Path


def verify(db, source):
    db.execute("PRAGMA temp_store=FILE")
    db.execute(
        "CREATE TEMP TABLE feed(seq INTEGER, stamp TEXT, cell TEXT, total INTEGER, raw REAL, avail INTEGER)"
    )
    with source.open(newline="", encoding="utf-8-sig") as f:
        db.executemany(
            "INSERT INTO feed VALUES(?,?,?,?,?,?)",
            (
                (
                    r["ingest_seq"],
                    r["ts"],
                    r["cell_id"],
                    r["dl_bytes_total"],
                    r["prb_util"] or None,
                    r["avail_sec"],
                )
                for r in csv.DictReader(f)
            ),
        )
    db.executescript("""
    CREATE TEMP TABLE clean AS
    WITH ranked AS (
      SELECT *, (unixepoch(stamp)-unixepoch('2026-12-07'))/300 AS t,
        row_number() OVER (PARTITION BY cell,unixepoch(stamp) ORDER BY seq DESC,rowid DESC) AS n
      FROM feed
    )
    SELECT *,lag(total) OVER w AS previous,lag(t) OVER w AS last_t
    FROM ranked JOIN cells USING(cell) WHERE n=1
    WINDOW w AS (PARTITION BY cell ORDER BY t);
    CREATE UNIQUE INDEX temp.by_cell ON clean(cell,t);
    """)
    count, volume, mean, wrong = db.execute(
        """
        SELECT count(*),sum(CASE WHEN previous IS NULL THEN 0 WHEN total<previous
           THEN total ELSE total-previous END),
           avg(raw*CASE vendor WHEN 'CHARLIE' THEN 100 ELSE 1 END),
           avg(raw*CASE vendor WHEN 'BRAVO' THEN 100 ELSE 1 END) FROM clean"""
    ).fetchone()
    incidents = db.execute("""
        WITH down AS (
          SELECT *,t-row_number() OVER(PARTITION BY cell ORDER BY t) AS block
          FROM clean WHERE avail=0
        ), runs AS (
          SELECT site,cell,min(t) a,max(t)+1 b FROM down GROUP BY cell,block HAVING count(*)>=2
        ), edges AS (
          SELECT *,max(b) OVER(PARTITION BY site ORDER BY a,cell ROWS BETWEEN
            UNBOUNDED PRECEDING AND 1 PRECEDING) AS extent FROM runs
        ), islands AS (
          SELECT *,sum(extent IS NULL OR a>=extent) OVER(PARTITION BY site ORDER BY a,cell) AS id
          FROM edges
        ), merged AS (
          SELECT site,min(a) AS first,max(b) AS finish FROM islands GROUP BY site,id
        )
        SELECT count(*) FROM merged m WHERE NOT EXISTS (
          SELECT 1 FROM windows w WHERE w.site=m.site AND w.start<=m.first AND m.finish<=w.end)
    """).fetchone()[0]
    ids = db.execute("""
        WITH usable AS (
          SELECT * FROM clean c WHERE t=last_t+1 AND total>=previous AND avail=300
          AND t<coalesce(retired,576) AND NOT EXISTS
          (SELECT 1 FROM windows w WHERE w.site=c.site AND w.start<c.t+1 AND w.end>c.t)
        ), zeros AS (
          SELECT cell,t,t-row_number() OVER(PARTITION BY cell ORDER BY t) AS block
          FROM usable WHERE t>=288 AND total=previous
        )
        SELECT DISTINCT z.cell FROM zeros z LEFT JOIN usable u ON u.cell=z.cell AND u.t=z.t-288
        GROUP BY z.cell,z.block HAVING count(*)>=6 AND count(u.t)>=0.9*count(*)
          AND sum(u.total-u.previous)>=1000000000 AND sum(u.total>u.previous)>=0.8*count(u.t)
        ORDER BY z.cell
    """)
    answer = dict(
        A1=count,
        A2=f"{volume/1e9:.2f}",
        A3=incidents,
        A4=f"{mean:.2f}" if mean is not None else None,
        A5=",".join(r[0] for r in ids),
    )
    print("Independent SQL", answer, "bytes", volume, "dictionary PRB", wrong)
    profile = db.execute("""
        SELECT vendor,count(raw),min(raw),max(raw),sum(raw>1),sum(raw IS NULL)
        FROM clean GROUP BY vendor""")
    for vendor, n, low, high, above, nulls in profile:
        median = db.execute(
            """SELECT avg(raw) FROM (SELECT raw FROM clean WHERE vendor=?
            AND raw IS NOT NULL ORDER BY raw LIMIT ? OFFSET ?)""",
            (vendor, 2 - n % 2, max(0, (n - 1) // 2)),
        ).fetchone()[0]
        print(
            vendor,
            dict(
                non_null=n,
                minimum=low,
                median=median,
                maximum=high,
                above_one=above,
                nulls=nulls,
            ),
        )
    summary, stats = db.execute("SELECT summary,diagnostics FROM report").fetchone()
    if json.loads(summary) != answer or json.loads(stats)["bytes"] != volume:
        raise ValueError("Cross-check failed")
    return answer


if __name__ == "__main__":
    with closing(
        sqlite3.connect("file:outputs/baseline.db?mode=ro", uri=True)
    ) as connection:
        verify(connection, Path("data/kpi_5min.csv"))
