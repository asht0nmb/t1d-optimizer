"""Compare core/metrics with iglu-python on synthetic CGM traces.

iglu is GPL-2, so it is an outside check only and never a project dependency:

    uv run --with iglu-python python scripts/validate_metrics_against_iglu.py

Prints one row per metric with the median and largest relative difference.
No personal data is read.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import iglu_python as iglu  # noqa: E402

from core.metrics import cgm_metrics, risk_indices, variability  # noqa: E402
from core.metrics.episodes import find_episodes  # noqa: E402
from core.metrics.preprocess import clean_cgm, segments, to_grid  # noqa: E402
from core.metrics.settings import MetricSettings  # noqa: E402

DAYS = 14
TRACES = 12


def synthetic_trace(seed: int, *, gaps: bool) -> pd.Series:
    """Daily rhythm, three meals a day and slow noise, 5-minute readings."""
    rng = np.random.default_rng(seed)
    n = DAYS * 288
    t = np.arange(n)
    bg = 130 + 15 * np.sin(2 * np.pi * t / 288 + rng.uniform(0, 6))
    for day in range(DAYS):
        for hour in (8, 13, 19):
            at = day * 288 + int((hour + rng.normal(0, 0.7)) * 12)
            x = np.clip(t - at, 0, None) / rng.uniform(9, 16)
            bg = bg + rng.uniform(20, 130) * x * np.exp(1 - x)
    noise = np.zeros(n)
    for i in range(1, n):
        noise[i] = 0.97 * noise[i - 1] + rng.normal(0, 4)
    bg = np.clip(bg + noise, 40, 400).round()
    index = pd.date_range("2026-03-10", periods=n, freq="5min")
    series = pd.Series(bg, index=index)
    if gaps:
        for at in rng.integers(300, n - 300, 6):
            series.iloc[at : at + int(rng.integers(12, 60))] = np.nan
    return series.dropna()


def ours(s: pd.Series) -> dict[str, float]:
    df = pd.DataFrame({"timestamp": s.index.tz_localize("UTC"), "bg_mgdl": s.to_numpy()})
    settings = MetricSettings()
    clean, _ = clean_cgm(df, settings)
    start = df["timestamp"].iloc[0]
    times, grid = to_grid(clean, start, start + pd.Timedelta(days=DAYS), settings)
    bg = clean["bg"].to_numpy()
    b = cgm_metrics.time_in_bands(bg)
    ep = find_episodes(times, grid, tz="UTC")
    return {
        "time in range": b["tir"],
        "GMI": cgm_metrics.gmi(bg.mean()),
        "CV": cgm_metrics.cv_pct(bg),
        "LBGI": risk_indices.lbgi(bg),
        "HBGI": risk_indices.hbgi(bg),
        "GRI": risk_indices.gri(**{k: b[k] for k in ("tbr2", "tbr1", "tar1", "tar2")})["gri"],
        "ADRR": risk_indices.adrr([g.to_numpy() for _, g in s.groupby(s.index.date)]),
        "MODD": np.abs(variability.lagged_differences(grid, 24)).mean(),
        "CONGA 1 h": variability.lagged_differences(grid, 1).std(ddof=1),
        "MAG": variability.mag(grid),
        "GVP": variability.gvp(grid),
        "MAGE": variability.mage_segments(segments(grid), cgm_metrics.sd_bg(bg)),
        "high episodes": float((ep["kind"] == "high").sum()),
        "low episodes": float((ep["kind"] == "low").sum()),
    }


def reference(s: pd.Series) -> dict[str, float]:
    df = pd.DataFrame({"id": "x", "time": s.index, "gl": s.to_numpy()})

    def one(result) -> float:
        return float(result.iloc[0, -1]) if isinstance(result, pd.DataFrame) else float(result)

    # inter_gap=15 matches our longest filled gap; other iglu functions fix it at 45.
    ep = iglu.episode_calculation(df.copy(), inter_gap=15)
    per_day = ep.set_index(["type", "level"])["avg_ep_per_day"]
    return {
        "time in range": one(iglu.in_range_percent(df.copy(), [[70, 180]])),
        "GMI": one(iglu.gmi(df.copy())),
        "CV": one(iglu.cv_glu(df.copy())),
        "LBGI": one(iglu.lbgi(df.copy())),
        "HBGI": one(iglu.hbgi(df.copy())),
        "GRI": one(iglu.gri(df.copy())),
        "ADRR": one(iglu.adrr(df.copy())),
        "MODD": one(iglu.modd(df.copy())),
        "CONGA 1 h": one(iglu.conga(df.copy(), n=1)),
        "MAG": one(iglu.mag(df.copy())),
        "GVP": one(iglu.gvp(df.copy())),
        "MAGE": one(iglu.mage(df.copy())),
        "high episodes": per_day[("hyper", "lv1")] * len(s) / 288,
        "low episodes": per_day[("hypo", "lv1")] * len(s) / 288,
    }


def main() -> None:
    for gaps in (False, True):
        rows = []
        for seed in range(TRACES):
            s = synthetic_trace(seed, gaps=gaps)
            a, b = ours(s), reference(s)
            rows.append({k: abs(a[k] - b[k]) / abs(b[k]) * 100 if b[k] else abs(a[k]) for k in a})
        diff = pd.DataFrame(rows)
        print(f"\n{TRACES} traces, {'with' if gaps else 'no'} gaps, difference from iglu in %")
        print(pd.DataFrame({"median": diff.median(), "largest": diff.max()}).round(3).to_string())


if __name__ == "__main__":
    main()
