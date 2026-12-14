import { useState } from "react";
import { Chart } from "./Chart";
import {
  type Suspect,
  type Locate,
  type Point,
  range,
  duration,
  gb,
  useData,
} from "./data";

export function Sleep({
  list,
  locate,
  initial,
}: {
  list: Suspect[];
  locate: Locate;
  initial: number;
}) {
  const [index, setIndex] = useState(initial);
  if (!list.length)
    return (
      <section className="panel">
        <h2>Sleeping cells</h2>
        <p>No suspects detected.</p>
      </section>
    );
  return (
    <div className="split">
      <section className="panel">
        <h2>
          Suspects <small>{list.length}</small>
        </h2>
        <p>Ordered by baseline traffic</p>
        {list.map((s, i) => (
          <button
            className="choice"
            aria-pressed={i === index}
            key={s.cell + s.start}
            onClick={() => setIndex(i)}
          >
            <strong>{s.cell}</strong>
            <span>{duration(s)}</span>
          </button>
        ))}
      </section>
      <Evidence s={list[index]} locate={locate} />
    </div>
  );
}
function Evidence({ s, locate }: { s: Suspect; locate: Locate }) {
  const { value, error } = useData<Point[]>("cells/" + s.cell);
  const points = new Map(value?.map((p) => [p.slot, p]));
  const start = Math.max(288, s.start - 18),
    end = Math.min(576, s.end + 18);
  const values = (offset: number) =>
    Array.from({ length: end - start }, (_, i) => {
      const p = points.get(start + i - offset);
      return !p || p.gap || p.reset ? null : p.volume;
    });
  return (
    <section className="panel">
      <div className="title">
        <h2>
          {s.cell} <span className="badge Sleeping">Sleeping</span>
        </h2>
        <button onClick={() => locate(s.cell, s.start)}>View on map ↗</button>
      </div>
      <p>
        {range(s)} UTC · {duration(s)} · {s.end - s.start} consecutive readings
      </p>
      <div className="facts">
        {[
          ["Day 1 baseline", gb(s.baseline) + " GB"],
          ["Day 2 observed", gb(s.observed) + " GB"],
          ["Baseline coverage", (s.coverage * 100).toFixed(1) + "%"],
          ["Availability", s.availability + " / 300 s"],
        ].map(([t, v]) => (
          <div key={t}>
            {t}
            <b>{v}</b>
          </div>
        ))}
      </div>
      <div className="title">
        <h3>Downlink per 5 minutes</h3>
        <small>
          <em>━ 08 Dec</em>　┄ 07 Dec　 ·　 UTC
        </small>
      </div>
      {value ? (
        <Chart
          values={values(0)}
          comparison={values(288)}
          start={start}
          highlight={[s.start, s.end]}
          label="Day two traffic compared with the same time on day one"
        />
      ) : (
        <p>{error || "Loading comparison…"}</p>
      )}
      <p>
        The shaded interval has zero downlink despite full availability. Peak
        connected users were {s.peak_rrc}, with {s.calls} call attempts and{" "}
        {s.mean_prb === null
          ? "no reported PRB"
          : s.mean_prb.toFixed(2) + "% mean PRB"}
        .
      </p>
      <p>
        Only one prior day is available. Verify demand and site work before
        escalation. Breaks in the lines mark missing or uncertain samples.
      </p>
    </section>
  );
}
