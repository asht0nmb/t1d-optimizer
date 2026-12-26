"""Causal feature sets, nested so each step's added value can be measured.

``cgm``      glucose history and clock time only
``insulin``  plus raw insulin and carb totals over recent windows
``physio``   plus IOB, COB, deviation and the effect of doses already given
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from forecasting.config import ForecastConfig
from forecasting.physiology import carb_fraction_left, iob_fraction, remaining

LAGS = (1, 2, 3, 4, 5, 6, 9, 12, 18, 24, 36)
WINDOWS = ((0, 6), (6, 12), (12, 24), (24, 48), (48, 72))


def _window_sum(x: pd.Series, a: int, b: int) -> pd.Series:
    """Sum over steps ``k-b+1 .. k-a``."""
    c = x.cumsum()
    return c.shift(a, fill_value=0.0) - c.shift(b, fill_value=0.0)


def cgm_features(g: pd.DataFrame, cfg: ForecastConfig) -> pd.DataFrame:
    f = pd.DataFrame(index=g.index)
    bg = g["bg"].ffill(limit=cfg.bg_fill_steps)
    f["bg"] = bg
    for k in LAGS:
        f[f"d{k}"] = bg - bg.shift(k)
    f["accel"] = (bg - bg.shift(3)) - (bg.shift(3) - bg.shift(6))
    for name, w in (("1h", 12), ("3h", 36), ("24h", 288)):
        r = bg.rolling(w, min_periods=w // 2)
        f[f"mean_{name}"], f[f"sd_{name}"] = r.mean() - bg, r.std()
    f["max_3h"], f["min_3h"] = bg.rolling(36, min_periods=18).max() - bg, bg.rolling(36, min_periods=18).min() - bg
    local = g.index.tz_convert(cfg.timezone)
    hour = np.asarray(local.hour + local.minute / 60)
    f["sin_h"], f["cos_h"] = np.sin(2 * np.pi * hour / 24), np.cos(2 * np.pi * hour / 24)
    f["weekend"] = np.asarray(local.dayofweek >= 5, float)
    return f


def insulin_features(g: pd.DataFrame) -> pd.DataFrame:
    f = pd.DataFrame(index=g.index)
    for a, b in WINDOWS:
        for col in ("bolus", "carbs", "basal_u"):
            f[f"{col}_{a * 5}_{b * 5}"] = _window_sum(g[col], a, b)
    f["override_0_60"] = _window_sum(g["override_u"], 0, 12)
    f["sleeping"] = (g["mode"] == "sleeping").astype(float)
    f["exercising"] = (g["mode"] == "exercising").astype(float)
    return f


def physio_features(g: pd.DataFrame, cfg: ForecastConfig, horizon: int) -> pd.DataFrame:
    """Features for one horizon in minutes. Doses after now are never used."""
    f = pd.DataFrame(index=g.index)
    dose = (g["bolus"] + g["net_basal_u"]).to_numpy()
    iob_later = remaining(dose, lambda m: iob_fraction(m, cfg), ahead_minutes=horizon)
    cob_later = remaining(g["carbs"].to_numpy(), lambda m: carb_fraction_left(m, cfg), ahead_minutes=horizon)
    f["iob"], f["cob"] = g["iob"], g["cob"]
    f["isf"], f["carb_ratio"] = g["isf"], g["carb_ratio"]
    f["insulin_ahead"] = -(g["iob"] - iob_later) * g["isf"]
    f["carbs_ahead"] = (g["cob"] - cob_later) * g["isf"] / g["carb_ratio"]
    f["insulin_effect"] = g["insulin_effect"]
    dev = g["deviation"]
    f["dev_15"] = dev.rolling(3, min_periods=2).mean()
    f["dev_30"] = dev.rolling(6, min_periods=4).mean()
    f["dev_60"] = dev.rolling(12, min_periods=8).mean()
    f["dev_24h"] = dev.rolling(288, min_periods=144).mean()
    return f


def build_features(g: pd.DataFrame, cfg: ForecastConfig, horizon: int) -> tuple[pd.DataFrame, dict[str, list[str]]]:
    parts = [cgm_features(g, cfg), insulin_features(g), physio_features(g, cfg, horizon)]
    names = [list(p.columns) for p in parts]
    sets = {"cgm": names[0], "insulin": names[0] + names[1], "physio": names[0] + names[1] + names[2]}
    return pd.concat(parts, axis=1).astype("float32"), sets


def valid_origins(g: pd.DataFrame, cfg: ForecastConfig) -> np.ndarray:
    """Steps from which a forecast is scored: the same set for every model."""
    present = g["bg"].notna()
    history = present.rolling(36, min_periods=36).mean() >= 0.8
    recent = g["bg"].ffill(limit=cfg.bg_fill_steps).notna().rolling(7, min_periods=7).min() == 1
    return (present & history & recent & g["insulin_known"] & ~g["suspect"] & g["carb_ratio"].notna()).to_numpy()


def target(g: pd.DataFrame, horizon: int) -> pd.Series:
    """Actual reading ``horizon`` minutes ahead; NaN when there is none."""
    return g["bg"].shift(-horizon // 5).where(~g["suspect"].shift(-horizon // 5, fill_value=True))
