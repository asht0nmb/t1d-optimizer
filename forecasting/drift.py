"""Day-level drift outside meals, after oref's autosens.

autosens takes the median deviation over steps with no carbs being absorbed.
This keeps that idea and drops the parts that serve dosing: no clamping, no
conversion to a basal or ISF change. The output is mg/dL per hour that insulin
does not account for outside meals, per local day. See record 0307.
"""

from __future__ import annotations

import pandas as pd


def non_meal_drift(g: pd.DataFrame, timezone: str, carb_free_minutes: int = 180, min_steps: int = 96) -> pd.DataFrame:
    """Median non-meal deviation per local day, in mg/dL per hour.

    A step counts when no carbs were logged in the last ``carb_free_minutes``,
    under 1 g is still being absorbed, the step is not suspect, and deviation
    is known. As in autosens, a positive deviation below 80 mg/dL counts as 0,
    because a rise out of a low is usually treated, not unexplained. Days with
    fewer than ``min_steps`` counted steps (8 hours) are left out.
    """
    recent = g["carbs"].rolling(carb_free_minutes // 5, min_periods=1).sum()
    ok = (recent == 0) & (g["cob"] < 1) & ~g["suspect"] & g["deviation"].notna() & g["bg"].notna()
    dev = g["deviation"].mask((g["bg"] < 80) & (g["deviation"] > 0), 0.0)
    day = g.index.tz_convert(timezone).strftime("%Y-%m-%d")
    out = pd.DataFrame({"day": day[ok.to_numpy()], "dev": dev[ok].to_numpy()}).groupby("day")["dev"].agg(["median", "count"])
    out = out[out["count"] >= min_steps]
    return pd.DataFrame({"drift_mgdl_per_hour": out["median"] * 12, "steps": out["count"]})


def persistence(drift: pd.Series, lags=(1, 7)) -> dict[str, float]:
    """How much today's drift says about later days: correlation at each lag in days.

    Low values mean the day-level number is mostly noise, whatever it looks like.
    """
    s = drift.copy()
    s.index = pd.to_datetime(s.index)
    s = s.asfreq("D")
    out = {f"day_{k}": float(s.corr(s.shift(-k))) for k in lags}
    week = s.rolling(7, min_periods=5).median()
    out["week_to_next_week"] = float(week.corr(week.shift(-7)))
    return out
