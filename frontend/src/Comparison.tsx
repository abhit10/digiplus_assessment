import type { Comparison, Version } from "./data";

export function VersionPicker({
  comparison, version, select,
}: {
  comparison: Comparison;
  version: Version;
  select: (v: Version) => void;
}) {
  const choices = ["baseline", "updated"] as const;
  return (
    <div className="tabs versions" role="group" aria-label="Dataset version">
      {choices.map((key) => (
        <button
          key={key}
          disabled={!comparison[key]}
          aria-pressed={key === version}
          onClick={() => select(key)}
        >
          {key === "baseline" ? "Baseline" : "Updated"}
        </button>
      ))}
    </div>
  );
}

export function Changes({ comparison }: { comparison: Comparison }) {
  const { baseline, updated, late } = comparison;
  if (!updated || !late) {
    return <p>Baseline only. Apply the late feed to compare results.</p>;
  }
  return (
    <section className="panel changes" aria-label="Change summary">
      <div className="title">
        <h2>Baseline to updated</h2>
        <small>{late.processed} late rows · {late.cells.length} cells · {late.sites.length} sites</small>
      </div>
      <div className="change-values">
        <div>
          <small>Traffic · GB</small>
          <span>{baseline.traffic} → <strong>{updated.traffic}</strong></span>
        </div>
        <div>
          <small>Unplanned incidents</small>
          <span>{baseline.unplanned} → <strong>{updated.unplanned}</strong></span>
        </div>
        <div>
          <small>Minimum outage</small>
          <span>{baseline.threshold} → <strong>{updated.threshold} slots</strong> ({updated.threshold * 5} min)</span>
        </div>
        <div>
          <small>Inserted / replaced</small>
          <span>{late.inserted} / {late.replaced}</span>
        </div>
        <div>
          <small>Ignored / rejected</small>
          <span>{late.ignored} / {late.rejected}</span>
        </div>
      </div>
      <details>
        <summary>Affected inventory</summary>
        <p>Sites · {late.sites.join(", ") || "None"}</p>
        <p>Cells · {late.cells.join(", ") || "None"}</p>
      </details>
    </section>
  );
}
