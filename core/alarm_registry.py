"""Every pump alarm, alert, sensor alert and malfunction code, in one place.

A numeric id is only unique inside its category: id 2 is an occlusion as an
alarm, low power as an alert and high glucose as a sensor alert. Always look a
code up by ``(category, id)``. Canonical names are unique across categories.

Naming: ``*_alarm`` for alarms, ``*_alert`` for pump alerts, ``cgm_*`` for
sensor alerts, ``malfunction_<id>`` for malfunctions. Where the vendor numbers
several alarms of one kind, the canonical name ends in the code itself.

``status`` says how sure the meaning is:

* ``verified``: checked against stored data as well as the vendor's name
* ``vendor``: the name comes from tconnectsync and has not been tested
* ``inferred``: worked out from the data; the vendor gives no name
* ``unknown``: no name and too little data

``docs/operating_docs/PUMP_CODES.md`` is generated from this module.
Decision record: ``docs/decisions/0005-alarm-names.md``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

__all__ = [
    "ALARMS", "AlarmSpec", "CATEGORIES", "DELIVERY_STOPPED_ID",
    "OCCLUSION_NAMES", "canonical_name", "decode_params", "lookup",
    "vendor_name",
]

CATEGORIES = ("alarm", "alert", "cgm_alert", "malfunction")

# The pump raises this with every alarm that stops delivery. Its param1 is the
# id of the alarm it came with. That is the cause of the stop, except 18, which is
# only the reminder that delivery is still off.
DELIVERY_STOPPED_ID = 23


@dataclass(frozen=True)
class AlarmSpec:
    category: str
    id: int
    name: str
    vendor_name: str | None
    status: str
    meaning: str = ""
    param1: str = ""
    param2: str = ""


_FAULT = "constant code for where in the firmware it was raised"

# id -> (canonical name or None to derive it, status, meaning, param1, param2)
_ALARM_NOTES: dict[int, tuple] = {
    2: ("occlusion_alarm", "verified", "Insulin flow blocked; delivery stops.", _FAULT, "0 or 1, meaning unknown"),
    3: ("pump_reset_alarm", "verified", "The pump restarted.", "", ""),
    7: ("auto_off_alarm", "verified", "No interaction for the auto-off time; delivery stops.", "", ""),
    8: ("empty_cartridge_alarm", "verified", "Under 1 unit left; delivery stops.", _FAULT, "insulin left in the cartridge, tenths of a unit"),
    12: ("battery_shutdown_alarm", "verified", "The battery ran out; the pump shut down.", _FAULT, ""),
    18: ("resume_pump_alarm", "verified", "Reminder that delivery is still suspended, raised when the suspend timer (15 minutes by default) runs out.", "not decoded", ""),
    21: ("altitude_alarm", "vendor", "", "", ""),
    22: ("stuck_button_alarm", "vendor", "", "", ""),
    23: ("delivery_stopped_alarm", "verified", "Raised in the same second as another alarm that means delivery is stopped. Not a cause in itself.", "id of the alarm it came with: the cause of the stop, or 18 when that alarm is the reminder that delivery is still off", ""),
    25: ("cartridge_removed_alarm", "vendor", "", "", ""),
    26: ("occlusion_alarm_26", "verified", "A second kind of occlusion. The pump treats it as delivery-stopping, like alarm 2; what separates the two is not documented.", _FAULT, "0 or 1, meaning unknown"),
}
_ALERT_NOTES: dict[int, tuple] = {
    0: ("low_insulin_alert_0", "verified", "Insulin fell to the first low-insulin level: just under 20 units in every stored case.", _FAULT, "insulin left in the cartridge, tenths of a unit"),
    2: ("low_power_alert_2", "verified", "Battery low, first level.", _FAULT, ""),
    3: ("low_power_alert_3", "verified", "Battery low, second level.", _FAULT, ""),
    17: ("low_insulin_alert_17", "verified", "Insulin fell to the second low-insulin level: just under 5 units in every stored case.", _FAULT, "insulin left in the cartridge, tenths of a unit"),
    48: ("cgm_unavailable_alert", "vendor", "The pump had no usable sensor data.", "", ""),
    50: ("control_iq_high_alert", "verified", "Control-IQ expects glucose to stay high. Almost every one is raised with glucose just above 200.", "", _FAULT),
    51: ("control_iq_low_alert", "verified", "Control-IQ predicts a low. Most are raised before glucose reaches 70.", "", _FAULT),
}
_CGM_NOTES: dict[int, tuple] = {
    1: ("cgm_urgent_low", "verified", "Glucose under the fixed urgent-low level.", "glucose when raised, mg/dL", "threshold, mg/dL"),
    2: ("cgm_high", "verified", "Glucose over the user's high level.", "glucose when raised, mg/dL", "threshold, mg/dL"),
    3: ("cgm_low", "verified", "Glucose under the user's low level.", "glucose when raised, mg/dL", "threshold, mg/dL"),
    6: ("cgm_rise_rate", "verified", "Glucose rising faster than the user's limit.", "rate, tenths of mg/dL per minute", "threshold, mg/dL per minute"),
    8: ("cgm_fall_rate", "verified", "Glucose falling faster than the user's limit.", "rate, tenths of mg/dL per minute, a negative number stored as unsigned 32-bit", "threshold, mg/dL per minute"),
    11: ("cgm_sensor_failed", "verified", "The sensor session ended in a fault.", "algorithm state: 35 algorithm failure, 37 transmitter failure", _FAULT),
    12: ("cgm_sensor_expires_24h", "verified", "The sensor's rated 10 days end in 24 hours. A G7 reads on through a 12-hour grace period.", "seconds left of the rated 10 days", _FAULT),
    13: ("cgm_sensor_expired", "verified", "The sensor session ended on time, grace period included.", "seconds left, always 0", _FAULT),
    14: ("cgm_out_of_range", "verified", "No signal from the sensor for 20 minutes.", "minutes without signal", _FAULT),
    22: ("cgm_sensor_expires_2h", "verified", "The sensor's rated 10 days end in 2 hours. A G7 reads on through a 12-hour grace period.", "seconds left", _FAULT),
    31: ("cgm_grace_period_started", "verified", "The 12-hour grace period after a G7 session has begun.", "seconds left", _FAULT),
    32: ("cgm_grace_period_ending", "verified", "The G7 grace period ends in 2 hours, then again at 30 minutes.", "seconds left", _FAULT),
    40: ("cgm_pump_bluetooth_error", "vendor", "", "", ""),
    48: ("cgm_unavailable", "vendor", "", "", ""),
}

# Vendor names, copied from tconnectsync 3.x. A test compares them with the
# installed package. ``Default*`` entries are its placeholders for "no name".
_VENDOR: dict[str, dict[int, str]] = {
    "alarm": {
        0: "CartridgeAlarm", 1: "CartridgeAlarm2", 2: "OcclusionAlarm",
        3: "PumpResetAlarm", 5: "CartridgeAlarm3", 6: "CartridgeAlarm4",
        7: "AutoOffAlarm", 8: "EmptyCartridgeAlarm", 9: "CartridgeAlarm5",
        10: "TemperatureAlarm", 11: "TemperatureAlarm2",
        12: "BatteryShutdownAlarm", 14: "InvalidDateAlarm",
        15: "TemperatureAlarm3", 16: "CartridgeAlarm6", 18: "ResumePumpAlarm",
        20: "CartridgeAlarm7", 21: "AltitudeAlarm", 22: "StuckButtonAlarm",
        23: "ResumePumpAlarm2", 24: "AtmosphericPressureOutOfRangeAlarm",
        25: "CartridgeRemovedAlarm", 26: "OcclusionAlarm2",
        29: "CartridgeAlarm10", 30: "CartridgeAlarm11", 31: "CartridgeAlarm12",
    },
    "alert": {
        0: "LowInsulinAlert", 1: "UsbConnectionAlert", 2: "LowPowerAlert",
        3: "LowPowerAlert2", 4: "DataErrorAlert", 5: "AutoOffAlert",
        6: "MaxBasalRateAlert", 7: "PowerSourceAlert", 8: "MinBasalAlert",
        9: "ConnectionErrorAlert", 10: "ConnectionErrorAlert2",
        11: "IncompleteBolusAlert", 12: "IncompleteTempRateAlert",
        13: "IncompleteCartridgeChangeAlert", 14: "IncompleteFillTubingAlert",
        15: "IncompleteFillCannulaAlert", 16: "IncompleteSettingAlert",
        17: "LowInsulinAlert2", 18: "MaxBasalAlert", 19: "LowTransmitterAlert",
        20: "TransmitterAlert", 22: "SensorExpiringAlert",
        23: "PumpRebootingAlert", 24: "DeviceConnectionError",
        25: "CgmGraphRemoved", 26: "MinBasalAlert2",
        27: "IncompleteCalibration", 28: "CalibrationTimeout",
        29: "InvalidTransmitterId", 33: "ButtonAlert", 34: "QuickBolusAlert",
        35: "BasalIqAlert", 39: "TransmitterEndOfLife", 40: "CgmError",
        41: "CgmError2", 42: "CgmError3", 44: "TransmitterExpiringAlert",
        45: "TransmitterExpiringAlert2", 46: "TransmitterExpiringAlert3",
        48: "CgmUnavailable", 51: "ControlIqLow", 54: "DevicePaired",
    },
    "cgm_alert": {
        1: "CgmFixedLow", 2: "CgmHigh", 3: "CgmLow", 8: "CgmRapidFall",
        11: "CgmSensorFail", 12: "CgmSensorExpiringSoon",
        13: "CgmSensorExpired", 14: "CgmOutOfRange", 20: "CgmTransmitterError",
        22: "CgmSensorExpiring2", 25: "CgmReplaceSensor", 26: "CgmTemperature",
        27: "CgmFailedConnection", 39: "CgmTransmitterExpired",
        40: "PumpBluetoothError", 45: "CgmTransmitterExpiringSoon",
        46: "CgmTransmitterExpiring2", 48: "CgmUnavailable",
    },
}


def _derive_name(category: str, code: int, vendor: str, repeated: bool) -> str:
    """Snake-case the vendor name; numbered kinds end in the code instead."""
    base = re.sub(r"\d+$", "", vendor)
    snake = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", base).lower()
    if category in ("alarm", "alert") and not snake.endswith(category):
        snake = f"{snake}_{category}"
    return f"{snake}_{code}" if repeated else snake


def _build() -> dict[tuple[str, int], AlarmSpec]:
    out: dict[tuple[str, int], AlarmSpec] = {}
    for category, notes in (
        ("alarm", _ALARM_NOTES), ("alert", _ALERT_NOTES), ("cgm_alert", _CGM_NOTES),
    ):
        vendor = _VENDOR[category]
        stems = [re.sub(r"\d+$", "", v) for v in vendor.values()]
        for code in sorted({*vendor, *notes}):
            v = vendor.get(code)
            note = notes.get(code)
            if note:
                name, status, meaning, p1, p2 = note
            else:
                assert v is not None
                repeated = stems.count(re.sub(r"\d+$", "", v)) > 1
                name, status, meaning, p1, p2 = (
                    _derive_name(category, code, v, repeated), "vendor", "", "", ""
                )
            out[(category, code)] = AlarmSpec(category, code, name, v, status, meaning, p1, p2)
    return out


ALARMS: dict[tuple[str, int], AlarmSpec] = _build()

OCCLUSION_NAMES: frozenset[str] = frozenset({"occlusion_alarm", "occlusion_alarm_26"})


def lookup(category: str, code: int) -> AlarmSpec:
    """The spec for a code; an unlisted code gets a stable generated name."""
    spec = ALARMS.get((category, int(code)))
    if spec is not None:
        return spec
    if category == "malfunction":
        name = f"malfunction_{int(code)}"
    else:
        name = f"unknown_{category}_{int(code)}"
    return AlarmSpec(category, int(code), name, None, "unknown")


def canonical_name(category: str, code: int) -> str:
    return lookup(category, code).name


def vendor_name(category: str, code: int) -> str | None:
    return lookup(category, code).vendor_name


def _signed32(value: float) -> float:
    return value - 2**32 if value >= 2**31 else value


def decode_params(
    category: str, code: int, param1: float | None, param2: float | None
) -> dict[str, float | str]:
    """Turn the two raw parameters into named values where they are understood.

    Returns an empty dict when nothing about them is known.
    """
    def ok(x: float | None) -> bool:
        return x is not None and x == x

    out: dict[str, float | str] = {}
    key = (category, int(code))
    if category == "cgm_alert" and code in (1, 2, 3):
        if ok(param1):
            out["glucose_mgdl"] = float(param1)
        if ok(param2):
            out["threshold_mgdl"] = float(param2)
    elif category == "cgm_alert" and code in (6, 8):
        if ok(param1):
            out["rate_mgdl_per_min"] = _signed32(float(param1)) / 10.0
        if ok(param2):
            out["threshold_mgdl_per_min"] = float(param2)
    elif category == "cgm_alert" and code in (12, 13, 22, 31, 32) and ok(param1):
        out["minutes_left"] = float(param1) / 60.0
    elif key == ("cgm_alert", 14) and ok(param1):
        out["minutes_without_signal"] = float(param1)
    elif key in {("alert", 0), ("alert", 17), ("alarm", 8)} and ok(param2):
        out["cartridge_units"] = float(param2) / 10.0
    elif key == ("alarm", DELIVERY_STOPPED_ID) and ok(param1):
        out["cause_id"] = float(param1)
        out["cause_name"] = canonical_name("alarm", int(param1))
    return out
