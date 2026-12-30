"""Each check is shown one clean input and one with a single planted fault."""

from __future__ import annotations

import pandas as pd
import pytest

from core.data_audit import audit, compare_history, render

T0 = pd.Timestamp("2026-01-10 08:00", tz="America/Los_Angeles")


def _status(frames, check):
    return {f.check: f for f in audit(frames)}[check]


def _cgm(minutes, **cols):
    n = len(minutes)
    return pd.DataFrame({
        "pump_serial": "P1", "seqnum": range(1, n + 1),
        "timestamp": [T0 + pd.Timedelta(minutes=m) for m in minutes],
        "bg_mgdl": 120, **cols,
    })


def test_repeated_key_is_a_problem():
    clean = _cgm([0, 5, 10])
    assert _status({"cgm": clean}, "cgm: one row per key").status == "ok"
    twice = clean.assign(seqnum=[1, 2, 2])
    found = _status({"cgm": twice}, "cgm: one row per key")
    assert (found.status, found.count, found.out_of) == ("problem", 1, 3)


def test_three_readings_in_one_second():
    assert _status({"cgm": _cgm([0, 0, 0, 5])}, "cgm: readings are spread out").count == 1


def test_a_zero_needs_a_status():
    check = "cgm: zeros have a reason"
    zeros = _cgm([0, 5]).assign(bg_mgdl=[0, 0], glucose_status=["high", None])
    assert _status({"cgm": zeros}, check).count == 1


def test_two_pumps_in_one_slot():
    both = _cgm([0, 1, 5]).assign(pump_serial=["P1", "P2", "P1"])
    assert _status({"cgm": both}, "cgm: one pump at a time").count == 1


def _stops(status, resume_minutes):
    return pd.DataFrame({
        "pump_serial": "P1",
        "suspend_timestamp": [T0, T0 + pd.Timedelta(minutes=60)],
        "resume_timestamp": pd.to_datetime(
            [None if m is None else T0 + pd.Timedelta(minutes=m) for m in resume_minutes], utc=True
        ),
        "suspend_reason": ["user", "alarm"], "pairing_status": status, "cause_id": [None, 2],
    })


@pytest.mark.parametrize("status, resume, check", [
    (["open", "paired"], [None, 70], "suspension: open ones are the latest"),
    (["paired", "paired"], [90, 95], "suspension: none overlap"),
    (["resume_only", "paired"], [0, 70], "suspension: starts are known"),
])
def test_suspension_faults(status, resume, check):
    good = _stops(["paired", "paired"], [30, 70])
    assert _status({"suspension": good}, check).status == "ok"
    assert _status({"suspension": _stops(status, resume)}, check).count == 1


def test_a_stop_without_its_alarm():
    stops = _stops(["paired", "paired"], [30, 70]).assign(cause_id=[None, None])
    found = _status({"suspension": stops}, "suspension: faults have a cause")
    assert (found.count, found.out_of) == (1, 1)


def _counter(units_at_end):
    minutes = range(0, 125, 5)
    basal = pd.DataFrame({
        "pump_serial": "P1", "seqnum": range(100, 125), "commanded_rate": 0.6,
        "timestamp": [T0 + pd.Timedelta(minutes=m) for m in minutes],
    })
    status = pd.DataFrame({
        "pump_serial": "P1", "seqnum": [1, 2],
        "timestamp": [T0, T0 + pd.Timedelta(minutes=120)],
        "basal_units_today": [4.0, units_at_end],
    })
    return {"basal": basal, "pump_status": status}


def test_basal_is_compared_with_the_pumps_counter():
    """0.6 U/h for two hours is 1.2 U, so the counter should go from 4.0 to 5.2."""
    check = "basal: agrees with the pump's counter"
    assert _status(_counter(5.2), check).status == "ok"
    assert _status(_counter(5.6), check).status == "problem"


def test_yesterdays_total_in_the_first_row_is_left_out():
    frames = _counter(5.2)
    first = frames["pump_status"].iloc[[0]].assign(
        seqnum=0, timestamp=T0 - pd.Timedelta(minutes=5), basal_units_today=20.0
    )
    frames["pump_status"] = pd.concat([first, frames["pump_status"]], ignore_index=True)
    found = _status(frames, "basal: agrees with the pump's counter")
    assert (found.status, found.out_of) == ("ok", 1)


def test_no_comparable_day_is_not_a_pass():
    assert _status(_counter(4.0), "basal: agrees with the pump's counter").status == "skipped"


def test_a_day_without_readings_is_counted():
    found = _status({"cgm": _cgm([0, 5, 2 * 1440])}, "cgm: every day has readings")
    assert (found.count, found.out_of, found.status) == (1, 3, "look")


def test_hours_only_the_older_copy_has_are_a_problem():
    older, newer = {"cgm": _cgm([0, 60, 120])}, {"cgm": _cgm([60, 125])}
    (found,) = compare_history(newer, older)
    assert (found.count, found.out_of, found.status) == (1, 3, "problem")


def test_report_shows_counts_and_no_readings():
    text = render(audit({"cgm": _cgm([0, 5]).assign(bg_mgdl=[0, 123])}))
    assert "1 of 2" in text
    assert "123" not in text and "2026" not in text and "P1" not in text


def test_an_hour_run_twice_is_counted():
    normal = pd.date_range("2026-03-02 08:00", periods=36, freq="5min", tz="UTC")
    again = pd.date_range("2026-03-02 09:02", periods=12, freq="5min", tz="UTC")
    basal = pd.DataFrame({"timestamp": normal.append(again), "pump_serial": "A"})
    found = _status({"basal": basal}, "basal: no hour runs twice")
    assert (found.count, found.out_of, found.status) == (1, 3, "look")
