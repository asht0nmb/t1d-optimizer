"""Known-answer tests for recovering pump settings (decision record 0302)."""

from __future__ import annotations

import pandas as pd
import pytest

from forecasting.config import ForecastConfig
from forecasting.settings import recover_settings, settings_on_grid

CFG = ForecastConfig()


def rows(**over):
    base = {"timestamp": pd.Timestamp("2026-01-01 12:00", tz="UTC"), "bolus_source": "user",
            "carbs_g": 42, "food_insulin": 10.0, "correction_insulin": 2.0, "bg_mgdl": 210,
            "iob": 0.0}
    base.update(over)
    return pd.DataFrame([base])


def test_correction_factor_is_solved_from_the_calculators_own_arithmetic():
    # (210 - 110) / (2.0 + 0.0) = 50 mg/dL per unit; 42 / 10 = 4.2 g per unit.
    got = recover_settings(rows(), CFG).iloc[0]
    assert got["isf"] == pytest.approx(50.0)
    assert got["carb_ratio"] == pytest.approx(4.2)


def test_insulin_already_on_board_is_added_back_before_solving():
    got = recover_settings(rows(correction_insulin=1.0, iob=1.0), CFG).iloc[0]
    assert got["isf"] == pytest.approx(50.0)


def test_a_bolus_near_target_cannot_pin_the_correction_factor():
    # The carb ratio still comes out of the same row; only the correction factor is withheld.
    got = recover_settings(rows(bg_mgdl=120, correction_insulin=0.4), CFG).iloc[0]
    assert pd.isna(got["isf"])
    assert got["carb_ratio"] == pytest.approx(4.2)


def test_pump_calculated_boluses_are_not_used():
    assert recover_settings(rows(bolus_source="auto"), CFG).empty


def test_the_grid_carries_the_last_known_setting_forward_and_not_backward():
    settings = pd.DataFrame({"timestamp": [pd.Timestamp("2026-01-02 00:00", tz="UTC")],
                             "isf": [30.0], "carb_ratio": [5.0]})
    index = pd.date_range("2026-01-01", "2026-01-03", freq="12h", tz="UTC")
    out = settings_on_grid(settings, index)
    assert out["isf"].isna().iloc[0]
    assert out["isf"].iloc[-1] == pytest.approx(30.0)
