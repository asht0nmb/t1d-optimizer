"""Known-answer tests for wear-day comparison (0306) and non-meal drift (0307)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from forecasting.drift import non_meal_drift, persistence
from forecasting.site_age import wear_day_table, wear_effect


def grid(days=9, bg=lambda t: 150.0):
    index = pd.date_range("2026-01-01", periods=days * 288, freq="5min", tz="UTC")
    g = pd.DataFrame(index=index)
    g["bg"] = [bg(t) for t in index]
    g["suspect"] = False
    g["carbs"], g["cob"], g["deviation"] = 0.0, 0.0, 0.5
    return g


def test_each_set_is_compared_with_its_own_first_day():
    # Set A runs at 100 then 130; set B at 200 then 230. Both are +30 on day 1.
    def bg(t):
        base = 100.0 if t < pd.Timestamp("2026-01-04", tz="UTC") else 200.0
        day = (t - pd.Timestamp("2026-01-01", tz="UTC")).days % 3
        return base + 30.0 * day
    g = grid(bg=bg)
    changes = pd.DatetimeIndex(["2026-01-01", "2026-01-04", "2026-01-07"], tz="UTC")
    effect = wear_effect(wear_day_table(g, changes, "UTC", min_days=2, max_days=4, drop_last_hours=0), reps=50)
    assert effect.loc[1, "change_from_day0"] == pytest.approx(30.0)
    assert effect.loc[2, "change_from_day0"] == pytest.approx(60.0)
    assert effect.loc[1, "sets"] == 2


def test_a_set_shorter_than_the_minimum_is_left_out():
    g = grid()
    changes = pd.DatetimeIndex(["2026-01-01", "2026-01-02", "2026-01-05"], tz="UTC")
    assert len(wear_day_table(g, changes, "UTC", min_days=2)) == 1


def test_time_of_day_is_balanced_within_a_wear_day():
    # Day 0 of the set covers only evening hours and day 1 only morning hours if
    # the set starts at 18:00; evenings run 40 higher. Block-balancing compares
    # the two days on the blocks each has, so the per-day value is the block mean.
    g = grid(bg=lambda t: 190.0 if t.hour >= 18 else 150.0)
    changes = pd.DatetimeIndex(["2026-01-01 18:00", "2026-01-04 18:00"], tz="UTC")
    t = wear_day_table(g, changes, "UTC", min_days=2, max_days=4, drop_last_hours=0)
    # Each wear day spans 18:00 to 18:00: blocks 18-24 at 190 and three blocks at 150.
    assert t.iloc[0, 0] == pytest.approx((190 + 150 * 3) / 4)
    assert t.iloc[0, 1] == pytest.approx(t.iloc[0, 0])


def test_drift_is_the_median_non_meal_deviation_per_hour():
    g = grid(days=2)
    d = non_meal_drift(g, "UTC")
    assert d["drift_mgdl_per_hour"].tolist() == pytest.approx([6.0, 6.0])  # 0.5 per 5 min


def test_steps_near_logged_carbs_are_left_out_of_drift():
    g = grid(days=2)
    g.iloc[100, g.columns.get_loc("carbs")] = 40.0
    g.iloc[100:136, g.columns.get_loc("deviation")] = 10.0
    assert non_meal_drift(g, "UTC")["drift_mgdl_per_hour"].iloc[0] == pytest.approx(6.0)


def test_a_rise_out_of_a_low_counts_as_zero():
    g = grid(days=1)
    g["bg"], g["deviation"] = 70.0, 3.0
    assert non_meal_drift(g, "UTC")["drift_mgdl_per_hour"].iloc[0] == 0.0


def test_a_day_with_too_little_data_is_left_out():
    g = grid(days=1)
    g.iloc[:200, g.columns.get_loc("deviation")] = np.nan
    assert non_meal_drift(g, "UTC").empty


def test_persistence_is_one_for_a_repeating_signal_and_low_for_noise():
    days = pd.date_range("2026-01-01", periods=120).strftime("%Y-%m-%d")
    steady = pd.Series(np.repeat(np.arange(12.0), 10), index=days)
    assert persistence(steady)["day_1"] > 0.9
    noise = pd.Series(np.random.default_rng(0).normal(size=120), index=days)
    assert abs(persistence(noise)["day_1"]) < 0.25


def test_the_hours_before_a_change_are_left_out():
    # The set runs at 150 until its last 12 hours, which run at 300.
    end = pd.Timestamp("2026-01-04", tz="UTC")
    g = grid(bg=lambda t: 300.0 if end - pd.Timedelta(hours=12) <= t < end else 150.0)
    changes = pd.DatetimeIndex(["2026-01-01", "2026-01-04"], tz="UTC")
    t = wear_day_table(g, changes, "UTC", min_days=2, max_days=4, drop_last_hours=12)
    assert t.iloc[0].max() == pytest.approx(150.0)
