"""CGM cleaning and gridding. Definition: docs/decisions/0200."""

from __future__ import annotations

import dataclasses

import numpy as np
import pandas as pd

from core.metrics.settings import MetricSettings

GRID_MINUTES = 5
# Clock jitter allowed when deciding whether a gap is short enough to fill.
_JITTER_MINUTES = GRID_MINUTES / 2


@dataclasses.dataclass(frozen=True)
class CleaningCounts:
    """What cleaning removed or changed, over the rows it was given."""

    raw_rows: int = 0
    no_reading_dropped: int = 0
    clipped_low: int = 0
    clipped_high: int = 0
    duplicates_dropped: int = 0


def _empty() -> pd.DataFrame:
    return pd.DataFrame(
        {"ts": pd.Series(dtype="datetime64[ns, UTC]"), "bg": pd.Series(dtype=float)}
    )


def clean_cgm(
    cgm: pd.DataFrame | None, settings: MetricSettings
) -> tuple[pd.DataFrame, CleaningCounts]:
    """Return ``(frame[ts (UTC), bg], counts)`` sorted by time.

    Input needs ``timestamp`` (naive is read as UTC) and ``bg_mgdl``;
    ``backfilled`` is optional.
    """
    if cgm is None or cgm.empty or not {"timestamp", "bg_mgdl"} <= set(cgm.columns):
        return _empty(), CleaningCounts()

    bg = pd.to_numeric(cgm["bg_mgdl"], errors="coerce").to_numpy(dtype=float)
    ts = pd.to_datetime(cgm["timestamp"], utc=True).dt.as_unit("ns")
    backfilled = (
        cgm["backfilled"].eq(True).to_numpy()
        if "backfilled" in cgm.columns
        else np.zeros(len(cgm), dtype=bool)
    )
    valid = (bg > 0) & ts.notna().to_numpy()  # NaN > 0 is False
    frame = pd.DataFrame(
        {"ts": ts.to_numpy()[valid], "bg": bg[valid], "backfilled": backfilled[valid]}
    )
    frame["ts"] = pd.to_datetime(frame["ts"], utc=True)
    low = int((frame["bg"] < settings.sensor_low).sum())
    high = int((frame["bg"] > settings.sensor_high).sum())
    frame["bg"] = frame["bg"].clip(settings.sensor_low, settings.sensor_high)
    frame = frame.sort_values(["ts", "backfilled"], kind="stable").reset_index(drop=True)

    keep = _deduplicate(
        frame["ts"].astype("int64").to_numpy(),
        frame["backfilled"].to_numpy(),
        int(settings.duplicate_window_seconds * 1e9),
    )
    out = frame.loc[keep, ["ts", "bg"]].reset_index(drop=True)
    return out, CleaningCounts(
        raw_rows=len(cgm),
        no_reading_dropped=int((~valid).sum()),
        clipped_low=low,
        clipped_high=high,
        duplicates_dropped=len(frame) - len(out),
    )


def _deduplicate(ns: np.ndarray, backfilled: np.ndarray, window_ns: int) -> list[int]:
    kept: list[int] = []
    for i, t in enumerate(ns.tolist()):
        if not kept or t - ns[kept[-1]] >= window_ns:
            kept.append(i)
        elif backfilled[kept[-1]] and not backfilled[i]:
            kept[-1] = i
    return kept


def to_grid(
    clean: pd.DataFrame,
    since: pd.Timestamp,
    until: pd.Timestamp,
    settings: MetricSettings,
) -> tuple[pd.DatetimeIndex, np.ndarray]:
    """Glucose every 5 minutes on ``[since, until)``; NaN inside long gaps."""
    times = pd.date_range(
        pd.Timestamp(since).tz_convert("UTC"),
        pd.Timestamp(until).tz_convert("UTC"),
        freq=f"{GRID_MINUTES}min",
        inclusive="left",
    ).as_unit("ns")
    values = np.full(len(times), np.nan)
    if clean.empty or not len(times):
        return times, values

    x = clean["ts"].astype("int64").to_numpy()
    y = clean["bg"].to_numpy(dtype=float)
    t = times.asi8
    right = np.searchsorted(x, t, side="left")
    exact = (right < len(x)) & (x[np.minimum(right, len(x) - 1)] == t)
    values[exact] = y[right[exact]]

    inside = ~exact & (right > 0) & (right < len(x))
    r = right[inside]
    gap = x[r] - x[r - 1]
    limit = (settings.interpolate_max_gap_minutes + _JITTER_MINUTES) * 60e9
    weight = (t[inside] - x[r - 1]) / gap
    values[inside] = np.where(gap <= limit, y[r - 1] + weight * (y[r] - y[r - 1]), np.nan)
    return times, values


def segments(values: np.ndarray) -> list[np.ndarray]:
    """Split a gridded series into its runs without gaps."""
    ok = ~np.isnan(values)
    if not ok.any():
        return []
    edges = np.flatnonzero(np.diff(ok.astype(int))) + 1
    return [part for part in np.split(values, edges) if not np.isnan(part[0])]
