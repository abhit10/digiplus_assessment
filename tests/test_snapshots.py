"""Optional full replay check on the locally published, private baseline."""

import json
import os
from collections import Counter

import pytest
from fastapi.testclient import TestClient

from cellwatch.api import ROOT, app
from cellwatch.ingest import SLOTS


@pytest.mark.skipif(
    os.environ.get("CELLWATCH_FULL_TEST") != "1",
    reason="Set CELLWATCH_FULL_TEST=1 after publishing the baseline",
)
@pytest.mark.parametrize("version", ["baseline", "updated"])
def test_every_snapshot(version):
    with TestClient(app) as client:

        def get(path):
            separator = "&" if "?" in path else "?"
            response = client.get("/api/" + path + separator + "version=" + version)
            assert response.status_code == 200, path
            return response.json()

        stats = get("diagnostics")
        suspects = get("suspects")
        events = get("incidents")
        traffic = get("traffic")
        summary = get("summary")
        if version == "baseline":
            assert summary == json.loads((ROOT / "answers.json").read_text())
        else:
            saved = json.loads((ROOT / "outputs/change.answers.json").read_text())
            assert saved == {"A6": summary["A2"], "A7": summary["A3"]}
        assert len(traffic) == SLOTS
        assert sum(p["volume"] for p in traffic) == stats["bytes"]
        states = Counter()
        for i, point in enumerate(traffic):
            assert i == point["slot"]
            items = get(f"snapshot?slot={i}")
            assert len(items) == len({it["cell"] for it in items}) == stats["cells"]
            states.update(s["state"] for s in items)
            assert sum(s["volume"] or 0 for s in items) == point["volume"]
            assert sum(s["avail"] == 0 for s in items) == point["down"]
            assert sum(s["avail"] is not None for s in items) == point["observed"]
            planned = {
                r["cell"]
                for e in events
                if e["ticket"]
                for r in e["runs"]
                if r["start"] <= i < r["end"]
            }
            sleeping = {r["cell"] for r in suspects if r["start"] <= i < r["end"]}
            for s in items:
                if s["retired"] is not None and s["retired"] <= i:
                    expected = "Retired"
                elif s["avail"] is None:
                    expected = "Missing"
                elif s["avail"] == 0:
                    expected = "Planned" if s["cell"] in planned else "Down"
                elif s["cell"] in sleeping:
                    assert s["volume"] == 0 and s["avail"] == 300
                    expected = "Sleeping"
                else:
                    expected = "Available"
                assert s["state"] == expected
        assert states["Missing"] == stats["missing"]
        assert states["Retired"] == stats["retired_silence"]
        assert states["Sleeping"] == sum(r["end"] - r["start"] for r in suspects)
