"""Convert pump log events into normalized pandas DataFrames.

Each builder reads one kind of event and keeps every field that has a known
meaning. Intervals and combined events (suspensions, site changes, gaps) are
not made here: they need full history and live in :mod:`ingestion.derive`.

Column meanings: ``core/field_labels.py``. Codes: ``core/event_codes.py``.
"""

import json
import logging
import math
from collections import defaultdict
from datetime import datetime, timedelta

import pandas as pd

from tconnectsync.eventparser.events import (
    LidAaDailyStatus,
    LidAaPcmChange,
    LidAaUserModeChange,
    LidAlarmActivated,
    LidAlarmCleared,
    LidAlertActivated,
    LidAlertCleared,
    LidBasalDelivery,
    LidBasalRateChange,
    LidBgReadingTaken,
    LidBolexActivated,
    LidBolexCompleted,
    LidBolusActivated,
    LidBolusCompleted,
    LidBolusDelivery,
    LidBolusRequestedMsg1,
    LidBolusRequestedMsg2,
    LidBolusRequestedMsg3,
    LidCannulaFilled,
    LidCartridgeFilled,
    LidCarbsEntered,
    LidCgmAlertAckDex,
    LidCgmAlertActivated,
    LidCgmAlertActivatedDex,
    LidCgmAlertActivatedFsl2,
    LidCgmAlertCleared,
    LidCgmAlertClearedDex,
    LidCgmAlertClearedFsl2,
    LidCgmDataFsl2,
    LidCgmDataG7,
    LidCgmDataGxb,
    LidCgmJoinSessionFsl2,
    LidCgmJoinSessionG7,
    LidCgmJoinSessionGx,
    LidCgmStartSessionFsl2,
    LidCgmStartSessionGx,
    LidCgmStopSessionFsl2,
    LidCgmStopSessionG7,
    LidCgmStopSessionGx,
    LidDailyBasal,
    LidMalfunctionActivated,
    LidNewDay,
    LidPumpingResumed,
    LidPumpingSuspended,
    LidTubingFilled,
)
from tconnectsync.eventparser.raw_event import RawEvent

from core import alarm_registry
from core.event_codes import EVENT_CODES
from core.field_labels import FIELDS
from core.pump_clock import ClockChange, PumpClock, build_segments

logger = logging.getLogger(__name__)

# Classes a builder reads, plus those left out on purpose (see event_codes).
_HANDLED_TYPES = (
    LidCgmDataG7, LidCgmDataGxb, LidCgmDataFsl2,
    LidBolusCompleted, LidBolexCompleted,
    LidBolusRequestedMsg1, LidBolusRequestedMsg2, LidBolusRequestedMsg3,
    LidBasalDelivery,
    LidPumpingSuspended, LidPumpingResumed,
    LidCartridgeFilled, LidCannulaFilled, LidTubingFilled,
    LidCgmStartSessionGx, LidCgmJoinSessionGx, LidCgmStopSessionGx,
    LidCgmJoinSessionG7, LidCgmStopSessionG7,
    LidCgmStartSessionFsl2, LidCgmJoinSessionFsl2, LidCgmStopSessionFsl2,
    LidAaUserModeChange, LidAaPcmChange, LidNewDay, LidAaDailyStatus,
    LidAlarmActivated, LidAlarmCleared, LidAlertActivated, LidAlertCleared,
    LidCgmAlertActivatedDex, LidCgmAlertClearedDex, LidCgmAlertAckDex,
    LidCgmAlertActivated, LidCgmAlertCleared,
    LidCgmAlertActivatedFsl2, LidCgmAlertClearedFsl2,
    LidMalfunctionActivated,
    LidBgReadingTaken, LidDailyBasal,
    # Left out on purpose; the reasons are in core/event_codes.py.
    LidBolusDelivery, LidBolusActivated, LidBolexActivated,
    LidBasalRateChange, LidCarbsEntered,
)

_NO_CLOCK = PumpClock()


# ---------------------------------------------------------------------------
# Reading fields
# ---------------------------------------------------------------------------

def _num(event, *names: str) -> float | None:
    """First numeric value among ``names``, or None.

    Looks at the decoded event, then its raw contents. Anything that is not a
    number (missing, or a decoder that no longer fits) counts as absent.
    """
    for name in names:
        value = getattr(event, name, None)
        if value is None:
            props = getattr(event, "props", None)
            value = props.get(name.lower()) if isinstance(props, dict) else None
        if isinstance(value, (int, float)) and not (
            isinstance(value, float) and math.isnan(value)
        ):
            return value
    return None


def _int(event, *names: str) -> int | None:
    value = _num(event, *names)
    return None if value is None else int(value)


def _float(event, *names: str, scale: float = 1.0) -> float:
    value = _num(event, *names)
    return float("nan") if value is None else float(value) * scale


def _positive(event, *names: str, scale: float = 1.0) -> float:
    """A setting where the pump writes 0 for "does not apply"."""
    value = _float(event, *names, scale=scale)
    return value if value > 0 else float("nan")


def _flag(event, *names: str) -> bool | None:
    value = _num(event, *names)
    return None if value is None else bool(value)


def _named(mapping: dict[int, str], code: int | None) -> str | None:
    return None if code is None else mapping.get(code, f"unknown_{code}")


def _code(event) -> int | None:
    """Event code of an event tconnectsync has no class for."""
    return event.id if isinstance(event, RawEvent) else None


def _stamp(event, serial: str, clock: PumpClock) -> dict:
    """The columns every pump-log row shares."""
    when = clock.label(event.eventTimestamp.datetime)
    seqnum = _int(event, "seqNum")
    return {
        "pump_serial": serial,
        "seqnum": seqnum,
        "timestamp": when,
        "timestamp_utc": clock.to_utc(when, seqnum),
    }


def _frame(table: str, rows: list[dict], sort: str = "timestamp") -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=[f.name for f in FIELDS[table]])
    if "timestamp_utc" in df.columns:
        df["timestamp_utc"] = pd.to_datetime(df["timestamp_utc"], utc=True)
    if not df.empty:
        if "seqnum" in df.columns and df["seqnum"].notna().all():
            df = df.drop_duplicates("seqnum")  # the same event, fetched twice
        df = df.sort_values(sort, kind="stable").reset_index(drop=True)
    return df


# ---------------------------------------------------------------------------
# CGM
# ---------------------------------------------------------------------------

_TANDEM_EPOCH_NAIVE = datetime(2008, 1, 1)
_BACKFILL_BIT = 2  # cgmDataType is a set of flags, not a single value
_GLUCOSE_STATUS = {0: "value", 1: "high", 2: "low", 6: "do_not_show"}
_SENSOR_BY_CLASS = (
    (LidCgmDataG7, "g7"), (LidCgmDataGxb, "g6"), (LidCgmDataFsl2, "libre2"),
)


_NO_TREND = 127


def _decode_egv_timestamp(egv_seconds: int, event_dt) -> "datetime | None":
    """Sensor reading time: seconds since 2008-01-01 on the pump's clock.

    Labelled with the event's zone, not converted. 0 means not available.
    """
    if not isinstance(egv_seconds, int) or egv_seconds <= 0:
        return None
    naive_wall = _TANDEM_EPOCH_NAIVE + timedelta(seconds=egv_seconds)
    tz = event_dt.tzinfo if event_dt is not None else None
    return naive_wall.replace(tzinfo=tz) if tz is not None else naive_wall


def build_cgm_df(
    events: list, pump_serial: str, clock: PumpClock = _NO_CLOCK
) -> pd.DataFrame:
    """Every logged reading. A backfilled one is placed at its sensor time."""
    rows = []
    for e in events:
        sensor = next((s for cls, s in _SENSOR_BY_CLASS if isinstance(e, cls)), None)
        if sensor is None:
            continue
        backfilled = bool((_int(e, "cgmDataTypeRaw") or 0) & _BACKFILL_BIT)
        row = _stamp(e, pump_serial, clock)
        received = row["timestamp"]
        sensor_dt = (
            _decode_egv_timestamp(getattr(e, "egvTimeStamp", None), received)
            if backfilled else None
        )
        if sensor_dt is not None:
            row["timestamp"] = sensor_dt
            row["timestamp_utc"] = clock.to_utc(sensor_dt, row["seqnum"])
        rows.append({
            **row,
            "bg_mgdl": int(e.currentGlucoseDisplayValue),
            "glucose_status": _named(_GLUCOSE_STATUS, _int(e, "glucoseValueStatusRaw")),
            "backfilled": backfilled,
            "received_timestamp": received if sensor_dt is not None else None,
            # 0 on a late reading and 127 on any mean "not sent".
            "trend_mgdl_per_min": (
                float("nan") if backfilled or _int(e, "rateRaw") == _NO_TREND
                else _float(e, "rateRaw", scale=0.1)
            ),
            "algorithm_state": _int(e, "algorithmStateRaw", "algorithmState"),
            "sensor_type": sensor,
        })
    # Repeated readings are kept: core.cgm_quality decides which one to use.
    return _frame("cgm", rows)


# ---------------------------------------------------------------------------
# Bolus
# ---------------------------------------------------------------------------

_COMPLETION = {
    0: "stopped_by_user", 1: "stopped_by_alarm", 2: "stopped_by_malfunction",
    3: "completed", 5: "rejected", 6: "stopped_by_low_suspend",
}


def build_bolus_df(
    events: list, pump_serial: str, clock: PumpClock = _NO_CLOCK
) -> pd.DataFrame:
    """Delivered boluses, one row per bolus.

    An extended bolus ends twice, once for each part, under the same id. The
    parts are added together and ``extended_units`` keeps the second.
    """
    now_part: dict[int, dict] = {}
    later_part: dict[int, dict] = {}
    for e in events:
        if isinstance(e, LidBolexCompleted):
            target = later_part
        elif isinstance(e, LidBolusCompleted):
            target = now_part
        else:
            continue
        target[int(e.bolusId)] = {
            **_stamp(e, pump_serial, clock),
            "bolus_id": int(e.bolusId),
            "insulin_units": float(e.insulinDelivered),
            "insulin_requested": _float(e, "insulinRequested"),
            "iob_at_completion": _float(e, "iob"),
            "completion_status": _named(_COMPLETION, _int(e, "completionStatusRaw")),
            "extended_units": float("nan"),
        }
    rows = []
    for bolus_id in {**now_part, **later_part}:
        first, second = now_part.get(bolus_id), later_part.get(bolus_id)
        row = dict(first or second)
        if second is not None:
            row["extended_units"] = second["insulin_units"]
            if first is not None:
                for col in ("insulin_units", "insulin_requested"):
                    row[col] = first[col] + second[col]
                row["iob_at_completion"] = second["iob_at_completion"]
                row["completion_status"] = second["completion_status"]
        rows.append(row)
    return _frame("bolus", rows)


# ---------------------------------------------------------------------------
# Bolus request (three messages joined on the bolus id)
# ---------------------------------------------------------------------------

_REQUEST_TYPE = {
    0: "standard", 1: "extended", 2: "quick", 3: "automatic",
    4: "remote_standard", 5: "remote_extended", 6: "automatic_eating_soon",
    7: "late",
}


def _derive_bolus_source(msg2) -> str:
    """Who sized the bolus: user, auto or override."""
    options_raw = msg2.optionsRaw
    if not isinstance(options_raw, int) or options_raw not in _REQUEST_TYPE:
        logger.warning("Unexpected optionsRaw value: %r for bolusid %s", options_raw, msg2.bolusId)
        return "unknown"
    if options_raw in (3, 6):
        return "auto"
    if msg2.userOverrideRaw == 1:
        return "override"
    return "user"


def build_request_df(
    events: list, pump_serial: str, clock: PumpClock = _NO_CLOCK
) -> pd.DataFrame:
    """What was asked for, and the settings the calculator used."""
    parts: tuple[dict, dict, dict] = ({}, {}, {})
    for e in events:
        for i, cls in enumerate(
            (LidBolusRequestedMsg1, LidBolusRequestedMsg2, LidBolusRequestedMsg3)
        ):
            if isinstance(e, cls):
                parts[i][e.bolusId] = e
    msg1, msg2, msg3 = parts
    for n, later in ((2, msg2), (3, msg3)):
        for bid in later:
            if bid not in msg1:
                logger.warning(
                    "LidBolusRequestedMsg%d with bolusid=%s has no matching Msg1; discarding", n, bid)

    rows = []
    for bid, m1 in msg1.items():
        m2, m3 = msg2.get(bid), msg3.get(bid)
        if m2 is None:
            logger.warning("LidBolusRequestedMsg1 bolusid=%s has no matching Msg2", bid)
        rows.append({
            **_stamp(m1, pump_serial, clock),
            "bolus_id": int(m1.bolusId),
            "carbs_g": int(m1.carbAmount),
            "bg_mgdl": int(m1.bg),
            "iob": float(m1.iob),
            "bolus_source": "unknown" if m2 is None else _derive_bolus_source(m2),
            "request_type": _named(_REQUEST_TYPE, _int(m2, "optionsRaw")),
            "food_insulin": _float(m3, "foodBolusSize"),
            "correction_insulin": _float(m3, "correctionBolusSize"),
            "total_requested": _float(m3, "totalBolusSize"),
            "carb_ratio_g_per_u": _positive(m1, "carbRatioRaw", scale=0.001),
            "isf_mgdl_per_u": _positive(m2, "isf"),
            "target_bg_mgdl": _positive(m2, "targetBg"),
            "correction_included": _flag(m1, "correctionBolusIncludedRaw"),
            "declined_correction": _flag(m2, "declinedCorrectionRaw"),
            "extended_duration_minutes": _positive(m2, "duration"),
        })
    return _frame("requests", rows)


# ---------------------------------------------------------------------------
# Basal
# ---------------------------------------------------------------------------

_RATE_SOURCE_MAP = {
    0: "suspended", 1: "profile", 2: "temp_rate", 3: "algorithm",
    4: "temp_rate_and_algorithm",
}
_RATE_NOT_SET = 65535


def _rate(event, name: str) -> float:
    """Milliunits per hour to units per hour."""
    value = _num(event, name)
    if value is None or value == _RATE_NOT_SET:
        return float("nan")
    return float(value) / 1000.0


def build_basal_df(
    events: list, pump_serial: str, clock: PumpClock = _NO_CLOCK
) -> pd.DataFrame:
    """Commanded basal rate and the three rates it was chosen from."""
    return _frame("basal", [
        {
            **_stamp(e, pump_serial, clock),
            "commanded_rate": float(e.commandedRate) / 1000.0,
            "rate_source": _RATE_SOURCE_MAP.get(e.commandedRateSourceRaw, "unknown"),
            "profile_basal_rate": _rate(e, "profileBasalRate"),
            "algorithm_rate": _rate(e, "algorithmRate"),
            "temp_rate": _rate(e, "tempRate"),
        }
        for e in events if isinstance(e, LidBasalDelivery)
    ])


# ---------------------------------------------------------------------------
# Suspend and resume events
# ---------------------------------------------------------------------------

_SUSPEND_REASON_MAP = {
    0: "user", 1: "alarm", 2: "malfunction", 6: "plgs_auto",
}


def build_pumping_events_df(
    events: list, pump_serial: str, clock: PumpClock = _NO_CLOCK
) -> pd.DataFrame:
    """Every suspend and resume, unpaired. ingestion.derive pairs them."""
    rows = []
    for e in events:
        if isinstance(e, LidPumpingSuspended):
            action = "suspended"
            reason = _SUSPEND_REASON_MAP.get(e.suspendReasonRaw, "unknown")
        elif isinstance(e, LidPumpingResumed):
            action, reason = "resumed", None
        else:
            continue
        rows.append({
            **_stamp(e, pump_serial, clock),
            "action": action,
            "reason": reason,
            "cartridge_units": _int(e, "insulinAmount"),
            "reminder_minutes": _int(e, "rpaTimeout") if reason else None,
        })
    return _frame("pumping_events", rows)


def build_suspension_df(
    events: list, pump_serial: str, clock: PumpClock = _NO_CLOCK
) -> pd.DataFrame:
    """Suspensions from one batch of events."""
    from .derive import derive_suspensions

    return derive_suspensions(
        build_pumping_events_df(events, pump_serial, clock),
        build_alarm_df(events, pump_serial, clock),
    )


# ---------------------------------------------------------------------------
# Site changes, sessions, modes
# ---------------------------------------------------------------------------

_USER_MODE_MAP = {0: "normal", 1: "sleeping", 2: "exercising", 3: "eating_soon"}
_PCM_MAP = {0: "no_control", 1: "open_loop", 2: "pining", 3: "closed_loop"}
_MODE_ACTION = {
    0: "none", 1: "start_sleep", 2: "stop_sleep", 3: "start_exercise",
    4: "stop_exercise", 5: "stop_all", 6: "start_eating_soon",
    7: "stop_eating_soon",
}
_EXERCISE_CHOICE = {0: "continuous", 1: "timed"}
_SESSION_TYPES = (
    (LidCgmStartSessionGx, "start", "g6"), (LidCgmJoinSessionGx, "join", "g6"),
    (LidCgmStopSessionGx, "stop", "g6"),
    (LidCgmJoinSessionG7, "join", "g7"), (LidCgmStopSessionG7, "stop", "g7"),
    (LidCgmStartSessionFsl2, "start", "libre2"),
    (LidCgmJoinSessionFsl2, "join", "libre2"),
    (LidCgmStopSessionFsl2, "stop", "libre2"),
)
_FILL_TYPES = (
    (LidCartridgeFilled, "cartridge"), (LidCannulaFilled, "cannula"),
    (LidTubingFilled, "tubing"),
)


def _describe_event(e) -> tuple[str, str, str | None, dict] | None:
    """(event_type, event_subtype, previous_state, details), or None."""
    for cls, step in _FILL_TYPES:
        if isinstance(e, cls):
            if step == "cartridge":
                return "site_change", step, None, {
                    "insulin_volume": _num(e, "insulinVolume"),
                    "insulin_volume_v2": _num(e, "v2Volume"),
                }
            return "site_change", step, None, {
                "prime_size": _num(e, "primeSize"),
                "completion_status": _named(_COMPLETION, _int(e, "completionStatusRaw")),
            }
    for cls, action, sensor in _SESSION_TYPES:
        if isinstance(e, cls):
            return "cgm_session", action, None, {
                "sensor_type": sensor,
                # Seconds on the sensor's own clock, not wall time.
                "session_start_s": _num(e, "sessionStartTime"),
                # A G7 sensor sends this instead of a start time.
                "session_signature": _int(e, "sessionSignature"),
                "session_stop_s": _num(e, "sessionStopTime"),
                "session_join_s": _num(e, "sessionJoinTime"),
                "sensor_clock_s": _num(e, "cgmTimestamp", "currentTransmitterTime"),
                "planned_duration_days": _num(e, "sessionDuration"),
                "join_reason_code": _int(e, "sessionJoinReasonRaw", "sessionJoinReason"),
                "stop_reason_code": _int(e, "sessionStopReasonRaw", "sessionStopReason"),
                "stop_session_code": _int(e, "stopSessionCode"),
            }
    if isinstance(e, LidAaUserModeChange):
        return (
            "mode_change",
            _named(_USER_MODE_MAP, _int(e, "currentUserModeRaw")) or "unknown",
            _named(_USER_MODE_MAP, _int(e, "previousUserModeRaw")),
            {
                "requested_action": _named(_MODE_ACTION, _int(e, "requestedActionRaw")),
                "exercise_time": _num(e, "exerciseTime"),
                "exercise_choice": _named(_EXERCISE_CHOICE, _int(e, "exerciseChoiceRaw")),
                "exercise_stopped_by_timer": _flag(e, "exerciseStoppedByTimerRaw"),
                "sleep_started_by_user": _flag(e, "sleepStartedByGuiRaw"),
                "eating_soon_stopped_by_timer": _flag(e, "eatingSoonStoppedByTimerRaw"),
            },
        )
    if isinstance(e, LidAaPcmChange):
        return (
            "pcm_change",
            _named(_PCM_MAP, _int(e, "currentPcmRaw")) or "unknown",
            _named(_PCM_MAP, _int(e, "previousPcmRaw")),
            {
                "pump_suspended": _flag(e, "pumpSuspendedRaw"),
                "cgm_available": _flag(e, "cgmAvailableRaw"),
                "calculation_available": _flag(e, "calculationAvailableRaw"),
                "closed_loop_preferred": _flag(e, "closedLoopPreferredRaw"),
                "sufficient_closed_loop_params": _flag(e, "sufficientClosedLoopParamsRaw"),
            },
        )
    if isinstance(e, LidNewDay):
        return "daily_marker", "new_day", None, {
            "commanded_basal_rate": _num(e, "commandedBasalRate")}
    if isinstance(e, LidAaDailyStatus):
        return "daily_marker", "daily_status", None, {
            "control_state": _named(_PCM_MAP, _int(e, "pumpControlStateRaw")),
            "user_mode": _named(_USER_MODE_MAP, _int(e, "usermodeRaw")),
        }
    return None


def build_events_df(
    events: list, pump_serial: str, clock: PumpClock = _NO_CLOCK
) -> pd.DataFrame:
    """Site change steps, sensor sessions, mode and Control-IQ state changes.

    Every state is written as a name, in ``event_subtype``, ``previous_state``
    and ``details`` alike.
    """
    rows = []
    for e in events:
        described = _describe_event(e)
        if described is None:
            continue
        kind, subtype, previous, details = described
        rows.append({
            **_stamp(e, pump_serial, clock),
            "event_type": kind,
            "event_subtype": subtype,
            "previous_state": previous,
            "details": json.dumps({k: v for k, v in details.items() if v is not None}),
        })
    return _frame("events", rows).drop(columns=["forced_by_alarm"])


# ---------------------------------------------------------------------------
# Alarms, alerts, sensor alerts, malfunctions
# ---------------------------------------------------------------------------

_ALARM_TYPES = (
    ((LidAlarmActivated,), "alarm", "activated", "alarmIdRaw"),
    ((LidAlarmCleared,), "alarm", "cleared", "alarmIdRaw"),
    ((LidAlertActivated,), "alert", "activated", "alertIdRaw"),
    ((LidAlertCleared,), "alert", "cleared", "alertIdRaw"),
    ((LidCgmAlertActivatedDex, LidCgmAlertActivated, LidCgmAlertActivatedFsl2),
     "cgm_alert", "activated", "dalertIdRaw"),
    ((LidCgmAlertClearedDex, LidCgmAlertCleared, LidCgmAlertClearedFsl2),
     "cgm_alert", "cleared", "dalertIdRaw"),
    ((LidCgmAlertAckDex,), "cgm_alert", "ack", "dalertIdRaw"),
    ((LidMalfunctionActivated,), "malfunction", "activated", "malfIdRaw"),
)
# Codes without a tconnectsync class.
_ACK_CODES = {8: ("alarm", "alarmId"), 27: ("alert", "alertId")}
_ACK_SOURCE = {0: "user", 1: "software"}


def _classify_alarm(e) -> tuple[str, str, str] | None:
    code = _code(e)
    if code in _ACK_CODES:
        category, id_field = _ACK_CODES[code]
        return category, "ack", id_field
    for classes, category, action, id_field in _ALARM_TYPES:
        if isinstance(e, classes):
            return category, action, id_field
    return None


def build_alarm_df(
    events: list, pump_serial: str, clock: PumpClock = _NO_CLOCK
) -> pd.DataFrame:
    """Everything the pump warned about, named by ``core.alarm_registry``."""
    rows = []
    for e in events:
        kind = _classify_alarm(e)
        if kind is None:
            continue
        category, action, id_field = kind
        alarm_id = _int(e, id_field)
        if alarm_id is None:
            logger.warning("%s %s event without an id; skipping", category, action)
            continue
        spec = alarm_registry.lookup(category, alarm_id)
        rows.append({
            **_stamp(e, pump_serial, clock),
            "category": category,
            "action": action,
            "alarm_id": alarm_id,
            "alarm_name": spec.name,
            "vendor_name": spec.vendor_name,
            "param1": _float(e, "param1"),
            "param2": _float(e, "param2"),
            "ack_source": _named(_ACK_SOURCE, _int(e, "ackSourceRaw", "ackSource"))
            if action == "ack" else None,
        })
    return _frame("alarms", rows)


# aarmType in code 434. Each value was matched to the alarm raised in the same
# second on the one day of raw log available.
_ANNUNCIATION_CATEGORY = {3: "alert", 4: "alarm", 6: "cgm_alert"}


def build_annunciations_df(
    events: list, pump_serial: str, clock: PumpClock = _NO_CLOCK
) -> pd.DataFrame:
    """Each time the pump sounded or vibrated (code 434)."""
    rows = []
    for e in events:
        if _code(e) != 434:
            continue
        category = _named(_ANNUNCIATION_CATEGORY, _int(e, "aarmType"))
        alarm_id = _int(e, "aarmid")
        rows.append({
            **_stamp(e, pump_serial, clock),
            "category": category,
            "alarm_id": alarm_id,
            "alarm_name": alarm_registry.canonical_name(category, alarm_id)
            if alarm_id is not None and category in alarm_registry.CATEGORIES else None,
            "pattern": _int(e, "annunPattern"),
            "volume": _int(e, "annunVolume"),
        })
    return _frame("alarm_annunciations", rows)


_SCAN_CONNECTED, _SCAN_MISSED = 2, 3


def build_cgm_connection_df(
    events: list, pump_serial: str, clock: PumpClock = _NO_CLOCK
) -> pd.DataFrame:
    """Sensor connection attempts (code 219): the misses, and state changes.

    A success with no state change says nothing the reading itself does not.
    """
    rows = []
    for e in events:
        if _code(e) != 219:
            continue
        outcome = _int(e, "scanningEvent")
        before, after = _int(e, "previousScannerState"), _int(e, "currentScannerState")
        if outcome not in (_SCAN_CONNECTED, _SCAN_MISSED):
            continue
        if outcome == _SCAN_CONNECTED and before == after:
            continue
        rows.append({
            **_stamp(e, pump_serial, clock),
            "result": "connected" if outcome == _SCAN_CONNECTED else "missed",
            "previous_state": before,
            "current_state": after,
            "fault_count": _int(e, "scannerFaultCount"),
        })
    return _frame("cgm_connection", rows)


# ---------------------------------------------------------------------------
# Pump status, entered glucose, clock changes
# ---------------------------------------------------------------------------

def build_pump_status_df(
    events: list, pump_serial: str, clock: PumpClock = _NO_CLOCK
) -> pd.DataFrame:
    """The pump's own insulin on board and running basal total."""
    return _frame("pump_status", [
        {
            **_stamp(e, pump_serial, clock),
            "iob_units": _float(e, "iob"),
            "basal_units_today": _float(e, "dailyTotalBasal"),
            "last_basal_rate": _float(e, "lastBasalRate"),
            # Tandem sends the percentage as "abc". tconnectsync looks for two
            # other fields that real responses do not contain.
            "battery_percent": _float(e, "abc"),
        }
        for e in events if isinstance(e, LidDailyBasal)
    ])


def build_bg_readings_df(
    events: list, pump_serial: str, clock: PumpClock = _NO_CLOCK
) -> pd.DataFrame:
    """Glucose given to the bolus calculator, with the settings in force."""
    return _frame("bg_readings", [
        {
            **_stamp(e, pump_serial, clock),
            "bg_mgdl": _int(e, "bg"),
            "entry": _named({0: "manual", 1: "from_sensor"}, _int(e, "bgEntryTypeRaw")),
            "source": _named({0: "pump", 1: "remote"}, _int(e, "bgSourceTypeRaw")),
            "iob": _float(e, "iob"),
            "isf_mgdl_per_u": _positive(e, "isf"),
            "target_bg_mgdl": _positive(e, "targetBg"),
            "is_calibration": _flag(e, "cgmCalibrationRaw"),
        }
        for e in events if isinstance(e, LidBgReadingTaken)
    ])


def build_clock_changes_df(
    changes: list[ClockChange], pump_serial: str, clock: PumpClock
) -> pd.DataFrame:
    rows = []
    for c in changes:
        offset = clock.offset(c.seqnum)
        rows.append({
            "pump_serial": pump_serial,
            "seqnum": c.seqnum,
            "timestamp": pd.Timestamp(clock.label(c.wall_after)),
            "kind": "date" if abs(c.shift) >= timedelta(days=1) else "time",
            "wall_before": c.wall_before,
            "wall_after": c.wall_after,
            "shift_minutes": c.shift.total_seconds() / 60.0,
            "utc_offset_minutes": None if offset is None else offset.total_seconds() / 60.0,
        })
    return _frame("pump_clock_changes", rows, sort="seqnum")


def build_pump_settings_df(pump: dict) -> pd.DataFrame:
    """Profiles from the pump's latest upload, one row per time segment.

    ``pump`` is one entry of Tandem's pump list. Segments that are all zero
    are unused slots.
    """
    envelope = pump.get("settings") or {}
    profiles = ((envelope.get("details") or {}).get("profiles")) or {}
    captured = envelope.get("uploadedTimeStamp") or pump.get("lastUploadDate")
    if not captured:
        return _frame("pump_settings", [], sort="captured_at")
    rows = []
    for profile in profiles.get("profile") or []:
        for seg in profile.get("timeDependentSegments") or []:
            if not any(seg.get(k) for k in ("startTime", "basalRate", "isf", "carbRatio", "targetBg")):
                continue
            rows.append({
                "pump_serial": str(pump["serialNumber"]),
                "captured_at": pd.to_datetime(captured, utc=True),
                "profile_id": profile.get("idp"),
                "start_minute": seg.get("startTime"),
                "profile_name": profile.get("name"),
                "is_active": profile.get("idp") == profiles.get("activeIdp"),
                "basal_u_hr": (seg.get("basalRate") or 0) / 1000.0,
                "isf_mgdl_per_u": seg.get("isf"),
                "carb_ratio_g_per_u": (seg.get("carbRatio") or 0) / 1000.0,
                "target_bg_mgdl": seg.get("targetBg"),
                "insulin_duration_minutes": profile.get("insulinDuration"),
            })
    return _frame("pump_settings", rows, sort="captured_at")


# ---------------------------------------------------------------------------
# All tables
# ---------------------------------------------------------------------------

def _warn_unhandled(events: list) -> None:
    """Say so when the log holds something nobody has looked at yet."""
    counts: dict[str, int] = defaultdict(int)
    for e in events:
        if isinstance(e, _HANDLED_TYPES):
            continue
        code = _code(e)
        if code is None:
            known = getattr(type(e), "ID", None) in EVENT_CODES
        else:
            known = code in EVENT_CODES
        if not known:
            counts[type(e).__name__ if code is None else f"code {code}"] += 1
    for name, count in sorted(counts.items()):
        logger.warning("Unhandled event type %s: %d occurrences", name, count)


def build_all(
    events: list,
    pump_serial: str,
    config: dict | None = None,
    clock_changes: list[ClockChange] | None = None,
) -> dict[str, pd.DataFrame]:
    """Build every table from one batch of events for one pump.

    With *config*, intervals and labels are added too. They only see this
    batch; callers that store data rebuild them from full history with
    :func:`ingestion.derive.rebuild_derived`.
    """
    changes = clock_changes or []
    # Imported here to avoid a circular import at module load time.
    from .derive import pump_clock
    clock = pump_clock(changes, config)
    args = (events, pump_serial, clock)
    result = {
        "cgm": build_cgm_df(*args),
        "bolus": build_bolus_df(*args),
        "requests": build_request_df(*args),
        "basal": build_basal_df(*args),
        "pumping_events": build_pumping_events_df(*args),
        "events": build_events_df(*args),
        "alarms": build_alarm_df(*args),
        "alarm_annunciations": build_annunciations_df(*args),
        "cgm_connection": build_cgm_connection_df(*args),
        "pump_status": build_pump_status_df(*args),
        "bg_readings": build_bg_readings_df(*args),
        "pump_clock_changes": build_clock_changes_df(changes, pump_serial, clock),
        "suspension": build_suspension_df(*args),
    }
    _warn_unhandled(events)

    if config is not None:
        # Imported here to avoid a circular import at module load time.
        from .enrich import enrich_all
        result = enrich_all(result, config)
    return result
