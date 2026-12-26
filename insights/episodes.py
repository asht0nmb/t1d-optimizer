"""Meals and lows, taken from the metric suite and prepared for comparison."""

from __future__ import annotations

import numpy as np
import pandas as pd

from core.metrics.episodes import find_episodes
from core.metrics.meals import MEAL_COLUMNS, meal_table
from core.metrics.preprocess import clean_cgm, to_grid
from core.metrics.settings import MetricSettings
from insights.config import HIGH, InsightsConfig
from insights.tables import Frames


def low_episodes(frames: Frames, cfg: InsightsConfig, settings: MetricSettings) -> pd.DataFrame:
    """Lows below 70 mg/dL lasting 15 minutes or more (decision 0203).

    ``lowest`` is the lowest actual reading. The suite's own extreme comes from
    interpolated five-minute points, which can miss the true minimum.
    """
    clean, _ = clean_cgm(frames.raw["cgm"], settings)
    # Time of day matters here, so work on the pump's own clock.
    clean = clean.assign(ts=clean["wall"]).sort_values("ts").drop_duplicates("ts")
    times, grid = to_grid(clean, frames.since, frames.until, settings)
    episodes = find_episodes(times, grid, tz=cfg.tz)
    lows = episodes[episodes["kind"] == "low"].reset_index(drop=True)
    lowest = [
        clean.loc[(clean["ts"] >= r.start) & (clean["ts"] <= r.end), "bg"].min()
        for r in lows.itertuples()
    ]
    return lows.assign(lowest=pd.Series(lowest, dtype=float).fillna(lows["extreme_bg"]))


def meals(frames: Frames, cfg: InsightsConfig, settings: MetricSettings) -> pd.DataFrame:
    """The suite's meal table plus what comparisons need.

    Adds ``pre_rise``, the climb in the 30 minutes before the bolus. Meals with
    insulin off for part of the window, other than Control-IQ's own low-glucose
    suspend, have ``coverage_ok`` set to False.
    """
    window = pd.Timedelta(minutes=settings.meal_window_minutes)
    table = meal_table(
        frames.raw["requests"], frames.raw["cgm"], tz=cfg.tz, high=HIGH, settings=settings,
        bolus=frames.raw["bolus"],
    )
    # Drop small entries, then work out the neighbours again without them.
    table = table[table["carbs_g"] >= cfg.min_meal_carbs].reset_index(drop=True)
    if table.empty:
        return pd.DataFrame(columns=[*MEAL_COLUMNS, "pre_rise"])
    gap = table["meal_start"].diff()
    stopped = _stopped_spans(frames.raw["suspension"], window)
    off = [
        sum(max((min(b, t + window) - max(a, t)).total_seconds() / 60, 0) for a, b in stopped)
        for t in table["meal_start"]
    ]
    before = [_near(frames.glucose, t - pd.Timedelta(minutes=30)) for t in table["meal_start"]]
    return table.assign(
        minutes_since_prev_meal=gap.dt.total_seconds() / 60,
        next_meal_in_window=gap.shift(-1) < window,
        coverage_ok=table["coverage_ok"].astype(bool)
        & (np.array(off) < cfg.max_insulin_off_minutes),
        pre_rise=table["bg_start"].astype(float) - before,
    )


def carb_times(frames: Frames, cfg: InsightsConfig) -> pd.Series:
    """When any carbs were entered, however few."""
    r = frames.raw["requests"]
    if r.empty or not {"timestamp", "carbs_g"} <= set(r.columns):
        return pd.Series(dtype=f"datetime64[us, {cfg.tz}]")
    ate = pd.to_numeric(r["carbs_g"], errors="coerce") > 0
    return pd.to_datetime(r.loc[ate, "timestamp"], utc=True).dt.tz_convert(cfg.tz)


def _stopped_spans(suspension: pd.DataFrame, window: pd.Timedelta) -> list[tuple]:
    if suspension.empty or "resume_timestamp" not in suspension.columns:
        return []
    s = suspension
    if "suspend_reason" in s.columns:
        s = s[s["suspend_reason"].astype(object).ne("plgs_auto")]
    start = pd.to_datetime(s["suspend_timestamp"], utc=True)
    end = pd.to_datetime(s["resume_timestamp"], utc=True)
    # With no resume recorded the end is unknown, so allow for one meal window.
    return list(zip(start, end.fillna(start + window)))


def _near(glucose: pd.Series, t: pd.Timestamp) -> float:
    """Last reading in the 15 minutes up to ``t``, or NaN."""
    s = glucose[(glucose.index > t - pd.Timedelta(minutes=15)) & (glucose.index <= t)]
    return float(s.iloc[-1]) if len(s) else np.nan
