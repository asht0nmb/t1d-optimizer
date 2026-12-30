"""Known-answer tests for core.pump_settings (decision record 0302)."""

import pandas as pd
import pytest

from core.pump_settings import recover_settings


def row(**over):
    base = {"timestamp": pd.Timestamp("2026-01-01 12:00", tz="UTC"), "bolus_source": "user",
            "carbs_g": 42, "food_insulin": 10.0, "correction_insulin": 2.0, "bg_mgdl": 210,
            "iob": 0.0}
    base.update(over)
    return pd.DataFrame([base])


def test_solves_both_settings_from_one_bolus():
    got = recover_settings(row(), target_mgdl=110, max_bg_mgdl=400).iloc[0]
    assert got["isf"] == pytest.approx(50.0)  # (210 - 110) / 2
    assert got["carb_ratio"] == pytest.approx(4.2)  # 42 / 10


def test_adds_back_insulin_on_board():
    got = recover_settings(row(correction_insulin=1.5, iob=0.5), target_mgdl=110, max_bg_mgdl=400).iloc[0]
    assert got["isf"] == pytest.approx(50.0)


def test_empty_input_gives_empty_output():
    assert recover_settings(pd.DataFrame(), target_mgdl=110, max_bg_mgdl=400).empty


def test_skips_automatic_boluses_and_unsolvable_rows():
    assert recover_settings(row(bolus_source="auto"), target_mgdl=110, max_bg_mgdl=400).empty
    assert recover_settings(row(carbs_g=0, food_insulin=0.0, correction_insulin=0.1),
                            target_mgdl=110, max_bg_mgdl=400).empty
