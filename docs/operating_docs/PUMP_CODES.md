# Pump codes

Generated from `core/alarm_registry.py` and `core/event_codes.py` by `scripts/generate_data_docs.py`. Edit those files, not this one.

An id is only unique inside its category: id 2 is an occlusion as an alarm, low power as an alert and high glucose as a sensor alert. Always read `category` and `alarm_id` together, or use `alarm_name`, which is unique.

`verified` means the meaning was checked against stored data. `vendor` means the name comes from tconnectsync and is untested. `inferred` means it was worked out from the data because the vendor gives no name.

## Pump alarms (`alarm`)

| id | name | vendor name | status | meaning | param1 | param2 |
| --- | --- | --- | --- | --- | --- | --- |
|  | `cartridge_alarm_0` | CartridgeAlarm | vendor |  |  |  |
| 1 | `cartridge_alarm_1` | CartridgeAlarm2 | vendor |  |  |  |
| 2 | `occlusion_alarm` | OcclusionAlarm | verified | Insulin flow blocked; delivery stops. | constant code for where in the firmware it was raised | 0 or 1, meaning unknown |
| 3 | `pump_reset_alarm` | PumpResetAlarm | verified | The pump restarted. |  |  |
| 5 | `cartridge_alarm_5` | CartridgeAlarm3 | vendor |  |  |  |
| 6 | `cartridge_alarm_6` | CartridgeAlarm4 | vendor |  |  |  |
| 7 | `auto_off_alarm` | AutoOffAlarm | verified | No interaction for the auto-off time; delivery stops. |  |  |
| 8 | `empty_cartridge_alarm` | EmptyCartridgeAlarm | verified | Under 1 unit left; delivery stops. | constant code for where in the firmware it was raised | insulin left in the cartridge, tenths of a unit |
| 9 | `cartridge_alarm_9` | CartridgeAlarm5 | vendor |  |  |  |
| 10 | `temperature_alarm_10` | TemperatureAlarm | vendor |  |  |  |
| 11 | `temperature_alarm_11` | TemperatureAlarm2 | vendor |  |  |  |
| 12 | `battery_shutdown_alarm` | BatteryShutdownAlarm | verified | The battery ran out; the pump shut down. | constant code for where in the firmware it was raised |  |
| 14 | `invalid_date_alarm` | InvalidDateAlarm | vendor |  |  |  |
| 15 | `temperature_alarm_15` | TemperatureAlarm3 | vendor |  |  |  |
| 16 | `cartridge_alarm_16` | CartridgeAlarm6 | vendor |  |  |  |
| 18 | `resume_pump_alarm` | ResumePumpAlarm | verified | Reminder that delivery is still suspended, raised when the suspend timer (15 minutes by default) runs out. | not decoded |  |
| 20 | `cartridge_alarm_20` | CartridgeAlarm7 | vendor |  |  |  |
| 21 | `altitude_alarm` | AltitudeAlarm | vendor |  |  |  |
| 22 | `stuck_button_alarm` | StuckButtonAlarm | vendor |  |  |  |
| 23 | `delivery_stopped_alarm` | ResumePumpAlarm2 | verified | Raised in the same second as another alarm that means delivery is stopped. Not a cause in itself. | id of the alarm it came with: the cause of the stop, or 18 when that alarm is the reminder that delivery is still off |  |
| 24 | `atmospheric_pressure_out_of_range_alarm` | AtmosphericPressureOutOfRangeAlarm | vendor |  |  |  |
| 25 | `cartridge_removed_alarm` | CartridgeRemovedAlarm | vendor |  |  |  |
| 26 | `occlusion_alarm_26` | OcclusionAlarm2 | verified | A second kind of occlusion. The pump treats it as delivery-stopping, like alarm 2; what separates the two is not documented. | constant code for where in the firmware it was raised | 0 or 1, meaning unknown |
| 29 | `cartridge_alarm_29` | CartridgeAlarm10 | vendor |  |  |  |
| 30 | `cartridge_alarm_30` | CartridgeAlarm11 | vendor |  |  |  |
| 31 | `cartridge_alarm_31` | CartridgeAlarm12 | vendor |  |  |  |

## Pump alerts (`alert`)

| id | name | vendor name | status | meaning | param1 | param2 |
| --- | --- | --- | --- | --- | --- | --- |
|  | `low_insulin_alert_0` | LowInsulinAlert | verified | Insulin fell to the first low-insulin level: just under 20 units in every stored case. | constant code for where in the firmware it was raised | insulin left in the cartridge, tenths of a unit |
| 1 | `usb_connection_alert` | UsbConnectionAlert | vendor |  |  |  |
| 2 | `low_power_alert_2` | LowPowerAlert | verified | Battery low, first level. | constant code for where in the firmware it was raised |  |
| 3 | `low_power_alert_3` | LowPowerAlert2 | verified | Battery low, second level. | constant code for where in the firmware it was raised |  |
| 4 | `data_error_alert` | DataErrorAlert | vendor |  |  |  |
| 5 | `auto_off_alert` | AutoOffAlert | vendor |  |  |  |
| 6 | `max_basal_rate_alert` | MaxBasalRateAlert | vendor |  |  |  |
| 7 | `power_source_alert` | PowerSourceAlert | vendor |  |  |  |
| 8 | `min_basal_alert_8` | MinBasalAlert | vendor |  |  |  |
| 9 | `connection_error_alert_9` | ConnectionErrorAlert | vendor |  |  |  |
| 10 | `connection_error_alert_10` | ConnectionErrorAlert2 | vendor |  |  |  |
| 11 | `incomplete_bolus_alert` | IncompleteBolusAlert | vendor |  |  |  |
| 12 | `incomplete_temp_rate_alert` | IncompleteTempRateAlert | vendor |  |  |  |
| 13 | `incomplete_cartridge_change_alert` | IncompleteCartridgeChangeAlert | vendor |  |  |  |
| 14 | `incomplete_fill_tubing_alert` | IncompleteFillTubingAlert | vendor |  |  |  |
| 15 | `incomplete_fill_cannula_alert` | IncompleteFillCannulaAlert | vendor |  |  |  |
| 16 | `incomplete_setting_alert` | IncompleteSettingAlert | vendor |  |  |  |
| 17 | `low_insulin_alert_17` | LowInsulinAlert2 | verified | Insulin fell to the second low-insulin level: just under 5 units in every stored case. | constant code for where in the firmware it was raised | insulin left in the cartridge, tenths of a unit |
| 18 | `max_basal_alert` | MaxBasalAlert | vendor |  |  |  |
| 19 | `low_transmitter_alert` | LowTransmitterAlert | vendor |  |  |  |
| 20 | `transmitter_alert` | TransmitterAlert | vendor |  |  |  |
| 22 | `sensor_expiring_alert` | SensorExpiringAlert | vendor |  |  |  |
| 23 | `pump_rebooting_alert` | PumpRebootingAlert | vendor |  |  |  |
| 24 | `device_connection_error_alert` | DeviceConnectionError | vendor |  |  |  |
| 25 | `cgm_graph_removed_alert` | CgmGraphRemoved | vendor |  |  |  |
| 26 | `min_basal_alert_26` | MinBasalAlert2 | vendor |  |  |  |
| 27 | `incomplete_calibration_alert` | IncompleteCalibration | vendor |  |  |  |
| 28 | `calibration_timeout_alert` | CalibrationTimeout | vendor |  |  |  |
| 29 | `invalid_transmitter_id_alert` | InvalidTransmitterId | vendor |  |  |  |
| 33 | `button_alert` | ButtonAlert | vendor |  |  |  |
| 34 | `quick_bolus_alert` | QuickBolusAlert | vendor |  |  |  |
| 35 | `basal_iq_alert` | BasalIqAlert | vendor |  |  |  |
| 39 | `transmitter_end_of_life_alert` | TransmitterEndOfLife | vendor |  |  |  |
| 40 | `cgm_error_alert_40` | CgmError | vendor |  |  |  |
| 41 | `cgm_error_alert_41` | CgmError2 | vendor |  |  |  |
| 42 | `cgm_error_alert_42` | CgmError3 | vendor |  |  |  |
| 44 | `transmitter_expiring_alert_44` | TransmitterExpiringAlert | vendor |  |  |  |
| 45 | `transmitter_expiring_alert_45` | TransmitterExpiringAlert2 | vendor |  |  |  |
| 46 | `transmitter_expiring_alert_46` | TransmitterExpiringAlert3 | vendor |  |  |  |
| 48 | `cgm_unavailable_alert` | CgmUnavailable | vendor | The pump had no usable sensor data. |  |  |
| 50 | `control_iq_high_alert` |  | verified | Control-IQ expects glucose to stay high. Almost every one is raised with glucose just above 200. |  | constant code for where in the firmware it was raised |
| 51 | `control_iq_low_alert` | ControlIqLow | verified | Control-IQ predicts a low. Most are raised before glucose reaches 70. |  | constant code for where in the firmware it was raised |
| 54 | `device_paired_alert` | DevicePaired | vendor |  |  |  |

## Sensor alerts (`cgm_alert`)

| id | name | vendor name | status | meaning | param1 | param2 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `cgm_urgent_low` | CgmFixedLow | verified | Glucose under the fixed urgent-low level. | glucose when raised, mg/dL | threshold, mg/dL |
| 2 | `cgm_high` | CgmHigh | verified | Glucose over the user's high level. | glucose when raised, mg/dL | threshold, mg/dL |
| 3 | `cgm_low` | CgmLow | verified | Glucose under the user's low level. | glucose when raised, mg/dL | threshold, mg/dL |
| 6 | `cgm_rise_rate` |  | verified | Glucose rising faster than the user's limit. | rate, tenths of mg/dL per minute | threshold, mg/dL per minute |
| 8 | `cgm_fall_rate` | CgmRapidFall | verified | Glucose falling faster than the user's limit. | rate, tenths of mg/dL per minute, a negative number stored as unsigned 32-bit | threshold, mg/dL per minute |
| 11 | `cgm_sensor_failed` | CgmSensorFail | verified | The sensor session ended in a fault. | algorithm state: 35 algorithm failure, 37 transmitter failure | constant code for where in the firmware it was raised |
| 12 | `cgm_sensor_expires_24h` | CgmSensorExpiringSoon | verified | The sensor's rated 10 days end in 24 hours. A G7 reads on through a 12-hour grace period. | seconds left of the rated 10 days | constant code for where in the firmware it was raised |
| 13 | `cgm_sensor_expired` | CgmSensorExpired | verified | The sensor session ended on time, grace period included. | seconds left, always 0 | constant code for where in the firmware it was raised |
| 14 | `cgm_out_of_range` | CgmOutOfRange | verified | No signal from the sensor for 20 minutes. | minutes without signal | constant code for where in the firmware it was raised |
| 20 | `cgm_transmitter_error` | CgmTransmitterError | vendor |  |  |  |
| 22 | `cgm_sensor_expires_2h` | CgmSensorExpiring2 | verified | The sensor's rated 10 days end in 2 hours. A G7 reads on through a 12-hour grace period. | seconds left | constant code for where in the firmware it was raised |
| 25 | `cgm_replace_sensor` | CgmReplaceSensor | vendor |  |  |  |
| 26 | `cgm_temperature` | CgmTemperature | vendor |  |  |  |
| 27 | `cgm_failed_connection` | CgmFailedConnection | vendor |  |  |  |
| 31 | `cgm_grace_period_started` |  | verified | The 12-hour grace period after a G7 session has begun. | seconds left | constant code for where in the firmware it was raised |
| 32 | `cgm_grace_period_ending` |  | verified | The G7 grace period ends in 2 hours, then again at 30 minutes. | seconds left | constant code for where in the firmware it was raised |
| 39 | `cgm_transmitter_expired` | CgmTransmitterExpired | vendor |  |  |  |
| 40 | `cgm_pump_bluetooth_error` | PumpBluetoothError | vendor |  |  |  |
| 45 | `cgm_transmitter_expiring_soon` | CgmTransmitterExpiringSoon | vendor |  |  |  |
| 46 | `cgm_transmitter_expiring` | CgmTransmitterExpiring2 | vendor |  |  |  |
| 48 | `cgm_unavailable` | CgmUnavailable | vendor |  |  |  |

## Malfunctions (`malfunction`)

Log code 6. The vendor publishes no list, so they are named `malfunction_<id>`.

## Every log code

"no class" means tconnectsync cannot decode the code, so its contents were thrown away before v5. Codes with no table are kept only in the local raw archive.

| code | what it is | table | notes |
| --- | --- | --- | --- |
| 3 | basal rate change |  | Old firmware. The five-minute stream (279) already carries every rate. |
| 4 | alert raised | `alarms` |  |
| 5 | alarm raised | `alarms` |  |
| 6 | malfunction raised | `alarms` | Category malfunction. |
| 8 | alarm acknowledged | `alarms` | No class. Contents: alarm id only. |
| 9 | status screen snapshot |  | No class. Battery, insulin and IOB as shown on screen. |
| 11 | delivery suspended | `pumping_events` |  |
| 12 | delivery resumed | `pumping_events` |  |
| 13 | pump time changed | `pump_clock_changes` |  |
| 14 | pump date changed | `pump_clock_changes` |  |
| 16 | glucose entered | `bg_readings` |  |
| 20 | bolus completed | `bolus` |  |
| 21 | extended bolus part completed | `bolus` | Added to the first part; extended_units holds this one. |
| 22 | screen turned on |  | No class. One per screen wake; useful only as a sign of interaction. |
| 23 | screen turned off |  | No class. |
| 26 | alert cleared | `alarms` |  |
| 27 | alert acknowledged | `alarms` | No class. ackSource 0 user, 1 software. |
| 28 | alarm cleared | `alarms` |  |
| 33 | cartridge filled | `events` |  |
| 34 | charger connected |  | No class. Not needed; documented for completeness. Name from the owner's notes, not tested. |
| 35 | charger disconnected |  | No class. As code 34. |
| 36 | USB connected |  |  |
| 37 | USB disconnected |  |  |
| 48 | carbs entered |  | Carbs without a bolus. Never seen in this data. |
| 53 | shelf mode |  |  |
| 55 | bolus started |  | Repeats the request; completion carries the delivered amount. |
| 59 | extended bolus started |  |  |
| 60 | log corruption |  | Part of the pump's log was lost. |
| 61 | cannula filled | `events` |  |
| 63 | tubing filled | `events` |  |
| 64 | bolus request, part 1 | `requests` | Carbs, glucose, carb ratio, IOB. |
| 65 | bolus request, part 2 | `requests` | Correction factor, target, override flag. |
| 66 | bolus request, part 3 | `requests` | Food, correction and total size. |
| 81 | pump status | `pump_status` | tconnectsync looks for battery fields under names the API does not use, so battery is read from the raw contents. |
| 90 | new day | `events` |  |
| 99 | pump started |  |  |
| 140 | suspend-before-low status |  | Basal-IQ, before Control-IQ. |
| 171 | sensor alert raised, old firmware | `alarms` | Last seen in spring 2024. Same ids as 369. |
| 172 | sensor alert cleared, old firmware | `alarms` |  |
| 191 | version info |  |  |
| 203 | software update |  |  |
| 212 | G6 session started | `events` |  |
| 213 | G6 session joined | `events` |  |
| 214 | G6 session stopped | `events` |  |
| 219 | sensor connection attempt | `cgm_connection` | No class. Every five minutes the pump starts a scan (event 1), then logs a connection (2) or a miss (3). |
| 229 | user mode changed | `events` |  |
| 230 | Control-IQ state changed | `events` | Carries five yes-or-no reasons for the state. |
| 256 | G6 reading | `cgm` |  |
| 279 | basal delivery | `basal` |  |
| 280 | bolus delivery |  | Start and end of each bolus, in milliunits. Matches 20. |
| 307 | component versions |  |  |
| 313 | daily Control-IQ status | `events` |  |
| 369 | Dexcom alert raised | `alarms` |  |
| 370 | Dexcom alert cleared | `alarms` |  |
| 371 | Dexcom alert acknowledged | `alarms` |  |
| 372 | Libre 2 reading | `cgm` |  |
| 394 | G7 session joined | `events` |  |
| 399 | G7 reading | `cgm` |  |
| 404 | Libre 2 session started | `events` |  |
| 405 | Libre 2 session stopped | `events` |  |
| 406 | Libre 2 session joined | `events` |  |
| 434 | alarm sounded | `alarm_annunciations` | No class. One each time the pump sounds or vibrates; an unanswered alert repeats about every five minutes. |
| 447 | G7 session stopped | `events` |  |
| 460 | Libre 2 alert raised | `alarms` | Never seen in this data; mapped the same way as 369. |
| 461 | Libre 2 alert cleared | `alarms` | Never seen in this data; mapped the same way as 370. |
| 477 | Libre 3 session joined |  | Not used. |
| 480 | Libre 3 reading |  | Not used. |
| 486 | Libre 3 session stopped |  | Not used. |
