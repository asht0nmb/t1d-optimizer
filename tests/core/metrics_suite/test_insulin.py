"""Known answers from docs/decisions/0205-insulin-metrics.md."""

import datetime as dt

import pandas as pd
import pytest

from core.metrics.insulin import daily_insulin
from core.metrics.settings import MetricSettings

from .helpers import TZ, basal, bolus, requests

D = dt.date(2026, 4, 13)


def _day(**frames):
    return daily_insulin(frames, days=[D], tz=TZ, settings=MetricSettings()).iloc[0]


def test_constant_rate_full_day():
    r = _day(basal=basal("2026-04-13", "2026-04-14", 1.2))
    assert r["basal_units"] == pytest.approx(28.8)
    assert r["basal_unknown_minutes"] == pytest.approx(0)
    assert r["complete"]


def test_rate_is_held_at_most_15_minutes():
    r = _day(basal=basal("2026-04-13 06:00", "2026-04-13 06:05", 1.2))
    assert r["basal_units"] == pytest.approx(0.3)
    assert r["basal_unknown_minutes"] == pytest.approx(1425)
    assert not r["complete"]


def test_suspension_removes_delivery_and_stale_open_one_ends_at_next_rate():
    b = basal("2026-04-13", "2026-04-14", 1.2)
    sus = pd.DataFrame(
        {
            "suspend_timestamp": [
                pd.Timestamp("2026-04-13 10:00", tz=TZ),
                pd.Timestamp("2026-04-13 15:00", tz=TZ),
            ],
            "resume_timestamp": [pd.Timestamp("2026-04-13 12:00", tz=TZ), pd.NaT],
            "pump_serial": "PUMP1",
        }
    )
    r = _day(basal=b, suspension=sus)
    # 10:00 to 12:00 off, then 15:00 to the next command at 15:05: 125 minutes at 1.2 U/h
    assert r["basal_units"] == pytest.approx(26.3)
    assert r["zero_basal_minutes"] == pytest.approx(125)


def test_rate_running_at_midnight_carries_into_the_day():
    r = _day(basal=basal("2026-04-12 23:55", "2026-04-13 00:00", 1.2))
    # 23:55 rate held to 00:10, so 10 minutes fall in the new day
    assert r["basal_units"] == pytest.approx(0.2)


def test_suspended_record_is_known_zero_until_next_record():
    b = pd.concat(
        [
            basal("2026-04-13", "2026-04-13 10:00", 1.0),
            basal("2026-04-13 10:00", "2026-04-13 10:05", 0.0, source="suspended"),
            basal("2026-04-13 14:00", "2026-04-14", 1.0),
        ]
    )
    r = _day(basal=b)
    assert r["basal_units"] == pytest.approx(20.0)
    assert r["basal_unknown_minutes"] == pytest.approx(0)
    assert r["zero_basal_minutes"] == pytest.approx(240)


def test_bolus_split_and_carbs():
    r = _day(
        basal=basal("2026-04-13", "2026-04-14", 1.0),
        bolus=bolus([("2026-04-13 08:01", 1, 5.0), ("2026-04-13 10:00", 2, 0.6)]),
        requests=requests([("2026-04-13 08:00", 1, 40, "user"), ("2026-04-13 09:59", 2, 0, "auto")]),
    )
    assert r["bolus_units"] == pytest.approx(5.6)
    assert r["auto_bolus_units"] == pytest.approx(0.6)
    assert r["total_units"] == pytest.approx(29.6)
    assert r["carbs_g"] == 40


def test_fall_back_day_has_25_hours():
    day = dt.date(2026, 11, 1)
    r = daily_insulin(
        {"basal": basal("2026-11-01", "2026-11-02", 1.0)}, days=[day], tz=TZ, settings=MetricSettings()
    ).iloc[0]
    assert r["basal_units"] == pytest.approx(25.0)


def test_no_basal_table_is_unknown_not_zero():
    r = _day(bolus=bolus([("2026-04-13 08:01", 1, 5.0)]))
    assert not r["complete"]
    assert r["bolus_units"] == 5.0


def _clock_set_back(hours: int, *, true_time: bool = False) -> pd.DataFrame:
    """A pump whose clock reads 14:00 a second time, ``hours`` earlier than it should."""
    before = basal("2026-04-13", "2026-04-13 14:00", 1.2)
    after = basal(f"2026-04-13 {14 - hours}:00", "2026-04-14", 1.2)
    rows = pd.concat([before, after], ignore_index=True)
    if true_time:
        start = pd.Timestamp("2026-04-13", tz=TZ).tz_convert("UTC")
        rows["timestamp_utc"] = start + pd.to_timedelta(rows.index * 5, unit="min")
    return rows


@pytest.mark.parametrize("true_time", [False, True])
@pytest.mark.parametrize(("hours", "complete"), [(1, True), (2, False), (10, False)])
def test_day_with_repeated_hours_is_not_complete(hours, complete, true_time):
    r = _day(basal=_clock_set_back(hours, true_time=true_time))
    assert r["repeated_minutes"] == pytest.approx(60 * hours)
    assert bool(r["complete"]) is complete


def test_two_pumps_in_one_hour_are_not_a_repeated_hour():
    b = pd.concat([basal("2026-04-13", "2026-04-14", 1.0, pump=p) for p in ("A", "B")])
    assert _day(basal=b)["repeated_minutes"] == 0


def test_suite_counts_days_with_repeated_hours():
    from core.metrics.report import ReportWindow
    from core.metrics.suite import compute_metric_suite

    from .helpers import Config

    s = compute_metric_suite(
        {"basal": _clock_set_back(3)}, config=Config(), window=ReportWindow(D, 1, TZ)
    )
    assert s.quality["days_with_repeated_hours"] == 1
