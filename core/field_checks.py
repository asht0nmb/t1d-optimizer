"""How each label in ``core.field_labels`` was checked.

A column with no entry here cannot be ``verified``: a test compares the two.
Say what was compared with what. Leave out counts and values that describe a
person, since this file is public.

``LOG`` is one full day of raw pump log (G7 sensor). ``HISTORY`` is several
years of stored rows from several pumps. ``VENDOR`` is the event layout in
tconnectsync, which names a field but does not prove what it holds.
"""

from __future__ import annotations

__all__ = ["CHECKS", "COMMON"]

# Columns that mean the same in every table.
COMMON: dict[str, str] = {
    "pump_serial": "VENDOR: the serial the log was requested for.",
    "seqnum": "HISTORY: always rises with the log, across clock changes too.",
    "start_seqnum": "Copied from the first event's seqnum.",
    "bolus_id": "HISTORY: joins a bolus to its request, one missing in several years.",
    "timestamp": "LOG: sensor readings land 5 minutes apart on it, and it matches the clock-change events.",
    "timestamp_utc": "HISTORY: follows the clock-change events. LOG: a few minutes off Tandem's own estimate, because the pump's clock runs slow.",
}

CHECKS: dict[str, dict[str, str]] = {
    "cgm": {
        "bg_mgdl": "LOG: equals the glucose the pump copied into fingerstick entries, boluses and alerts at the same minute.",
        "glucose_status": "VENDOR names. LOG: only ordinary numbers seen, so high and low are untested.",
        "backfilled": "LOG: true exactly when the reading reached the pump minutes late.",
        "received_timestamp": "LOG: the delay to it equals the interval field the pump logs.",
        "trend_mgdl_per_min": "LOG: a tenth scale tracks the real change on live G7 readings, and every late reading had 0. G6 scale untested.",
        "algorithm_state": "VENDOR names for G7. LOG: 32 on every reading. HISTORY: failed-sensor alerts carry 35 or 37.",
        "sensor_type": "Set by which event type carried the reading.",
    },
    "bolus": {
        "timestamp": "HISTORY: a few minutes after the request with the same id, longer for larger doses.",
        "insulin_units": "LOG: equals the delivery event's own total.",
        "insulin_requested": "LOG: equals the request's total.",
        "iob_at_completion": "LOG: equals insulin on board at the request plus what was delivered.",
        "completion_status": "VENDOR names. LOG: only completed seen.",
        "extended_units": "VENDOR name. No extended bolus in the log day.",
    },
    "requests": {
        "timestamp": "HISTORY: before the matching bolus.",
        "carbs_g": "LOG: carbs divided by the carb ratio gives the food dose.",
        "bg_mgdl": "HISTORY: equals the last sensor reading on most user boluses. On automatic ones it equals neither the sensor nor a 30-minute-ahead value.",
        "iob": "LOG: equals the pump's own status counter to within the minutes between them.",
        "bolus_source": "LOG: automatic requests all carry the automatic type and no carbs.",
        "request_type": "VENDOR names. LOG: standard and automatic seen.",
        "food_insulin": "LOG: carbs divided by the carb ratio.",
        "correction_insulin": "LOG: non-zero exactly when the pump says a correction was calculated.",
        "total_requested": "HISTORY: food plus correction on every bolus that was not overridden.",
        "carb_ratio_g_per_u": "LOG: thousandths. Carbs divided by it gives the food dose.",
        "isf_mgdl_per_u": "LOG: reproduces the correction dose.",
        "target_bg_mgdl": "LOG: reproduces the correction dose.",
        "correction_included": "LOG: true exactly when a correction dose was calculated.",
        "declined_correction": "VENDOR name. Never true in the log day.",
        "extended_duration_minutes": "VENDOR name. No extended bolus in the log day.",
        "is_auto": "Follows from bolus_source.",
        "has_meal": "Follows from carbs_g.",
        "has_correction": "Follows from correction_insulin.",
        "is_override": "HISTORY: the only boluses where the total differs from food plus correction.",
        "override_direction": "Follows from override_delta.",
        "override_delta": "Total minus food minus correction.",
        "bolus_category": "Compared with the separate labels: an override with carbs loses its meal.",
    },
    "basal": {
        "commanded_rate": "LOG: adding it up over the day matches the pump's daily counter.",
        "rate_source": "LOG: every row's rate equals the profile or Control-IQ rate this names. Temporary rates are untested.",
        "profile_basal_rate": "LOG: equals the commanded rate whenever the source is the profile.",
        "algorithm_rate": "LOG: equals the commanded rate whenever the source is Control-IQ.",
        "temp_rate": "VENDOR name. None in the log day and only a handful stored.",
    },
    "pumping_events": {
        "action": "Set by which log event it came from.",
        "reason": "VENDOR names. HISTORY: alarm stops have a delivery alarm in the same second.",
        "cartridge_units": "HISTORY: falls between stops by the insulin delivered.",
        "reminder_minutes": "HISTORY: the resume reminder fires this many minutes later.",
    },
    "suspension": {
        "suspend_timestamp": "Time of the stop event.",
        "resume_timestamp": "Time of the restart event paired with it.",
        "suspend_timestamp_utc": "As timestamp_utc.",
        "resume_timestamp_utc": "As timestamp_utc.",
        "duration_minutes": "The two times subtracted.",
        "suspend_reason": "VENDOR names. HISTORY: alarm stops have a delivery alarm in the same second.",
        "cartridge_units_at_suspend": "HISTORY: falls between stops by the insulin delivered.",
        "pairing_status": "Rule in decision 0007, waiting for approval.",
        "pairing_suspect": "Rule in decision 0007: set when another stop or an implausible length sits between the two.",
        "cause_category": "HISTORY: the alarm logged in the same second as the stop.",
        "cause_id": "As cause_category.",
        "cause_name": "As cause_category.",
    },
    "events": {
        "event_type": "Set by which log event it came from.",
        "event_subtype": "VENDOR names. HISTORY: the no-control state appears once per suspension.",
        "previous_state": "HISTORY: equals the state the event before it set, over 99% of the time.",
        "details": "Each key has its own label in DETAIL_FIELDS.",
        "forced_by_alarm": "Time window in config, waiting for approval.",
    },
    "alarms": {
        "category": "Set by which log event it came from.",
        "action": "Set by which log event it came from.",
        "alarm_id": "VENDOR maps match for every code.",
        "alarm_name": "Status per code is in PUMP_CODES.md.",
        "vendor_name": "A test compares it with the installed tconnectsync.",
        "param1": "Checked per code. See PUMP_CODES.md.",
        "param2": "Checked per code. See PUMP_CODES.md.",
        "ack_source": "VENDOR names.",
    },
    "alarm_annunciations": {
        "category": "LOG: each follows an alarm, alert or sensor alert with the same id.",
        "alarm_id": "LOG: as category.",
        "alarm_name": "As alarms.alarm_name.",
        "pattern": "Not checked: no list of patterns exists.",
        "volume": "Not checked: no list of volume codes exists.",
    },
    "site_issues": {
        "first_occlusion_ts": "Computed from alarms 2 and 26.",
        "last_occlusion_ts": "Computed from alarms 2 and 26.",
        "occlusion_count": "Computed from alarms 2 and 26.",
        "resolved_by_site_change_ts": "Computed from site_changes.",
        "resolution_delay_minutes": "The two times subtracted.",
    },
    "site_changes": {
        "started_at": "Time of the first fill event.",
        "completed_at": "Time of the last fill event.",
        "steps": "Fill events in log order.",
        "kind": "Rule in decision 0009, waiting for approval.",
        "cartridge_units": "HISTORY: takes only a few round values, and later cartridge readings plus delivery often exceed it.",
        "tubing_units": "HISTORY: sizes match a tubing fill.",
        "cannula_units": "HISTORY: sizes match a cannula fill.",
        "forced_by_alarm": "Time window in config, waiting for approval.",
    },
    "cgm_gaps": {
        name: "Rule in decision 0008, waiting for approval."
        for name in ("start_ts", "kind", "end_ts", "duration_minutes", "missing_readings", "cause", "ongoing")
    },
    "cgm_sessions": {
        "started_at": "HISTORY: the join events, which the vendor's maps name the same way. Readings around them were not compared.",
        "ended_at": "HISTORY: readings run up to it and most often none follow within the hour.",
        "duration_days": "The two times subtracted.",
        "sensor_type": "Set by which log event it came from.",
        "stop_reason_code": "Not checked for G7.",
        "end_cause": "HISTORY: sensor alerts near the end of a session. The rule waits for approval.",
    },
    "cgm_connection": {
        "result": "LOG: live readings come with a connection and none with a miss.",
        "previous_state": "Not checked: no list of scanner states exists.",
        "current_state": "Not checked: no list of scanner states exists.",
        "fault_count": "VENDOR name.",
    },
    "pump_status": {
        "iob_units": "LOG: equals the bolus calculator's value to within the minutes between them.",
        "basal_units_today": "LOG: matches the basal rate added up since midnight.",
        "last_basal_rate": "LOG: equals the rate in force on nearly every row; the rest sit on a rate change.",
        "battery_percent": "LOG: tracks the battery voltage logged beside it.",
    },
    "bg_readings": {
        "bg_mgdl": "LOG: equals the last sensor reading on every sensor-filled entry.",
        "entry": "VENDOR names. LOG: sensor-filled entries equal the sensor.",
        "source": "VENDOR names.",
        "iob": "LOG: equals the request that follows.",
        "isf_mgdl_per_u": "LOG: equals the request that follows.",
        "target_bg_mgdl": "LOG: equals the request that follows.",
        "is_calibration": "VENDOR name. None in the log day.",
    },
    "pump_clock_changes": {
        "kind": "Set by which log event it came from.",
        "wall_before": "HISTORY: read from the change event. The error it corrected grows about a minute a month, as a slow clock would.",
        "wall_after": "HISTORY: as wall_before.",
        "shift_minutes": "The two times subtracted.",
        "utc_offset_minutes": "HISTORY: real zone offsets come out, but rounding to 15 minutes hides clock drift.",
    },
    "pump_settings": {
        name: "Not checked: no real settings upload has been read yet."
        for name in (
            "captured_at", "profile_id", "start_minute", "profile_name", "is_active", "basal_u_hr",
            "isf_mgdl_per_u", "carb_ratio_g_per_u", "target_bg_mgdl", "insulin_duration_minutes",
        )
    },
}
