"""Rolling-origin backtest: train on the past, score the period that follows."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from forecasting import models
from forecasting.config import ForecastConfig
from forecasting.features import build_features, target, valid_origins


@dataclass(frozen=True)
class Fold:
    name: str
    start: str
    end: str


# Model and feature choices were made on ``dev`` only. ``final`` is reported once.
FOLDS = {
    "dev": (Fold("2024H2", "2024-07-01", "2025-01-01"), Fold("2025H1", "2025-01-01", "2025-07-01"),
            Fold("2025H2", "2025-07-01", "2026-01-01")),
    "final": (Fold("2026H1", "2026-01-01", "2026-07-01"), Fold("2026H2", "2026-07-01", "2026-12-01")),
}

LINEAR_PHYSIO = ["d1", "d3", "d6", "mean_24h", "insulin_ahead", "carbs_ahead", "dev_30", "dev_60"]


def make_models(sets: dict[str, list[str]], horizon: int) -> dict:
    return {
        "persistence": models.Persistence(),
        "damped trend": models.DampedTrend(),
        "oref-style physiology": models.OrefStyle(horizon),
        "linear, CGM only": models.Ridge(sets["cgm"]),
        "linear, all data": models.Ridge(sets["physio"]),
        "linear, 8 physiology terms": models.Ridge(LINEAR_PHYSIO),
        "trees, CGM only": models.Trees(sets["cgm"]),
        "trees, + raw insulin and carbs": models.Trees(sets["insulin"]),
        "trees, + physiology": models.Trees(sets["physio"]),
        "trees, + physiology, direction enforced": models.Trees(sets["physio"], physical=True),
    }


def split(g: pd.DataFrame, cfg: ForecastConfig, horizon: int, fold: Fold, train_stride: int = 3):
    """Features and targets for one fold.

    A training row is kept only if its target falls at least a day before the
    test period starts, so no training label overlaps a test feature window.
    """
    x, sets = build_features(g, cfg, horizon)
    y = target(g, horizon) - g["bg"]
    ok = valid_origins(g, cfg) & y.notna().to_numpy()
    start, end = (pd.Timestamp(t, tz=cfg.timezone) for t in (fold.start, fold.end))
    train = ok & (g.index < start - pd.Timedelta(days=1, minutes=horizon)) & (np.arange(len(g)) % train_stride == 0)
    test = ok & (g.index >= start) & (g.index < end)
    return x, sets, y.to_numpy(float), train, test


def run_fold(g: pd.DataFrame, cfg: ForecastConfig, horizon: int, fold: Fold, only: list[str] | None = None) -> pd.DataFrame:
    """Forecasts for every test origin: columns ``now``, ``actual`` and one per model."""
    x, sets, y, train, test = split(g, cfg, horizon, fold)
    now = g["bg"].to_numpy(float)
    out = pd.DataFrame({"now": now[test], "actual": now[test] + y[test]}, index=g.index[test])
    for name, m in make_models(sets, horizon).items():
        if only is None or name in only:
            m.fit(x[train], y[train])
            out[name] = np.clip(now[test] + m.predict(x[test]), cfg.valid_bg_min, cfg.valid_bg_max)
    return out
