"""Daily insulin and carb totals. Definition: docs/decisions/0205."""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd

from core.insulin_delivery import SEGMENT_COLUMNS, basal_segments
from core.metrics.settings import MetricSettings
from core.metrics.windows import local_day_bounds

DAILY_COLUMNS = [
    "date", "basal_units", "bolus_units", "auto_bolus_units", "total_units",
    "carbs_g", "basal_unknown_minutes", "zero_basal_minutes", "complete",
]


def _ns(series: pd.Series) -> np.ndarray:
    return pd.to_datetime(series, utc=True).dt.as_unit("ns").astype("int64").to_numpy()


def _usable(df: pd.DataFrame | None, *columns: str) -> bool:
    return df is not None and not df.empty and set(columns) <= set(df.columns)


def _by_pump(df: pd.DataFrame):
    if "pump_serial" in df.columns:
        return [(k, g) for k, g in df.groupby("pump_serial")]
    return [(None, df)]


def _basal_segments(frames, since, until, settings: MetricSettings) -> pd.DataFrame:
    """Shared delivery segments of every pump, in one frame."""
    basal, suspension = frames.get("basal"), frames.get("suspension")
    parts = []
    if _usable(basal, "timestamp", "commanded_rate"):
        # A day of lead-in finds the rate already running at the start.
        ts = pd.to_datetime(basal["timestamp"], utc=True)
        basal = basal[(ts >= since - pd.Timedelta(days=1)) & (ts < until)]
        for pump, rows in _by_pump(basal.dropna(subset=["timestamp", "commanded_rate"])):
            sus = suspension
            if pump is not None and _usable(sus, "pump_serial"):
                sus = sus[sus["pump_serial"] == pump]
            seg = basal_segments(
                rows, sus, since, until, max_hold_minutes=settings.basal_max_hold_minutes
            )
            parts.append(seg[seg["state"] != "unknown"])
    if not parts:
        return pd.DataFrame(columns=SEGMENT_COLUMNS)
    return pd.concat(parts, ignore_index=True)


def _covered(start: np.ndarray, end: np.ndarray) -> float:
    """Length of the union of intervals, so two pumps are not counted twice."""
    total, reach = 0, None
    for lo, hi in sorted(zip(start.tolist(), end.tolist())):
        if reach is None or lo > reach:
            total, reach = total + hi - lo, hi
        elif hi > reach:
            total, reach = total + hi - reach, hi
    return float(total)


def daily_insulin(
    frames: dict[str, pd.DataFrame],
    *,
    days: list[dt.date],
    tz: str,
    settings: MetricSettings,
) -> pd.DataFrame:
    """One row per local day; ``days`` must be consecutive. ``complete`` marks days fit for averaging."""
    since, until = (
        pd.Timestamp(local_day_bounds(days[0], tz=tz)[0]),
        pd.Timestamp(local_day_bounds(days[-1], tz=tz)[1]),
    )
    seg = _basal_segments(frames, since, until, settings)
    seg_start = seg_end = np.array([], dtype="int64")
    if not seg.empty:
        seg_start, seg_end = _ns(seg["start"]), _ns(seg["end"])
    rate = seg["rate_u_per_hr"].to_numpy(dtype=float)
    bolus, requests = frames.get("bolus"), frames.get("requests")
    bolus_ns = units = is_auto = None
    if _usable(bolus, "timestamp", "insulin_units"):
        bolus_ns = _ns(bolus["timestamp"])
        units = bolus["insulin_units"].astype(float).fillna(0).to_numpy()
        is_auto = _auto_mask(bolus, requests)
    carb_ns = carbs = None
    if _usable(requests, "timestamp", "carbs_g"):
        carb_ns = _ns(requests["timestamp"])
        carbs = pd.to_numeric(requests["carbs_g"], errors="coerce").fillna(0).to_numpy(float)

    rows = []
    for day in days:
        lo, hi = (pd.Timestamp(t).value for t in local_day_bounds(day, tz=tz))
        a, b = np.maximum(seg_start, lo), np.minimum(seg_end, hi)
        inside = b > a
        a, b, r = a[inside], b[inside], rate[inside]
        basal_units = float((r * (b - a)).sum() / 3.6e12)
        known_min = _covered(a, b) / 60e9
        zero_min = _covered(a[r == 0], b[r == 0]) / 60e9
        length = (hi - lo) / 60e9

        bolus_units = auto_units = 0.0
        if bolus_ns is not None:
            m = (bolus_ns >= lo) & (bolus_ns < hi)
            bolus_units, auto_units = float(units[m].sum()), float(units[m & is_auto].sum())
        carbs_g = 0.0
        if carb_ns is not None:
            carbs_g = float(carbs[(carb_ns >= lo) & (carb_ns < hi)].sum())
        rows.append(
            {
                "date": day,
                "basal_units": basal_units,
                "bolus_units": bolus_units,
                "auto_bolus_units": auto_units,
                "total_units": basal_units + bolus_units,
                "carbs_g": carbs_g,
                "basal_unknown_minutes": max(length - known_min, 0.0),
                "zero_basal_minutes": zero_min,
                "complete": 100 * known_min / length >= settings.insulin_day_min_known_pct,
            }
        )
    return pd.DataFrame(rows, columns=DAILY_COLUMNS)


def _auto_mask(bolus: pd.DataFrame, requests: pd.DataFrame | None) -> np.ndarray:
    keys = [k for k in ("pump_serial", "bolus_id") if k in bolus.columns]
    if "bolus_id" not in keys or not _usable(requests, "bolus_source", *keys):
        return np.zeros(len(bolus), dtype=bool)
    auto = requests.loc[requests["bolus_source"] == "auto", keys]
    wanted = set(auto.itertuples(index=False, name=None))
    return np.array(
        [k in wanted for k in bolus[keys].itertuples(index=False, name=None)], dtype=bool
    )
