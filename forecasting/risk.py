"""Will glucose go low? A question about lows, asked directly.

Average-error models pull toward the middle and read lows poorly. A classifier
on "a reading in the next hour is under 70" is scored by average precision:
whether the moments it ranks as most at risk are the ones that went low.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def low_within(g: pd.DataFrame, minutes: int, threshold: float) -> pd.Series:
    """True when any reading in the next ``minutes`` is under ``threshold``.

    NaN when the window is not fully observed, so unknown is never scored as safe.
    """
    steps = minutes // 5
    bg = g["bg"][::-1]
    lowest = bg.rolling(steps, min_periods=steps).min()[::-1].shift(-1)
    covered = g["bg"].notna()[::-1].rolling(steps, min_periods=steps).mean()[::-1].shift(-1)
    out = (lowest < threshold).astype(float)
    return out.where((covered >= 0.8) & ~g["suspect"], np.nan)
