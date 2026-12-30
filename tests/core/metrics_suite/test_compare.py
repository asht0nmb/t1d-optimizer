"""Contract tests for docs/decisions/0208-comparing-two-periods.md."""

import datetime as dt
import json

import numpy as np
import pandas as pd
import pytest

from core.metrics import ReportWindow
from core.metrics.compare import _t_quantile, compare_suites
from core.metrics.suite import compute_metric_suite

from .helpers import TZ, Config, basal, bolus, cgm, requests


def suite(start, day_levels, *, wave=0.0, units=6.0):
    """One flat (or waving) glucose level per day, 24 U basal, one bolus a day."""
    start = dt.date.fromisoformat(start)
    ds = [start + dt.timedelta(days=i) for i in range(len(day_levels))]
    shape = wave * np.sin(np.arange(288) * 2 * np.pi / 72)
    bg = np.concatenate([level + shape for level in day_levels])
    units = np.broadcast_to(units, len(ds))
    frames = {
        "cgm": cgm(str(start), bg),
        "basal": basal(str(start), str(ds[-1] + dt.timedelta(days=1)), 1.0),
        "bolus": bolus([(f"{d} 12:01", i, float(u)) for i, (d, u) in enumerate(zip(ds, units))]),
        "requests": requests([(f"{d} 12:00", i, 50, "user") for i, d in enumerate(ds)]),
    }
    window = ReportWindow(end_date=ds[-1], days=len(ds), tz=TZ)
    return compute_metric_suite(frames, config=Config(), window=window)


def test_change_in_mean_is_exact_and_clear():
    c = compare_suites(suite("2026-04-01", [100, 110] * 4), suite("2026-04-13", [130, 140] * 4))
    row = c.changes["mean_glucose"]
    assert (row.before, row.after, row.change) == pytest.approx((105, 135, 30))
    assert row.low < 30 < row.high and row.low > 0
    assert row.verdict == "clear"
    assert (row.days_before, row.days_after) == (8, 8)
    json.dumps(c.to_dict(), allow_nan=False)


def test_values_match_the_suite_when_every_day_counts():
    a = suite("2026-04-01", [110, 150, 190] * 5, wave=70)
    b = suite("2026-04-20", [120, 160, 180] * 5, wave=60)
    c = compare_suites(a, b)
    assert len(c.changes) >= 18
    for key, row in c.changes.items():
        assert row.reason is None, key
        assert row.before == pytest.approx(a.values[key].value, rel=1e-6), key
        assert row.after == pytest.approx(b.values[key].value, rel=1e-6), key


def test_identical_steady_periods_show_no_change():
    c = compare_suites(suite("2026-04-01", [120] * 8), suite("2026-04-13", [120] * 8))
    row = c.changes["time_in_range"]
    assert row.change == 0 and row.verdict == "within_usual_variation"
    assert row.large_enough_to_matter is False
    # no variation seen is not proof of none, so there is no interval
    assert row.low is None and row.high is None


def test_steady_periods_that_differ_are_withheld():
    c = compare_suites(suite("2026-04-01", [120] * 8), suite("2026-04-13", [130] * 8))
    row = c.changes["mean_glucose"]
    assert row.verdict is None and "day to day" in row.reason


def test_time_in_range_size_uses_five_points():
    # 1 of 10 days high, then 4 of 10: 90% to 60%
    a = suite("2026-04-01", [120] * 9 + [200])
    b = suite("2026-04-13", [120] * 6 + [200] * 4)
    row = compare_suites(a, b).changes["time_in_range"]
    assert row.change == pytest.approx(-30)
    assert row.large_enough_to_matter is True
    assert row.verdict == "within_usual_variation"
    assert compare_suites(a, b).changes["mean_glucose"].large_enough_to_matter is None


def test_overlapping_periods_are_refused():
    with pytest.raises(ValueError, match="overlap"):
        compare_suites(suite("2026-04-01", [100, 110] * 4), suite("2026-04-08", [100, 110] * 4))


def test_too_few_days_is_withheld_with_the_number():
    row = compare_suites(
        suite("2026-04-01", [100, 110, 120] * 2), suite("2026-04-13", [100, 110] * 4)
    ).changes["mean_glucose"]
    assert row.change is None and row.verdict is None and "7" in row.reason


def test_coverage_gap_is_a_caution():
    a, b = suite("2026-04-01", [100, 110] * 4), suite("2026-04-13", [100, 110] * 4)
    assert not any("coverage" in x for x in compare_suites(a, b).cautions)
    b.quality["coverage_pct"] = 80.0
    assert any("coverage" in x for x in compare_suites(a, b).cautions)


@pytest.mark.parametrize("df,expected", [(2, 4.303), (10, 2.228), (30, 2.042)])
def test_t_quantile_matches_the_table(df, expected):
    assert _t_quantile(0.975, df) == pytest.approx(expected, abs=0.001)


@pytest.mark.parametrize("rho", [0.0, 0.4])
def test_interval_covers_the_true_change(rho):
    from core.metrics.compare import _difference

    rng = np.random.default_rng(3)
    dates = pd.date_range("2026-04-01", periods=14).date
    hits, pairs = 0, 2000
    for _ in range(pairs):
        e = rng.standard_normal((2, 40))
        for i in range(1, 40):
            e[:, i] = rho * e[:, i - 1] + np.sqrt(1 - rho**2) * e[:, i]
        x = e[:, -14:]
        _, low, high, _ = _difference((x[0], dates), (x[1], dates))
        hits += low <= 0 <= high
    assert 0.93 <= hits / pairs <= 0.99
