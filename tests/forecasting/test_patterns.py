"""Known-answer tests for episodes and time-of-day patterns (records 0304, 0305)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from forecasting.config import ForecastConfig, PatternConfig
from forecasting.episodes import unexplained_rises
from forecasting.evaluate import episodes
from forecasting.patterns import _fdr, block_table, time_of_day_patterns
from forecasting.risk import low_within

PC = PatternConfig(rise_window_minutes=45, rise_deviation_mgdl=45.0, rise_merge_minutes=90)


def grid(n=600, seed=0):
    index = pd.date_range("2026-01-01 00:00", periods=n, freq="5min", tz="UTC")
    g = pd.DataFrame(index=index)
    g["bg"], g["deviation"], g["unexplained"] = 140.0, 0.0, 0.0
    for col in ("carbs", "bolus", "override_u"):
        g[col] = 0.0
    g["suspect"] = False
    return g


def test_runs_closer_than_the_merge_gap_become_one_episode():
    flag = np.zeros(100, bool)
    flag[[10, 11, 12, 20, 60]] = True
    assert episodes(flag, merge_steps=10) == [(10, 20), (60, 60)]


def test_a_sustained_unexplained_rise_opens_one_episode():
    g = grid()
    g.iloc[300:309, g.columns.get_loc("unexplained")] = 8.0  # 45 minutes at 8 = 72 mg/dL
    g.iloc[300:330, g.columns.get_loc("bg")] = 200.0
    out = unexplained_rises(g, PC)
    assert len(out) == 1
    assert out["rise_mgdl"].iloc[0] == pytest.approx(72.0)
    assert not out["logged"].iloc[0]


def test_a_rise_below_the_threshold_opens_nothing():
    g = grid()
    g.iloc[300:309, g.columns.get_loc("unexplained")] = 4.0
    assert unexplained_rises(g, PC).empty


def test_carbs_logged_before_the_rise_mark_the_episode_as_logged():
    g = grid()
    g.iloc[300:309, g.columns.get_loc("unexplained")] = 8.0
    g.iloc[295, g.columns.get_loc("carbs")] = 50.0
    out = unexplained_rises(g, PC)
    assert out["logged"].iloc[0]
    assert out["carbs_g"].iloc[0] == pytest.approx(50.0)


def test_days_marked_suspect_cannot_open_an_episode():
    g = grid()
    g.iloc[300:309, g.columns.get_loc("unexplained")] = 8.0
    g["suspect"] = True
    assert unexplained_rises(g, PC).empty


def test_a_low_in_the_window_is_flagged_and_an_unobserved_window_is_not_called_safe():
    g = grid(n=40)
    g.iloc[10, g.columns.get_loc("bg")] = 60.0
    out = low_within(g, 60, 70.0)
    assert out.iloc[0] == 1.0
    assert out.iloc[9] == 1.0
    assert out.iloc[10] == 0.0  # the low itself is now, not ahead
    g.iloc[20:32, g.columns.get_loc("bg")] = np.nan
    assert np.isnan(low_within(g, 60, 70.0).iloc[19])


def _day_blocks(values_by_block, days=20, noise=0.0, seed=0):
    rng = np.random.default_rng(seed)
    index = pd.date_range("2026-01-01", periods=days * 288, freq="5min", tz="UTC")
    g = pd.DataFrame(index=index)
    hour = index.hour
    g["bg"] = [values_by_block.get(h // 3 * 3, 150) for h in hour] + rng.normal(0, noise, len(index))
    g["deviation"], g["unexplained"], g["suspect"] = 0.0, 0.0, False
    return g


def test_a_block_with_no_real_difference_is_not_reported():
    g = _day_blocks({}, noise=30.0)
    cfg = PatternConfig(permutations=200, min_days=10)
    out = time_of_day_patterns(block_table(g, ForecastConfig(timezone="UTC"), cfg), cfg)
    assert not out["significant"].any()


def test_a_real_overnight_difference_is_reported():
    g = _day_blocks({0: 230}, noise=30.0)
    cfg = PatternConfig(permutations=200, min_days=10)
    out = time_of_day_patterns(block_table(g, ForecastConfig(timezone="UTC"), cfg), cfg)
    assert out.iloc[0]["block"] == 0
    assert out.iloc[0]["significant"]


def test_the_false_discovery_rule_keeps_the_run_of_smallest_p_values():
    p = np.array([0.001, 0.2, 0.01, 0.9])
    assert list(_fdr(p, 0.05)) == [True, False, True, False]
    assert not _fdr(np.array([0.2, 0.3]), 0.05).any()


def test_a_steady_upward_drift_is_not_an_episode():
    # The model's unexplained change runs above zero for long stretches; that alone must not open episodes.
    g = grid(n=900)
    g["unexplained"] = 6.0
    assert unexplained_rises(g, PC).empty


def test_the_rest_of_the_day_is_the_mean_of_the_other_blocks():
    g = _day_blocks({0: 230}, noise=0.0)
    cfg = PatternConfig(permutations=50, min_days=10)
    out = time_of_day_patterns(block_table(g, ForecastConfig(timezone="UTC"), cfg), cfg).set_index("block")
    assert out.loc[0, "value"] == pytest.approx(230.0)
    assert out.loc[0, "rest"] == pytest.approx(150.0)
    assert out.loc[3, "rest"] == pytest.approx((230.0 + 150.0 * 6) / 7)
