import { createContext, useContext, useEffect, useState } from "react";

export type Summary = {
  A1: number;
  A2: string;
  A3: number;
  A4: string | null;
  A5: string;
};
export type Stats = Record<string, number>;
export type Run = { cell: string; start: number; end: number };
export type Incident = Omit<Run, "cell"> & {
  site: string;
  ticket: string | null;
  activity: string | null;
  window_start: number | null;
  window_end: number | null;
  runs: Run[];
};
export type Suspect = Run & {
  baseline: number;
  observed: number;
  availability: number;
  coverage: number;
  calls: number;
  peak_rrc: number;
  mean_prb: number | null;
};
export type Point = {
  slot: number;
  volume: number;
  avail: number;
  gap: number;
  reset: number;
  prb: number | null;
};
export type Sector = {
  cell: string;
  cluster: string;
  site: string;
  vendor: string;
  band: number;
  retired: number | null;
  state: string;
  ticket: string | null;
  rrc: number | null;
  calls: number | null;
  avail: number | null;
  prb: number | null;
  volume: number | null;
  gap: number | null;
  reset: number | null;
};
export type Sample = {
  slot: number;
  volume: number;
  down: number;
  observed: number;
};
export type Locate = (cell: string, slot: number) => void;

export type Version = "baseline" | "updated";
type Totals = { traffic: string; unplanned: number; threshold: number };
export type Comparison = {
  baseline: Totals;
  updated: Totals | null;
  late: {
    processed: number;
    inserted: number;
    replaced: number;
    ignored: number;
    rejected: number;
    cells: string[];
    sites: string[];
  } | null;
};
export const Dataset = createContext<Version>("baseline");

export function useData<T>(endpoint: string) {
  const version = useContext(Dataset);
  const path = endpoint === "comparison"
    ? endpoint
    : endpoint + (endpoint.includes("?") ? "&" : "?") + "version=" + version;
  const [response, setResponse] = useState<{
    path: string;
    value?: T;
    error?: string;
  }>();
  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/" + path, { signal: controller.signal })
      .then(async (res) => {
        if (!res.ok) throw Error();
        const value: T = await res.json();
        if (!controller.signal.aborted) setResponse({ path, value });
      })
      .catch(() => {
        if (!controller.signal.aborted)
          setResponse({
            path,
            error: "Data unavailable. Check the pipeline and API.",
          });
      });
    return () => controller.abort();
  }, [path]);
  return response?.path === path
    ? response
    : { value: undefined, error: undefined };
}
export const fmt = (n: number) => n.toLocaleString("en-US");
export const gb = (n: number) => (n / 1e9).toFixed(2);
export const duration = (r: { start: number; end: number }) =>
  (r.end - r.start) * 5 + " min";
export const clock = (slot: number) =>
  new Date(Date.UTC(2026, 11, 7, 0, slot * 5)).toISOString().slice(11, 16);
export const stamp = (slot: number) =>
  String(7 + Math.floor(slot / 288)).padStart(2, "0") + " Dec · " + clock(slot);
export const range = (r: { start: number; end: number }) =>
  stamp(r.start) +
  " – " +
  (Math.floor(r.start / 288) === Math.floor(r.end / 288)
    ? clock(r.end)
    : stamp(r.end));
