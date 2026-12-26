"""Post-meal glucose response, one row per meal. Definition: docs/decisions/0206."""

from __future__ import annotations

import numpy as np
import pandas as pd

from core.metrics.preprocess import GRID_MINUTES, clean_cgm, has_true_time, to_grid, true_time
from core.metrics.settings import MetricSettings

MEAL_COLUMNS = [
    "meal_start", "carbs_g", "n_requests", "bolus_units", "bg_start", "peak_bg",
    "peak_rise", "minutes_to_peak", "minutes_to_range", "returned_to_range",
    "minutes_since_prev_meal", "next_meal_in_window", "coverage_pct", "coverage_ok",
]


def _without_true_time(df: pd.DataFrame | None) -> pd.DataFrame | None:
    return None if df is None else df.drop(columns="timestamp_utc", errors="ignore")


def _group_requests(requests: pd.DataFrame, merge_minutes: float) -> list[pd.DataFrame]:
    """Requests with carbs, grouped by distance from the first of each meal."""
    carbs = pd.to_numeric(requests["carbs_g"], errors="coerce").fillna(0)
    rows = requests.assign(carbs_g=carbs)[carbs > 0].copy()
    keys = [k for k in ("pump_serial", "bolus_id") if k in rows.columns]
    if "bolus_id" in keys:
        rows = rows[~rows.duplicated(keys) | rows["bolus_id"].isna()]
    rows["_wall"] = pd.to_datetime(rows["timestamp"], utc=True)
    rows["timestamp"] = true_time(rows)
    rows = rows.dropna(subset=["timestamp"]).sort_values("timestamp").reset_index(drop=True)
    first, groups, n = None, [], -1
    for t in rows["timestamp"]:
        if first is None or (t - first).total_seconds() / 60 > merge_minutes:
            first, n = t, n + 1
        groups.append(n)
    return [g for _, g in rows.groupby(np.array(groups, dtype=int))]


def meal_table(
    requests: pd.DataFrame | None,
    cgm: pd.DataFrame | None,
    *,
    tz: str,
    high: float,
    settings: MetricSettings,
    bolus: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Return one row per meal. ``high`` is the top of the target range."""
    if (
        requests is None
        or requests.empty
        or not {"timestamp", "carbs_g"} <= set(requests.columns)
    ):
        return pd.DataFrame(columns=MEAL_COLUMNS)

    # Meals and glucose must be on one clock: true time only when both have it.
    if cgm is None or not (has_true_time(cgm) and has_true_time(requests)):
        cgm, requests = _without_true_time(cgm), _without_true_time(requests)
    clean, _ = clean_cgm(cgm, settings)
    x = clean["ts"].astype("int64").to_numpy()
    y = clean["bg"].to_numpy(dtype=float)
    window = pd.Timedelta(minutes=settings.meal_window_minutes)
    meals = _group_requests(requests, settings.meal_merge_minutes)
    starts = [g["timestamp"].iloc[0] for g in meals]

    rows = []
    for i, (start, group) in enumerate(zip(starts, meals)):
        t0 = start.as_unit("ns").value
        row = {
            "meal_start": group["_wall"].iloc[0].tz_convert(tz),
            "carbs_g": float(group["carbs_g"].sum()),
            "n_requests": len(group),
            "bolus_units": _delivered(group, bolus),
            "minutes_since_prev_meal": (start - starts[i - 1]).total_seconds() / 60
            if i
            else np.nan,
            "next_meal_in_window": i + 1 < len(starts) and starts[i + 1] < start + window,
        }
        row.update(_response(x, y, t0, window.value, high, settings))
        step = pd.Timedelta(minutes=GRID_MINUTES)
        _, grid = to_grid(clean, start + step, start + window + step, settings)
        row["coverage_pct"] = float(100 * np.mean(~np.isnan(grid)))
        row["coverage_ok"] = (
            row["coverage_pct"] >= settings.meal_min_coverage_pct
            and not np.isnan(row["bg_start"])
        )
        rows.append(row)
    return pd.DataFrame(rows, columns=MEAL_COLUMNS)


def _response(x, y, t0: int, window_ns: int, high: float, settings: MetricSettings) -> dict:
    nan = float("nan")
    out = {
        "bg_start": nan, "peak_bg": nan, "peak_rise": nan, "minutes_to_peak": nan,
        "minutes_to_range": nan, "returned_to_range": False,
    }
    first = int(np.searchsorted(x, t0, side="right"))  # first reading after the meal
    if first and t0 - x[first - 1] <= settings.meal_baseline_max_age_minutes * 60e9:
        out["bg_start"] = float(y[first - 1])
    last = int(np.searchsorted(x, t0 + window_ns, side="right"))
    if last <= first:
        return out
    after, minutes = y[first:last], (x[first:last] - t0) / 60e9
    peak = int(np.argmax(after))
    out["peak_bg"] = float(after[peak])
    out["peak_rise"] = out["peak_bg"] - out["bg_start"]
    out["minutes_to_peak"] = float(minutes[peak])
    back = np.flatnonzero(after[peak:] <= high)
    if after[peak] <= high:
        out["minutes_to_range"], out["returned_to_range"] = 0.0, True
    elif back.size:
        out["minutes_to_range"] = float(minutes[peak + back[0]])
        out["returned_to_range"] = True
    return out


def _delivered(group: pd.DataFrame, bolus: pd.DataFrame | None) -> float:
    keys = [k for k in ("pump_serial", "bolus_id") if k in group.columns]
    if (
        bolus is None
        or bolus.empty
        or "bolus_id" not in keys
        or not {*keys, "insulin_units"} <= set(bolus.columns)
    ):
        return float("nan")
    match = group[keys].merge(bolus[[*keys, "insulin_units"]], on=keys)
    return float(match["insulin_units"].astype(float).sum()) if len(match) else float("nan")
