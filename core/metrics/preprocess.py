"""CGM cleaning and gridding. Definition: docs/decisions/0200."""

from __future__ import annotations

import dataclasses

import numpy as np
import pandas as pd

from core.cgm_quality import clean_cgm as clean_rows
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
        {
            "ts": pd.Series(dtype="datetime64[ns, UTC]"),
            "wall": pd.Series(dtype="datetime64[ns, UTC]"),
            "bg": pd.Series(dtype=float),
        }
    )


def clean_cgm(
    cgm: pd.DataFrame | None, settings: MetricSettings
) -> tuple[pd.DataFrame, CleaningCounts]:
    """Return ``(frame[ts (UTC), wall, bg], counts)`` sorted by time.

    ``ts`` is the true instant and measures elapsed time. ``wall`` is the pump's
    own clock and gives the day and time of day. They are equal until every row
    has a ``timestamp_utc``. Input needs ``timestamp`` (naive is read as UTC) and
    ``bg_mgdl``; ``backfilled`` is optional.
    """
    if cgm is None or cgm.empty or not {"timestamp", "bg_mgdl"} <= set(cgm.columns):
        return _empty(), CleaningCounts()

    # The rule itself lives in core.cgm_quality, shared by every reader.
    wall = pd.to_datetime(cgm["timestamp"], utc=True).dt.as_unit("ns")
    rows = cgm.assign(
        _wall=wall, timestamp=true_time(cgm).dt.as_unit("ns")
    ).dropna(subset=["timestamp", "_wall"])
    limits = {"sensor_low": settings.sensor_low, "sensor_high": settings.sensor_high}
    usable = clean_rows(rows, near_duplicate_seconds=0, **limits)
    # One person wears one sensor, so copies logged by a second pump go too.
    kept = clean_rows(
        rows.drop(columns="pump_serial", errors="ignore"),
        near_duplicate_seconds=settings.duplicate_window_seconds,
        **limits,
    )
    raw = pd.to_numeric(usable["bg_mgdl_raw"], errors="coerce")
    changed = raw != usable["bg_mgdl"]
    out = pd.DataFrame({"ts": kept["timestamp"], "wall": kept["_wall"], "bg": kept["bg_mgdl"].astype(float)})
    return out, CleaningCounts(
        raw_rows=len(cgm),
        no_reading_dropped=len(cgm) - len(usable),
        clipped_low=int((changed & (usable["bg_mgdl"] == settings.sensor_low)).sum()),
        clipped_high=int((changed & (usable["bg_mgdl"] == settings.sensor_high)).sum()),
        duplicates_dropped=len(usable) - len(kept),
    )


def has_true_time(df: pd.DataFrame) -> bool:
    return "timestamp_utc" in df.columns and bool(df["timestamp_utc"].notna().all())


def true_time(df: pd.DataFrame) -> pd.Series:
    """``timestamp_utc`` when every row has one, otherwise the wall clock."""
    return pd.to_datetime(df["timestamp_utc" if has_true_time(df) else "timestamp"], utc=True)


def true_bounds(
    clean: pd.DataFrame, since: pd.Timestamp, until: pd.Timestamp
) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Move wall-clock bounds to true time, using the nearest readings."""
    if clean.empty:
        return since, until
    behind = clean["ts"] - clean["wall"]
    return since + behind.iloc[0], until + behind.iloc[-1]


def wall_clock(times: pd.DatetimeIndex, clean: pd.DataFrame) -> pd.DatetimeIndex:
    """What the pump's clock showed at each true time, from the latest reading."""
    if clean.empty or not len(times):
        return times
    at = np.searchsorted(clean["ts"].astype("int64").to_numpy(), times.asi8, side="right") - 1
    behind = (clean["ts"] - clean["wall"]).iloc[np.maximum(at, 0)]
    return times - pd.TimedeltaIndex(behind)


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
