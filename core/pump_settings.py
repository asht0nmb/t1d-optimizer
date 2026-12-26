"""Recover the pump settings in force when each user bolus was calculated.

The pump's bolus calculator works out ``food = carbs / carb_ratio`` and
``correction = (BG - target) / ISF - IOB`` (floored at zero), and stores the
inputs and outputs of that sum. Solving it backwards gives the correction factor
(ISF) and carb ratio the pump used, without needing the settings themselves.
These are facts about past calculations, not estimates of what the settings
ought to be. See ``docs/decisions/0302-recovered-pump-settings.md``.

Core rules apply: pandas and numpy only, and the caller passes every threshold.
"""

from __future__ import annotations

import pandas as pd

__all__ = ["recover_settings"]


def recover_settings(
    requests: pd.DataFrame,
    *,
    target_mgdl: float,
    max_bg_mgdl: float,
    min_correction_units: float = 0.3,
    min_margin_mgdl: float = 30.0,
    min_food_units: float = 1.0,
) -> pd.DataFrame:
    """Return ``timestamp``, ``isf`` and ``carb_ratio`` for each user bolus where either can be solved.

    ``isf`` is solved only when the correction is at least ``min_correction_units``
    and glucose is at least ``min_margin_mgdl`` above the target, because a small
    correction rounds to the pump's 0.01-unit step and makes the ratio unstable.
    Automatic (Control-IQ) boluses are skipped: their ``bg_mgdl`` is not the
    current reading. Rows where neither value can be solved are dropped.
    """
    cols = ["timestamp", "isf", "carb_ratio"]
    if requests is None or requests.empty:
        return pd.DataFrame(columns=cols)
    r = requests[requests["bolus_source"] != "auto"].copy()
    bg = r["bg_mgdl"].astype(float)
    corr = r["correction_insulin"].astype(float)
    iob = r["iob"].astype(float)
    solvable = (corr >= min_correction_units) & (bg > target_mgdl + min_margin_mgdl) & (bg <= max_bg_mgdl)
    r["isf"] = ((bg - target_mgdl) / (corr + iob)).where(solvable)
    food = r["food_insulin"].astype(float)
    r["carb_ratio"] = (r["carbs_g"].astype(float) / food).where((food >= min_food_units) & (r["carbs_g"] > 0))
    out = r.loc[r["isf"].notna() | r["carb_ratio"].notna(), cols]
    return out.sort_values("timestamp").reset_index(drop=True)
