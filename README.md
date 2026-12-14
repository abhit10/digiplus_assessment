DGP1.eyJ2IjoxLCJyIjoiMjMxMDU2IiwibiI6IkFiaGl0IEt1bmthbGthciIsInMiOjE3OTcyMjY5NDUwODEsImEiOnsiYTEiOiIyNzMyMjEiLCJhMiI6IjY1MTUxLjc2IiwiYTMiOiIxOSIsImE0IjoiNDIuMTEiLCJhNSI6Ik1IMTI1NS0xLE1IMjUzOC0yLE1IMjYyMi0zLE1INTU4NC0zLE1INTk4My0yIiwiYTYiOiI2NTE1My45OCIsImE3IjoiMTcifSwidCI6eyJhMSI6WzE3ODU4MzYsMTc4NTgzNl0sImEyIjpbMTgyMTU5NSwxODIxNTk1XSwiYTMiOlszNTk4NTE1LDM1OTg1MTVdLCJhNCI6WzM2MDM5MjAsMzYwMzkyMF0sImE1IjpbMzYxNjEwMywzNjE2MTAzXSwiYTYiOls2MTUxNjY1LDYxNTE2NjVdLCJhNyI6WzYxNTg5NTQsNjE1ODk1NF19LCJjciI6NDM0NTIwMywiZyI6NjE2NjA3NH0.17xglch

# CellWatch — Mobile Network Monitoring

**[Live demo](https://cellwatch-demo.onrender.com/)** · React · TypeScript · Python · FastAPI · SQLite

CellWatch processes a 48-hour mobile network feed covering 480 cells across 160 sites. It measures traffic, identifies service interruptions and detects sleeping cells through an interactive, read-only dashboard.

The public demo uses synthetic data to protect the private assessment dataset. The results below are from the actual assessment feed. The free Render instance may take a moment to wake up.

## Key features

- Bounded-memory CSV ingestion with genuine multiprocessing and highest-sequence deduplication.
- Traffic calculation with counter-reset handling, missing-interval tracking and vendor-specific PRB normalization.
- Site-level incident detection and planned/unplanned classification using UTC-normalized maintenance windows.
- Interactive sector map, traffic charts, incident explorer and sleeping-cell evidence.
- Baseline and updated views, with incremental late-data processing without rereading the original KPI CSV.

## Assessment results

| Question | Result |
| --- | --- |
| A1 — Clean readings | 273221 |
| A2 — Total traffic (GB) | 65151.76 |
| A3 — Unplanned incidents | 19 |
| A4 — Mean PRB (%) | 42.11 |
| A5 — Sleeping-cell suspects | MH1255-1, MH2538-2, MH2622-3, MH5584-3, MH5983-2 |
| A6 — Updated traffic (GB) | 65153.98 |
| A7 — Updated unplanned incidents | 17 |

All answers are computed from the input data, not hardcoded. Independent SQL verifiers check the baseline and updated results.

## Data dictionary correction

BRAVO reports PRB as a percentage, while CHARLIE reports a ratio, contrary to the dictionary. The observed maximum is 99.5 for ALPHA and BRAVO and 0.995 for CHARLIE. Only CHARLIE is multiplied by 100. Nulls are excluded and valid zeros retained, yielding a network mean of 42.11%.

## Architecture and detection

`CSV → bounded worker batches → SQLite canonical readings → analytics → FastAPI → React`

The parent process reads in arrival order, keeps at most twice the worker count in flight and writes through a single SQLite connection. Analytics read at most one cell history (576 slots) at a time. The highest ingest sequence wins; chronological counter differences handle resets and flag uncertain gap-spanning deltas.

Only zero availability counts as down. Missing intervals break outage runs. Overlapping qualifying runs are merged within each site; planned incidents must fit entirely inside one approved maintenance window. Maintenance times are converted from IST to UTC.

Sleeping-cell detection requires at least 30 minutes of full availability with zero traffic, at least 90% usable previous-day coverage, at least 1 GB of baseline traffic and positive traffic in at least 80% of usable baseline slots. Gaps, resets, first readings, retirement and approved work are excluded.

| Suspect | Silent duration | Comparable day 1 traffic | Day 2 traffic |
| --- | ---: | ---: | ---: |
| MH1255-1 | 140 min | 8.04 GB | 0 GB |
| MH2538-2 | 200 min | 15.68 GB | 0 GB |
| MH2622-3 | 170 min | 14.70 GB | 0 GB |
| MH5584-3 | 280 min | 14.93 GB | 0 GB |
| MH5983-2 | 260 min | 27.81 GB | 0 GB |

## Change request

The updater preserves the baseline database, creates an isolated SQLite copy, applies late readings using the highest-sequence rule and recalculates traffic for affected cells. Incidents are recomputed across all cells with the new three-interval (15-minute) threshold. The original KPI CSV is not reopened.

Of 92 late rows, 69 filled missing intervals and 23 replaced existing readings, affecting 29 cells across 15 sites. Reapplying the delivery produced identical results.

| Metric | Baseline | Updated |
| --- | ---: | ---: |
| Canonical readings | 273221 | 273290 |
| Traffic (GB) | 65151.76 | 65153.98 |
| Merged incidents | 24 | 22 |
| Planned incidents | 5 | 5 |
| Unplanned incidents | 19 | 17 |

## Performance benchmarks

Median of three paired runs on Intel Core i7-13620H, 16 GB RAM, Windows 11, Python 3.14. Each run used 278,572 raw records, batch size 2,000 and a fresh database.

| Workers | Ingestion time | Raw rows/s | End-to-end time | Peak working set* |
| --- | ---: | ---: | ---: | ---: |
| 1 | 5.30 s | 52,514 | 7.96 s | 66.4 MiB |
| 4 | 7.24 s | 38,470 | 11.48 s | 142.6 MiB |

Four workers were slower because SQLite writes dominated ingestion and multiprocessing added overhead. Both configurations produced identical result hashes. *Memory figures are approximate, from separate polling runs, and may double-count shared pages.

## Run locally

Prerequisites: Python 3.14, Node.js 22.20+ (22.x), and the private assessment CSVs supplied separately. Place `cells.csv`, `maintenance.csv`, `kpi_5min.csv` and `kpi_late.csv` in `data/`.

From the repository root in Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m cellwatch --data data --workers 4 --batch 2000 --expected-rows 278572
.\.venv\Scripts\python.exe -m cellwatch.change --min-down 3
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
.\.venv\Scripts\python.exe -m uvicorn cellwatch.api:app --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000/](http://127.0.0.1:8000/). On Linux/macOS, use `python3` to create the environment, `.venv/bin/python` and `npm` in place of the Windows executables.

For an existing baseline, run only `python -m cellwatch.change --min-down 3` with the virtual environment active to apply the late delivery.

## Testing and security

40 Python tests passed, including 13 late-feed regressions and two full-feed checks. React tests and the production build passed. Flake8, Ruff, dependency consistency and API security checks passed.

With the virtual environment active:

```sh
python -m pytest -q
npm --prefix frontend test
python -m cellwatch.verify
python -m cellwatch.verify_change
python -m cellwatch.benchmark
```

The last three commands require the relevant private inputs or databases. For full-feed tests, set `CELLWATCH_FULL_TEST=1` after generating both databases.

Security controls include read-only database access, parameterized SQL, validated API inputs, host restrictions, same-origin requests and a self-only content security policy. The public demo exposes only synthetic reports. Private inputs and generated databases are excluded from Git.

## Scope and limitations

The solution targets finite feed replay rather than continuous production streaming. The map is schematic because coordinates are unavailable. Sleeping-cell detection uses one baseline day and identifies suspects, not confirmed faults. Geographic mapping, automatic playback, authentication and external alerting were left out. Live dependency vulnerability audits were blocked by registry access; a visual browser check was outstanding in the recorded verification.
