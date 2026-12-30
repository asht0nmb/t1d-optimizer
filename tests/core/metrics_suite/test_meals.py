"""Known answers from docs/decisions/0206-post-meal-metrics.md."""

import numpy as np
import pandas as pd
import pytest

from core.metrics.meals import meal_table
from core.metrics.settings import MetricSettings

from .helpers import TZ, bolus, cgm, requests

S = MetricSettings()


def _curve(knots, end=240):
    """CGM from 12:00 minus 15 min, linear between (minute, value) knots."""
    m = np.arange(-15, end + 1, 5)
    return cgm("2026-04-13 11:45", np.interp(m, *zip(*knots)))


def _meals(req, c, **kw):
    return meal_table(req, c, tz=TZ, high=180, settings=S, **kw)


def test_rise_peak_and_return():
    c = _curve([(0, 100), (60, 220), (100, 180), (180, 120)])
    r = _meals(requests([("2026-04-13 12:00", 1, 40, "user")]), c).iloc[0]
    assert (r["bg_start"], r["peak_bg"], r["peak_rise"]) == (100, 220, 120)
    assert (r["minutes_to_peak"], r["minutes_to_range"]) == (60, 100)
    assert r["returned_to_range"] and r["coverage_ok"]


def test_never_back_in_range():
    c = _curve([(0, 100), (60, 250)])
    r = _meals(requests([("2026-04-13 12:00", 1, 40, "user")]), c).iloc[0]
    assert not r["returned_to_range"] and pd.isna(r["minutes_to_range"])


def test_peak_inside_range_needs_no_return():
    c = _curve([(0, 100), (60, 150), (180, 100)])
    r = _meals(requests([("2026-04-13 12:00", 1, 40, "user")]), c).iloc[0]
    assert r["minutes_to_range"] == 0 and r["returned_to_range"]


def test_requests_within_30_minutes_are_one_meal():
    req = requests([("2026-04-13 12:00", 1, 40, "user"), ("2026-04-13 12:20", 2, 10, "user")])
    m = _meals(req, _curve([(0, 100)]), bolus=bolus([("2026-04-13 12:01", 1, 4), ("2026-04-13 12:21", 2, 1)]))
    assert len(m) == 1
    assert (m.iloc[0]["carbs_g"], m.iloc[0]["n_requests"], m.iloc[0]["bolus_units"]) == (50, 2, 5)


def test_zero_carb_override_is_not_a_meal():
    assert _meals(requests([("2026-04-13 12:00", 1, 0, "override")]), _curve([(0, 100)])).empty


def test_neighbouring_meals_are_flagged():
    req = requests([("2026-04-13 12:00", 1, 40, "user"), ("2026-04-13 14:00", 2, 30, "user")])
    m = _meals(req, _curve([(0, 100)]))
    assert m["next_meal_in_window"].tolist() == [True, False]
    assert pd.isna(m.iloc[0]["minutes_since_prev_meal"])
    assert m.iloc[1]["minutes_since_prev_meal"] == 120


def test_missing_cgm_keeps_the_meal_but_flags_coverage():
    m = _meals(requests([("2026-04-13 12:00", 1, 40, "user")]), pd.DataFrame())
    assert len(m) == 1 and not m.iloc[0]["coverage_ok"]
    assert m.iloc[0]["coverage_pct"] == pytest.approx(0)
    assert pd.isna(m.iloc[0]["peak_rise"])
