"""Recover the pump settings in force when each bolus was calculated.

The pump's calculator does ``food = carbs / CR`` and
``correction = (BG - target) / ISF - IOB`` (floored at zero). Both inputs and
outputs are stored, so the settings can be solved for. These are facts about
past calculations, not estimates of what the settings ought to be.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from core.pump_settings import recover_settings as _recover
from forecasting.config import ForecastConfig


def recover_settings(requests: pd.DataFrame, cfg: ForecastConfig) -> pd.DataFrame:
    """One row per user bolus where the ISF and/or carb ratio can be solved."""
    return _recover(requests, target_mgdl=cfg.correction_target_mgdl, max_bg_mgdl=cfg.valid_bg_max)


def settings_on_grid(settings: pd.DataFrame, index: pd.DatetimeIndex, recent: int = 5) -> pd.DataFrame:
    """Causal step series: median of the last ``recent`` recovered values."""
    out = pd.DataFrame(index=index)
    for col in ("isf", "carb_ratio"):
        s = settings.dropna(subset=[col]).set_index("timestamp")[col]
        if s.empty:
            out[col] = np.nan
            continue
        s = s.rolling(recent, min_periods=1).median()
        s.index = pd.DatetimeIndex(s.index).tz_convert("UTC")
        s = s[~s.index.duplicated(keep="last")]
        out[col] = s.reindex(index, method="ffill")
    return out
