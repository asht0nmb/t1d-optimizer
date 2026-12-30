"""Likely meals hidden behind zero-carb override boluses (record 0308).

An override bolus with no carbs entered can be insulin for food that was never
logged, or a larger correction because the user expected insulin to act less than
usual: resistance while high, ketones, illness or a failing site. Both leave glucose
higher than the insulin model expects, so the excess alone cannot tell them apart.
The shape of the curve helps: unlogged food usually makes glucose rise, while
insulin that acts less makes it fall less than predicted. Only a flagged bolus
followed by a rise is called food-like. This module sums the
deviation (observed change minus modelled insulin effect, measured against its own
trailing 24-hour median, as in record 0304) over the window after each bolus and
converts it to grams with the carb sensitivity ISF / carb ratio at that time.

The same quantity is computed for two groups whose answer is known from the log:
user boluses with carbs (the meal reference) and zero-carb user boluses given while
high (the correction control). They set how often the flag fires for real meals and
for non-meals, and `hidden_meal_share` turns the override flag rate into an estimate
of the share of overrides that carried food. Overrides are chosen by the user, often
because insulin seemed to be working less, and the controls are not, so that share is
an upper bound on food, not an estimate of it. Every value here is a retrospective
observation about the data, never a dosing judgment.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from forecasting.config import PatternConfig
from forecasting.episodes import excess_unexplained

COLUMNS = ["time", "group", "bg_start", "excess_deviation_mgdl", "implied_carbs_g",
           "isolated", "usable", "rise_mgdl", "food_like"]


def bolus_groups(requests: pd.DataFrame, cfg: PatternConfig) -> pd.Series:
    """Label each bolus request: zero_carb_override, meal, correction or other."""
    carbs = requests["carbs_g"].fillna(0.0)
    source = requests["bolus_source"]
    group = pd.Series("other", index=requests.index)
    group[(source == "override") & (carbs <= 0)] = "zero_carb_override"
    group[(source == "user") & (carbs >= cfg.meal_min_carbs_g)] = "meal"
    group[(source == "user") & (carbs <= 0)
          & (requests["bg_mgdl"] >= cfg.correction_min_bg_mgdl)] = "correction"
    return group


def implied_carbs(g: pd.DataFrame, requests: pd.DataFrame, cfg: PatternConfig) -> pd.DataFrame:
    """One row per bolus in a known group, with the carbs its aftermath implies.

    The window is the ``override_horizon_minutes`` of steps after the step that holds
    the bolus. ``isolated`` is true when no carbs were logged from
    ``override_isolation_minutes`` before the bolus to the end of the window, other
    than the bolus's own carbs. ``usable`` also needs no suspect step, at most
    ``override_max_missing_steps`` steps without a deviation value, and a carb
    sensitivity at the bolus.

    ``rise_mgdl`` is the highest reading in the ``override_rise_minutes`` after the
    bolus minus the reading at it. ``food_like`` is true for a usable bolus that is
    flagged (implied carbs at or above ``override_implied_carbs_g``) and whose
    ``rise_mgdl`` is at least ``override_rise_mgdl``. A flagged bolus without a rise
    is glucose falling less than the dose predicts, which food does not explain
    better than insulin acting less.
    """
    groups = bolus_groups(requests, cfg)
    keep = groups != "other"
    req, groups = requests[keep], groups[keep]
    steps = cfg.override_horizon_minutes // 5
    back = cfg.override_isolation_minutes // 5
    excess = excess_unexplained(g, "deviation").to_numpy()
    carbs, suspect = g["carbs"].to_numpy(), g["suspect"].to_numpy()
    bg = g["bg"].to_numpy()
    csf = (g["isf"] / g["carb_ratio"]).to_numpy()
    rise_steps = cfg.override_rise_minutes // 5
    positions = g.index.searchsorted(req["timestamp"], side="left")
    rows = []
    for (_, r), group, k in zip(req.iterrows(), groups, positions):
        lo, hi = k + 1, k + 1 + steps
        if k - back < 0 or hi > len(g):
            rows.append([r["timestamp"], group, np.nan, np.nan, np.nan, False, False,
                         np.nan, False])
            continue
        window = excess[lo:hi]
        own = float(r["carbs_g"] or 0.0)
        isolated = bool(abs(carbs[k - back : hi].sum() - own) < 1e-9)
        sens = csf[k]
        usable = (isolated and not suspect[k - back : hi].any()
                  and int(np.isnan(window).sum()) <= cfg.override_max_missing_steps
                  and bool(np.isfinite(sens) and sens > 0))
        dev = float(np.nansum(window))
        grams = dev / sens if usable else np.nan
        after = bg[lo : lo + rise_steps]
        rise = float(np.nanmax(after) - bg[k]) if np.isfinite(after).any() else np.nan
        food_like = bool(usable and grams >= cfg.override_implied_carbs_g
                         and np.isfinite(rise) and rise >= cfg.override_rise_mgdl)
        rows.append([r["timestamp"], group, float(bg[k]), dev, grams, isolated, usable,
                     rise, food_like])
    return pd.DataFrame(rows, columns=COLUMNS)


def flag_rates(table: pd.DataFrame, cfg: PatternConfig) -> pd.Series:
    """Share of usable events in each group at or above the implied-carbs threshold."""
    used = table[table["usable"]]
    return (used["implied_carbs_g"] >= cfg.override_implied_carbs_g).groupby(used["group"]).mean()


def hidden_meal_share(override_rate: float, meal_rate: float, correction_rate: float) -> float:
    """Share of overrides carrying food, if they are a mix of meals and corrections.

    Solves override_rate = p * meal_rate + (1 - p) * correction_rate for p, clipped to
    [0, 1]. NaN when the two reference rates are equal, since then nothing separates them.
    """
    spread = meal_rate - correction_rate
    if not np.isfinite(spread) or abs(spread) < 1e-12:
        return float("nan")
    return float(np.clip((override_rate - correction_rate) / spread, 0.0, 1.0))
