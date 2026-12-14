import { useEffect, useState } from "react";
import { type Sector, type Point, stamp, useData, gb } from "./data";
import { Chart } from "./Chart";

const states = [
  "Available",
  "Down",
  "Planned",
  "Sleeping",
  "Missing",
  "Retired",
];
const symbols = ["", "×", "P", "S", "?", "–"];
const labels: Record<string, string> = {
  cluster: "Cluster",
  band: "Band",
  state: "State",
  vendor: "Vendor",
};
type Field = "cluster" | "band" | "vendor" | "state";
type Props = { initialSlot: number; initialCell: string; onFocus: (sector: string, index: number) => void };

export function Topology({ initialSlot, initialCell, onFocus }: Props) {
  const [slot, setSlot] = useState(initialSlot);
  const [loaded, setLoaded] = useState(slot);
  const [cell, setCell] = useState(initialCell);
  useEffect(() => { onFocus(cell, slot); }, [cell, slot, onFocus]);
  const [query, setQuery] = useState("");
  const [filters, setFilters] = useState<Record<Field, string>>({
    cluster: "",
    band: "",
    vendor: "",
    state: "",
  });
  useEffect(() => {
    const t = setTimeout(() => setLoaded(slot), 65);
    return () => clearTimeout(t);
  }, [slot]);
  const { value, error } = useData<Sector[]>("snapshot?slot=" + loaded);
  const sectors = value || [];
  const fields = Object.keys(filters) as Field[];
  const visible = sectors.filter(
    (s) =>
      s.cell.includes(query.trim().toUpperCase()) &&
      fields.every((f) => !filters[f] || String(s[f]) === filters[f]),
  );
  const groups = new Map<string, Map<string, Sector[]>>();
  visible.forEach((s) => {
    if (!groups.has(s.cluster)) groups.set(s.cluster, new Map());
    const sites = groups.get(s.cluster)!;
    if (!sites.has(s.site)) sites.set(s.site, []);
    sites.get(s.site)!.push(s);
  });
  const selected = visible.find((s) => s.cell === cell) ?? visible[0];
  return (
    <>
      <section className="panel time">
        <div className="title">
          <h2>
            Sector map <small>Cluster &amp; site schematic</small>
          </h2>
          <div>
            <button
              aria-label="Previous interval"
              disabled={!slot}
              onClick={() => setSlot(slot - 1)}
            >
              ‹
            </button>{" "}
            <strong>{stamp(slot)} UTC</strong>{" "}
            <button
              aria-label="Next interval"
              disabled={slot === 575}
              onClick={() => setSlot(slot + 1)}
            >
              ›
            </button>
          </div>
        </div>
        <input
          aria-label="Five-minute interval"
          aria-valuetext={stamp(slot) + " UTC"}
          type="range"
          min={0}
          max={575}
          value={slot}
          onChange={(e) => setSlot(+e.target.value)}
        />
        <div className="ticks">
          <span>07 Dec · 00:00</span>
          <span>08 Dec · 00:00</span>
          <span>08 Dec · 23:55</span>
        </div>
        <div className="filters">
          <input
            aria-label="Find site or cell"
            type="search"
            placeholder="Find site or cell"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          {fields.map((f) => (
            <select
              aria-label={labels[f]}
              key={f}
              value={filters[f]}
              onChange={(e) => setFilters({ ...filters, [f]: e.target.value })}
            >
              <option value="">{labels[f]} · All</option>
              {(f === "state"
                ? states
                : Array.from(new Set(sectors.map((s) => String(s[f])))).sort(
                    (a, b) => a.localeCompare(b, "en", { numeric: true }),
                  )
              ).map((x) => (
                <option key={x} value={x}>
                  {x}
                  {f === "band" ? " MHz" : ""}
                </option>
              ))}
            </select>
          ))}
          <button
            onClick={() => {
              setFilters({ cluster: "", vendor: "", state: "", band: "" });
              setQuery("");
            }}
          >
            Clear
          </button>
        </div>
      </section>
      {error ? (
        <p role="alert">{error}</p>
      ) : !value || loaded !== slot ? (
        <p role="status">Loading snapshot…</p>
      ) : (
        <div className="maplayout">
          <section className="panel">
            <div className="legend">
              <strong>{visible.length} cells</strong>
              {states.map((x, i) => (
                <button
                  key={x}
                  aria-pressed={filters.state === x}
                  onClick={() =>
                    setFilters({
                      ...filters,
                      state: filters.state === x ? "" : x,
                    })
                  }
                >
                  <span className={"dot " + x}>{symbols[i]}</span>
                  {x} {sectors.filter((s) => s.state === x).length}
                </button>
              ))}
            </div>
            {!visible.length && <p>No sectors match these filters.</p>}
            {Array.from(groups, ([cluster, sites]) => (
              <div key={cluster} className="cluster">
                <h3>{cluster}</h3>
                <div className="sites">
                  {Array.from(sites, ([site, items]) => (
                    <div key={site} className="site">
                      <span>{site}</span>
                      <div>
                        {items.map((s) => (
                          <button
                            className={"sector " + s.state}
                            key={s.cell}
                            title={s.cell + " · " + s.state}
                            aria-label={s.cell + " " + s.state}
                            aria-pressed={selected?.cell === s.cell}
                            onClick={() => setCell(s.cell)}
                          >
                            {s.cell.split("-")[1]}
                            {symbols[states.indexOf(s.state)]}
                          </button>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </section>
          {selected && <Detail sector={selected} slot={slot} />}
        </div>
      )}
    </>
  );
}

function Detail({ sector: s, slot }: { sector: Sector; slot: number }) {
  const { value, error } = useData<Point[]>("cells/" + s.cell);
  const points = new Map(value?.map((p) => [p.slot, p.volume]));
  const rows = [
    ["Vendor", s.vendor],
    ["Band", s.band + " MHz"],
    ["Availability", s.avail === null ? "No reading" : s.avail + " / 300 s"],
    ["Downlink", s.volume === null ? "—" : gb(s.volume) + " GB"],
    ["PRB", s.prb === null ? "—" : s.prb.toFixed(2) + "%"],
    ["Connected users", s.rrc ?? "—"],
    ["Call attempts", s.calls ?? "—"],
  ];
  return (
    <aside className="panel detail">
      <div className="title">
        <h2>{s.cell}</h2>
        <span className={"badge " + s.state}>{s.state}</span>
      </div>
      <p>
        {s.cluster} · {stamp(slot)} UTC
      </p>
      {rows.map(([k, v]) => (
        <div className="pair" key={k}>
          {k}
          <strong>{v}</strong>
        </div>
      ))}
      {s.ticket && <p>Approved window · {s.ticket}</p>}
      {s.retired !== null && <p>Decommissioning · {stamp(s.retired)} UTC</p>}
      {!!s.gap && <p>Volume spans a gap in reporting.</p>}
      {!!s.reset && <p>Counter reset in this interval.</p>}
      <h3>48-hour downlink · UTC</h3>
      {value ? (
        <Chart
          label="Selected cell downlink"
          values={Array.from({ length: 576 }, (_, i) => points.get(i) ?? null)}
          highlight={[slot, slot + 1]}
        />
      ) : (
        <p>{error || "Loading history…"}</p>
      )}
    </aside>
  );
}
