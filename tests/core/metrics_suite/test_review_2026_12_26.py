"""Cases found by the review of 2026-12-26. Rules: records 0200, 0205, 0206, 0207."""

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from core.insulin_delivery import basal_segments
from core.metrics import ReportWindow
from core.metrics.insulin import daily_insulin
from core.metrics.meals import meal_table
from core.metrics.preprocess import clean_cgm
from core.metrics.settings import MetricSettings
from core.metrics.suite import compute_metric_suite

from .helpers import TZ, Config, basal, bolus, cgm, requests

S = MetricSettings()
D = dt.date(2026, 4, 14)


def at(text):
    return pd.Timestamp(text, tz=TZ)


def suspended(start, end=None, pump="PUMP1"):
    return pd.DataFrame(
        {
            "suspend_timestamp": [at(start)],
            "resume_timestamp": pd.to_datetime([at(end) if end else pd.NaT], utc=True),
            "pump_serial": pump,
        }
    )


def rows(first, last=None, **frames):
    first, last = dt.date.fromisoformat(first), dt.date.fromisoformat(last or first)
    days = [first + dt.timedelta(days=i) for i in range((last - first).days + 1)]
    return daily_insulin(frames, days=days, tz=TZ, settings=S)


def suite(days=1, **frames):
    return compute_metric_suite(
        frames, config=Config(), window=ReportWindow(end_date=D, days=days, tz=TZ)
    )


# --- pumps and suspensions


def test_retired_pumps_open_suspension_ends_when_the_new_pump_delivers():
    old = basal("2026-04-12", "2026-04-12 10:00", 1.0, pump="OLD")
    new = pd.concat(
        [
            basal("2026-04-12 11:00", "2026-04-13", 1.0, pump="NEW"),
            basal("2026-04-14 18:00", "2026-04-15", 1.0, pump="NEW"),
        ]
    )
    r = rows(
        "2026-04-12", "2026-04-14",
        basal=pd.concat([old, new]), suspension=suspended("2026-04-12 10:00", pump="OLD"),
    )
    assert r["complete"].tolist() == [True, False, False]
    assert r["zero_basal_minutes"].tolist() == pytest.approx([60, 0, 0])


def test_two_pumps_delivering_at_once_is_not_a_complete_day():
    two = pd.concat([basal("2026-04-14", "2026-04-15", 1.0, pump=p) for p in "AB"])
    s = suite(basal=two, bolus=bolus([("2026-04-14 12:00", 1, 6.0)]))
    assert s.values["total_daily_insulin"].value is None
    assert s.quality["days_with_two_pumps"] == 1


def test_changing_pumps_midday_is_a_complete_day():
    swap = pd.concat(
        [
            basal("2026-04-14", "2026-04-14 12:00", 1.0, pump="A"),
            basal("2026-04-14 12:05", "2026-04-15", 1.0, pump="B"),
        ]
    )
    r = rows("2026-04-14", basal=swap).iloc[0]
    assert r["complete"] and r["basal_units"] == pytest.approx(24, abs=0.3)


def test_old_open_suspension_does_not_turn_a_gap_into_zero_delivery():
    frames = {
        "basal": pd.concat(
            [basal("2026-04-01", "2026-04-03", 1.0), basal("2026-04-14", "2026-04-15", 1.0)]
        ),
        "suspension": suspended("2026-04-01 12:00"),
    }
    r = rows("2026-04-12", **frames).iloc[0]
    assert r["basal_unknown_minutes"] == 1440 and not r["complete"]


def test_open_suspension_with_nothing_after_it_becomes_unknown():
    r = rows(
        "2026-04-14", "2026-04-15",
        basal=basal("2026-04-14", "2026-04-14 12:00", 1.0),
        suspension=suspended("2026-04-14 12:00"),
    )
    assert r["zero_basal_minutes"].tolist() == [15, 0]
    assert r["complete"].tolist() == [False, False]


def test_completeness_does_not_depend_on_where_the_window_ends():
    b = pd.concat(
        [
            basal("2026-04-13", "2026-04-13 22:00", 1.0),
            basal("2026-04-13 22:00", "2026-04-13 22:05", 0.0, source="suspended"),
            basal("2026-04-14 02:00", "2026-04-15", 1.0),
        ]
    )
    short, long = rows("2026-04-13", basal=b), rows("2026-04-13", "2026-04-14", basal=b)
    assert short.iloc[0].fillna(-1).to_dict() == long.iloc[0].fillna(-1).to_dict()
    assert short.iloc[0]["complete"] and short.iloc[0]["zero_basal_minutes"] == 120


# --- clocks


def test_basal_days_follow_the_pump_clock():
    b = pd.concat(
        [
            basal("2026-04-12", "2026-04-13", 1.0),
            basal("2026-04-13", "2026-04-14", 2.0),
            basal("2026-04-14", "2026-04-15", 1.0),
        ]
    )
    for hours in (8, -8):
        moved = b.assign(timestamp_utc=b["timestamp"] + pd.Timedelta(hours=hours))
        r = rows("2026-04-13", basal=moved).iloc[0]
        assert r["basal_units"] == pytest.approx(48) and r["complete"], hours


def test_one_clock_for_basal_and_suspensions():
    b = basal("2026-04-14", "2026-04-15", 2.0)
    b["timestamp_utc"] = b["timestamp"] + pd.Timedelta(hours=1)
    sus = suspended("2026-04-14 10:00", "2026-04-14 12:00")
    sus["suspend_timestamp_utc"] = sus["resume_timestamp_utc"] = pd.NaT
    r = rows("2026-04-14", basal=b, suspension=sus).iloc[0]
    assert r["basal_units"] == pytest.approx(44) and r["basal_unknown_minutes"] == 0
    seg = basal_segments(b, sus, at("2026-04-14"), at("2026-04-15"))
    assert seg["units"].sum() == pytest.approx(44)


def test_closed_suspension_without_a_true_resume_is_not_open():
    b = basal("2026-04-14", "2026-04-14 10:00", 1.0)
    b["timestamp_utc"] = b["timestamp"]
    sus = suspended("2026-04-14 10:00", "2026-04-14 11:00")
    sus["suspend_timestamp_utc"], sus["resume_timestamp_utc"] = sus["suspend_timestamp"], pd.NaT
    seg = basal_segments(b, sus, at("2026-04-14"), at("2026-04-15"))
    off = seg[seg["state"] == "suspended"]
    assert (off["end"] - off["start"]).sum() == pd.Timedelta(hours=1)


def test_null_rate_source_is_accepted():
    # 00:00 to 11:55, the last one held for 15 minutes
    b = basal("2026-04-14", "2026-04-14 12:00", 0.0)
    b["rate_source"] = pd.array([None] * len(b), dtype="string")
    assert rows("2026-04-14", basal=b).iloc[0]["zero_basal_minutes"] == 730


# --- missing data is withheld, never zero

BASAL = basal("2026-04-14", "2026-04-15", 1.0)
BOLUS = bolus([("2026-04-14 12:00", 1, 5.0)])
REQUESTS = requests([("2026-04-14 12:00", 1, 0, "auto")])


@pytest.mark.parametrize(
    "req",
    [
        REQUESTS.drop(columns="bolus_source"),
        REQUESTS.assign(bolus_source=None),
        REQUESTS.assign(bolus_id=9),
    ],
)
def test_unlabelled_bolus_withholds_the_automatic_share(req):
    s = suite(basal=BASAL, bolus=BOLUS, requests=req)
    assert s.values["auto_bolus_share"].value is None
    assert s.values["total_daily_insulin"].value == pytest.approx(29)


def test_requests_without_a_pump_column_still_match():
    s = suite(basal=BASAL, bolus=BOLUS, requests=REQUESTS.drop(columns="pump_serial"))
    assert s.values["auto_bolus_share"].value == pytest.approx(100)


def test_requests_without_carbs_column_withhold_carbs():
    s = suite(basal=BASAL, bolus=BOLUS, requests=REQUESTS.drop(columns="carbs_g"))
    assert s.values["carbs_per_day"].value is None and s.values["meals_per_day"].value is None


@pytest.mark.parametrize(
    "bol",
    [
        BOLUS.assign(insulin_units=np.nan),
        BOLUS.drop(columns="insulin_units"),
        bolus([("2026-04-13 12:00", 1, 5.0)]),
    ],
)
def test_unknown_bolus_units_withhold_totals(bol):
    s = suite(basal=BASAL, bolus=bol, requests=REQUESTS)
    for key in ("total_daily_insulin", "basal_share", "bolus_per_day", "auto_bolus_share"):
        assert s.values[key].value is None and s.values[key].reason, key


# --- glucose and meals


def test_two_pumps_logging_one_sensor_do_not_double_the_readings():
    a = cgm("2026-04-14", [100] * 144, pump="A")
    b = cgm("2026-04-14 00:02", [100] * 144, pump="B")
    s = suite(cgm=pd.concat([a, b]))
    assert s.quality["coverage_pct"] == pytest.approx(50)
    assert s.quality["duplicates_dropped"] == 144


def test_readings_changed_by_status_are_counted():
    df = cgm("2026-04-14", [0, 0, 100]).assign(glucose_status=["high", "low", "value"])
    out, n = clean_cgm(df, S)
    assert out["bg"].tolist() == [400, 40, 100]
    assert (n.clipped_high, n.clipped_low) == (1, 1)


def test_cgm_without_timestamp_is_treated_as_missing():
    s = suite(cgm=cgm("2026-04-14", [100]).drop(columns="timestamp"))
    assert s.values["mean_glucose"].value is None


def test_undated_and_repeated_requests_do_not_add_to_a_meal():
    req = requests([("2026-04-14 12:00", 1, 40, "user")])
    lost = req.assign(timestamp=pd.NaT, bolus_id=2)
    out = meal_table(
        pd.concat([req, req, lost]), None, tz=TZ, high=180.0, settings=S,
        bolus=bolus([("2026-04-14 12:01", 1, 5.0)]),
    )
    assert out[["carbs_g", "n_requests", "bolus_units"]].values.tolist() == [[40, 1, 5]]
