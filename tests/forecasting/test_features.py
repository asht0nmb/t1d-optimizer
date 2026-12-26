"""The features must never see the future (decision record 0303)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from forecasting.config import ForecastConfig
from forecasting.features import build_features, target, valid_origins
from forecasting.features import _window_sum

CFG = ForecastConfig()


def grid(n=400):
    index = pd.date_range("2026-01-01", periods=n, freq="5min", tz="UTC")
    rng = np.random.default_rng(0)
    g = pd.DataFrame(index=index)
    g["bg"] = 140 + np.cumsum(rng.normal(0, 2, n))
    g["bolus"] = np.where(np.arange(n) % 50 == 0, 4.0, 0.0)
    g["carbs"] = np.where(np.arange(n) % 50 == 0, 40.0, 0.0)
    g["override_u"], g["net_basal_u"] = 0.0, 0.0
    g["basal_u"], g["basal_rate"], g["basal_known"] = 0.1, 1.2, True
    g["suspect"], g["mode"] = False, "normal"
    g["isf"], g["carb_ratio"] = 20.0, 4.2
    g["iob"], g["cob"] = 2.0, 10.0
    g["insulin_effect"], g["carb_effect"], g["deviation"], g["unexplained"] = -3.0, 3.0, 0.5, -2.5
    g["insulin_known"] = True
    return g


def test_window_sums_cover_exactly_the_steps_they_name():
    x = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0])
    # Steps k-1 and k-2, so at k=3 (zero-based) that is values 3.0 and 2.0.
    assert _window_sum(x, 1, 3).to_numpy()[3] == pytest.approx(5.0)
    assert _window_sum(x, 0, 2).to_numpy()[1] == pytest.approx(3.0)


def test_changing_a_later_reading_changes_no_earlier_feature():
    a = grid()
    b = a.copy()
    b.iloc[300, b.columns.get_loc("bg")] += 120
    fa, _ = build_features(a, CFG, 60)
    fb, _ = build_features(b, CFG, 60)
    same = fa.iloc[:300].to_numpy()
    assert np.allclose(np.nan_to_num(same), np.nan_to_num(fb.iloc[:300].to_numpy()))


def test_changing_a_later_dose_changes_no_earlier_feature():
    a = grid()
    b = a.copy()
    b.iloc[300, b.columns.get_loc("bolus")] += 9.0
    fa, _ = build_features(a, CFG, 60)
    fb, _ = build_features(b, CFG, 60)
    assert np.allclose(np.nan_to_num(fa.iloc[:300].to_numpy()), np.nan_to_num(fb.iloc[:300].to_numpy()))


def test_the_target_is_the_reading_one_horizon_later():
    g = grid()
    assert target(g, 60).iloc[10] == pytest.approx(g["bg"].iloc[22])


def test_a_suspect_target_is_not_scored():
    g = grid()
    g.iloc[22, g.columns.get_loc("suspect")] = True
    assert np.isnan(target(g, 60).iloc[10])


def test_an_origin_needs_a_reading_now_and_recent_history():
    g = grid()
    g.iloc[100:140, g.columns.get_loc("bg")] = np.nan
    ok = valid_origins(g, CFG)
    assert not ok[100:140].any()
    assert not ok[141]  # history is still mostly missing
    assert ok[200]
