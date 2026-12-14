import { useState, Fragment } from "react";
import {
  type Incident,
  type Locate,
  duration,
  stamp,
  clock,
  range,
} from "./data";

export function Incidents({
  events,
  locate,
}: {
  events: Incident[];
  locate: Locate;
}) {
  const [kind, setKind] = useState("All");
  const [open, setOpen] = useState("");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(0);
  const rows = events.filter(
    (e) =>
      (kind === "All" || (kind === "Planned") === !!e.ticket) &&
      [e.site, e.ticket, ...e.runs.map((r) => r.cell)].some((s) =>
        s?.includes(query.trim().toUpperCase()),
      ),
  );
  const per = 7;
  return (
    <section className="panel incidents">
      <div className="title">
        <h2>
          Site incidents <small>{rows.length}</small>
        </h2>
        <div className="tabs">
          {["All", "Unplanned", "Planned"].map((k) => (
            <button
              key={k}
              aria-pressed={kind === k}
              onClick={() => {
                setKind(k);
                setPage(0);
              }}
            >
              {k}
            </button>
          ))}
        </div>
      </div>
      <input
        type="search"
        className="wide"
        placeholder="Search site, sector or ticket"
        aria-label="Search incidents"
        value={query}
        onChange={(e) => {
          setQuery(e.target.value);
          setPage(0);
        }}
      />
      <div className="scroll">
        <table>
          <thead>
            <tr>
              {[
                "Site / sectors",
                "Start · UTC",
                "End",
                "Duration",
                "Classification",
                "",
              ].map((h) => (
                <th key={h}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.slice(page * per, page * per + per).map((e) => {
              const key = e.site + "-" + e.start;
              const show = open === key;
              const toggle = () => setOpen(show ? "" : key);
              return (
                <Fragment key={key}>
                  <tr className="click" onClick={toggle}>
                    <td>
                      <button aria-expanded={show} className="plain">
                        {e.site}
                      </button>{" "}
                      <small>
                        {Array.from(
                          new Set(e.runs.map((r) => r.cell.split("-")[1])),
                        )
                          .sort()
                          .join(" · ")}
                      </small>
                    </td>
                    <td>{stamp(e.start)}</td>
                    <td>{clock(e.end)}</td>
                    <td>{duration(e)}</td>
                    <td>
                      <span
                        className={"badge " + (e.ticket ? "Planned" : "Down")}
                      >
                        {e.ticket ? "Planned" : "Unplanned"}
                      </span>
                    </td>
                    <td>{show ? "−" : "+"}</td>
                  </tr>
                  {show && (
                    <tr>
                      <td colSpan={6} className="expanded">
                        <strong>
                          {e.ticket
                            ? e.ticket +
                              " · " +
                              e.activity +
                              " · " +
                              stamp(e.window_start!) +
                              " – " +
                              clock(e.window_end!)
                            : "No single approved window covers this entire incident."}
                        </strong>
                        {e.runs.map((r) => (
                          <div key={r.cell + r.start}>
                            <button
                              className="link"
                              onClick={() => locate(r.cell, r.start)}
                            >
                              {r.cell} ↗
                            </button>{" "}
                            {range(r)} UTC · {r.end - r.start} consecutive down
                            readings
                          </div>
                        ))}
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
      {!rows.length ? (
        <p>No matching incidents.</p>
      ) : (
        <footer>
          <span>
            {page * per + 1}–{Math.min(rows.length, (page + 1) * per)} of{" "}
            {rows.length}
          </span>
          <div>
            <button disabled={!page} onClick={() => setPage(page - 1)}>
              Previous
            </button>{" "}
            <button
              disabled={(page + 1) * per >= rows.length}
              onClick={() => setPage(page + 1)}
            >
              Next
            </button>
          </div>
        </footer>
      )}
    </section>
  );
}
