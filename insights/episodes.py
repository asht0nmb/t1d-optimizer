"""Turn glucose and carb entries into lows and meals."""

from __future__ import annotations

import numpy as np
import pandas as pd

from insights.config import InsightsConfig
from insights.tables import Frames

_STEP = pd.Timedelta(minutes=5)
_RUN = 3  # three five-minute readings span the 15 minutes in the consensus definition
_MAX_GAP = pd.Timedelta(minutes=30)
_MEAL_COLUMNS = [
    "meal_start", "carbs_g", "bg_start", "peak_rise", "minutes_to_range",
    "returned_to_range", "minutes_since_prev_meal", "minutes_to_next_meal",
    "pre_rise", "coverage_ok",
]


def low_episodes(glucose: pd.Series, low: float) -> pd.DataFrame:
    """Lows of at least 15 minutes, ending after 15 minutes back at or above ``low``."""
    rows, start, below, above, last = [], None, 0, 0, None
    run_start, nadir = None, np.inf

    def close(end):
        rows.append({"start": start, "end": end, "nadir": nadir})

    for ts, bg in glucose.items():
        if last is not None and ts - last > _MAX_GAP:
            if start is not None:
                close(last + _STEP)
            start, below, above, nadir = None, 0, 0, np.inf
        if bg < low:
            if below == 0 and start is None:
                run_start, nadir = ts, np.inf
            below, above = below + 1, 0
            nadir = min(nadir, bg)
            if below == _RUN and start is None:
                start = run_start
        else:
            above, below = above + 1, 0
            if start is not None and above == _RUN:
                close(ts - (_RUN - 1) * _STEP)
                start, above, nadir = None, 0, np.inf
        last = ts
    if start is not None:
        close(last + _STEP)
    return pd.DataFrame(rows, columns=["start", "end", "nadir"])


def meals(frames: Frames, cfg: InsightsConfig) -> pd.DataFrame:
    """One row per meal, where a meal is carbs entered, not a bolus label.

    ``coverage_ok`` is False when glucose is missing for much of the window or
    when insulin delivery stopped for a reason other than Control-IQ's own
    low-glucose suspend, since such a meal says little about meals in general.
    """
    req = frames.requests
    if req.empty or "carbs_g" not in req.columns:
        return pd.DataFrame(columns=_MEAL_COLUMNS)
    req = req[pd.to_numeric(req["carbs_g"], errors="coerce") > 0]
    if req.empty:
        return pd.DataFrame(columns=_MEAL_COLUMNS)

    gap = req["timestamp"].diff() > pd.Timedelta(minutes=cfg.meal_merge_minutes)
    grouped = req.groupby(gap.cumsum())
    meal = pd.DataFrame(
        {"meal_start": grouped["timestamp"].first(), "carbs_g": grouped["carbs_g"].sum()}
    )
    meal = meal[meal["carbs_g"] >= cfg.min_meal_carbs].reset_index(drop=True)
    since_prev = meal["meal_start"].diff().dt.total_seconds() / 60
    meal["minutes_since_prev_meal"] = since_prev
    meal["minutes_to_next_meal"] = since_prev.shift(-1)
    if meal.empty:
        return pd.DataFrame(columns=_MEAL_COLUMNS)
    stopped = _stopped_spans(frames.suspension)
    response = [_response(t, frames.glucose, stopped, cfg) for t in meal["meal_start"]]
    return meal.join(pd.DataFrame(response))[_MEAL_COLUMNS]


def _stopped_spans(suspension: pd.DataFrame) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    if suspension.empty or "resume_timestamp" not in suspension.columns:
        return []
    s = suspension
    if "suspend_reason" in s.columns:
        s = s[s["suspend_reason"] != "plgs_auto"]
    # A suspension that never paired with a resume has an unknown end, so it is
    # not used here rather than being treated as endless.
    s = s.dropna(subset=["resume_timestamp"])
    return list(zip(s["suspend_timestamp"], s["resume_timestamp"]))


def _response(t: pd.Timestamp, glucose: pd.Series, stopped, cfg: InsightsConfig) -> dict:
    window = pd.Timedelta(minutes=cfg.meal_window_minutes)
    after = glucose[(glucose.index >= t) & (glucose.index < t + window)]
    out = {
        "bg_start": np.nan, "peak_rise": np.nan, "minutes_to_range": np.nan,
        "returned_to_range": False, "pre_rise": np.nan, "coverage_ok": False,
    }
    start = _near(glucose, t)
    if after.empty or np.isnan(start):
        return out
    peak_at = after.idxmax()
    out["bg_start"], out["peak_rise"] = start, float(after.max() - start)
    out["pre_rise"] = start - _near(glucose, t - pd.Timedelta(minutes=30))
    if after.max() <= cfg.high:
        out["minutes_to_range"], out["returned_to_range"] = 0.0, True
    else:
        back = after[(after.index > peak_at) & (after <= cfg.high)]
        if len(back):
            out["minutes_to_range"] = (back.index[0] - t).total_seconds() / 60
            out["returned_to_range"] = True
    off = sum(
        max((min(b, t + window) - max(a, t)).total_seconds() / 60, 0) for a, b in stopped
    )
    expected = cfg.meal_window_minutes / 5
    out["coverage_ok"] = len(after) / expected >= cfg.min_block_coverage and off < 30
    return out


def _near(glucose: pd.Series, t: pd.Timestamp) -> float:
    """Last reading in the 15 minutes up to ``t``, or NaN."""
    s = glucose[(glucose.index > t - pd.Timedelta(minutes=15)) & (glucose.index <= t)]
    return float(s.iloc[-1]) if len(s) else np.nan
