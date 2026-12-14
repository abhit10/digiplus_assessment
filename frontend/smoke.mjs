import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { setTimeout as pause } from "node:timers/promises";
import { JSDOM } from "jsdom";

// Exercise the production bundle in memory. No server or private feed required.
const sector = {
  cell: "AA-1",
  site: "AA",
  cluster: "C1",
  state: "Sleeping",
  vendor: "ALPHA",
  band: 700,
  volume: 0,
  prb: 0,
  rrc: 0,
  calls: 0,
  avail: 300,
  retired: null,
};
const run = { cell: sector.cell, start: 360, end: 370 };
const synthetic = {
  summary: { A1: 2, A2: "1.23", A3: 0, A4: "25.00", A5: sector.cell },
  diagnostics: {
    cells: 2,
    incidents: 1,
    planned: 1,
    null_prb: 0,
    raw: 2,
    accepted: 2,
    rejected: 0,
    duplicates: 0,
    canonical: 2,
    ties: 0,
    conflicting_ties: 0,
    missing: 0,
    retired_silence: 0,
    after_retirement: 0,
    gaps: 0,
    resets: 0,
    windows: 1,
    runs: 1,
    bytes: 1230000000,
    workers: 1,
    processes: 1,
    batch: 2,
    ingest_seconds: 1,
    write_seconds: 0.6,
    wait_seconds: 0.2,
    rows_per_second: 2,
  },
  incidents: [
    {
      site: "AA",
      ticket: "T1",
      activity: "Power",
      start: 3,
      end: 5,
      window_start: 1,
      window_end: 6,
      runs: [{ ...run, start: 3, end: 5 }],
    },
  ],
  suspects: [
    {
      ...run,
      baseline: 1230000000,
      observed: 0,
      availability: 300,
      coverage: 1,
      calls: 0,
      peak_rrc: 0,
      mean_prb: 0,
    },
  ],
  traffic: [{ slot: 360, volume: 0, down: 0, observed: 2 }],
  "snapshot?slot=360": [
    sector,
    { ...sector, cell: "AA-2", state: "Available" },
  ],
  "snapshot?slot=361": [
    sector,
    { ...sector, cell: "AA-2", state: "Missing", avail: null },
  ],
  "cells/AA-1": [
    { slot: 360, volume: 0, avail: 300, gap: 0, reset: 0, prb: 0 },
  ],
};
const data = process.env.CELLWATCH_TEST_DATA
  ? JSON.parse(readFileSync(process.env.CELLWATCH_TEST_DATA, "utf8"))
  : synthetic;
const get = (selector) => document.querySelector(selector);
const all = (selector) => Array.from(document.querySelectorAll(selector));
async function until(check) {
  for (let i = 0; i < 150; i++) {
    if (check()) return;
    await pause(20);
  }
  assert.fail(
    "Timed out waiting for " +
      check +
      " in " +
      document.body.textContent.slice(0, 250),
  );
}
test("navigate the built dashboard, filter events and inspect evidence", async () => {
  const dom = new JSDOM(readFileSync("dist/index.html", "utf8"), {
    url: "http://localhost/",
  });
  const { window } = dom;
  const { document } = window;
  Object.assign(globalThis, {
    window,
    document,
    MutationObserver: window.MutationObserver,
    HTMLElement: window.HTMLElement,
  });
  window.scrollTo = () => {};
  globalThis.fetch = async (route) => {
    const body = data[route.slice(5)];
    return new Response(JSON.stringify(body), { status: body ? 200 : 404 });
  };
  const entry = document
    .querySelector("script[type=module]")
    .getAttribute("src");
  await import("./dist" + entry);
  await until(() => get(".incidents"));
  assert.equal(all(".metric").length, 4);
  const graph = get(".traffic svg[tabindex]");
  graph.focus();
  graph.dispatchEvent(
    new window.KeyboardEvent("keydown", { key: "End", bubbles: true }),
  );
  await until(() => get(".tooltip")?.textContent.includes("23:55"));
  assert.equal(
    all(".outage-bars rect").length,
    data.traffic.filter((sample) => sample.down > 0).length,
  );
  all(".tabs button")[2].click();
  await until(
    () => all("tbody .click").length === Math.min(7, data.diagnostics.planned),
  );
  get("tbody .plain").click();
  await until(() => get(".expanded"));
  assert.match(get(".expanded").textContent, /consecutive down readings/);
  get(".suspect").click();
  await until(() => get(".split .plot"));
  assert.ok(get(".split").textContent.includes(data.suspects[0].cell));
  all("nav button")[0].click();
  await until(() => get(".traffic"));
  get(".traffic button").click();
  await until(() => all(".sector").length === data.diagnostics.cells);
  const slider = get("input[type=range]");
  assert.equal(slider.max, "575");
  assert.equal(slider.value, "360");
  get('[aria-label="Next interval"]').click();
  await until(() => slider.value === "361" && get(".maplayout"));
  const filter = get("select[aria-label=State]");
  filter.value = "Sleeping";
  filter.dispatchEvent(new window.Event("change", { bubbles: true }));
  await until(
    () =>
      all(".sector").length ===
      data["snapshot?slot=361"].filter((s) => s.state === "Sleeping").length,
  );
  all("nav button")[3].click();
  await until(() => get(".diagnostics"));
  assert.ok(!get(".diagnostics").textContent.includes("NaN"));
  window.close();
});
