"""Retrospective episodes: stretches of glucose rise that the insulin and carb model does not explain.

The per-step unexplained change (observed change minus the modelled effect of
insulin and of logged carbs) is first measured against its own trailing 24-hour
median, because over long periods it runs above zero (see the README). The excess
is summed over a window; when the sum passes a threshold an episode opens. Each
episode is then checked against logged carbs nearby, so the output separates
rises with carbs logged from rises without. These are observations with no claim
about cause: an unlogged meal, a failing site, illness and stress all look alike.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from forecasting.config import PatternConfig
from forecasting.evaluate import episodes as _runs


def excess_unexplained(g: pd.DataFrame, column: str = "unexplained") -> pd.Series:
    """Per-step change in ``column`` above its trailing 24-hour median."""
    u = g[column]
    return u - u.rolling(288, min_periods=144).median()


def unexplained_rises(g: pd.DataFrame, cfg: PatternConfig) -> pd.DataFrame:
    """One row per episode, with the carbs and override insulin around it."""
    steps = cfg.rise_window_minutes // 5
    excess = excess_unexplained(g)
    summed = excess.rolling(steps, min_periods=steps).sum()
    flag = (summed >= cfg.rise_deviation_mgdl).to_numpy() & ~g["suspect"].to_numpy()
    back, fwd = cfg.carb_lookback_minutes // 5, cfg.carb_lookahead_minutes // 5
    rows = []
    for a, b in _runs(flag, cfg.rise_merge_minutes // 5):
        start = max(0, a - steps + 1)
        window = slice(max(0, start - back), min(len(g), b + fwd + 1))
        carbs = float(g["carbs"].to_numpy()[window].sum())
        rows.append({
            "start": g.index[start],
            "peak": g.index[a + int(np.nanargmax(summed.to_numpy()[a : b + 1]))],
            "end": g.index[b],
            "rise_mgdl": float(np.nanmax(summed.to_numpy()[a : b + 1])),
            "bg_start": float(g["bg"].ffill(limit=3).to_numpy()[start]),
            "bg_peak": float(np.nanmax(g["bg"].to_numpy()[start : b + 1])),
            "carbs_g": carbs,
            "override_u": float(g["override_u"].to_numpy()[window].sum()),
            "bolus_u": float(g["bolus"].to_numpy()[window].sum()),
            "logged": carbs > 0,
        })
    return pd.DataFrame(rows, columns=["start", "peak", "end", "rise_mgdl", "bg_start", "bg_peak",
                                       "carbs_g", "override_u", "bolus_u", "logged"])
