"""Local read-only API. One connection per request, no cross-thread sharing."""

import json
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
DATABASE = ROOT / "outputs/baseline.db"
UI = ROOT / "frontend/dist"
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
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
def connect():
    try:
        db = sqlite3.connect(
            DATABASE.resolve().as_uri() + "?mode=ro", uri=True, timeout=2
        )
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


def report():
    with connect() as db:
        row = db.execute("SELECT summary,diagnostics FROM report LIMIT 1").fetchone()
        if row is None:
            raise HTTPException(503, "Incomplete run")
        return json.loads(row[0]), json.loads(row[1])


@app.get("/api/ready")
def ready() -> dict[str, bool]:
    report()
    return {"ready": True}


@app.get("/api/summary")
def summary() -> Summary:
    return Summary(**report()[0])


@app.get("/api/diagnostics")
def diagnostics() -> dict:
    return report()[1]


@app.get("/api/incidents")
def incidents(
    limit: Limit = 100,
    offset: Offset = 0,
    kind: Literal["all", "planned", "unplanned"] = "all",
) -> list[Incident]:
    with connect() as db:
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
def suspects(limit: Limit = 100, offset: Offset = 0) -> list[Suspect]:
    with connect() as db:
        return [
            Suspect(**row)
            for row in db.execute(
                "SELECT * FROM suspects ORDER BY baseline DESC,cell,start LIMIT ? OFFSET ?",
                (limit, offset),
            )
        ]


@app.get("/api/snapshot")
def snapshot(slot: Slot) -> list[Sector]:
    with connect() as db:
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
    start: Slot = 0,
    end: Annotated[int, Query(gt=0, le=SLOTS)] = SLOTS,
) -> list[Point]:
    bounds(start, end)
    with connect() as db:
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
    start: Slot = 0, end: Annotated[int, Query(gt=0, le=SLOTS)] = SLOTS
) -> list[Traffic]:
    bounds(start, end)
    with connect() as db:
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
