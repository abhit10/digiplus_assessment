"""Local read-only API. One connection per request, no cross-thread sharing."""

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Path as Route, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .ingest import SLOTS

ROOT = Path(__file__).resolve().parent.parent
DEMO = os.getenv("CELLWATCH_DEMO") == "1" or bool(os.getenv("RENDER"))
STORE = ROOT / ("outputs/demo" if DEMO else "outputs")
DATABASE = STORE / "baseline.db"
UPDATED = STORE / "change.db"
HOSTS = ["127.0.0.1", "localhost", "testserver"]
if DEMO and os.getenv("RENDER_EXTERNAL_HOSTNAME"):
    HOSTS.append(os.environ["RENDER_EXTERNAL_HOSTNAME"])
Version = Literal["baseline", "updated"]
UI = ROOT / "frontend/dist"
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=HOSTS
)


@app.middleware("http")
async def headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.update(
        {
            "Content-Security-Policy": "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "no-referrer",
            "Cache-Control": "no-store",
        }
    )
    return response


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail": "Invalid request parameters"}, status_code=422)


@contextmanager
def connect(version: Version = "baseline"):
    path = UPDATED if version == "updated" else DATABASE
    try:
        db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            yield db
        finally:
            db.close()
    except sqlite3.Error:
        raise HTTPException(
            503, "No complete run available. Run the pipeline first."
        ) from None


class Summary(BaseModel):
    A1: int
    A2: str
    A3: int
    A4: str | None
    A5: str


class Run(BaseModel):
    cell: str
    start: int
    end: int


class Incident(BaseModel):
    site: str
    start: int
    end: int
    ticket: str | None
    activity: str | None
    window_start: float | None
    window_end: float | None
    runs: list[Run]


class Suspect(Run):
    baseline: int
    observed: int
    coverage: float
    availability: int
    peak_rrc: int
    calls: int
    mean_prb: float | None


class Sector(BaseModel):
    cell: str
    site: str
    cluster: str
    vendor: str
    band: int
    retired: int | None
    avail: int | None
    volume: int | None
    prb: float | None
    rrc: int | None
    calls: int | None
    gap: int | None
    reset: int | None
    ticket: str | None
    state: Literal["Available", "Down", "Planned", "Sleeping", "Missing", "Retired"]


class Point(BaseModel):
    slot: int
    volume: int
    avail: int
    prb: float | None
    gap: int
    reset: int


class Traffic(BaseModel):
    slot: int
    volume: int
    down: int
    observed: int


Slot = Annotated[int, Query(ge=0, lt=SLOTS)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=300000)]


def report(version: Version = "baseline"):
    with connect(version) as db:
        row = db.execute("SELECT summary,diagnostics FROM report LIMIT 1").fetchone()
        if row is None:
            raise HTTPException(503, "Incomplete run")
        return json.loads(row[0]), json.loads(row[1])


@app.get("/healthz")
def health():
    report()
    if DEMO:
        report("updated")
    if not (UI / "index.html").is_file():
        raise HTTPException(503, "Dashboard unavailable")
    return {"ready": True}


@app.get("/api/ready")
def ready(version: Version = "baseline") -> dict[str, bool]:
    report(version)
    return {"ready": True}


@app.get("/api/summary")
def summary(version: Version = "baseline") -> Summary:
    return Summary(**report(version)[0])


@app.get("/api/diagnostics")
def diagnostics(version: Version = "baseline") -> dict:
    return report(version)[1]


class Totals(BaseModel):
    traffic: str
    unplanned: int
    threshold: int


class LateStats(BaseModel):
    processed: int
    inserted: int
    replaced: int
    ignored: int
    rejected: int
    cells: list[str]
    sites: list[str]


class Comparison(BaseModel):
    baseline: Totals
    updated: Totals | None = None
    late: LateStats | None = None


def totals(summary, stats):
    return Totals(
        traffic=summary["A2"],
        unplanned=summary["A3"],
        threshold=stats.get("min_down", 2),
    )


@app.get("/api/comparison")
def comparison() -> Comparison:
    baseline = totals(*report())
    if not UPDATED.is_file():
        return Comparison(baseline=baseline)
    summary, stats = report("updated")
    if "late" not in stats:
        return Comparison(baseline=baseline)
    return Comparison(
        baseline=baseline,
        updated=totals(summary, stats),
        late=LateStats(**stats["late"]),
    )


@app.get("/api/incidents")
def incidents(
    version: Version = "baseline",
    limit: Limit = 100,
    offset: Offset = 0,
    kind: Literal["all", "planned", "unplanned"] = "all",
) -> list[Incident]:
    with connect(version) as db:
        rows = db.execute(
            """
          SELECT i.*,w.activity,w.start AS window_start,w.end AS window_end
          FROM incidents i LEFT JOIN windows w USING(ticket)
          WHERE ?='all' OR (i.ticket IS NULL)=(?='unplanned')
          ORDER BY i.start DESC,i.site LIMIT ? OFFSET ?""",
            (kind, kind, limit, offset),
        )
        return [Incident(**dict(row, runs=json.loads(row["runs"]))) for row in rows]


@app.get("/api/suspects")
def suspects(
    limit: Limit = 100, offset: Offset = 0, version: Version = "baseline"
) -> list[Suspect]:
    with connect(version) as db:
        return [
            Suspect(**row)
            for row in db.execute(
                "SELECT * FROM suspects ORDER BY baseline DESC,cell,start LIMIT ? OFFSET ?",
                (limit, offset),
            )
        ]


@app.get("/api/snapshot")
def snapshot(slot: Slot, version: Version = "baseline") -> list[Sector]:
    with connect(version) as db:
        rows = db.execute(
            """
           SELECT c.*,r.avail,r.volume,r.prb,r.rrc,r.calls,r.gap,r.reset,
             (SELECT i.ticket FROM incidents i JOIN runs u ON u.site=i.site
              WHERE i.site=c.site AND i.start<=:s AND i.end>:s AND u.cell=c.cell
                AND u.start<=:s AND u.end>:s LIMIT 1) AS ticket,
             EXISTS(SELECT 1 FROM suspects s WHERE s.cell=c.cell AND s.start<=:s AND s.end>:s) AS asleep
           FROM cells c LEFT JOIN readings r ON c.cell=r.cell AND r.slot=:s
           ORDER BY c.cluster,c.site,c.cell LIMIT 480""",
            {"s": slot},
        )
        result = []
        for row in rows:
            if row["retired"] is not None and row["retired"] <= slot:
                state = "Retired"
            elif row["avail"] is None:
                state = "Missing"
            elif row["avail"] == 0:
                state = "Planned" if row["ticket"] else "Down"
            elif row["asleep"]:
                state = "Sleeping"
            else:
                state = "Available"
            result.append(Sector(**row, state=state))
        return result


def bounds(start, end):
    if start >= end:
        raise HTTPException(422, "End must follow start")


@app.get("/api/cells/{cell}")
def details(
    cell: Annotated[str, Route(pattern=r"^[A-Z0-9]{1,16}-[1-9][0-9]?$")],
    version: Version = "baseline",
    start: Slot = 0,
    end: Annotated[int, Query(gt=0, le=SLOTS)] = SLOTS,
) -> list[Point]:
    bounds(start, end)
    with connect(version) as db:
        if not db.execute("SELECT 1 FROM cells WHERE cell=?", (cell,)).fetchone():
            raise HTTPException(404, "Unknown cell")
        return [
            Point(**row)
            for row in db.execute(
                """
            SELECT slot,volume,avail,prb,gap,reset FROM readings
            WHERE cell=? AND slot>=? AND slot<? ORDER BY slot""",
                (cell, start, end),
            )
        ]


@app.get("/api/traffic")
def traffic(
    version: Version = "baseline",
    start: Slot = 0,
    end: Annotated[int, Query(gt=0, le=SLOTS)] = SLOTS,
) -> list[Traffic]:
    bounds(start, end)
    with connect(version) as db:
        return [
            Traffic(**row)
            for row in db.execute(
                """
            SELECT slot,sum(volume) AS volume,sum(avail=0) AS down,count(*) AS observed
            FROM readings WHERE slot>=? AND slot<? GROUP BY slot ORDER BY slot""",
                (start, end),
            )
        ]


if (UI / "index.html").is_file():
    app.mount("/", StaticFiles(directory=UI, html=True))
