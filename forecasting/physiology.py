"""Insulin and carb effects on the 5-minute grid, by convolution.

Uses the activity curve already ported from trio-oref in ``detection/iob.py``.
``detection/deviation.py`` computes the same quantities row by row; this module
does a multi-year history in under a second, and a test checks they agree.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from detection.iob import _activity_and_iob_fraction
from forecasting.config import ForecastConfig


def _convolve(x: np.ndarray, kernel: np.ndarray) -> np.ndarray:
    n = 1 << int(np.ceil(np.log2(len(x) + len(kernel))))
    return np.fft.irfft(np.fft.rfft(x, n) * np.fft.rfft(kernel, n), n)[: len(x)]


def iob_fraction(minutes: np.ndarray, cfg: ForecastConfig) -> np.ndarray:
    return _activity_and_iob_fraction(np.asarray(minutes, float), cfg.dia_hours, cfg.peak_minutes)[1]


def carb_fraction_left(minutes: np.ndarray, cfg: ForecastConfig) -> np.ndarray:
    """Share of a meal not yet absorbed: a delay, then a triangular rate."""
    x = np.clip((np.asarray(minutes, float) - cfg.carb_delay_minutes) / cfg.carb_absorption_minutes, 0, 1)
    return 1 - np.where(x < 0.5, 2 * x**2, 1 - 2 * (1 - x) ** 2)


def remaining(dose: np.ndarray, fraction_left, ahead_minutes: float = 0.0, span_minutes: float = 480.0) -> np.ndarray:
    """Dose still to act ``ahead_minutes`` from now, using only doses given so far.

    A dose in a step happened on average 2.5 minutes before the step ends.
    """
    t = np.arange(0, span_minutes, 5.0) + 2.5 + ahead_minutes
    return _convolve(dose, fraction_left(t))


def add_physiology(grid: pd.DataFrame, settings: pd.DataFrame, cfg: ForecastConfig) -> pd.DataFrame:
    """Add IOB, COB, insulin/carb effect per step and deviation.

    ``insulin_effect`` (oref's BGI) is the glucose change expected from insulin
    over the last step; ``deviation`` is the observed change minus that, so it
    includes carbs, activity, sensor noise and any error in the ISF.
    """
    g = grid.copy()
    g["isf"], g["carb_ratio"] = settings["isf"], settings["carb_ratio"]
    dose = (g["bolus"] + g["net_basal_u"]).to_numpy()
    left_i = lambda m: iob_fraction(m, cfg)  # noqa: E731
    left_c = lambda m: carb_fraction_left(m, cfg)  # noqa: E731
    g["iob"] = remaining(dose, left_i)
    g["cob"] = remaining(g["carbs"].to_numpy(), left_c)
    used = np.concatenate([[0.0], g["iob"].to_numpy()[:-1]]) + dose - g["iob"].to_numpy()
    g["insulin_effect"] = -used * g["isf"]
    absorbed = np.concatenate([[0.0], g["cob"].to_numpy()[:-1]]) + g["carbs"].to_numpy() - g["cob"].to_numpy()
    g["carb_effect"] = absorbed * g["isf"] / g["carb_ratio"]
    g["deviation"] = g["bg"].ffill(limit=1).diff() - g["insulin_effect"]
    # What neither insulin nor logged carbs account for. Its long-run mean is not
    # zero (see docs/forecasting/README.md), so pattern code compares it with a
    # trailing median rather than with zero.
    g["unexplained"] = g["deviation"] - g["carb_effect"]
    known = pd.Series(g["basal_known"].astype(float)).rolling(int(cfg.dia_hours * 12), min_periods=1).mean()
    g["insulin_known"] = (known >= 0.9) & g["isf"].notna()
    g.loc[~g["insulin_known"], ["iob", "insulin_effect", "deviation", "unexplained"]] = np.nan
    return g
