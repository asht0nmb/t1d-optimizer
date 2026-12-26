"""Meals and lows, taken from the metric suite and prepared for comparison."""

from __future__ import annotations

import numpy as np
import pandas as pd

from core.metrics.episodes import find_episodes
from core.metrics.meals import MEAL_COLUMNS, meal_table
from core.metrics.preprocess import clean_cgm, to_grid
from core.metrics.settings import MetricSettings
from insights.config import InsightsConfig
from insights.tables import Frames

# Insulin off for this much of a meal's window makes it unlike other meals.
_MAX_OFF_MINUTES = 30


def low_episodes(frames: Frames, cfg: InsightsConfig, settings: MetricSettings) -> pd.DataFrame:
    """Lows below 70 mg/dL lasting 15 minutes or more (decision 0203)."""
    clean, _ = clean_cgm(frames.raw["cgm"], settings)
    times, grid = to_grid(clean, frames.since, frames.until, settings)
    episodes = find_episodes(times, grid, tz=cfg.tz)
    return episodes[episodes["kind"] == "low"].reset_index(drop=True)


def meals(frames: Frames, cfg: InsightsConfig, settings: MetricSettings) -> pd.DataFrame:
    """The suite's meal table plus what comparisons need.

    Adds ``pre_rise``, the climb in the 30 minutes before the bolus. Meals with
    insulin off for part of the window, other than Control-IQ's own low-glucose
    suspend, have ``coverage_ok`` set to False.
    """
    table = meal_table(
        frames.raw["requests"], frames.raw["cgm"], tz=cfg.tz, high=cfg.high, settings=settings,
        bolus=frames.raw["bolus"],
    )
    if table.empty:
        return pd.DataFrame(columns=[*MEAL_COLUMNS, "pre_rise"])
    table = table[table["carbs_g"] >= cfg.min_meal_carbs].reset_index(drop=True)
    stopped = _stopped_spans(frames.raw["suspension"])
    window = pd.Timedelta(minutes=settings.meal_window_minutes)
    off = [
        sum(max((min(b, t + window) - max(a, t)).total_seconds() / 60, 0) for a, b in stopped)
        for t in table["meal_start"]
    ]
    before = [_near(frames.glucose, t - pd.Timedelta(minutes=30)) for t in table["meal_start"]]
    return table.assign(
        coverage_ok=table["coverage_ok"].astype(bool) & (np.array(off) < _MAX_OFF_MINUTES),
        pre_rise=table["bg_start"].astype(float) - before,
    )


def _stopped_spans(suspension: pd.DataFrame) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    if suspension.empty or "resume_timestamp" not in suspension.columns:
        return []
    s = suspension
    if "suspend_reason" in s.columns:
        s = s[s["suspend_reason"] != "plgs_auto"]
    # A suspension that never paired with a resume has an unknown end, so it is
    # not used here rather than being treated as endless.
    s = s.dropna(subset=["resume_timestamp"])
    return list(zip(
        pd.to_datetime(s["suspend_timestamp"], utc=True),
        pd.to_datetime(s["resume_timestamp"], utc=True),
    ))


def _near(glucose: pd.Series, t: pd.Timestamp) -> float:
    """Last reading in the 15 minutes up to ``t``, or NaN."""
    s = glucose[(glucose.index > t - pd.Timedelta(minutes=15)) & (glucose.index <= t)]
    return float(s.iloc[-1]) if len(s) else np.nan
