DGP1.eyJ2IjoxLCJyIjoiMjMxMDU2IiwibiI6IkFiaGl0IEt1bmthbGthciIsInMiOjE3OTcyMjY5NDUwODEsImEiOnsiYTEiOiIyNzMyMjEiLCJhMiI6IjY1MTUxLjc2IiwiYTMiOiIxOSIsImE0IjoiNDIuMTEiLCJhNSI6Ik1IMTI1NS0xLE1IMjUzOC0yLE1IMjYyMi0zLE1INTU4NC0zLE1INTk4My0yIiwiYTYiOiI2NTE1My45OCIsImE3IjoiMTcifSwidCI6eyJhMSI6WzE3ODU4MzYsMTc4NTgzNl0sImEyIjpbMTgyMTU5NSwxODIxNTk1XSwiYTMiOlszNTk4NTE1LDM1OTg1MTVdLCJhNCI6WzM2MDM5MjAsMzYwMzkyMF0sImE1IjpbMzYxNjEwMywzNjE2MTAzXSwiYTYiOls2MTUxNjY1LDYxNTE2NjVdLCJhNyI6WzYxNTg5NTQsNjE1ODk1NF19LCJjciI6NDM0NTIwMywiZyI6NjE2NjA3NH0.17xglch

# CellWatch

CellWatch replays a 48-hour mobile network feed, measures downlink traffic and identifies service interruptions. The React console is a local, read-only handover tool. All times shown are UTC.

## Run on Windows

Use Python 3.14 and Node 22.20 or later in the 22.x line. The Python code uses `itertools.batched` (Python 3.12+). Run commands from the repository root in PowerShell. Install dependencies from trusted registries. The feed is private and must be supplied separately.

Place the four unchanged files `cells.csv`, `maintenance.csv`, `kpi_5min.csv` and `kpi_late.csv` directly inside `data/`. These commands start from scratch. If the baseline already exists, skip directly to [the incremental update](#apply-to-an-existing-baseline). The expected count is the raw input size including duplicates.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m cellwatch --data data --workers 4 --batch 2000 --expected-rows 278572
.\.venv\Scripts\python.exe -m cellwatch.change --min-down 3
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
.\.venv\Scripts\python.exe -m uvicorn cellwatch.api:app --host 127.0.0.1 --port 8000
```

Open [CellWatch](http://127.0.0.1:8000/). Stop with Ctrl+C. The service mounts the production UI on startup, so restart it after the first build. The Python pipeline uses only the standard library. It prints A1 as soon as the feed is validated, then emits the remaining baseline answers to `answers.json` and publishes `outputs/baseline.db`. The web server never accepts a filename from a client.

On macOS or Linux use `python3 -m venv .venv`, then `.venv/bin/python` and `npm` in place of the Windows executables. For frontend development run `npm --prefix frontend run dev` alongside the API. Vite forwards `/api` to port 8000. No API keys, login or hosted services are needed.

For a different local run use `python -m cellwatch --data data --db outputs/experiment.db --workers 1`. This writes `outputs/experiment.answers.json` alongside the experiment database. The dashboard only reads the two published databases. Supply a matching `--expected-rows` if the raw count is known. Without this flag a well-formed file ending early cannot be distinguished from missing telemetry.

## Assessment results

| Question | Result |
| --- | --- |
| A1 · Clean readings | 273221 |
| A2 · Downlink, decimal GB | 65151.76 |
| A3 · Unplanned merged site incidents | 19 |
| A4 · Mean PRB, percent | 42.11 |
| A5 · Sleeping-cell suspects | MH1255-1,MH2538-2,MH2622-3,MH5584-3,MH5983-2 |
| A6 · Traffic after change | 65153.98 |
| A7 · Incidents after change | 17 |

The results above are a record of the run. No answers or candidate IDs are inputs to the pipeline. `python -m cellwatch.verify` independently rereads the KPI CSV into temporary disk-backed SQLite storage. It uses SQL ranking, lag, contiguous groups and a running maximum to check all five outputs and the exact byte total. It reuses the imported inventory and UTC maintenance windows. Separate tests cover timestamp conversion.

## Official change request

A collector buffered readings for more than two hours and later delivered `kpi_late.csv`. Apply the highest-sequence rule to fill gaps and correct existing readings. Change the minimum incident from two consecutive down intervals to three. Both changes apply to A6 and A7.

### Apply to an existing baseline

Place `kpi_late.csv` inside `data/`. With the baseline database already present, these are the only pipeline commands needed in PowerShell.

```powershell
.\.venv\Scripts\python.exe -m cellwatch.change --min-down 3
.\.venv\Scripts\python.exe -m cellwatch.verify_change
```

The first command publishes `outputs/change.db` and `outputs/change.answers.json`. The second checks the result independently. Neither command opens `kpi_5min.csv`. Leave `outputs/baseline.db` and `answers.json` in place. If the application was already running with the previous code, rebuild the frontend and restart Uvicorn. A data-only update needs a page refresh.

| Measure | Baseline | Updated | Change |
| --- | ---: | ---: | ---: |
| Canonical readings | 273221 | 273290 | +69 |
| Unexplained missing intervals | 2002 | 1933 | −69 |
| Downlink bytes | 65151755709549 | 65153975195921 | +2219486372 |
| Downlink GB | 65151.76 | 65153.98 | +2.22 |
| Minimum consecutive down readings | 2 | 3 | +1 |
| Minimum outage minutes | 10 | 15 | +5 |
| Merged incidents | 24 | 22 | −2 |
| Planned | 5 | 5 | 0 |
| Unplanned | 19 | 17 | −2 |

Of **92 late rows**, 69 filled gaps, 23 replaced older versions, 0 were ignored and 0 were rejected. The 29 affected cells belong to 15 sites. Expand **Affected inventory** on Overview or Pipeline for their identifiers. The five sleeping-cell suspects stayed the same. Three short site incidents at MH4203, MH5532 and MH7792 dropped out. The additional qualifying incident at MH5997 spans 03:35–04:10 UTC on 8 December.

### Incremental design and verification

1. The updater opens the baseline read-only and uses SQLite backup to seed a temporary database. The disk snapshot isolates the update and preserves A1–A5. This is a full database copy with incremental row changes. It requires enough disk for a staging copy alongside the two published versions.
2. The existing CSV reader, validator and vendor normalization process the late file in batches of at most 256 rows. There is no event-age cutoff. A lookup by cell and slot distinguishes insertions from replacements. Only a strictly higher sequence may replace a winner. Lower and equal sequences are ignored. Invalid data rows are counted by reason. Structural failures abort publication.
3. In a single transaction the updater recalculates every observed delta, reset and gap for each affected cell in time order, including the new first observation and all successors. Other cells retain their existing deltas. Integer byte totals are summed across the whole updated inventory. The final conversion uses 1 GB = 1,000,000,000 bytes.
4. All cells are rescanned for outage runs using the configured threshold. Gaps and nonzero availability break runs. Strict same-site overlap, transitive merging, and full containment in one UTC maintenance window are unchanged. The sleep detector also runs against the updated histories. The default threshold is two in the original CLI and three in the change CLI. Both accept `--min-down`.
5. The committed copy replaces the published change database atomically. Repeating the command starts from the same immutable baseline and reproduces the same winners, totals and first-pass counts. The CLI handles one complete late delivery. A different delivery supplied alone starts a new comparison against the baseline.
6. The SQL verifier independently unions the baseline readings with the buffered CSV, ranks competing versions and recomputes all deltas with `lag`. It compares all 273290 winners on the result-bearing fields and checks the exact bounds, sites and planned flags of all 22 merged incidents. The verified figures appear above. Reapplying the real late file produced an identical answer file and ordered content hash. An access guard on the replay would have failed on any attempt to open the original KPI CSV.

The console selects **Updated** when both versions exist. Switch to **Baseline** to inspect the original results. The API accepts only `version=baseline` or `version=updated` and defaults to baseline. The comparison endpoint returns both sets of totals. The selected version controls all event lists, traffic charts, map snapshots, sector details and sleeping evidence. Execution timings on Pipeline refer to the original ingestion.

## Baseline analysis

### What changed after checking the dictionary

BRAVO sends a percentage and CHARLIE sends a ratio. These are raw values from the winning records, grouped by inventory vendor. Run the verifier to reproduce the profile.

| Vendor | Non-null | Min | Median | Max | Above 1 | Null |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ALPHA | 122561 | 0 | 49.18 | 99.5 | 122399 | 617 |
| BRAVO | 106986 | 0 | 49.26 | 99.5 | 106771 | 514 |
| CHARLIE | 42318 | 0 | 0.494 | 0.995 | 0 | 225 |

The documented scaling would give a physically impossible network mean of 1676.99%. Scaling only CHARLIE by 100 aligns all three distributions. Raw and normalized PRB are both stored. The mean weights every one of the 271865 non-null samples equally, including zeros. A reading below 1 from a percentage vendor remains unchanged.

### Feed reconciliation and incidents

- The interval is 7 December 2026 00:00 through 9 December 00:00, excluding the ending instant. There are 576 slots, 480 cells across 160 sites in 8 clusters and 9 approved windows. Five sectors retire during the feed.
- All 278572 input records passed validation. Removing 5351 duplicates left 273221 records, with no equal-sequence ties. Of 276480 possible slots, 1257 were expected silence after retirement and 2002 were unexpected absences. There were no readings after retirement.
- Per-cell traffic totals 65151755709549 bytes. The first observed counter contributes zero. A decrease contributes the new reading, with 78 resets. Across gaps, the previous observation is used and all bytes are assigned to the new observation. The 1923 gap-spanning deltas are flagged because their precise timing is unknown. A gap can hide a reset.
- Only zero availability counts as down. A missing or partially available slot breaks a run. At least two consecutive down slots qualify. End times are exclusive. Sweep the 41 runs by site and start time, extending the current end for strict overlaps. Touching runs stay separate. This produces 24 merged incidents.
- Naive maintenance timestamps are IST (UTC+05:30). Explicit offsets are respected. A single approved window must contain the entire merged incident on that site, allowing equal endpoints. Five incidents qualify. Partial coverage and unions of windows do not qualify.

### Sleeping-cell evidence

The signal is a complete loss of traffic during normally active periods. Day 2 must have at least six consecutive fully available five-minute readings with exactly zero derived bytes. The same time on day 1 must have at least 90% usable observations, at least 1 decimal GB combined and positive traffic in at least 80% of usable slots. Both days exclude resets, gaps, first readings, retirement and approved work. No interpolation is used. A strict zero threshold limits false positives from merely light demand.

| Cell | 8 Dec UTC | Minutes | Usable baseline | Day 1 GB | Day 2 GB | Mean day 2 PRB |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| MH1255-1 | 06:50–09:10 | 140 | 28/28 | 8.04 | 0 | 1.96% |
| MH2538-2 | 05:50–09:10 | 200 | 39/40 | 15.68 | 0 | 1.82% |
| MH2622-3 | 05:05–07:55 | 170 | 34/34 | 14.70 | 0 | 2.08% |
| MH5584-3 | 08:40–13:20 | 280 | 56/56 | 14.93 | 0 | 1.95% |
| MH5983-2 | 05:10–09:30 | 260 | 51/52 | 27.81 | 0 | 2.16% |

Every detected slot reports 300 seconds available, zero connected users and zero call attempts. MH1255-1 has a missing 06:40 sample. Its 06:45 delta spans that gap, so the confirmed run starts at 06:50. Baseline volumes exclude uncertain deltas, which can reduce them relative to a simple sum over the clock range.

Run `python -m cellwatch.sensitivity` to check alternatives. The same five IDs survive 15- and 60-minute cutoffs and a 2 GB minimum, changing one parameter at a time. Requiring 100% coverage removes two otherwise strong signals for one unusable baseline slot each. The defaults balance short idle periods, naturally quiet sectors and sparse reporting. A single prior day cannot establish a recurring demand pattern. Small nonzero leakage and resets inside a true outage may mask sleeping cells. Confirm with operators before dispatch.

## Architecture and memory

1. The parent reads CSV records in arrival order and submits at most twice the worker count in batches. Each spawned worker validates the schema values, resolves timestamps, checks inventory membership and normalizes vendor units. The parent drains futures in arrival order and commits each batch through a single SQLite writer. No worker inherits a connection.
2. The primary key is cell and slot. The greatest ingest sequence wins, with later file position breaking ties. A trigger records ties against the current winner and whether the payload differs. The finite replay keeps all valid arrivals on disk until EOF. This tolerates the two-hour lateness bound without provisional counter errors or early eviction.
3. Indexed chronological reads materialize at most one cell's history (576 slots) at a time. Memory scales with the inventory, bounded in-flight batches and a site's runs and windows. Disk scales with canonical rows. The CLI uses an 8 MiB SQLite cache target and builds in a fresh database before replacing the last successful run. Blank fields outside nullable columns, unknown IDs, impossible PRB values and invalid times fail validation. Records are limited to one physical CSV line of at most 1024 characters.
4. FastAPI serves indexed snapshots, cell history, summary, diagnostics, aggregate traffic and filtered event lists. Each request opens SQLite read-only. Input parameters are constrained and SQL values bound. The React app cancels stale requests. The sector layout groups real identifiers by cluster and site because the inventory contains no coordinates.

## Using the console

- **Overview** shows 48-hour totals. The lower red bars count all sectors reporting zero availability in each slot, including isolated down readings. Click an interval to inspect it, or focus the graph and use the arrow keys and Enter. Filter incidents by classification or search by site, sector or ticket. Expand a row for the contributing down runs and window evidence.
- **Sector map** covers all 576 slots. Move the slider or use the five-minute controls. Filter by cluster, vendor, band or state. Click a sector to inspect its reported availability, PRB, users, calls and history. Planned means a qualifying down run inside a planned incident. A single down slot still shows as down.
- **Sleeping cells** compares the same sector across the two dates. The shaded region is the detected run. Gaps and resets break the lines.
- **Pipeline** shows reconciliation and execution details for the published run.

## Measured throughput

Tests ran on an Intel Core i7-13620H with 16 logical CPUs and 16 GB RAM running Windows 11 build 26300 and CPython 3.14.0. Each pair used the same 278572 raw records, batch size 2000 and fresh databases on the same disk. Each run used actual child processes, including the one-worker case. The benchmark checks the number of contributing process IDs.

| Workers | Ingest s | Raw rows/s | Writer s | Waiting for workers s | End-to-end s | End-to-end rows/s |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 5.3047 | 52514 | 4.3809 | 0.2269 | 7.9558 | 35015 |
| 4 | 7.2412 | 38470 | 5.7907 | 0.2529 | 11.4755 | 24275 |

Values are column medians of three consecutive paired runs of the baseline code before the late delivery. Ingestion rates for the three pairs were 52514/52627, 60312/26747 and 42647/38470 rows/s. An earlier set of three pairs before simplifying the run detector had medians of 55844 and 47556 rows/s respectively. The monotonic timer includes setup, CSV reads, worker startup, validation, process communication and committed upserts. The end-to-end timer also includes analysis, indices, report persistence and publication. Hashing and UI startup are excluded.

Four workers achieved **0.73× ingestion speed** and **0.69× end-to-end speed**. The parent spent about four fifths of ingestion time writing and committing SQLite batches. It spent little time waiting for completed futures. Adding parsers cannot parallelize those writes, and process startup, serialization and disk variability matter at this scale. The tests run one worker first and do not control the OS disk cache.

Separate 100 ms polling runs measured peak summed working sets of about 66.4 MiB (one worker) and 142.6 MiB (four). These include interpreter processes and can double-count shared pages or miss short peaks. The queue bound limits in-flight work.

The deterministic SHA-256 over ordered inventory, windows, readings, conflicts, runs, incidents, suspects and answers matched across both series of paired runs.

```text
2f6b74411ced02bc9ede0a1ac371815eb0e63bd5b7d16b8138810a5adf2dd5c5
```

These timings and the hash describe the original baseline run. The change also narrowed the duplicate audit trigger to sequence updates. The old trigger logged derived-field updates as extra conflict records after the ingestion report had already counted ties. The updater removes those extra entries only on the copy. New baseline builds therefore have a different conflict-table hash, with no change to A1–A5. For parity, compare the two worker hashes from the same code version.

## Verification and troubleshooting

With the virtual environment active, run the following from the root. The first four commands work with synthetic test data and need no assessment CSVs. On Windows, use `npm.cmd` if the shell blocks npm's PowerShell shim.

```sh
python -m pytest -q
python -m flake8 --extend-ignore=E203,E501,W503 cellwatch tests
python -m pip check
npm --prefix frontend test
python -m cellwatch.verify
python -m cellwatch.sensitivity
python -m cellwatch.benchmark
```

The baseline verification and sensitivity commands need the baseline run. The full original CSV is only needed for baseline ingestion, the original verifier and benchmarks. The benchmark takes the original feed and writes only under `outputs/`. The React test builds the app with strict TypeScript, then exercises the compiled bundle in jsdom. The Python tests cover ingestion, failure recovery, incident and sleep logic, parity, API boundaries and security. All 40 Python cases passed, including 13 new regressions and two full-feed snapshot checks. The regressions cover missing slots, strict sequence precedence, first and successor corrections, resets, validation, idempotent replay, transaction rollback, global thresholds, splits, joins, transitive merging, maintenance boundaries and version isolation. The React smoke test also passed. After publishing both versions, run the full suite in PowerShell with `$env:CELLWATCH_FULL_TEST="1"` followed by `python -m pytest -q`. This checks all 576 API snapshots for each dataset against the traffic series and incident and sleeping classifications. A second DOM run using captured API responses also passed. Direct browser access to localhost timed out in the build environment. Visual review is outstanding.

- **503 on readiness** — verify `outputs/baseline.db` exists and that ingestion completed. A failed import keeps the last good database. Check the terminal before using earlier results.
- **404 on the home page** — build the frontend, then restart Uvicorn. Check [readiness](http://127.0.0.1:8000/api/ready).
- **Database replacement fails on Windows** — close tools holding the previous DB open and rerun. Avoid concurrent publishers.
- **Import errors** — use the virtual environment interpreter and check the CSV header order against `cellwatch/ingest.py`. Do not edit the source counters or fill missing samples.

## Security and scope

Keep the no-login console on loopback. It has a host allowlist, same-origin access, no upload or write endpoints, generic request errors, frame restrictions and a self-only content security policy. SQL uses bound values. React renders text through ordinary JSX. Only compiled frontend assets are mounted. Neither the private CSVs nor generated databases belong in Git.

The build environment could not resolve the npm and PyPI registry hosts. The build used cached packages. Dependency consistency, offline lockfile installation, Flake8, Ruff and API security tests were checked. Live vulnerability checks remain outstanding. Run these on a connected machine with the virtual environment active and review findings before upgrading dependencies.

```sh
python -m pip install pip-audit ruff
python -m pip_audit -r requirements-dev.txt
python -m ruff check cellwatch tests
npm --prefix frontend audit
```

The implementation targets this 480-cell, 48-hour feed. It deliberately leaves out continuous streaming beyond EOF, geographic mapping, automatic playback, authentication, cloud deployment and external alerting. The console requests up to 100 incidents and 100 suspect runs, enough for this feed. The API supports pagination for larger result sets. For code navigation and change points, see [the interview guide](docs/INTERVIEW_GUIDE.md).
