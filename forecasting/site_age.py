"""Glucose by day of infusion-set wear, compared within each set.

Each set (one site-change event to the next) is compared only with itself, so a
set that ran high from the start is not compared with one that ran low. Within
a set, glucose for each wear day is the mean of its 6-hour time-of-day blocks,
so a wear day that happens to cover more evening hours is not penalised. The
interval comes from resampling whole sets. See record 0306.
"""

from __future__ import annotations

import warnings
from itertools import pairwise

import numpy as np
import pandas as pd


def wear_day_table(g: pd.DataFrame, changes: pd.DatetimeIndex, timezone: str, min_days: float = 2.0,
                   max_days: float = 7.0, block_hours: int = 6, drop_last_hours: float = 12.0) -> pd.DataFrame:
    """One row per set and one column per day of wear: time-of-day-balanced mean glucose.

    The last ``drop_last_hours`` before each change are left out: a set is often
    changed because it is failing, and those hours would make late wear days look
    worse for a reason that is not wear.
    """
    changes = pd.DatetimeIndex(changes).sort_values()
    bg = g["bg"].where(~g["suspect"])
    block = np.asarray(g.index.tz_convert(timezone).hour // block_hours)
    rows = {}
    for a, b in pairwise(changes):
        length = (b - a) / pd.Timedelta(days=1)
        if not min_days <= length <= max_days:
            continue
        m = np.asarray((g.index >= a) & (g.index < b - pd.Timedelta(hours=drop_last_hours)))
        day = ((g.index[m] - a) / pd.Timedelta(days=1)).astype(int)
        s = pd.DataFrame({"bg": bg.to_numpy()[m], "day": day, "block": block[m]})
        rows[a] = s.groupby(["day", "block"])["bg"].mean().groupby("day").mean()
    return pd.DataFrame(rows).T.sort_index()


def wear_effect(table: pd.DataFrame, reps: int = 2000, seed: int = 0) -> pd.DataFrame:
    """Mean change from wear day 0 within each set, with a 95% interval over sets."""
    diff = table.sub(table[0], axis=0)
    rng = np.random.default_rng(seed)
    pick = rng.integers(0, len(diff), (reps, len(diff)))
    values = diff.to_numpy(float)
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        boot = np.array([np.nanmean(values[p], axis=0) for p in pick])
    return pd.DataFrame({
        "sets": diff.notna().sum().to_numpy(),
        "change_from_day0": np.nanmean(values, axis=0),
        "low": np.nanpercentile(boot, 2.5, axis=0),
        "high": np.nanpercentile(boot, 97.5, axis=0),
    }, index=pd.Index(diff.columns, name="wear_day"))
