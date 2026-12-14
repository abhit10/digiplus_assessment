# Explaining CellWatch

## Walkthrough

1. Start with an incident on **Overview**. Expand it and explain why a single zero or a missing sample cannot create a qualifying incident. Click a run to show its sector at the start time.
2. Use **Sector map** to separate a reporting gap, a planned outage and a retired sector. A partial interval still counts as up. Raw seconds remain visible.
3. Open **Sleeping cells**. Compare the two lines and read off baseline bytes, coverage and current calls. A suspect is evidence for investigation, not a diagnosis.
4. Show **Pipeline** and the measured benchmark. Explain why a single writer simplifies duplicate corrections and limits throughput.

## Code map

| File | What to explain |
| --- | --- |
| `cellwatch/__main__.py` | CLI bounds, temporary database, final replacement, separate answer files |
| `cellwatch/ingest.py` | Batch queue, spawned parsers, vendor conversion, conditional upsert and tie trigger |
| `cellwatch/analysis.py` | Previous observed counter, consecutive runs, site sweep, window containment and sleeping criteria |
| `cellwatch/change.py` | Read-only backup, strict sequence comparisons, changed cells and transaction scope |
| `cellwatch/verify_change.py` | Independent SQL ranking of the database plus late delivery |
| `frontend/src/Comparison.tsx` | Version selector, before/after metrics and affected inventory |
| `cellwatch/verify.py` | Independent CSV replay using SQL window functions and vendor profiles |
| `cellwatch/benchmark.py` | Monotonic wall time, observed process counts, ordered result hash |
| `cellwatch/sensitivity.py` | Run alternative thresholds on the same canonical rows |
| `cellwatch/api.py` | Read-only queries, parameter validation, security headers and mounted assets |
| `frontend/src/data.ts` | Shared data types, cancellable fetches, UTC formatting |
| `frontend/src/main.tsx` | Navigation, overview metrics and execution diagnostics |
| `frontend/src/Incidents.tsx` | Event search, classification filters, pagination and contributing intervals |
| `frontend/src/Topology.tsx` | Time slider, inventory grouping, filters and cell inspector |
| `frontend/src/Sleep.tsx`, `Chart.tsx` | Baseline alignment, interrupted SVG lines and hover details |
| `tests/`, `frontend/smoke.mjs` | Synthetic inputs, edge cases, API behavior and production DOM test |

## Questions worth rehearsing

**Why not compute traffic as rows arrive?** A higher sequence can replace an earlier counter. Both its own delta and the next observed delta may change. Sorting final winners on disk resolves both. An endless feed would need a progress watermark, a lateness policy, correction handling and persisted per-cell state.

**Why zero on the first sample?** The prior counter is unknown. For counters 1000, 1500, 200, 350 the deltas are 0, 500, 200, 150. A decrease signals a restart. Total traffic is 850 bytes.

**Why does the merge use a strict inequality?** With exclusive end times, a new start equal to the previous end has no shared interval. Extend the farthest end, even when one run sits inside another. Classify only after the whole site event has been assembled.

**Why can four workers lose?** Parsing overlaps with writes. The measured parent wait time is small while SQLite work dominates. A larger batch can reduce transaction overhead at the cost of memory and latency. Measure before claiming an improvement.

**How would you handle a live change?** Preserve the baseline and translate the exact request into a failing boundary test. Edit the smallest affected rule, such as `deltas`, `planned` or the run length condition in `rebuild`. Run the full test suite and write to a distinct experiment database with `--db outputs/experiment.db`. Explain any changed totals. Update the independent calculation only when its assumptions need to change.

**How would you change the sleeping threshold?** Use `--min-slots`, `--baseline-gb` or `--coverage` with a separate output database. Check for quiet sectors, missing baseline intervals and work windows. The SQL verifier describes the default baseline rules.

**What changed for A6 and A7?** Start with the original canonical database and apply `python -m cellwatch.change --min-down 3`. Counter deltas depend on previous readings within a cell, so only 29 histories need repair. The 15-minute incident threshold applies to the entire network. Every sector must therefore be checked even if it received no buffered rows. `python -m cellwatch.verify_change` checks both answers without opening the original feed.
