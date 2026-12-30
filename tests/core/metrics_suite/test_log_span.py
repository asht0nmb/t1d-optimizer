"""Days a bolus or request log does not reach. Known answers from decision 0205."""

import datetime as dt

import pandas as pd
import pytest

from core.metrics.compare import compare_suites
from core.metrics.report import ReportWindow
from core.metrics.suite import compute_metric_suite

from .helpers import TZ, Config, basal, bolus, requests

LAST = dt.date(2026, 4, 14)


def _suite(days, last=LAST, **frames):
    return compute_metric_suite(
        frames, config=Config(), window=ReportWindow(end_date=last, days=days, tz=TZ)
    )


BASAL = basal("2026-04-13", "2026-04-15", 1.2)  # 28.8 U a day
LATE = {
    "bolus": bolus([("2026-04-14 12:01", 1, 12.0)]),
    "requests": requests([("2026-04-14 12:00", 1, 80, "user")]),
}


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        ("total_daily_insulin", 40.8),
        ("bolus_per_day", 12),
        ("basal_share", 100 * 28.8 / 40.8),
        ("auto_bolus_share", 0),
        ("carbs_per_day", 80),
        ("meals_per_day", 1),
    ],
)
def test_day_before_the_logs_start_is_left_out(key, expected):
    v = _suite(2, basal=BASAL, **LATE).values[key]
    assert v.value == pytest.approx(expected)
    assert v.n == 1


def test_day_before_the_logs_start_is_unknown_but_its_basal_counts():
    s = _suite(2, basal=BASAL, **LATE)
    first = s.daily.iloc[0]
    unknown = ["bolus_units", "auto_bolus_units", "total_units", "carbs_g"]
    assert first[unknown].isna().all()
    assert first["basal_units"] == pytest.approx(28.8) and first["insulin_complete"]
    assert s.values["zero_basal_minutes"].n == 2


def test_day_after_the_logs_end_is_left_out():
    s = _suite(2, last=dt.date(2026, 4, 15), basal=basal("2026-04-14", "2026-04-16", 1.2), **LATE)
    assert s.values["total_daily_insulin"].value == pytest.approx(40.8)
    assert s.values["carbs_per_day"].value == pytest.approx(80)


def test_day_without_a_bolus_inside_the_log_is_zero():
    times = ["2026-04-12 12:00", "2026-04-14 12:00"]
    s = _suite(
        3,
        basal=basal("2026-04-12", "2026-04-15", 1.2),
        bolus=bolus([(t, i, 12.0) for i, t in enumerate(times)]),
        requests=requests([(t, i, 60, "user") for i, t in enumerate(times)]),
    )
    assert s.daily["bolus_units"].tolist() == [12, 0, 12]
    assert s.daily["carbs_g"].tolist() == [60, 0, 60]
    assert s.values["bolus_per_day"].value == pytest.approx(8)
    assert s.values["meals_per_day"].value == pytest.approx(2 / 3)


def test_logs_that_miss_the_whole_period_withhold_the_figures():
    late = {
        "bolus": bolus([("2026-04-20 12:00", 1, 12.0)]),
        "requests": requests([("2026-04-20 12:00", 1, 80, "user")]),
    }
    s = _suite(2, basal=BASAL, **late)
    for key in ("total_daily_insulin", "bolus_per_day", "carbs_per_day", "meals_per_day"):
        assert s.values[key].value is None and s.values[key].reason, key


def test_bolus_and_request_logs_are_judged_separately():
    s = _suite(
        2,
        basal=BASAL,
        bolus=bolus([("2026-04-13 09:00", 1, 4.0), ("2026-04-14 12:01", 2, 12.0)]),
        requests=requests([("2026-04-14 12:00", 2, 80, "user")]),
    )
    assert s.values["bolus_per_day"].value == pytest.approx(8)
    assert s.values["carbs_per_day"].value == pytest.approx(80)


def test_comparison_leaves_out_days_the_log_does_not_reach():
    """Same 12 U every logged day, so a log starting late must not look like a rise."""
    b = basal("2026-04-01", "2026-04-21", 1.2)
    logged = [d.strftime("%Y-%m-%d 12:00") for d in pd.date_range("2026-04-03", "2026-04-20")]
    frames = {
        "basal": b,
        "bolus": bolus([(t, i, 12.0) for i, t in enumerate(logged)]),
        "requests": requests([(t, i, 80, "user") for i, t in enumerate(logged)]),
    }
    c = compare_suites(
        _suite(10, last=dt.date(2026, 4, 10), **frames),
        _suite(10, last=dt.date(2026, 4, 20), **frames),
    )
    for key in ("total_daily_insulin", "bolus_per_day", "carbs_per_day"):
        row = c.changes[key]
        assert (row.days_before, row.days_after) == (8, 10), key
        assert row.change == pytest.approx(0, abs=1e-9), key
