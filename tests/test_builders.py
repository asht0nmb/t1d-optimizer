"""Tests for ingestion/builders.py — all 6 DataFrame builders."""

import logging
import math
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pandas as pd
import pytest

from tconnectsync.eventparser.events import (
    LidAaDailyStatus,
    LidAaPcmChange,
    LidAaUserModeChange,
    LidAlarmActivated,
    LidBasalDelivery,
    LidBolusCompleted,
    LidBolusRequestedMsg1,
    LidBolusRequestedMsg2,
    LidBolusRequestedMsg3,
    LidCannulaFilled,
    LidCgmDataG7,
    LidNewDay,
    LidPumpingResumed,
    LidPumpingSuspended,
)

from core.cgm_quality import clean_cgm
from core.field_labels import FIELDS
from core.schema import DERIVED_TABLES, TABLES
from ingestion.builders import (
    build_all,
    build_basal_df,
    build_bolus_df,
    build_cgm_df,
    build_events_df,
    build_request_df,
    build_suspension_df,
)

PST = timezone(timedelta(hours=-8))
SERIAL = "TEST123"


# ---------------------------------------------------------------------------
# Mock helpers
# ---------------------------------------------------------------------------

def _ts(dt: datetime):
    """Create a mock object whose .datetime property returns *dt*."""
    ts = MagicMock()
    ts.datetime = dt
    return ts


def _cgm(dt: datetime, bg: int, seq: int = 0) -> MagicMock:
    e = MagicMock(spec=LidCgmDataG7)
    e.eventTimestamp = _ts(dt)
    e.currentGlucoseDisplayValue = bg
    e.seqNum = seq
    e.cgmDataTypeRaw = 1
    e.egvTimeStamp = None
    return e


# tconnectsync's `egvTimeStamp` is a raw UINT32 (`int # sec`) counted from
# `TANDEM_EPOCH = 1199145600` (2008-01-01 UTC). The seconds are interpreted as
# a *local-wall-clock* offset from that epoch (matching upstream's
# `process_cgm_reading.timestamp_for`, which does `arrow.get(TANDEM_EPOCH +
# egvTimeStamp, tzinfo='UTC').replace(tzinfo=user_tz)` — i.e. components first,
# label after). The fixture below mirrors that contract so backfill tests
# exercise the real upstream type instead of a fabricated `.datetime`-having
# wrapper.
_TANDEM_EPOCH_NAIVE = datetime(2008, 1, 1)


def _egv_seconds(dt_sensor: datetime) -> int:
    """Encode `dt_sensor` (tz-aware) as the int the pump would emit."""
    naive_wall = dt_sensor.replace(tzinfo=None)
    return int((naive_wall - _TANDEM_EPOCH_NAIVE).total_seconds())


def _cgm_backfill(dt_event, dt_sensor, bg, seq=0, data_type_raw=2):
    e = MagicMock(spec=LidCgmDataG7)
    e.eventTimestamp = _ts(dt_event)
    e.currentGlucoseDisplayValue = bg
    e.seqNum = seq
    e.cgmDataTypeRaw = data_type_raw
    # Real upstream type: a plain int, NOT a wrapper with `.datetime`.
    e.egvTimeStamp = _egv_seconds(dt_sensor)
    return e


def _bolus_completed(dt: datetime, insulin: float, bolus_id: int) -> MagicMock:
    e = MagicMock(spec=LidBolusCompleted)
    e.eventTimestamp = _ts(dt)
    e.insulinDelivered = insulin
    e.bolusId = bolus_id
    return e


def _msg1(dt: datetime, bolus_id: int, carbs: int = 45, bg: int = 180, iob: float = 1.2) -> MagicMock:
    e = MagicMock(spec=LidBolusRequestedMsg1)
    e.eventTimestamp = _ts(dt)
    e.bolusId = bolus_id
    e.carbAmount = carbs
    e.bg = bg
    e.iob = iob
    return e


def _msg2(bolus_id: int, options_raw: int = 0, user_override: int = 0) -> MagicMock:
    e = MagicMock(spec=LidBolusRequestedMsg2)
    e.bolusId = bolus_id
    e.optionsRaw = options_raw
    e.userOverrideRaw = user_override
    return e


def _msg3(bolus_id: int, food: float = 3.0, correction: float = 1.0, total: float = 4.0) -> MagicMock:
    e = MagicMock(spec=LidBolusRequestedMsg3)
    e.bolusId = bolus_id
    e.foodBolusSize = food
    e.correctionBolusSize = correction
    e.totalBolusSize = total
    return e


def _basal(dt: datetime, commanded_rate: int, source_raw: int = 3) -> MagicMock:
    e = MagicMock(spec=LidBasalDelivery)
    e.eventTimestamp = _ts(dt)
    e.commandedRate = commanded_rate
    e.commandedRateSourceRaw = source_raw
    return e


def _suspend(dt: datetime, reason_raw: int = 0, insulin: int = 200) -> MagicMock:
    e = MagicMock(spec=LidPumpingSuspended)
    e.eventTimestamp = _ts(dt)
    e.suspendReasonRaw = reason_raw
    e.insulinAmount = insulin
    return e


def _resume(dt: datetime) -> MagicMock:
    e = MagicMock(spec=LidPumpingResumed)
    e.eventTimestamp = _ts(dt)
    return e


def _alarm_activated(dt, alarm_id_raw, alarm_name="TestAlarm"):
    e = MagicMock(spec=LidAlarmActivated)
    e.eventTimestamp = _ts(dt)
    e.alarmIdRaw = alarm_id_raw
    e.alarmId = MagicMock()
    e.alarmId.name = alarm_name
    return e


def _mode_change(dt: datetime, current: int, previous: int, seq: int = 1) -> MagicMock:
    e = MagicMock(spec=LidAaUserModeChange)
    e.eventTimestamp = _ts(dt)
    e.currentUserModeRaw = current
    e.previousUserModeRaw = previous
    e.requestedActionRaw = 0
    e.exerciseTime = 60
    e.seqNum = seq
    return e


def _new_day(dt: datetime, basal_rate: float = 0.8, seq: int = 10) -> MagicMock:
    e = MagicMock(spec=LidNewDay)
    e.eventTimestamp = _ts(dt)
    e.commandedBasalRate = basal_rate
    e.seqNum = seq
    return e


def _cannula(dt: datetime, prime: float = 0.3, seq: int = 20) -> MagicMock:
    e = MagicMock(spec=LidCannulaFilled)
    e.eventTimestamp = _ts(dt)
    e.primeSize = prime
    e.seqNum = seq
    return e


# ===========================================================================
# 1. build_cgm_df
# ===========================================================================


class TestBuildCgmDf:
    def test_basic_rows(self):
        dt1 = datetime(2026, 3, 20, 10, 0, tzinfo=PST)
        dt2 = datetime(2026, 3, 20, 10, 5, tzinfo=PST)
        events = [_cgm(dt1, 150, 1), _cgm(dt2, 160, 2)]
        df = build_cgm_df(events, SERIAL)
        assert len(df) == 2
        assert list(df.columns) == [f.name for f in FIELDS["cgm"]]
        assert df.iloc[0]["bg_mgdl"] == 150
        assert df.iloc[1]["bg_mgdl"] == 160

    def test_dedup_on_seqnum(self):
        """Two events with the same seqnum dedup to 1; same timestamp but different seqnum kept."""
        dt = datetime(2026, 3, 20, 10, 0, tzinfo=PST)
        # Same seqnum → dedup
        events = [_cgm(dt, 150, seq=1), _cgm(dt, 155, seq=1)]
        df = build_cgm_df(events, SERIAL)
        assert len(df) == 1
        assert df.iloc[0]["bg_mgdl"] == 150  # keep="first"

    def test_empty_list(self):
        df = build_cgm_df([], SERIAL)
        assert df.empty
        assert list(df.columns) == [f.name for f in FIELDS["cgm"]]

    def test_non_cgm_events_ignored(self):
        events = [_bolus_completed(datetime(2026, 3, 20, 10, 0, tzinfo=PST), 2.0, 1)]
        df = build_cgm_df(events, SERIAL)
        assert df.empty

    def test_backfill_preserved_not_deduped(self):
        """3 backfilled readings with same eventTimestamp but different seqnums → all 3 preserved."""
        dt_event = datetime(2026, 3, 20, 10, 0, tzinfo=PST)
        dt_s1 = datetime(2026, 3, 20, 9, 45, tzinfo=PST)
        dt_s2 = datetime(2026, 3, 20, 9, 50, tzinfo=PST)
        dt_s3 = datetime(2026, 3, 20, 9, 55, tzinfo=PST)
        events = [
            _cgm_backfill(dt_event, dt_s1, 120, seq=100),
            _cgm_backfill(dt_event, dt_s2, 125, seq=101),
            _cgm_backfill(dt_event, dt_s3, 130, seq=102),
        ]
        df = build_cgm_df(events, SERIAL)
        assert len(df) == 3

    def test_backfill_column_present(self):
        """backfilled=True for cgmDataTypeRaw=2."""
        dt_event = datetime(2026, 3, 20, 10, 0, tzinfo=PST)
        dt_sensor = datetime(2026, 3, 20, 9, 50, tzinfo=PST)
        events = [_cgm_backfill(dt_event, dt_sensor, 120, seq=100, data_type_raw=2)]
        df = build_cgm_df(events, SERIAL)
        assert df.iloc[0]["backfilled"] == True

    def test_live_reading_not_backfilled(self):
        """backfilled=False for cgmDataTypeRaw=1."""
        dt = datetime(2026, 3, 20, 10, 0, tzinfo=PST)
        events = [_cgm(dt, 150, seq=1)]
        df = build_cgm_df(events, SERIAL)
        assert df.iloc[0]["backfilled"] == False

    def test_backfill_stores_pump_received_time(self):
        """For backfills, received_timestamp stores the pump-received time (eventTimestamp)."""
        dt_event = datetime(2026, 3, 20, 10, 0, tzinfo=PST)
        dt_sensor = datetime(2026, 3, 20, 9, 50, tzinfo=PST)
        events = [_cgm_backfill(dt_event, dt_sensor, 120, seq=100)]
        df = build_cgm_df(events, SERIAL)
        assert df.iloc[0]["timestamp"] == dt_sensor  # sensor time is primary
        assert df.iloc[0]["received_timestamp"] == dt_event  # pump-received is secondary

    def test_seqnum_column_present(self):
        """seqnum column exists and has correct value."""
        dt = datetime(2026, 3, 20, 10, 0, tzinfo=PST)
        events = [_cgm(dt, 150, seq=42)]
        df = build_cgm_df(events, SERIAL)
        assert "seqnum" in df.columns
        assert df.iloc[0]["seqnum"] == 42

    def test_backfill_uses_sensor_time_as_timestamp(self):
        """Backfilled readings should use egvTimestamp (sensor time) as primary timestamp."""
        dt_event = datetime(2026, 3, 20, 12, 3, tzinfo=PST)  # pump received
        dt_sensor = datetime(2026, 3, 20, 9, 50, tzinfo=PST)  # actual reading
        events = [_cgm_backfill(dt_event, dt_sensor, 200, seq=100)]
        df = build_cgm_df(events, SERIAL)
        assert df.iloc[0]["timestamp"] == dt_sensor  # sensor time, not pump time

    def test_backfill_sorted_by_sensor_time(self):
        """Multiple backfills should sort by their actual sensor times, not arrival time."""
        dt_event = datetime(2026, 3, 20, 12, 3, tzinfo=PST)
        dt_s1 = datetime(2026, 3, 20, 9, 45, tzinfo=PST)
        dt_s2 = datetime(2026, 3, 20, 9, 50, tzinfo=PST)
        dt_s3 = datetime(2026, 3, 20, 9, 55, tzinfo=PST)
        events = [
            _cgm_backfill(dt_event, dt_s3, 130, seq=102),  # out of order
            _cgm_backfill(dt_event, dt_s1, 120, seq=100),
            _cgm_backfill(dt_event, dt_s2, 125, seq=101),
        ]
        df = build_cgm_df(events, SERIAL)
        assert len(df) == 3
        assert list(df["bg_mgdl"]) == [120, 125, 130]  # sorted by sensor time

    def test_live_reading_uses_event_timestamp(self):
        """Live readings should continue using eventTimestamp as primary timestamp."""
        dt = datetime(2026, 3, 20, 10, 0, tzinfo=PST)
        events = [_cgm(dt, 150, seq=1)]
        df = build_cgm_df(events, SERIAL)
        assert df.iloc[0]["timestamp"] == dt

    def test_backfill_int_egvtimestamp_round_trips_to_sensor_dt(self):
        """Regression for v2 stillborn fix: `egvTimestamp` is a raw `int`,
        never a wrapper with `.datetime`. The builder must decode the int
        through TANDEM_EPOCH + tz-replacement (mirroring upstream
        `process_cgm_reading.timestamp_for`) and produce a tz-aware datetime
        equal to the original sensor wall clock."""
        dt_event = datetime(2026, 3, 20, 12, 3, 16, tzinfo=PST)
        dt_sensor = datetime(2026, 3, 20, 9, 50, tzinfo=PST)
        events = [_cgm_backfill(dt_event, dt_sensor, 200, seq=100)]
        df = build_cgm_df(events, SERIAL)
        ts = df.iloc[0]["timestamp"]
        # Must be tz-aware and equal to dt_sensor in wall-clock + offset.
        assert ts.tzinfo is not None
        assert ts == dt_sensor
        # received_timestamp keeps the pump-received wall clock.
        assert df.iloc[0]["received_timestamp"] == dt_event

    def test_backfill_int_egvtimestamp_zero_falls_back_to_event_time(self):
        """A zero (or missing) egvTimeStamp on a backfilled row is sentinel
        for "no sensor time available"; we must fall back to eventTimestamp
        rather than emitting 2008-01-01 garbage."""
        dt_event = datetime(2026, 3, 20, 12, 3, 16, tzinfo=PST)
        e = MagicMock(spec=LidCgmDataG7)
        e.eventTimestamp = _ts(dt_event)
        e.currentGlucoseDisplayValue = 200
        e.seqNum = 100
        e.cgmDataTypeRaw = 2
        e.egvTimeStamp = 0
        df = build_cgm_df([e], SERIAL)
        assert df.iloc[0]["timestamp"] == dt_event

    def test_readings_one_second_apart_are_both_kept(self):
        """The table holds what the pump logged; core.cgm_quality picks one."""
        dt1 = datetime(2026, 3, 20, 12, 3, 15, tzinfo=PST)
        dt2 = datetime(2026, 3, 20, 12, 3, 16, tzinfo=PST)
        events = [_cgm(dt1, 344, seq=50), _cgm(dt2, 136, seq=51)]
        df = build_cgm_df(events, SERIAL)
        assert df["bg_mgdl"].tolist() == [344, 136]
        assert clean_cgm(df)["bg_mgdl"].tolist() == [344]

    def test_normal_5min_spacing_preserved(self):
        """Two readings 5 minutes apart: both kept."""
        dt1 = datetime(2026, 3, 20, 10, 0, tzinfo=PST)
        dt2 = datetime(2026, 3, 20, 10, 5, tzinfo=PST)
        events = [_cgm(dt1, 150, seq=60), _cgm(dt2, 160, seq=61)]
        df = build_cgm_df(events, SERIAL)
        assert len(df) == 2

    def test_exactly_60s_kept(self):
        """Two readings exactly 60 seconds apart: both kept (filter is strictly <60s)."""
        dt1 = datetime(2026, 3, 20, 10, 0, 0, tzinfo=PST)
        dt2 = datetime(2026, 3, 20, 10, 1, 0, tzinfo=PST)
        events = [_cgm(dt1, 150, seq=70), _cgm(dt2, 160, seq=71)]
        df = build_cgm_df(events, SERIAL)
        assert len(df) == 2


# ===========================================================================
# 2. build_bolus_df
# ===========================================================================


class TestBuildBolusDf:
    def test_basic_rows(self):
        dt = datetime(2026, 3, 20, 12, 0, tzinfo=PST)
        events = [_bolus_completed(dt, 3.5, 42)]
        df = build_bolus_df(events, SERIAL)
        assert len(df) == 1
        assert df.iloc[0]["insulin_units"] == 3.5
        assert df.iloc[0]["bolus_id"] == 42

    def test_empty_list(self):
        df = build_bolus_df([], SERIAL)
        assert df.empty


# ===========================================================================
# 3. build_request_df
# ===========================================================================


class TestBuildRequestDf:
    def test_full_three_way_join(self):
        dt = datetime(2026, 3, 20, 12, 0, tzinfo=PST)
        events = [_msg1(dt, 1), _msg2(1, options_raw=0, user_override=0), _msg3(1)]
        df = build_request_df(events, SERIAL)
        assert len(df) == 1
        row = df.iloc[0]
        assert row["bolus_source"] == "user"
        assert row["food_insulin"] == 3.0
        assert row["correction_insulin"] == 1.0
        assert row["total_requested"] == 4.0

    def test_msg1_only(self):
        dt = datetime(2026, 3, 20, 12, 0, tzinfo=PST)
        events = [_msg1(dt, 1)]
        df = build_request_df(events, SERIAL)
        assert len(df) == 1
        row = df.iloc[0]
        assert row["bolus_source"] == "unknown"
        assert math.isnan(row["food_insulin"])
        assert math.isnan(row["correction_insulin"])
        assert math.isnan(row["total_requested"])

    def test_msg1_plus_msg2_no_msg3(self):
        dt = datetime(2026, 3, 20, 12, 0, tzinfo=PST)
        events = [_msg1(dt, 1), _msg2(1, options_raw=3)]
        df = build_request_df(events, SERIAL)
        assert len(df) == 1
        row = df.iloc[0]
        assert row["bolus_source"] == "auto"
        assert math.isnan(row["food_insulin"])

    def test_orphan_msg2_msg3_discarded(self):
        """Msg2/Msg3 without matching Msg1 should not appear in output."""
        events = [_msg2(99), _msg3(99)]
        df = build_request_df(events, SERIAL)
        assert df.empty

    def test_carbs_zero_pure_correction(self):
        dt = datetime(2026, 3, 20, 12, 0, tzinfo=PST)
        events = [
            _msg1(dt, 1, carbs=0, bg=250, iob=0.5),
            _msg2(1),
            _msg3(1, food=0.0, correction=2.0, total=2.0),
        ]
        df = build_request_df(events, SERIAL)
        assert df.iloc[0]["carbs_g"] == 0

    def test_bolus_source_auto(self):
        dt = datetime(2026, 3, 20, 12, 0, tzinfo=PST)
        events = [_msg1(dt, 1), _msg2(1, options_raw=3)]
        df = build_request_df(events, SERIAL)
        assert df.iloc[0]["bolus_source"] == "auto"

    def test_bolus_source_auto_6(self):
        dt = datetime(2026, 3, 20, 12, 0, tzinfo=PST)
        events = [_msg1(dt, 1), _msg2(1, options_raw=6)]
        df = build_request_df(events, SERIAL)
        assert df.iloc[0]["bolus_source"] == "auto"

    def test_bolus_source_override(self):
        dt = datetime(2026, 3, 20, 12, 0, tzinfo=PST)
        events = [_msg1(dt, 1), _msg2(1, options_raw=0, user_override=1)]
        df = build_request_df(events, SERIAL)
        assert df.iloc[0]["bolus_source"] == "override"

    def test_bolus_source_user(self):
        dt = datetime(2026, 3, 20, 12, 0, tzinfo=PST)
        events = [_msg1(dt, 1), _msg2(1, options_raw=0, user_override=0)]
        df = build_request_df(events, SERIAL)
        assert df.iloc[0]["bolus_source"] == "user"

    def test_bolus_source_unknown_out_of_range(self):
        dt = datetime(2026, 3, 20, 12, 0, tzinfo=PST)
        events = [_msg1(dt, 1), _msg2(1, options_raw=99)]
        df = build_request_df(events, SERIAL)
        assert df.iloc[0]["bolus_source"] == "unknown"


# ===========================================================================
# 4. build_basal_df
# ===========================================================================


class TestBuildBasalDf:
    def test_commanded_rate_conversion(self):
        dt = datetime(2026, 3, 20, 14, 0, tzinfo=PST)
        events = [_basal(dt, 1500, source_raw=3)]
        df = build_basal_df(events, SERIAL)
        assert len(df) == 1
        assert df.iloc[0]["commanded_rate"] == pytest.approx(1.5)

    def test_plausibility_range(self):
        """All output rates should be in [0, 10] u/hr for any reasonable input."""
        events = [
            _basal(datetime(2026, 3, 20, 14, i, tzinfo=PST), rate, source_raw=1)
            for i, rate in enumerate([0, 500, 1000, 2000, 5000, 10000])
        ]
        df = build_basal_df(events, SERIAL)
        assert (df["commanded_rate"] >= 0).all()
        assert (df["commanded_rate"] <= 10).all()

    def test_rate_source_mapping(self):
        dt_base = datetime(2026, 3, 20, 14, 0, tzinfo=PST)
        events = [
            _basal(dt_base + timedelta(minutes=i), 1000, source_raw=src)
            for i, src in enumerate([0, 1, 2, 3, 4])
        ]
        df = build_basal_df(events, SERIAL)
        expected = ["suspended", "profile", "temp_rate", "algorithm", "temp_rate_and_algorithm"]
        assert list(df["rate_source"]) == expected

    def test_unknown_rate_source(self):
        dt = datetime(2026, 3, 20, 14, 0, tzinfo=PST)
        events = [_basal(dt, 1000, source_raw=99)]
        df = build_basal_df(events, SERIAL)
        assert df.iloc[0]["rate_source"] == "unknown"

    def test_empty_list(self):
        df = build_basal_df([], SERIAL)
        assert df.empty


# ===========================================================================
# 5. build_suspension_df
# ===========================================================================


class TestBuildSuspensionDf:
    def test_normal_pair(self):
        t0 = datetime(2026, 3, 20, 10, 0, tzinfo=PST)
        t1 = datetime(2026, 3, 20, 10, 30, tzinfo=PST)
        events = [_suspend(t0), _resume(t1)]
        df = build_suspension_df(events, SERIAL)
        assert len(df) == 1
        assert df.iloc[0]["duration_minutes"] == pytest.approx(30.0)
        assert df.iloc[0]["pairing_suspect"] == False

    def test_orphan_suspend(self):
        t0 = datetime(2026, 3, 20, 10, 0, tzinfo=PST)
        events = [_suspend(t0)]
        df = build_suspension_df(events, SERIAL)
        assert len(df) == 1
        assert pd.isna(df.iloc[0]["resume_timestamp"])
        assert math.isnan(df.iloc[0]["duration_minutes"])

    def test_orphan_resume_kept_without_a_length(self):
        t0 = datetime(2026, 3, 20, 10, 0, tzinfo=PST)
        events = [_resume(t0)]
        df = build_suspension_df(events, SERIAL)
        assert df["pairing_status"].tolist() == ["resume_only"]
        assert df["resume_timestamp"].tolist() == [t0]
        assert math.isnan(df.iloc[0]["duration_minutes"])

    def test_out_of_order_timestamps_sorted(self):
        """Resume before suspend in list, but correct after sort by timestamp."""
        t0 = datetime(2026, 3, 20, 10, 0, tzinfo=PST)
        t1 = datetime(2026, 3, 20, 10, 30, tzinfo=PST)
        # Put resume first in the list; builder should sort by timestamp
        events = [_resume(t1), _suspend(t0)]
        df = build_suspension_df(events, SERIAL)
        assert len(df) == 1
        assert df.iloc[0]["duration_minutes"] == pytest.approx(30.0)

    def test_duration_over_24h_suspect(self):
        t0 = datetime(2026, 3, 20, 10, 0, tzinfo=PST)
        t1 = t0 + timedelta(hours=25)
        events = [_suspend(t0), _resume(t1)]
        df = build_suspension_df(events, SERIAL)
        assert len(df) == 1
        assert df.iloc[0]["pairing_suspect"] == True

    def test_double_suspend_then_resume(self):
        """Two suspends then one resume: first episode closed at second suspend's time."""
        t0 = datetime(2026, 3, 20, 10, 0, tzinfo=PST)
        t1 = datetime(2026, 3, 20, 10, 15, tzinfo=PST)
        t2 = datetime(2026, 3, 20, 10, 45, tzinfo=PST)
        events = [_suspend(t0), _suspend(t1), _resume(t2)]
        df = build_suspension_df(events, SERIAL)
        assert len(df) == 2
        # First episode: closed by the second suspend, pairing_suspect=True
        assert df.iloc[0]["duration_minutes"] == pytest.approx(15.0)
        assert df.iloc[0]["pairing_suspect"] == True
        # Second episode: normal
        assert df.iloc[1]["duration_minutes"] == pytest.approx(30.0)
        assert df.iloc[1]["pairing_suspect"] == False

    def test_suspend_reason_mapping(self):
        t0 = datetime(2026, 3, 20, 10, 0, tzinfo=PST)
        t1 = datetime(2026, 3, 20, 10, 30, tzinfo=PST)
        events = [_suspend(t0, reason_raw=6), _resume(t1)]
        df = build_suspension_df(events, SERIAL)
        assert df.iloc[0]["suspend_reason"] == "plgs_auto"

    def test_alarm_enrichment_by_timestamp(self):
        """Alarm-caused suspend matched to LidAlarmActivated at same timestamp."""
        t0 = datetime(2026, 3, 20, 10, 0, tzinfo=PST)
        t1 = datetime(2026, 3, 20, 10, 30, tzinfo=PST)
        events = [
            _suspend(t0, reason_raw=1),
            _alarm_activated(t0, alarm_id_raw=2, alarm_name="OcclusionAlarm"),
            _resume(t1),
        ]
        df = build_suspension_df(events, SERIAL)
        assert len(df) == 1
        assert df.iloc[0]["cause_id"] == 2
        assert df.iloc[0]["cause_name"] == "occlusion_alarm"

    def test_no_alarm_at_timestamp_yields_nan(self):
        """Alarm-caused suspend with no matching LidAlarmActivated gets NaN."""
        t0 = datetime(2026, 3, 20, 10, 0, tzinfo=PST)
        t1 = datetime(2026, 3, 20, 10, 30, tzinfo=PST)
        events = [_suspend(t0, reason_raw=1), _resume(t1)]
        df = build_suspension_df(events, SERIAL)
        assert len(df) == 1
        assert pd.isna(df.iloc[0]["cause_id"])
        assert pd.isna(df.iloc[0]["cause_name"])

    def test_user_suspend_no_alarm_enrichment(self):
        """User-initiated suspend at same timestamp as alarm: no enrichment."""
        t0 = datetime(2026, 3, 20, 10, 0, tzinfo=PST)
        t1 = datetime(2026, 3, 20, 10, 30, tzinfo=PST)
        events = [
            _suspend(t0, reason_raw=0),
            _alarm_activated(t0, alarm_id_raw=2, alarm_name="OcclusionAlarm"),
            _resume(t1),
        ]
        df = build_suspension_df(events, SERIAL)
        assert len(df) == 1
        assert pd.isna(df.iloc[0]["cause_id"])
        assert pd.isna(df.iloc[0]["cause_name"])


# ===========================================================================
# 6. build_events_df
# ===========================================================================


class TestBuildEventsDf:
    def test_mode_change(self):
        dt = datetime(2026, 3, 20, 9, 0, tzinfo=PST)
        events = [_mode_change(dt, current=2, previous=0, seq=5)]
        df = build_events_df(events, SERIAL)
        assert len(df) == 1
        assert df.iloc[0]["event_type"] == "mode_change"
        assert df.iloc[0]["event_subtype"] == "exercising"
        assert df.iloc[0]["previous_state"] == "normal"

    def test_site_change_cannula(self):
        dt = datetime(2026, 3, 20, 9, 0, tzinfo=PST)
        events = [_cannula(dt, prime=0.3, seq=20)]
        df = build_events_df(events, SERIAL)
        assert len(df) == 1
        assert df.iloc[0]["event_type"] == "site_change"
        assert df.iloc[0]["event_subtype"] == "cannula"

    def test_daily_marker(self):
        dt = datetime(2026, 3, 20, 0, 0, tzinfo=PST)
        events = [_new_day(dt, basal_rate=0.8, seq=10)]
        df = build_events_df(events, SERIAL)
        assert len(df) == 1
        assert df.iloc[0]["event_type"] == "daily_marker"
        assert df.iloc[0]["event_subtype"] == "new_day"

    def test_empty_list(self):
        df = build_events_df([], SERIAL)
        assert df.empty


# ===========================================================================
# 7. build_all
# ===========================================================================


class TestBuildAll:
    def test_returns_dict_with_all_keys(self):
        events = [
            _cgm(datetime(2026, 3, 20, 10, 0, tzinfo=PST), 150),
            _bolus_completed(datetime(2026, 3, 20, 12, 0, tzinfo=PST), 3.0, 1),
        ]
        result = build_all(events, SERIAL)
        # Settings come from the pump list, the rest from ingestion.derive.
        later = {"pump_settings", *DERIVED_TABLES} - {"suspension"}
        assert set(result.keys()) == set(TABLES) - later

    def test_unknown_event_logged(self, caplog):
        """An event not in _HANDLED_TYPES should produce a warning log."""

        class FakeUnknownEvent:
            pass

        unknown = FakeUnknownEvent()
        unknown.eventTimestamp = _ts(datetime(2026, 3, 20, 10, 0, tzinfo=PST))
        events = [unknown]
        with caplog.at_level(logging.WARNING, logger="ingestion.builders"):
            build_all(events, SERIAL)
        assert any("FakeUnknownEvent" in msg for msg in caplog.messages)


class TestLabelsFromTheFieldCheck:
    """docs/updates/2026-12-30-field-label-check.md"""

    def test_a_backfilled_reading_has_no_trend(self):
        # The pump logs rate 0 on every late reading, which would read as flat.
        at = datetime(2026, 3, 20, 10, 0, tzinfo=PST)
        live, late, none = _cgm(at, 150, 1), _cgm_backfill(at, at - timedelta(minutes=30), 140, 2), _cgm(at, 150, 3)
        live.rateRaw, late.rateRaw, none.rateRaw = -12, 0, 127
        trend = build_cgm_df([live, late, none], SERIAL).set_index("seqnum")["trend_mgdl_per_min"]
        assert trend[1] == pytest.approx(-1.2)
        assert pd.isna(trend[2]) and pd.isna(trend[3])

    def test_every_details_key_has_a_label(self):
        from core.field_labels import DETAIL_FIELDS
        from ingestion import builders as b

        emitted: dict[str, set[str]] = {}
        classes = [c for c, *_ in (*b._FILL_TYPES, *b._SESSION_TYPES)]
        for cls in (*classes, b.LidAaUserModeChange, b.LidAaPcmChange, b.LidNewDay, b.LidAaDailyStatus):
            kind, _, _, details = b._describe_event(MagicMock(spec=cls))
            emitted.setdefault(kind, set()).update(details)
        assert emitted == {k: {f.name for f in fs} for k, fs in DETAIL_FIELDS.items()}
