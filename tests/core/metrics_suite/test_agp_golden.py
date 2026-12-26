"""The shared AGP fixture, for any surface that has to prove it matches Python.

Regenerate after a deliberate change to decision 0204:
    uv run python -m tests.core.metrics_suite.test_agp_golden
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from core.metrics.agp import agp_profile

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "metrics" / "agp_golden.json"
WINDOW = {"end_date": "2026-03-10", "days": 5, "tz": "America/Los_Angeles"}


def _profile(readings: list[dict]) -> list[dict]:
    df = pd.DataFrame(readings)
    out = agp_profile(
        df, days=WINDOW["days"], end_date=dt.date.fromisoformat(WINDOW["end_date"]), tz=WINDOW["tz"]
    )
    return out.round(6).to_dict("records")


def test_agp_matches_golden():
    golden = json.loads(FIXTURE.read_text())
    got = _profile(golden["readings"])
    assert len(got) == len(golden["agp"]) == 84  # 03:00 to 06:00 is empty
    for a, b in zip(got, golden["agp"]):
        assert a == pytest.approx(b, abs=1e-5)


def _write() -> None:
    """Synthetic: 5 days across a clock change, an empty 3-hour stretch, two zeros."""
    rng = np.random.default_rng(7)
    ts = pd.date_range("2026-03-06", "2026-03-11", freq="15min", tz=WINDOW["tz"], inclusive="left")
    ts = ts[(ts.hour < 3) | (ts.hour >= 6)]
    hour = ts.hour.to_numpy()
    bg = (140 + 40 * np.sin(hour / 24 * 2 * np.pi) + rng.normal(0, 20, len(ts))).round()
    bg[[10, 200]] = 0
    readings = [
        {"timestamp": t.isoformat(), "bg_mgdl": int(v)} for t, v in zip(ts.tz_convert("UTC"), bg)
    ]
    FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    body = {"window": WINDOW, "readings": readings, "agp": _profile(readings)}
    FIXTURE.write_text(json.dumps(body, indent=0) + "\n")


if __name__ == "__main__":
    _write()
