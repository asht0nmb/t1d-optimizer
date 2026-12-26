"""Daily insulin and carb totals. Definition: docs/decisions/0205."""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd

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


def _basal_spans(basal, suspension, hold_ns: int) -> list[tuple[np.ndarray, ...]]:
    """Per pump: ``(start, end, rate, suspension starts, suspension ends)``."""
    spans = []
    if not _usable(basal, "timestamp", "commanded_rate"):
        return spans
    for pump, rows in _by_pump(basal):
        rows = rows.dropna(subset=["timestamp", "commanded_rate"]).sort_values("timestamp")
        if rows.empty:
            continue
        start = _ns(rows["timestamp"])
        rate = rows["commanded_rate"].astype(float).to_numpy()
        following = np.append(start[1:], start[-1] + hold_ns)
        end = np.minimum(following, start + hold_ns)
        if "rate_source" in rows.columns:
            stopped = rows["rate_source"].eq("suspended").to_numpy() & (rate == 0)
            end = np.where(stopped, following, end)
        s0 = s1 = np.array([], dtype="int64")
        if _usable(suspension, "suspend_timestamp", "resume_timestamp"):
            sus = suspension.dropna(subset=["suspend_timestamp", "resume_timestamp"])
            if pump is not None and "pump_serial" in sus.columns:
                sus = sus[sus["pump_serial"] == pump]
            if not sus.empty:
                s0, s1 = _merge(_ns(sus["suspend_timestamp"]), _ns(sus["resume_timestamp"]))
        spans.append((start, end, rate, s0, s1))
    return spans


def _merge(a: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    merged: list[list[int]] = []
    for lo, hi in sorted(zip(a.tolist(), b.tolist())):
        if merged and lo <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], hi)
        else:
            merged.append([lo, hi])
    arr = np.array(merged, dtype="int64")
    return arr[:, 0], arr[:, 1]


def _suspended_before(t: np.ndarray, s0: np.ndarray, s1: np.ndarray) -> np.ndarray:
    """Total suspended nanoseconds before each instant ``t``."""
    if not s0.size:
        return np.zeros(len(t), dtype="int64")
    done = np.concatenate([[0], np.cumsum(s1 - s0)])
    i = np.searchsorted(s0, t, side="right")
    prev = np.maximum(i - 1, 0)
    return np.where(i > 0, done[prev] + np.minimum(t, s1[prev]) - s0[prev], 0)


def _covered(intervals: list[tuple[np.ndarray, np.ndarray]]) -> float:
    a = np.concatenate([i[0] for i in intervals]) if intervals else np.array([])
    if not a.size:
        return 0.0
    lo, hi = _merge(a, np.concatenate([i[1] for i in intervals]))
    return float((hi - lo).sum())


def daily_insulin(
    frames: dict[str, pd.DataFrame],
    *,
    days: list[dt.date],
    tz: str,
    settings: MetricSettings,
) -> pd.DataFrame:
    """One row per local day. ``complete`` marks days fit for averaging."""
    spans = _basal_spans(
        frames.get("basal"),
        frames.get("suspension"),
        int(settings.basal_max_hold_minutes * 60e9),
    )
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
        basal_units = 0.0
        known, zero = [], []
        for start, end, rate, s0, s1 in spans:
            a, b = np.maximum(start, lo), np.minimum(end, hi)
            m = b > a
            a, b, r = a[m], b[m], rate[m]
            off = _suspended_before(b, s0, s1) - _suspended_before(a, s0, s1)
            basal_units += float((r * (b - a - off)).sum() / 3.6e12)
            known.append((a, b))
            zero.append((a[r == 0], b[r == 0]))
            sa, sb = np.maximum(s0, lo), np.minimum(s1, hi)
            sm = sb > sa
            known.append((sa[sm], sb[sm]))
            zero.append((sa[sm], sb[sm]))
        known_min, zero_min = _covered(known) / 60e9, _covered(zero) / 60e9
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
