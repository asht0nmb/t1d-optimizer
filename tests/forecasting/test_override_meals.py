"""Known-answer tests for the likely-meal check on zero-carb overrides (record 0308)."""

from __future__ import annotations

import math

import pandas as pd
import pytest

from forecasting.config import PatternConfig
from forecasting.override_meals import (
    bolus_groups,
    flag_rates,
    hidden_meal_share,
    implied_carbs,
)

PC = PatternConfig()
T0 = pd.Timestamp("2026-01-02 12:00", tz="UTC")


def grid(n=600):
    index = pd.date_range("2026-01-01 00:00", periods=n, freq="5min", tz="UTC")
    g = pd.DataFrame(index=index)
    g["bg"], g["deviation"], g["carbs"] = 200.0, 0.0, 0.0
    g["isf"], g["carb_ratio"] = 50.0, 10.0  # carb sensitivity 5 mg/dL per gram
    g["suspect"] = False
    return g


def request(source="override", carbs=0.0, bg=250.0, when=T0):
    return pd.DataFrame({"timestamp": [when], "bolus_source": [source],
                         "carbs_g": [carbs], "bg_mgdl": [bg]})


def test_groups_follow_source_carbs_and_glucose():
    req = pd.concat([request("override", 0), request("override", 30), request("user", 40),
                     request("user", 0, bg=250), request("user", 0, bg=120), request("auto", 0)],
                    ignore_index=True)
    assert bolus_groups(req, PC).tolist() == [
        "zero_carb_override", "other", "meal", "correction", "other", "other"]


def test_steady_extra_rise_after_the_bolus_converts_to_grams():
    g = grid()
    k = g.index.get_loc(T0)
    # +2 mg/dL per step for the 36 steps after the bolus: 72 mg/dL / 5 mg/dL per g = 14.4 g
    g.iloc[k + 1 : k + 37, g.columns.get_loc("deviation")] = 2.0
    row = implied_carbs(g, request(), PC).iloc[0]
    assert row["usable"]
    assert row["excess_deviation_mgdl"] == pytest.approx(72.0)
    assert row["implied_carbs_g"] == pytest.approx(14.4)


def test_a_fall_that_matches_the_model_implies_no_carbs():
    row = implied_carbs(grid(), request(), PC).iloc[0]
    assert row["implied_carbs_g"] == pytest.approx(0.0)


def test_carbs_logged_two_hours_before_make_the_bolus_unusable():
    g = grid()
    g.loc[T0 - pd.Timedelta("2h"), "carbs"] = 40.0
    row = implied_carbs(g, request(), PC).iloc[0]
    assert not row["isolated"] and not row["usable"]
    assert math.isnan(row["implied_carbs_g"])


def test_a_meal_bolus_is_isolated_despite_its_own_carbs():
    g = grid()
    g.loc[T0, "carbs"] = 40.0
    assert implied_carbs(g, request("user", 40.0, bg=150), PC).iloc[0]["usable"]


def test_a_suspect_step_in_the_window_makes_the_bolus_unusable():
    g = grid()
    g.loc[T0 + pd.Timedelta("1h"), "suspect"] = True
    assert not implied_carbs(g, request(), PC).iloc[0]["usable"]


def test_too_many_missing_deviation_steps_make_the_bolus_unusable():
    g = grid()
    k = g.index.get_loc(T0)
    g.iloc[k + 1 : k + 8, g.columns.get_loc("deviation")] = float("nan")  # 7 > 6 allowed
    assert not implied_carbs(g, request(), PC).iloc[0]["usable"]


def test_flag_rates_count_events_at_or_above_the_threshold():
    table = pd.DataFrame({
        "group": ["meal", "meal", "correction", "correction", "zero_carb_override"],
        "implied_carbs_g": [15.0, 14.9, 30.0, -5.0, 20.0],
        "usable": [True, True, True, True, False],
    })
    rates = flag_rates(table, PC)
    assert rates["meal"] == 0.5 and rates["correction"] == 0.5
    assert "zero_carb_override" not in rates


def test_hidden_meal_share_solves_the_two_group_mixture():
    assert hidden_meal_share(0.3, 0.7, 0.1) == pytest.approx(1 / 3)
    assert hidden_meal_share(0.05, 0.7, 0.1) == 0.0
    assert hidden_meal_share(0.9, 0.7, 0.1) == 1.0
    assert math.isnan(hidden_meal_share(0.3, 0.2, 0.2))


def test_a_flagged_bolus_with_a_rise_is_food_like():
    # Excess of 2 mg/dL per step gives 14.4 g; 3 per step gives 21.6 g, flagged.
    # Glucose climbs 25 mg/dL in the first hour: food-like.
    g = grid()
    k = g.index.get_loc(T0)
    g.iloc[k + 1 : k + 37, g.columns.get_loc("deviation")] = 3.0
    g.iloc[k + 6, g.columns.get_loc("bg")] = 225.0
    row = implied_carbs(g, request(), PC).iloc[0]
    assert row["implied_carbs_g"] == pytest.approx(21.6)
    assert row["rise_mgdl"] == pytest.approx(25.0)
    assert row["food_like"]


def test_a_flagged_bolus_that_only_falls_less_is_not_food_like():
    # Same excess, but glucose never climbs above its start: insulin acting less
    # explains it as well as food does.
    g = grid()
    k = g.index.get_loc(T0)
    g.iloc[k + 1 : k + 37, g.columns.get_loc("deviation")] = 3.0
    g.iloc[k + 1 : k + 37, g.columns.get_loc("bg")] = 180.0
    row = implied_carbs(g, request(), PC).iloc[0]
    assert row["implied_carbs_g"] == pytest.approx(21.6)
    assert row["rise_mgdl"] == pytest.approx(-20.0)
    assert not row["food_like"]
