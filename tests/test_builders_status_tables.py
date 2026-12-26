"""Known-answer tests for the v5 status tables and the alarm codes without a class.

Synthetic events only (tests/raw_events.py).
"""

from __future__ import annotations

import math

import pandas as pd
import pytest

from tests.raw_events import at_minutes as at
from tests.raw_events import build, raw

FAULT = {"faultLocatorData": 0}
# A clock change an hour before puts the log on home time (UTC-8 in January).
CHANGE = [raw(13, 0, at(-60), timePrior=6 * 3_600_000, timeAfter=7 * 3_600_000, rawRTCTime=0)]


def tables(*events):
    return build(list(events), CHANGE)


# ---------------------------------------------------------------- pump_status

def test_pump_status_keeps_the_pumps_iob_and_basal_so_far():
    row = tables(raw(81, 1, at(5), dailyTotalBasal=6.4, lastBasalRate=0.8, iob=1.5,
                     batteryChargePercentMSBRaw=15, batteryChargePercentLSBRaw=128,
                     batteryLipoMilliVolts=4000))["pump_status"].iloc[0]
    assert row["iob_units"] == pytest.approx(1.5)
    assert row["basal_units_today"] == pytest.approx(6.4)
    assert row["last_basal_rate"] == pytest.approx(0.8)
    assert row["timestamp_utc"] == pd.Timestamp("2031-01-15 16:05", tz="UTC")


@pytest.mark.xfail(strict=True, reason=(
    "Known bug, owned by the data foundation thread: builders.py reads a property "
    "named 'abc'; tconnectsync decodes battery from the MSB/LSB fields. Confirm the "
    "field name against one raw code-81 event, then remove this marker."))
def test_pump_status_battery_follows_tconnectsyncs_decoding():
    # tconnectsync: (256 * (MSB - 14) + LSB) / (3 * 256) -> (256 + 128) / 768 = 0.5
    row = tables(raw(81, 1, at(5), dailyTotalBasal=6.4, lastBasalRate=0.8, iob=1.5,
                     batteryChargePercentMSBRaw=15, batteryChargePercentLSBRaw=128,
                     batteryLipoMilliVolts=4000))["pump_status"].iloc[0]
    assert row["battery_percent"] == pytest.approx(50.0)


# ------------------------------------------------------- alarm_annunciations

@pytest.mark.parametrize(("aarm_type", "category", "name"), [
    (3, "alert", "low_power_alert_2"),
    (4, "alarm", "occlusion_alarm"),
    (6, "cgm_alert", "cgm_high"),
])
def test_annunciation_category_comes_from_aarm_type(aarm_type, category, name):
    row = tables(raw(434, 1, at(0), aarmType=aarm_type, aarmid=2, annunPattern=1,
                     annunVolume=2))["alarm_annunciations"].iloc[0]
    assert (row["category"], row["alarm_id"], row["alarm_name"]) == (category, 2, name)
    assert (row["pattern"], row["volume"]) == (1, 2)


def test_annunciation_with_an_unknown_type_keeps_the_code_and_no_name():
    row = tables(raw(434, 1, at(0), aarmType=9, aarmid=2))["alarm_annunciations"].iloc[0]
    assert row["category"] == "unknown_9"
    assert row["alarm_name"] is None


# ------------------------------------------------------------ cgm_connection

def test_connection_keeps_misses_and_state_changes_only():
    out = tables(
        raw(219, 1, at(0), scanningEvent=1, previousScannerState=2, currentScannerState=2),
        raw(219, 2, at(1), scanningEvent=2, previousScannerState=2, currentScannerState=2),
        raw(219, 3, at(5), scanningEvent=3, previousScannerState=2, currentScannerState=1,
            scannerFaultCount=1),
        raw(219, 4, at(10), scanningEvent=2, previousScannerState=1, currentScannerState=2),
    )["cgm_connection"]
    assert out["seqnum"].tolist() == [3, 4]
    assert out["result"].tolist() == ["missed", "connected"]
    assert out["fault_count"].iloc[0] == 1


# --------------------------------------------------------------- bg_readings

def test_bg_reading_names_entry_and_source_and_empties_a_zero_setting():
    row = tables(raw(16, 1, at(0), bg=123, bgEntryType=0, bgSourceType=1, cgmCalibration=1,
                     iob=2.5, isf=0, selectedIob=0, targetBg=110))["bg_readings"].iloc[0]
    assert row["bg_mgdl"] == 123
    assert (row["entry"], row["source"]) == ("manual", "remote")
    assert bool(row["is_calibration"])
    assert math.isnan(row["isf_mgdl_per_u"])  # 0 means "does not apply"
    assert row["target_bg_mgdl"] == 110.0


# --------------------------------------------------------- pump_clock_changes

def test_clock_changes_record_kind_shift_and_the_offset_after():
    changes = [
        raw(13, 10, at(0), timePrior=8 * 3_600_000, timeAfter=7 * 3_600_000, rawRTCTime=0),
        raw(14, 20, at(30), datePrior=8414, dateAfter=8415, rawRTCTime=0),
    ]
    out = build([raw(81, 30, at(40), dailyTotalBasal=1.0, lastBasalRate=1.0, iob=0.0)],
                changes)["pump_clock_changes"]
    assert out["seqnum"].tolist() == [10, 20]
    assert out["kind"].tolist() == ["time", "date"]
    assert out["shift_minutes"].tolist() == [-60.0, 1440.0]
    assert out["wall_after"].iloc[0] - out["wall_before"].iloc[0] == pd.Timedelta("-1h")


# --------------------------------------- alarms from codes 6, 8, 27, 171, 172

def test_old_firmware_sensor_alerts_are_read():
    out = tables(
        raw(171, 1, at(0), dalertId=11, param1=35, param2=0, **FAULT),
        raw(172, 2, at(5), dalertId=11),
    )["alarms"]
    assert out["category"].tolist() == ["cgm_alert", "cgm_alert"]
    assert out["action"].tolist() == ["activated", "cleared"]
    assert out["alarm_name"].tolist() == ["cgm_sensor_failed", "cgm_sensor_failed"]
    assert out["param1"].iloc[0] == 35.0


def test_a_malfunction_is_named_by_its_code():
    row = tables(raw(6, 1, at(0), malfId=99, param1=1, param2=2, **FAULT))["alarms"].iloc[0]
    assert (row["category"], row["action"], row["alarm_name"]) == (
        "malfunction", "activated", "malfunction_99")
    assert row["vendor_name"] is None or pd.isna(row["vendor_name"])


def test_pump_acknowledgements_are_kept_by_category():
    out = tables(
        raw(8, 1, at(0), alarmId=12),
        raw(27, 2, at(1), alertId=2, ackSource=0),
        raw(27, 3, at(2), alertId=2, ackSource=1),
    )["alarms"]
    assert out["action"].tolist() == ["ack", "ack", "ack"]
    assert out["category"].tolist() == ["alarm", "alert", "alert"]
    assert out["alarm_name"].tolist() == [
        "battery_shutdown_alarm", "low_power_alert_2", "low_power_alert_2"]
    assert out["ack_source"].tolist()[1:] == ["user", "software"]


def test_the_same_id_names_a_different_code_in_each_category():
    out = tables(
        raw(5, 1, at(0), alarmId=2, param1=7, param2=0, **FAULT),
        raw(4, 2, at(1), alertId=2, param1=0, param2=0, **FAULT),
        raw(171, 3, at(2), dalertId=2, param1=250, param2=240, **FAULT),
    )["alarms"]
    assert out["alarm_name"].tolist() == ["occlusion_alarm", "low_power_alert_2", "cgm_high"]
