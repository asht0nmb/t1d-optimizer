"""Known-answer tests for insulin and carb effects (decision record 0301)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from detection.deviation import DeviationConfig, compute_deviation_frame
from detection.iob import IobCurveConfig
from forecasting.config import ForecastConfig
from forecasting.physiology import (
    add_physiology,
    carb_fraction_left,
    iob_fraction,
    remaining,
)

CFG = ForecastConfig()


def test_a_dose_starts_whole_and_ends_at_nothing():
    assert iob_fraction([0.0], CFG)[0] == pytest.approx(1.0, abs=1e-9)
    assert iob_fraction([CFG.dia_hours * 60], CFG)[0] == 0.0


def test_insulin_on_board_only_falls():
    f = iob_fraction(np.arange(0, CFG.dia_hours * 60, 5.0), CFG)
    assert np.all(np.diff(f) <= 1e-12)


def test_carbs_absorb_over_the_configured_time_after_the_delay():
    cfg = ForecastConfig(carb_delay_minutes=10.0, carb_absorption_minutes=180.0)
    assert carb_fraction_left([0.0, 10.0], cfg) == pytest.approx([1.0, 1.0])
    assert carb_fraction_left([100.0], cfg)[0] == pytest.approx(0.5, abs=1e-9)  # halfway, by symmetry
    assert carb_fraction_left([190.0, 400.0], cfg) == pytest.approx([0.0, 0.0])


def test_remaining_insulin_matches_the_curve_for_a_single_dose():
    dose = np.zeros(80)
    dose[0] = 4.0
    left = remaining(dose, lambda m: iob_fraction(m, CFG))
    # Step 12 ends an hour after a dose given 2.5 minutes into step 0.
    assert left[12] == pytest.approx(4.0 * iob_fraction([62.5], CFG)[0], rel=1e-6)


def test_looking_ahead_uses_only_doses_already_given():
    dose = np.zeros(60)
    dose[30] = 5.0
    ahead = remaining(dose, lambda m: iob_fraction(m, CFG), ahead_minutes=60)
    assert ahead[29] == pytest.approx(0.0, abs=1e-9)
    assert ahead[30] == pytest.approx(5.0 * iob_fraction([62.5], CFG)[0], rel=1e-6)


def _grid(n=200, bolus_at=60, units=5.0):
    index = pd.date_range("2026-01-01", periods=n, freq="5min", tz="UTC")
    g = pd.DataFrame(index=index)
    g["bg"] = 150.0
    g["bolus"] = 0.0
    g.iloc[bolus_at, g.columns.get_loc("bolus")] = units
    for col in ("carbs", "net_basal_u", "override_u"):
        g[col] = 0.0
    g["basal_u"], g["basal_rate"] = 0.1, 1.2
    g["basal_known"], g["suspect"], g["mode"] = True, False, "normal"
    return g


def test_insulin_lowers_the_expected_glucose_and_flat_glucose_reads_as_a_rise():
    g = _grid()
    settings = pd.DataFrame({"isf": 20.0, "carb_ratio": 4.2}, index=g.index)
    out = add_physiology(g, settings, CFG)
    after = out.iloc[70:100]
    assert (after["insulin_effect"] < 0).all()
    assert (after["deviation"] > 0).all()
    # The whole dose is accounted for: total effect is the dose times the correction factor.
    assert out["insulin_effect"].sum() == pytest.approx(-5.0 * 20.0, rel=0.02)


def test_glucose_is_unknown_rather_than_zero_while_the_correction_factor_is():
    g = _grid()
    settings = pd.DataFrame({"isf": np.nan, "carb_ratio": 4.2}, index=g.index)
    out = add_physiology(g, settings, CFG)
    assert out["deviation"].isna().all()
    assert out["unexplained"].isna().all()
    assert not out["insulin_known"].any()


def test_matches_the_row_by_row_implementation_in_detection_deviation():
    g = _grid(n=160, bolus_at=80, units=4.0)
    isf = 20.0
    settings = pd.DataFrame({"isf": isf, "carb_ratio": 4.2}, index=g.index)
    mine = add_physiology(g, settings, CFG)
    cgm = pd.DataFrame({"timestamp": g.index, "bg_mgdl": g["bg"].to_numpy()})
    bolus = pd.DataFrame({"timestamp": [g.index[80]], "insulin_units": [4.0]})
    basal = pd.DataFrame({"timestamp": [g.index[0]], "commanded_rate": [0.0]})
    theirs = compute_deviation_frame(
        cgm, bolus, basal,
        DeviationConfig(isf, IobCurveConfig(CFG.dia_hours, CFG.peak_minutes)),
    )
    a = mine["insulin_effect"].to_numpy()[100:150]
    b = theirs["bgi"].to_numpy()[100:150]
    assert np.allclose(a, b, atol=0.35), f"max difference {np.max(np.abs(a - b)):.3f} mg/dL per 5 min"
