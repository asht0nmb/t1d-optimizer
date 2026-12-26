"""Scoring: error by horizon and glucose range, with uncertainty by day.

Forecasts five minutes apart are nearly the same forecast, so confidence
intervals resample whole days instead of rows.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def score(now: np.ndarray, actual: np.ndarray, forecast: np.ndarray, low: float = 70.0, high: float = 180.0) -> dict:
    err = forecast - actual
    out = {
        "n": len(err),
        "rmse": float(np.sqrt(np.mean(err**2))),
        "mae": float(np.mean(np.abs(err))),
        "bias": float(np.mean(err)),
        "mard": float(np.mean(np.abs(err) / actual) * 100),
    }
    for name, m in (("low", actual < low), ("in_range", (actual >= low) & (actual <= high)), ("high", actual > high)):
        out[f"mae_{name}"] = float(np.mean(np.abs(err[m]))) if m.any() else float("nan")
    return out


def paired_bootstrap(day: np.ndarray, sq_a: np.ndarray, sq_b: np.ndarray, reps: int = 1000, seed: int = 0) -> tuple[float, float, float]:
    """RMSE(a) - RMSE(b) with a 95% interval, resampling days."""
    d = pd.DataFrame({"day": day, "a": sq_a, "b": sq_b}).groupby("day").agg(["sum", "count"])
    a, b, n = d["a"]["sum"].to_numpy(), d["b"]["sum"].to_numpy(), d["a"]["count"].to_numpy()
    pick = np.random.default_rng(seed).integers(0, len(n), (reps, len(n)))
    diff = np.sqrt(a[pick].sum(1) / n[pick].sum(1)) - np.sqrt(b[pick].sum(1) / n[pick].sum(1))
    point = np.sqrt(a.sum() / n.sum()) - np.sqrt(b.sum() / n.sum())
    return float(point), *(float(q) for q in np.quantile(diff, [0.025, 0.975]))


def average_precision(y: np.ndarray, s: np.ndarray) -> float:
    order = np.argsort(-s, kind="stable")
    y = np.asarray(y, float)[order]
    hits = np.cumsum(y)
    return float((hits / np.arange(1, len(y) + 1) * y).sum() / y.sum()) if y.sum() else float("nan")


def episodes(flag: np.ndarray, merge_steps: int) -> list[tuple[int, int]]:
    """Runs of True as (first, last) indices, joining runs closer than ``merge_steps``."""
    idx = np.flatnonzero(flag)
    if not len(idx):
        return []
    cut = np.flatnonzero(np.diff(idx) > merge_steps)
    return list(zip(idx[np.r_[0, cut + 1]].tolist(), idx[np.r_[cut, len(idx) - 1]].tolist()))
