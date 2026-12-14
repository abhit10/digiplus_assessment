import { createRoot } from "react-dom/client";
import { useCallback, useState } from "react";
import { Changes, VersionPicker } from "./Comparison";
import { Chart } from "./Chart";
import { Topology } from "./Topology";
import { Sleep } from "./Sleep";
import { Incidents } from "./Incidents";
import {
  Dataset,
  type Comparison,
  type Version,
  useData,
  fmt,
  duration,
  type Sample,
  type Summary,
  type Stats,
  type Incident,
  type Suspect,
} from "./data";
import "./style.css";

const views = ["Overview", "Sector map", "Sleeping cells", "Pipeline"];
const icons = [
  "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  "M3 5l6-2 6 2 6-2v16l-6 2-6-2-6 2z M9 3v16 M15 5v16",
  "M20 15A9 9 0 0 1 9 3a9 9 0 1 0 11 12Z",
  "M4 6h16v5H4z M4 14h16v5H4z M7 8h1 M7 16h1",
];
function Icon({ path }: { path: string }) {
  return (
    <svg
      width="17"
      height="17"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={path} />
    </svg>
  );
}

function App() {
  const { value, error } = useData<Comparison>("comparison");
  const [selection, select] = useState<Version>();
  if (error) {
    return <main className="wrap"><p role="alert">{error} <button onClick={() => location.reload()}>Retry</button></p></main>;
  }
  if (!value) return <main className="wrap"><p role="status">Loading datasets...</p></main>;
  const version = selection ?? (value.updated ? "updated" : "baseline");
  return (
    <Dataset.Provider value={version}>
      <Dashboard comparison={value} version={version} select={select} />
    </Dataset.Provider>
  );
}

function Dashboard({
  comparison, version, select,
}: {
  comparison: Comparison;
  version: Version;
  select: (v: Version) => void;
}) {
  const [page, change] = useState(0);
  const [focus, setFocus] = useState({ initialCell: "", initialSlot: 360 });
  const rememberFocus = useCallback((initialCell: string, initialSlot: number) => {
    setFocus({ initialCell, initialSlot });
  }, []);
  const [suspect, choose] = useState(0);
  function go(n: number) {
    change(n);
    window.scrollTo(0, 0);
  }
  function locate(cell: string, slot: number) {
    setFocus({ initialCell: cell, initialSlot: slot });
    go(1);
  }
  const summary = useData<Summary>("summary"),
    stats = useData<Stats>("diagnostics"),
    events = useData<Incident[]>("incidents"),
    suspects = useData<Suspect[]>("suspects"),
    series = useData<Sample[]>("traffic");
  const error = [summary, stats, events, suspects, series].find(
    (r) => r.error,
  )?.error;
  const a = summary.value,
    d = stats.value,
    list = suspects.value;
  const points = new Map(series.value?.map((p) => [p.slot, p.volume]));
  const values = Array.from({ length: 576 }, (_, i) => points.get(i) ?? null);
  const down = Array<number | null>(576).fill(null);
  series.value?.forEach((sample) => {
    down[sample.slot] = sample.down;
  });
  const ready = a && d && events.value && list && series.value;
  return (
    <>
      <header>
        <div className="wrap top">
          <div className="brand">
            <svg
              width="32"
              height="32"
              viewBox="0 0 32 32"
              fill="none"
              aria-hidden="true"
            >
              <rect width="32" height="32" rx="9" fill="#5ce0c1" />
              <path
                d="M5 17h5l4-10 5 18 3-8h5"
                stroke="#081820"
                strokeWidth="2.5"
                strokeLinejoin="round"
              />
            </svg>
            CellWatch
          </div>
          <nav>
            {views.map((v, i) => (
              <button
                key={v}
                aria-current={i === page ? "page" : undefined}
                onClick={() => {
                  if (i === 2) choose(0);
                  go(i);
                }}
              >
                <Icon path={icons[i]} />
                {v}
              </button>
            ))}
          </nav>
          <div className={error ? "status offline" : "status"}>
            {error ? "Offline" : ready ? "Analysis complete" : "Loading"}
          </div>
        </div>
      </header>
      <main className="wrap">
        <div className="heading">
          <div>
            <div className="eyebrow">{import.meta.env.VITE_DEMO === "1" ? "SYNTHETIC DEMO / SIMULATED DATA" : "NETWORK OPERATIONS"}</div>
            <h1>
              {
                [
                  "Network overview",
                  "Network topology",
                  "Sleeping-cell evidence",
                  "Pipeline diagnostics",
                ][page]
              }
            </h1>
          </div>
          <div className="view-options">
            <VersionPicker comparison={comparison} version={version}
              select={(next) => { choose(0); select(next); }} />
            <span className="period">
            <Icon path="M4 5h16v16H4z M8 3v5 M16 3v5 M4 11h16" />
            07 – 08 Dec 2026 <small>UTC</small>
            </span>
          </div>
        </div>
        {error ? (
          <section className="panel" role="alert">
            {error} <button onClick={() => location.reload()}>Retry</button>
          </section>
        ) : !a || !d || !events.value || !list || !series.value ? (
          <p role="status">Loading network readings…</p>
        ) : page === 1 ? (
          <Topology {...focus} onFocus={rememberFocus} />
        ) : page === 2 ? (
          <Sleep list={list} initial={suspect} locate={locate} />
        ) : page === 3 ? (
          <>
            <Changes comparison={comparison} />
            <Diagnostics stats={d} />
          </>
        ) : (
          <>
            <Changes comparison={comparison} />
            <div className="metrics">
              {[
                [
                  "Total downlink",
                  Number(a.A2).toLocaleString("en-US", {
                    minimumFractionDigits: 2,
                  }),
                  "GB",
                  fmt(a.A1) + " clean readings",
                ],
                [
                  "Mean PRB",
                  a.A4 ?? "—",
                  "%",
                  fmt(a.A1 - d.null_prb) + " samples",
                ],
                [
                  "Unplanned incidents",
                  a.A3,
                  "",
                  d.planned + " planned · " + d.incidents + " total",
                ],
                [
                  "Sleeping cells",
                  a.A5 ? a.A5.split(",").length : 0,
                  "",
                  "Across " + d.cells + " inventory cells",
                ],
              ].map(([k, v, u, n], i) => (
                <section className={"panel metric m" + i} key={k}>
                  <span>{k}</span>
                  <b>
                    {v} <small>{u}</small>
                  </b>
                  <small>{n}</small>
                </section>
              ))}
            </div>
            <section className="panel traffic">
              <div className="title">
                <div>
                  <h2>Network traffic</h2>
                  <small>
                    <em>Downlink volume</em> ·{" "}
                    <span className="red">Down sectors</span> · 5-minute
                    intervals
                  </small>
                </div>
                <button onClick={() => go(1)}>Open sector map ↗</button>
              </div>
              <Chart
                values={values}
                down={down}
                label="Network downlink in GB across 48 hours. Use arrow keys to select a time and Enter to inspect it."
                onSelect={(slot) => locate("", slot)}
              />
            </section>
            <div className="bottom">
              <Incidents events={events.value} locate={locate} />
              <section className="panel watch">
                <div className="title">
                  <h2>Sleeping cells</h2>
                  <button
                    className="link"
                    onClick={() => {
                      choose(0);
                      go(2);
                    }}
                  >
                    Evidence ↗
                  </button>
                </div>
                <p>Full availability with no downlink</p>
                {list.length === 0 && <p>No sleeping cells found.</p>}
                {list.map((s, i) => (
                  <button
                    key={s.cell + s.start}
                    className="suspect"
                    onClick={() => {
                      choose(i);
                      go(2);
                    }}
                  >
                    <span>
                      <b>{s.cell}</b>
                      <small>{duration(s)} silent</small>
                    </span>
                    <span>
                      {(s.baseline / 1e9).toFixed(2)} GB<small>Prior day</small>
                    </span>
                    <span>›</span>
                  </button>
                ))}
              </section>
            </div>
          </>
        )}
      </main>
    </>
  );
}

function Diagnostics({ stats: d }: { stats: Stats }) {
  const groups = [
    [
      "Ingestion",
      "raw",
      "accepted",
      "rejected",
      "duplicates",
      "canonical",
      "ties",
      "conflicting_ties",
    ],
    [
      "Coverage",
      "cells",
      "missing",
      "retired_silence",
      "after_retirement",
      "gaps",
      "resets",
      "null_prb",
    ],
    ["Analysis", "windows", "runs", "incidents", "planned", "bytes"],
    [
      "Original ingestion",
      "workers",
      "processes",
      "batch",
      "ingest_seconds",
      "write_seconds",
      "wait_seconds",
      "rows_per_second",
    ],
  ];
  return (
    <>
      <div className="diagnostics">
        {groups.map(([name, ...keys]) => (
          <section key={name} className="panel">
            <h2>{name}</h2>
            {keys.map((k) => (
              <div className="pair" key={k}>
                {k.replaceAll("_", " ")}
                <strong>{fmt(d[k])}</strong>
              </div>
            ))}
          </section>
        ))}
      </div>
      <p>
        Gaps count readings after interruptions. Missing counts individual
        expected slots. Retired silence excludes intervals with a reported
        reading.
      </p>
    </>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
