"""What every stored column means, and how far that label can be trusted.

This is the single source for column order, column types and labels. The
Postgres converters, the draft migration, the JSON export for the web app and
``docs/operating_docs/DATA_CATALOG_V5.md`` all follow from it.

``status`` is one of:

* ``verified``: the label was checked against stored data or the raw pump log
* ``under_review``: taken from the vendor's field name, or it rests on a rule
  the owner has not approved yet
* ``known_wrong``: the stored values do not mean what the name says; ``note``
  gives the reason

Decision record: ``docs/decisions/0006-field-labels.md``.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

__all__ = ["FIELDS", "Field", "STATUSES", "field", "to_json_dict"]

STATUSES = ("verified", "under_review", "known_wrong")


@dataclass(frozen=True)
class Field:
    name: str
    kind: str  # text | int | float | bool | ts | wall | json
    label: str
    unit: str = ""
    status: str = "verified"
    note: str = ""
    required: bool = False
    # False for fields the v4 pipeline dropped: empty until data is re-pulled.
    in_v4: bool = True


def _new(name: str, kind: str, label: str, unit: str = "", status: str = "verified",
         note: str = "") -> Field:
    return Field(name, kind, label, unit, status, note, in_v4=False)


_SERIAL = Field("pump_serial", "text", "Pump the row came from", required=True,
                note="Identifies a device. Show only the last four characters.")
_SEQ = Field("seqnum", "int", "Position in the pump's own log", required=True,
             note="Always rises, even when the pump's clock goes back.")
_TS = Field("timestamp", "ts", "Pump clock time, labelled with the home time zone",
            required=True,
            note="Right for time of day. Off by the clock error when the pump's clock was wrong, or by the zone difference while travelling. Use timestamp_utc for elapsed time.")
_UTC = _new("timestamp_utc", "ts", "True time", status="under_review",
            note="Worked out from the pump's clock changes. Empty when they were not captured.")

FIELDS: dict[str, tuple[Field, ...]] = {
    "cgm": (
        _SERIAL, _SEQ, _TS, _UTC,
        Field("bg_mgdl", "int", "Sensor glucose as logged", "mg/dL", required=True,
              note="Uncleaned. A zero stands for a high or low reading, and newer pumps log values past the sensor's 40 to 400 range. Use core.cgm_quality.clean_cgm."),
        _new("glucose_status", "text", "Whether the value is a number, 'high', 'low' or 'do not show'"),
        Field("backfilled", "bool", "Arrived late, after the sensor reconnected"),
        Field("received_timestamp", "ts", "When the pump received a backfilled reading",
              note="Stored as sensor_timestamp before v5, which said the opposite."),
        _new("trend_mgdl_per_min", "float", "Rate of change reported by the sensor", "mg/dL per minute",
             "under_review", "Scale (a tenth) is from tconnectsync."),
        _new("algorithm_state", "int", "Sensor's internal state code", status="under_review"),
        _new("sensor_type", "text", "Sensor model: g6, g7, libre2"),
    ),
    "bolus": (
        _SERIAL, Field("bolus_id", "int", "Pump's id for the bolus", required=True),
        _new("seqnum", "int", "Position in the pump's own log"), _TS, _UTC,
        Field("insulin_units", "float", "Insulin delivered", "units", required=True),
        _new("insulin_requested", "float", "Insulin requested", "units"),
        _new("iob_at_completion", "float", "Insulin on board when the bolus ended", "units"),
        _new("completion_status", "text", "How the bolus ended"),
        _new("extended_units", "float", "Part delivered over time", "units", "under_review",
             "Included in insulin_units. No extended bolus was available to test."),
    ),
    "requests": (
        _SERIAL, Field("bolus_id", "int", "Pump's id for the bolus", required=True),
        _new("seqnum", "int", "Position in the pump's own log"), _TS, _UTC,
        Field("carbs_g", "int", "Carbs entered", "g"),
        Field("bg_mgdl", "int", "Glucose used by the calculator", "mg/dL", "under_review",
              "Not a fingerstick. On user boluses it follows the sensor. On automatic boluses it is a value from Control-IQ, not current glucose. Zero means none."),
        Field("iob", "float", "Insulin on board used by the calculator", "units"),
        Field("bolus_source", "text", "Who sized the bolus: user, auto, override"),
        _new("request_type", "text", "Standard, extended, quick, automatic, remote or late"),
        Field("food_insulin", "float", "Calculated dose for carbs", "units"),
        Field("correction_insulin", "float", "Calculated dose for glucose", "units"),
        Field("total_requested", "float", "Dose requested", "units"),
        _new("carb_ratio_g_per_u", "float", "Carb ratio in force", "g per unit"),
        _new("isf_mgdl_per_u", "float", "Correction factor in force", "mg/dL per unit"),
        _new("target_bg_mgdl", "int", "Target glucose in force", "mg/dL"),
        _new("correction_included", "bool", "A correction was part of the bolus", status="under_review"),
        _new("declined_correction", "bool", "The user turned the suggested correction down", status="under_review"),
        _new("extended_duration_minutes", "float", "Length of the extended part", "minutes", "under_review"),
        Field("is_auto", "bool", "Sized and started by Control-IQ"),
        Field("has_meal", "bool", "Carbs were entered"),
        Field("has_correction", "bool", "The calculator included a correction"),
        Field("is_override", "bool", "The user changed the calculated dose"),
        Field("override_direction", "text", "Whether the change was up, down or none"),
        Field("override_delta", "float", "Units added or removed by the user", "units"),
        Field("bolus_category", "text", "Old single category", status="known_wrong",
              note="Hides meals and corrections inside overrides. Use the separate labels."),
    ),
    "basal": (
        _SERIAL, _SEQ, _TS, _UTC,
        Field("commanded_rate", "float", "Rate the pump was told to run", "units per hour", required=True,
              note="Not the amount delivered. Use core.insulin_delivery."),
        Field("rate_source", "text", "What set the rate"),
        _new("profile_basal_rate", "float", "Rate in the active profile", "units per hour"),
        _new("algorithm_rate", "float", "Rate Control-IQ asked for", "units per hour",
             note="Empty when Control-IQ was not setting the rate."),
        _new("temp_rate", "float", "Temporary rate", "units per hour", "under_review"),
    ),
    "pumping_events": (
        _SERIAL, _SEQ, _TS, _UTC,
        _new("action", "text", "suspended or resumed"),
        _new("reason", "text", "Why delivery stopped"),
        _new("cartridge_units", "int", "Insulin left in the cartridge", "units"),
        _new("reminder_minutes", "int", "Time until the pump reminds the user to resume", "minutes"),
    ),
    "suspension": (
        _SERIAL, Field("start_seqnum", "int", "Log position of the event that opened the row", required=True, in_v4=False),
        Field("suspend_timestamp", "ts", "When delivery stopped, pump clock", required=True),
        Field("resume_timestamp", "ts", "When delivery restarted, pump clock"),
        _new("suspend_timestamp_utc", "ts", "When delivery stopped, true time", status="under_review"),
        _new("resume_timestamp_utc", "ts", "When delivery restarted, true time", status="under_review"),
        Field("duration_minutes", "float", "Time without delivery", "minutes"),
        Field("suspend_reason", "text", "User, alarm, malfunction or automatic"),
        Field("cartridge_units_at_suspend", "int", "Insulin left in the cartridge", "units",
              note="Stored as insulin_at_suspend before v5 and described as insulin on board."),
        Field("pairing_status", "text", "paired, open, replaced or resume_only", status="under_review"),
        Field("pairing_suspect", "bool", "The pair may not belong together"),
        Field("cause_category", "text", "Alarm, alert or malfunction behind the stop"),
        Field("cause_id", "int", "Its code"),
        Field("cause_name", "text", "Its name"),
    ),
    "events": (
        _SERIAL, _SEQ, _TS, _UTC,
        Field("event_type", "text", "Kind of event", required=True),
        Field("event_subtype", "text", "Which one, or the new state", required=True),
        Field("previous_state", "text", "State before the change"),
        Field("details", "json", "Remaining contents", required=True),
        Field("forced_by_alarm", "bool", "Site change step forced by a battery shutdown", status="under_review"),
    ),
    "alarms": (
        _SERIAL, _SEQ, _TS, _UTC,
        Field("category", "text", "alarm, alert, cgm_alert or malfunction", required=True),
        Field("action", "text", "activated, cleared or ack", required=True),
        Field("alarm_id", "int", "Code, unique only within its category", required=True),
        Field("alarm_name", "text", "Name from core.alarm_registry", required=True),
        _new("vendor_name", "text", "Name used by tconnectsync"),
        Field("param1", "float", "First raw parameter", note="Meaning depends on the alarm. Use core.alarm_registry.decode_params."),
        Field("param2", "float", "Second raw parameter", note="As param1."),
        _new("ack_source", "text", "Who dismissed it: user or software"),
    ),
    "alarm_annunciations": (
        _SERIAL, _SEQ, _TS, _UTC,
        _new("category", "text", "alarm, alert or cgm_alert", note="Worked out from one day of raw log."),
        _new("alarm_id", "int", "Code within the category"),
        _new("alarm_name", "text", "Name from core.alarm_registry"),
        _new("pattern", "int", "Sound or vibration pattern code", status="under_review"),
        _new("volume", "int", "Volume code", status="under_review"),
    ),
    "site_issues": (
        _SERIAL,
        Field("first_occlusion_ts", "ts", "First occlusion in the run", required=True),
        Field("last_occlusion_ts", "ts", "Last occlusion in the run", required=True),
        Field("occlusion_count", "int", "Occlusions in the run", required=True),
        Field("resolved_by_site_change_ts", "ts", "Next real site change"),
        Field("resolution_delay_minutes", "float", "Time until that change", "minutes"),
    ),
    "site_changes": (
        _SERIAL, _new("start_seqnum", "int", "Log position of the first step"),
        _new("started_at", "ts", "First step"),
        _new("completed_at", "ts", "Last step"),
        _new("steps", "text", "Steps done, in order"),
        _new("kind", "text", "full, cartridge_and_tubing, cannula_only and so on", status="under_review"),
        _new("cartridge_units", "float", "Insulin loaded", "units"),
        _new("tubing_units", "float", "Insulin used to fill the tubing", "units"),
        _new("cannula_units", "float", "Insulin used to fill the cannula", "units"),
        _new("forced_by_alarm", "bool", "Every step was forced by a battery shutdown", status="under_review"),
    ),
    "cgm_gaps": (
        _SERIAL,
        Field("start_ts", "ts", "Last reading before the gap", required=True, status="under_review"),
        Field("kind", "text", "missing: never recorded. late: arrived by backfill, so the pump could not see it at the time", required=True, status="under_review"),
        Field("end_ts", "ts", "First reading after the gap", status="under_review"),
        Field("duration_minutes", "float", "Length", "minutes", "under_review"),
        Field("missing_readings", "int", "Five-minute readings not seen in time", status="under_review"),
        Field("cause", "text", "Most specific sensor event found around the gap", status="under_review"),
        Field("ongoing", "bool", "No reading since", status="under_review"),
    ),
    "cgm_sessions": (
        _SERIAL, _new("start_seqnum", "int", "Log position of the session start"),
        _new("started_at", "ts", "Session joined or started"),
        _new("ended_at", "ts", "Session stopped"),
        _new("duration_days", "float", "Time between the two", "days"),
        _new("sensor_type", "text", "Sensor model"),
        _new("stop_reason_code", "int", "Vendor's reason code", status="under_review",
             note="tconnectsync gives no names for these codes."),
        _new("end_cause", "text", "Sensor alert at the end, if any", status="under_review"),
    ),
    "cgm_connection": (
        _SERIAL, _SEQ, _TS, _UTC,
        _new("result", "text", "missed or connected", status="verified",
             note="On the day checked, every live reading came with a connection and none with a miss."),
        _new("previous_state", "int", "Scanner state before", status="under_review"),
        _new("current_state", "int", "Scanner state after", status="under_review"),
        _new("fault_count", "int", "Scanner faults", status="under_review"),
    ),
    "pump_status": (
        _SERIAL, _SEQ, _TS, _UTC,
        _new("iob_units", "float", "Insulin on board by the pump's own model", "units"),
        _new("basal_units_today", "float", "Basal delivered since midnight, pump clock", "units"),
        _new("last_basal_rate", "float", "Rate running", "units per hour"),
        _new("battery_percent", "float", "Battery charge", "%", "under_review"),
    ),
    "bg_readings": (
        _SERIAL, _SEQ, _TS, _UTC,
        _new("bg_mgdl", "int", "Glucose entered or carried into the calculator", "mg/dL"),
        _new("entry", "text", "manual or from_sensor"),
        _new("source", "text", "pump or remote"),
        _new("iob", "float", "Insulin on board", "units"),
        _new("isf_mgdl_per_u", "float", "Correction factor in force", "mg/dL per unit"),
        _new("target_bg_mgdl", "int", "Target glucose in force", "mg/dL"),
        _new("is_calibration", "bool", "Used to calibrate the sensor", status="under_review"),
    ),
    "pump_clock_changes": (
        _SERIAL, _SEQ, _TS,
        _new("kind", "text", "time or date"),
        _new("wall_before", "wall", "Pump clock before"),
        _new("wall_after", "wall", "Pump clock after"),
        _new("shift_minutes", "float", "Change", "minutes"),
        _new("utc_offset_minutes", "float", "Offset from UTC after the change", "minutes", "under_review"),
    ),
    "pump_settings": (
        _SERIAL, _new("captured_at", "ts", "Upload the settings came from"),
        _new("profile_id", "int", "Pump's id for the profile"),
        _new("start_minute", "int", "Minutes after midnight the segment starts"),
        _new("profile_name", "text", "Profile name", note="Typed by the user; may be personal."),
        _new("is_active", "bool", "Profile in use at that upload"),
        _new("basal_u_hr", "float", "Basal rate", "units per hour"),
        _new("isf_mgdl_per_u", "float", "Correction factor", "mg/dL per unit"),
        _new("carb_ratio_g_per_u", "float", "Carb ratio", "g per unit"),
        _new("target_bg_mgdl", "int", "Target glucose", "mg/dL"),
        _new("insulin_duration_minutes", "int", "Insulin duration setting", "minutes"),
    ),
}


def field(table: str, column: str) -> Field:
    for f in FIELDS[table]:
        if f.name == column:
            return f
    raise KeyError(f"{table}.{column}")


def to_json_dict() -> dict:
    """The registry as plain data, for the web app."""
    return {
        "schema_version": 5,
        "tables": {t: [asdict(f) for f in fs] for t, fs in FIELDS.items()},
    }
