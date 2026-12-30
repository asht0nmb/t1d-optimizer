"""Known-answer tests for the tables built from full history (ingestion/derive.py).

Synthetic events only (tests/raw_events.py).
"""

from __future__ import annotations

import math

import pandas as pd
import pytest

from ingestion.derive import (
    derive_cgm_gaps,
    derive_cgm_sessions,
    derive_site_changes,
    derive_suspensions,
)
from ingestion.enrich import enrich_events_df
from tests.raw_events import CONFIG, build, raw, reading
from tests.raw_events import at_minutes as at

FAULT = {"faultLocatorData": 0}
CHANGE = [raw(13, 0, at(-600), timePrior=6 * 3_600_000, timeAfter=7 * 3_600_000, rawRTCTime=0)]


def tables(*events):
    return build(list(events), CHANGE)


def suspend(seq, minutes, reason=0):
    return raw(11, seq, at(minutes), insulinAmount=150, preSuspendState=0, rpaTimeout=15,
               suspendReason=reason)


def resume(seq, minutes):
    return raw(12, seq, at(minutes), insulinAmount=149, preResumeState=0)


def suspensions(*events):
    t = tables(*events)
    return derive_suspensions(t["pumping_events"], t["alarms"])


# ---------------------------------------------------------------- suspensions

def test_a_resume_whose_suspend_came_before_the_window_has_no_length():
    row = suspensions(resume(5, 10)).iloc[0]
    assert row["pairing_status"] == "resume_only"
    assert row["suspend_reason"] == "unknown"
    assert math.isnan(row["duration_minutes"])
    assert row["resume_timestamp"] == row["suspend_timestamp"]


def test_the_same_resume_pairs_once_the_full_history_is_there():
    out = suspensions(suspend(4, 0), resume(5, 10))
    assert out["pairing_status"].tolist() == ["paired"]
    assert out["duration_minutes"].iloc[0] == pytest.approx(10.0)
    assert not out["pairing_suspect"].iloc[0]


def test_a_suspend_with_no_resume_is_left_open():
    row = suspensions(suspend(4, 0)).iloc[0]
    assert row["pairing_status"] == "open"
    assert pd.isna(row["resume_timestamp"])
    assert math.isnan(row["duration_minutes"])


def test_a_second_suspend_replaces_the_first():
    out = suspensions(suspend(4, 0), suspend(5, 20), resume(6, 30))
    assert out["pairing_status"].tolist() == ["replaced", "paired"]
    assert out["duration_minutes"].tolist() == [20.0, 10.0]
    assert out["pairing_suspect"].tolist() == [True, False]


def test_a_suspension_over_a_day_is_suspect():
    row = suspensions(suspend(4, 0), resume(5, 25 * 60)).iloc[0]
    assert row["pairing_status"] == "paired" and row["pairing_suspect"]


def test_the_cause_is_the_alarm_named_by_delivery_stopped():
    row = suspensions(
        raw(5, 1, at(0), alarmId=2, param1=7, param2=0, **FAULT),
        raw(5, 2, at(0), alarmId=23, param1=2, param2=0, **FAULT),
        suspend(3, 0, reason=1), resume(4, 10),
    ).iloc[0]
    assert (row["cause_category"], row["cause_id"], row["cause_name"]) == (
        "alarm", 2, "occlusion_alarm")


def test_a_malfunction_suspend_takes_the_malfunction_as_cause():
    row = suspensions(
        raw(6, 1, at(0), malfId=99, param1=0, param2=0, **FAULT),
        suspend(2, 0, reason=2), resume(3, 10),
    ).iloc[0]
    assert (row["cause_category"], row["cause_name"]) == ("malfunction", "malfunction_99")


def test_a_user_suspend_has_no_cause_even_with_an_alarm_nearby():
    row = suspensions(
        raw(5, 1, at(0), alarmId=2, param1=7, param2=0, **FAULT),
        suspend(2, 0, reason=0), resume(3, 10),
    ).iloc[0]
    assert row["cause_category"] is None and row["cause_name"] is None


def test_duration_uses_true_instants_across_a_clock_change():
    # The clock goes back an hour during the suspension: 20 wall minutes, 80 real ones.
    back = raw(13, 5, at(20), timePrior=9 * 3_600_000, timeAfter=8 * 3_600_000, rawRTCTime=0)
    t = build([suspend(4, 0), resume(6, 20)], [*CHANGE, back])
    row = derive_suspensions(t["pumping_events"], t["alarms"]).iloc[0]
    assert row["duration_minutes"] == pytest.approx(80.0)


# ---------------------------------------------------------------- CGM gaps

def gaps(events, last_seen=None):
    t = tables(*events)
    return derive_cgm_gaps(t["cgm"], t["alarms"], t["events"], CONFIG["cgm_gaps"],
                           last_seen=last_seen)


def test_a_stretch_never_filled_is_a_missing_gap():
    out = gaps([reading(1, at(0), 100), reading(2, at(5), 100), reading(3, at(40), 100)])
    assert out["kind"].tolist() == ["missing"]
    row = out.iloc[0]
    assert row["duration_minutes"] == 35.0 and row["missing_readings"] == 6
    assert not row["ongoing"]


def test_a_stretch_filled_by_backfill_is_late_not_missing():
    out = gaps([
        reading(1, at(0), 100),
        *[reading(i + 2, at(40), 100, sensed_at=at(5 * (i + 1))) for i in range(7)],
        reading(9, at(40), 100),
    ])
    assert out["kind"].tolist() == ["late"]
    assert out["missing_readings"].iloc[0] == 7
    assert out["duration_minutes"].iloc[0] == 40.0


def test_a_partly_filled_stretch_gives_one_gap_of_each_kind():
    out = gaps([
        reading(1, at(0), 100),
        reading(2, at(60), 100, sensed_at=at(30)),
        reading(3, at(60), 100),
    ])
    assert sorted(out["kind"]) == ["late", "missing", "missing"]
    late = out[out["kind"] == "late"].iloc[0]
    assert late["duration_minutes"] == 60.0 and late["missing_readings"] == 1


def test_a_gap_shorter_than_the_minimum_is_not_reported():
    assert gaps([reading(1, at(0), 100), reading(2, at(10), 100)]).empty


def test_a_gap_still_open_at_the_last_pump_event_is_ongoing():
    out = gaps([reading(1, at(0), 100), reading(2, at(5), 100)],
               last_seen=pd.Timestamp(at(60)).tz_localize("America/Los_Angeles").tz_convert("UTC"))
    row = out.iloc[-1]
    assert row["ongoing"] and row["kind"] == "missing" and pd.isna(row["end_ts"])


def test_a_specific_sensor_alert_beats_signal_loss_as_the_cause():
    out = gaps([
        reading(1, at(0), 100),
        raw(369, 2, at(10), dalertId=14, sensorType=1, param1=20, param2=0, **FAULT),
        raw(369, 3, at(15), dalertId=11, sensorType=1, param1=35, param2=0, **FAULT),
        reading(4, at(60), 100),
    ])
    assert out["cause"].tolist() == ["cgm_sensor_failed"]


def test_signal_loss_alone_is_the_cause_when_nothing_else_fired():
    out = gaps([
        reading(1, at(0), 100),
        raw(369, 2, at(25), dalertId=14, sensorType=1, param1=20, param2=0, **FAULT),
        reading(3, at(60), 100),
    ])
    assert out["cause"].tolist() == ["cgm_out_of_range"]


# ---------------------------------------------------------------- CGM sessions

def g6(code, seq, minutes, **props):
    return raw(code, seq, at(minutes), currentTransmitterTime=seq, sessionDuration=10, **props)


def sessions(*events):
    t = tables(*events)
    return derive_cgm_sessions(t["events"], t["alarms"])


def test_start_join_stop_is_one_session_with_its_length_and_reason():
    out = sessions(
        g6(212, 1, 0, sessionStartTime=1000),
        g6(213, 2, 5, sessionStartTime=1000, sessionJoinReason=1),
        raw(369, 3, at(2 * 1440 - 10), dalertId=13, sensorType=1, param1=0, param2=0, **FAULT),
        g6(214, 4, 2 * 1440, sessionStartTime=1000, sessionStopTime=9000, sessionStopReason=2),
    )
    assert len(out) == 1
    row = out.iloc[0]
    assert row["sensor_type"] == "g6"
    assert row["duration_days"] == pytest.approx(2.0)
    assert row["stop_reason_code"] == 2
    assert row["end_cause"] == "cgm_sensor_expired"


def test_a_session_with_no_stop_keeps_an_empty_end():
    out = sessions(
        g6(212, 1, 0, sessionStartTime=1000),
        g6(212, 2, 3 * 1440, sessionStartTime=5000),
    )
    assert len(out) == 2
    assert pd.isna(out["ended_at"].iloc[0])  # the next start is not this one's stop


def test_a_join_of_the_same_session_after_a_restart_is_not_a_new_session():
    out = sessions(
        g6(213, 1, 0, sessionStartTime=1000, sessionJoinReason=1),
        g6(213, 2, 600, sessionStartTime=1000, sessionJoinReason=2),
    )
    assert len(out) == 1


def test_a_g7_sensor_joined_again_is_the_same_session():
    """A G7 sensor sends a signature and no start time."""
    out = sessions(
        raw(394, 1, at(0), sessionSignature=77),
        raw(394, 2, at(600), sessionSignature=77),
        raw(394, 3, at(3 * 1440), sessionSignature=88),
    )
    assert len(out) == 2


# ---------------------------------------------------------------- site changes

def cartridge(seq, minutes, units=200.0):
    return raw(33, seq, at(minutes), insulinVolume=units, v2Volume=units)


def tubing(seq, minutes, prime=12.5):
    return raw(63, seq, at(minutes), primeSize=prime, completionStatus=3)


def cannula(seq, minutes, prime=0.3):
    return raw(61, seq, at(minutes), primeSize=prime, completionStatus=3)


def site_changes(*events, enrich=False):
    t = tables(*events)
    events_df = t["events"]
    if enrich:
        events_df = enrich_events_df(events_df, t["alarms"], CONFIG["site_change_detection"])
    return derive_site_changes(events_df, CONFIG["site_changes"])


def test_cartridge_tubing_and_cannula_in_order_are_one_full_change():
    out = site_changes(cartridge(1, 0), tubing(2, 5), tubing(3, 7, prime=2.5), cannula(4, 10))
    assert len(out) == 1
    row = out.iloc[0]
    assert (row["kind"], row["steps"]) == ("full", "cartridge,tubing,cannula")
    assert row["cartridge_units"] == 200.0
    assert row["tubing_units"] == pytest.approx(15.0)  # repeated tubing primes add up
    assert row["cannula_units"] == pytest.approx(0.3)


def test_a_step_after_the_window_starts_a_new_change():
    out = site_changes(cartridge(1, 0), tubing(2, 5), cannula(3, 5 + 61))
    assert out["kind"].tolist() == ["cartridge_and_tubing", "cannula_only"]


def test_a_step_out_of_order_starts_a_new_change():
    out = site_changes(cannula(1, 0), cartridge(2, 5), tubing(3, 10))
    assert out["kind"].tolist() == ["cannula_only", "cartridge_and_tubing"]


def test_a_change_is_forced_only_when_every_step_followed_a_battery_shutdown():
    shutdown = raw(5, 1, at(0), alarmId=12, param1=0, param2=0, **FAULT)
    forced = site_changes(shutdown, cartridge(2, 10, units=150.0), tubing(3, 12), enrich=True)
    assert forced["forced_by_alarm"].tolist() == [True]
    real_fill = site_changes(shutdown, cartridge(2, 10, units=250.0), tubing(3, 12), enrich=True)
    assert real_fill["forced_by_alarm"].tolist() == [False]
