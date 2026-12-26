"""Glycemic variability metrics. Definitions: docs/decisions/0202.

``None`` means the metric is undefined for the input; ``0.0`` means a flat
result. MODD, CONGA, MAG and GVP work on an even 5-minute grid so that clock
drift does not break pairing and gaps are never bridged.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from core.metrics.preprocess import GRID_MINUTES, clean_cgm, to_grid
from core.metrics.settings import MetricSettings


def j_index(mean: float | None, sd: float | None) -> float | None:
    """``0.001 * (mean + sd)^2``; ``None`` if either input is ``None``."""
    if mean is None or sd is None:
        return None
    return 0.001 * (mean + sd) ** 2


def _grid(cgm: pd.DataFrame, settings: MetricSettings | None) -> np.ndarray:
    settings = settings or MetricSettings()
    clean, _ = clean_cgm(cgm, settings)
    if clean.empty:
        return np.array([])
    end = clean["ts"].iloc[-1] + pd.Timedelta(minutes=GRID_MINUTES)
    return to_grid(clean, clean["ts"].iloc[0], end, settings)[1]


def lagged_differences(grid: np.ndarray, hours: float) -> np.ndarray:
    """``g(t) - g(t - hours)`` wherever both grid points exist."""
    lag = int(round(hours * 60 / GRID_MINUTES))
    if len(grid) <= lag:
        return np.array([])
    diff = grid[lag:] - grid[:-lag]
    return diff[~np.isnan(diff)]


def modd(
    cgm: pd.DataFrame, tz: str = "UTC", *, settings: MetricSettings | None = None
) -> float | None:
    """Mean of ``|g(t) - g(t - 24 h)|``. ``tz`` is kept for old callers."""
    diff = lagged_differences(_grid(cgm, settings), 24)
    return float(np.mean(np.abs(diff))) if diff.size else None


def conga(
    cgm: pd.DataFrame,
    n_hours: float = 1.0,
    tz: str = "UTC",
    *,
    settings: MetricSettings | None = None,
) -> float | None:
    """Sample SD of ``g(t) - g(t - n_hours)``. ``tz`` is kept for old callers."""
    diff = lagged_differences(_grid(cgm, settings), n_hours)
    return float(np.std(diff, ddof=1)) if diff.size >= 2 else None


def _steps(grid) -> np.ndarray:
    diff = np.diff(np.asarray(grid, dtype=float))
    return diff[~np.isnan(diff)]


def mag(grid) -> float | None:
    """Mean absolute glucose change, mg/dL per hour, from a 5-minute grid."""
    step = _steps(grid)
    if not step.size:
        return None
    return float(np.abs(step).sum() / (step.size * GRID_MINUTES / 60))


def gvp(grid) -> float | None:
    """Glycemic variability percentage from a 5-minute grid."""
    step = _steps(grid)
    if not step.size:
        return None
    return float(100 * (np.hypot(step, GRID_MINUTES).sum() / (step.size * GRID_MINUTES) - 1))


def _excursions(values: np.ndarray, threshold: float) -> list[float]:
    """Signed rises and falls between turning points.

    A turning point counts once glucose has reversed by more than ``threshold``.
    """
    points: list[float] = []
    low = high = float(values[0])
    direction = 0
    for v in values.tolist():
        if direction >= 0 and high - v > threshold:
            points.append(high)
            direction, low = -1, v
        elif direction <= 0 and v - low > threshold:
            points.append(low)
            direction, high = 1, v
        low, high = min(low, v), max(high, v)
        if direction > 0:
            low = high
        elif direction < 0:
            high = low
    if direction:
        points.append(high if direction > 0 else low)
    return np.diff(points).tolist()


def mage_segments(parts: list[np.ndarray], sd: float | None = None) -> float | None:
    """MAGE over gap-free traces that share one SD threshold."""
    parts = [np.asarray(p, dtype=float) for p in parts if len(p)]
    if sum(len(p) for p in parts) < 3:
        return None
    if sd is None:
        sd = float(np.std(np.concatenate(parts), ddof=1))
    legs = np.array([e for p in parts for e in _excursions(p, sd)])
    means = [np.abs(side).mean() for side in (legs[legs > 0], legs[legs < 0]) if side.size]
    return float(np.mean(means)) if means else 0.0


def mage(bg, sd: float | None = None) -> float | None:
    """MAGE of one continuous trace. ``None`` below 3 readings, ``0.0`` if flat."""
    arr = np.asarray(bg, dtype=float).ravel()
    return mage_segments([arr[~np.isnan(arr)]], sd)
