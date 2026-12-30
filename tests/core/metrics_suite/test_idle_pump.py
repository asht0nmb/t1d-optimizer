"""A pump that is not worn logs zeros. Known answers from decision 0205."""

import datetime as dt

import pandas as pd
import pytest

from core.metrics.report import ReportWindow
from core.metrics.suite import compute_metric_suite

from .helpers import TZ, Config, basal, bolus

LAST = dt.date(2026, 4, 16)


def _suite(frames, days=4, last=LAST):
    return compute_metric_suite(
        frames, config=Config(), window=ReportWindow(end_date=last, days=days, tz=TZ)
    )


def _stopped(start: str, end: str, *, idle_pump="PUMP1", doses=()) -> dict:
    """1.2 U/h over 13 to 16 April, except for zeros from ``start`` to ``end``."""
    b = pd.concat(
        [
            basal("2026-04-13", start, 1.2),
            basal(start, end, 0.0, source="suspended", pump=idle_pump),
            basal(end, "2026-04-17", 1.2),
        ]
    )
    rows = [("2026-04-13 12:00", 1, 5.0), ("2026-04-16 12:00", 2, 5.0), *doses]
    return {"basal": b, "bolus": bolus(rows)}


def test_days_with_a_pump_nobody_wears_are_not_complete():
    s = _suite(_stopped("2026-04-14 06:00", "2026-04-15 12:00"))
    assert s.daily["insulin_complete"].tolist() == [True, False, False, True]
    assert s.daily["basal_unknown_minutes"].tolist() == pytest.approx([0, 1080, 720, 0])
    total = s.values["total_daily_insulin"]
    # days 1 and 4: 28.8 U of basal, with 5 U of boluses on each
    assert (total.value, total.n) == (pytest.approx(33.8), 2)
    assert s.values["zero_basal_minutes"].value == pytest.approx(0)


def test_an_eleven_hour_stop_is_real_time_without_basal():
    s = _suite(_stopped("2026-04-14 06:00", "2026-04-14 17:00"))
    assert s.daily["insulin_complete"].all()
    assert s.daily["zero_basal_minutes"].tolist() == pytest.approx([0, 660, 0, 0])


def test_a_bolus_shows_the_pump_was_worn():
    frames = _stopped("2026-04-14 06:00", "2026-04-15 12:00", doses=[("2026-04-14 21:00", 3, 2.0)])
    s = _suite(frames)
    assert s.daily["insulin_complete"].all()
    assert s.daily["zero_basal_minutes"].sum() == pytest.approx(1800)


def test_an_idle_pump_beside_a_worn_one_changes_nothing():
    worn = basal("2026-04-13", "2026-04-17", 1.2)
    idle = basal("2026-04-13", "2026-04-17", 0.0, source="suspended", pump="OLD")
    s = _suite({"basal": pd.concat([worn, idle])})
    assert s.daily["insulin_complete"].all()
    assert s.daily["basal_units"].tolist() == pytest.approx([28.8] * 4)


def test_a_period_inside_a_long_stop_has_no_insulin_figures():
    s = _suite(_stopped("2026-04-13 06:00", "2026-04-16 12:00"), days=1, last=dt.date(2026, 4, 15))
    assert not s.daily["insulin_complete"].any()
    for key in ("total_daily_insulin", "zero_basal_minutes"):
        assert s.values[key].value is None and s.values[key].reason, key


def test_suspensions_without_zero_rates_count_as_a_stop_too():
    frames = {
        "basal": pd.concat(
            [basal("2026-04-13", "2026-04-14 06:00", 1.2), basal("2026-04-15 12:00", "2026-04-17", 1.2)]
        ),
        "suspension": pd.DataFrame(
            {
                "suspend_timestamp": [pd.Timestamp("2026-04-14 06:00", tz=TZ)],
                "resume_timestamp": [pd.Timestamp("2026-04-15 12:00", tz=TZ)],
                "pump_serial": "PUMP1",
            }
        ),
    }
    assert _suite(frames).daily["insulin_complete"].tolist() == [True, False, False, True]
