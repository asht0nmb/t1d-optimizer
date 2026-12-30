# Data catalog, pipeline v5

Generated from `core/field_labels.py` by `scripts/generate_data_docs.py`. Edit that file, not this one.

`status` says how far the label can be trusted: `verified` was checked against stored data or the raw pump log, `under_review` rests on the vendor's field name or on a rule waiting for approval, and `known_wrong` does not mean what its name says. In the check column, LOG is one full day of raw pump log, HISTORY is several years of stored rows, and VENDOR is tconnectsync's field list, which names a field but does not prove what it holds. "New" columns were dropped by v4 and stay empty until the data is fetched again.

## `cgm`

One row per `pump_serial`, `seqnum`.

| column | type | meaning | unit | status | how it was checked | new | notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified | VENDOR: the serial the log was requested for. |  | Identifies a device. Show only the last four characters. |
| `seqnum` | int | Position in the pump's own log |  | verified | HISTORY: always rises with the log, across clock changes too. |  | Always rises, even when the pump's clock goes back. |
| `timestamp` | ts | Pump clock time, labelled with the home time zone |  | verified | LOG: sensor readings land 5 minutes apart on it, and it matches the clock-change events. |  | Right for time of day. Off by the clock error when the pump's clock was wrong, or by the zone difference while travelling. Use timestamp_utc for elapsed time. The pump's clock also runs slow, by about a minute a month until it is next set. |
| `timestamp_utc` | ts | Pump clock time converted to UTC |  | under_review | HISTORY: follows the clock-change events. LOG: a few minutes off Tandem's own estimate, because the pump's clock runs slow. | yes | Worked out from the pump's clock changes, and empty when they were not captured. Corrects zones and wrong settings but not slow drift, so it can be several minutes early. |
| `bg_mgdl` | int | Sensor glucose as logged | mg/dL | verified | LOG: equals the glucose the pump copied into fingerstick entries, boluses and alerts at the same minute. |  | Uncleaned. A zero stands for a high or low reading, and newer pumps log values past the sensor's 40 to 400 range. Use core.cgm_quality.clean_cgm. |
| `glucose_status` | text | Whether the value is a number, 'high', 'low' or 'do not show' |  | under_review | VENDOR names. LOG: only ordinary numbers seen, so high and low are untested. | yes |  |
| `backfilled` | bool | Arrived late, after the sensor reconnected |  | verified | LOG: true exactly when the reading reached the pump minutes late. |  |  |
| `received_timestamp` | ts | When the pump received a backfilled reading |  | verified | LOG: the delay to it equals the interval field the pump logs. |  | Stored as sensor_timestamp before v5, which said the opposite. |
| `trend_mgdl_per_min` | float | Rate of change reported by the sensor | mg/dL per minute | under_review | LOG: a tenth scale tracks the real change on live G7 readings, and every late reading had 0. G6 scale untested. | yes | Empty on backfilled readings, where the pump logs 0 for 'not sent'. The scale is confirmed for G7 only. |
| `algorithm_state` | int | Sensor's internal state code |  | verified | VENDOR names for G7. LOG: 32 on every reading. HISTORY: failed-sensor alerts carry 35 or 37. | yes | G7: 2 warm-up, 32 valid reading, 33 invalid reading, 34 to 39 session stopped (34 ended, 35 algorithm failure, 36 by hand, 37 transmitter failure, 38 failed self-check, 39 out of range). G6 uses other codes, and 6, 7 and 14 are valid. |
| `sensor_type` | text | Sensor model: g6, g7, libre2 |  | verified | Set by which event type carried the reading. | yes |  |

## `bolus`

One row per `pump_serial`, `bolus_id`.

| column | type | meaning | unit | status | how it was checked | new | notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified | VENDOR: the serial the log was requested for. |  | Identifies a device. Show only the last four characters. |
| `bolus_id` | int | Pump's id for the bolus |  | verified | HISTORY: joins a bolus to its request, one missing in several years. |  |  |
| `seqnum` | int | Position in the pump's own log |  | verified | HISTORY: always rises with the log, across clock changes too. | yes |  |
| `timestamp` | ts | When the bolus finished, pump clock |  | verified | HISTORY: a few minutes after the request with the same id, longer for larger doses. |  | Not when it was started: requests.timestamp has that. For an extended bolus it is the end of the part given at once. |
| `timestamp_utc` | ts | Pump clock time converted to UTC |  | under_review | HISTORY: follows the clock-change events. LOG: a few minutes off Tandem's own estimate, because the pump's clock runs slow. | yes | Worked out from the pump's clock changes, and empty when they were not captured. Corrects zones and wrong settings but not slow drift, so it can be several minutes early. |
| `insulin_units` | float | Insulin delivered | units | verified | LOG: equals the delivery event's own total. |  |  |
| `insulin_requested` | float | Insulin requested | units | verified | LOG: equals the request's total. | yes |  |
| `iob_at_completion` | float | Insulin on board when the bolus ended | units | verified | LOG: equals insulin on board at the request plus what was delivered. | yes | Includes the bolus itself. |
| `completion_status` | text | How the bolus ended |  | under_review | VENDOR names. LOG: only completed seen. | yes |  |
| `extended_units` | float | Part delivered over time | units | under_review | VENDOR name. No extended bolus in the log day. | yes | Included in insulin_units. No extended bolus was available to test. |

## `requests`

One row per `pump_serial`, `bolus_id`.

| column | type | meaning | unit | status | how it was checked | new | notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified | VENDOR: the serial the log was requested for. |  | Identifies a device. Show only the last four characters. |
| `bolus_id` | int | Pump's id for the bolus |  | verified | HISTORY: joins a bolus to its request, one missing in several years. |  |  |
| `seqnum` | int | Position in the pump's own log |  | verified | HISTORY: always rises with the log, across clock changes too. | yes |  |
| `timestamp` | ts | When the bolus was requested, pump clock |  | verified | HISTORY: before the matching bolus. |  | Right for time of day. Off by the clock error when the pump's clock was wrong, or by the zone difference while travelling. Use timestamp_utc for elapsed time. The pump's clock also runs slow, by about a minute a month until it is next set. |
| `timestamp_utc` | ts | Pump clock time converted to UTC |  | under_review | HISTORY: follows the clock-change events. LOG: a few minutes off Tandem's own estimate, because the pump's clock runs slow. | yes | Worked out from the pump's clock changes, and empty when they were not captured. Corrects zones and wrong settings but not slow drift, so it can be several minutes early. |
| `carbs_g` | int | Carbs entered | g | verified | LOG: carbs divided by the carb ratio gives the food dose. |  |  |
| `bg_mgdl` | int | Glucose used by the calculator | mg/dL | under_review | HISTORY: equals the last sensor reading on most user boluses. On automatic ones it equals neither the sensor nor a 30-minute-ahead value. |  | Not a fingerstick. On user boluses it follows the sensor. On automatic boluses its meaning is not known: it is not current glucose. Zero means none. |
| `iob` | float | Insulin on board used by the calculator | units | verified | LOG: equals the pump's own status counter to within the minutes between them. |  |  |
| `bolus_source` | text | Who sized the bolus: user, auto, override |  | verified | LOG: automatic requests all carry the automatic type and no carbs. |  |  |
| `request_type` | text | Standard, extended, quick, automatic, remote or late |  | verified | VENDOR names. LOG: standard and automatic seen. | yes |  |
| `food_insulin` | float | Calculated dose for carbs | units | verified | LOG: carbs divided by the carb ratio. |  |  |
| `correction_insulin` | float | Calculated dose for glucose | units | verified | LOG: non-zero exactly when the pump says a correction was calculated. |  |  |
| `total_requested` | float | Dose requested | units | verified | HISTORY: food plus correction on every bolus that was not overridden. |  |  |
| `carb_ratio_g_per_u` | float | Carb ratio in force | g per unit | verified | LOG: thousandths. Carbs divided by it gives the food dose. | yes |  |
| `isf_mgdl_per_u` | float | Correction factor in force | mg/dL per unit | verified | LOG: reproduces the correction dose. | yes |  |
| `target_bg_mgdl` | int | Target glucose in force | mg/dL | verified | LOG: reproduces the correction dose. | yes |  |
| `correction_included` | bool | The calculator worked out a correction dose |  | verified | LOG: true exactly when a correction dose was calculated. | yes |  |
| `declined_correction` | bool | The user turned the suggested correction down |  | under_review | VENDOR name. Never true in the log day. | yes |  |
| `extended_duration_minutes` | float | Length of the extended part | minutes | under_review | VENDOR name. No extended bolus in the log day. | yes |  |
| `is_auto` | bool | Sized and started by Control-IQ |  | verified | Follows from bolus_source. |  |  |
| `has_meal` | bool | Carbs were entered |  | verified | Follows from carbs_g. |  |  |
| `has_correction` | bool | The calculator included a correction |  | verified | Follows from correction_insulin. |  |  |
| `is_override` | bool | The user changed the calculated dose |  | verified | HISTORY: the only boluses where the total differs from food plus correction. |  |  |
| `override_direction` | text | Whether the change was up, down or none |  | verified | Follows from override_delta. |  |  |
| `override_delta` | float | Units added or removed by the user | units | verified | Total minus food minus correction. |  |  |
| `bolus_category` | text | Old single category |  | known_wrong | Compared with the separate labels: an override with carbs loses its meal. |  | Hides meals and corrections inside overrides. Use the separate labels. |

## `basal`

One row per `pump_serial`, `seqnum`.

| column | type | meaning | unit | status | how it was checked | new | notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified | VENDOR: the serial the log was requested for. |  | Identifies a device. Show only the last four characters. |
| `seqnum` | int | Position in the pump's own log |  | verified | HISTORY: always rises with the log, across clock changes too. |  | Always rises, even when the pump's clock goes back. |
| `timestamp` | ts | Pump clock time, labelled with the home time zone |  | verified | LOG: sensor readings land 5 minutes apart on it, and it matches the clock-change events. |  | Right for time of day. Off by the clock error when the pump's clock was wrong, or by the zone difference while travelling. Use timestamp_utc for elapsed time. The pump's clock also runs slow, by about a minute a month until it is next set. |
| `timestamp_utc` | ts | Pump clock time converted to UTC |  | under_review | HISTORY: follows the clock-change events. LOG: a few minutes off Tandem's own estimate, because the pump's clock runs slow. | yes | Worked out from the pump's clock changes, and empty when they were not captured. Corrects zones and wrong settings but not slow drift, so it can be several minutes early. |
| `commanded_rate` | float | Rate the pump was told to run | units per hour | verified | LOG: adding it up over the day matches the pump's daily counter. |  | Not the amount delivered. Use core.insulin_delivery. A pump that nobody wears keeps logging 0, so a day of zeros is not a day without insulin (record 0205). |
| `rate_source` | text | What set the rate |  | verified | LOG: every row's rate equals the profile or Control-IQ rate this names. Temporary rates are untested. |  |  |
| `profile_basal_rate` | float | Rate in the active profile | units per hour | verified | LOG: equals the commanded rate whenever the source is the profile. | yes |  |
| `algorithm_rate` | float | Rate Control-IQ asked for | units per hour | verified | LOG: equals the commanded rate whenever the source is Control-IQ. | yes | Empty when Control-IQ was not setting the rate. |
| `temp_rate` | float | Temporary rate | units per hour | under_review | VENDOR name. None in the log day and only a handful stored. | yes |  |

## `pumping_events`

One row per `pump_serial`, `seqnum`.

| column | type | meaning | unit | status | how it was checked | new | notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified | VENDOR: the serial the log was requested for. |  | Identifies a device. Show only the last four characters. |
| `seqnum` | int | Position in the pump's own log |  | verified | HISTORY: always rises with the log, across clock changes too. |  | Always rises, even when the pump's clock goes back. |
| `timestamp` | ts | Pump clock time, labelled with the home time zone |  | verified | LOG: sensor readings land 5 minutes apart on it, and it matches the clock-change events. |  | Right for time of day. Off by the clock error when the pump's clock was wrong, or by the zone difference while travelling. Use timestamp_utc for elapsed time. The pump's clock also runs slow, by about a minute a month until it is next set. |
| `timestamp_utc` | ts | Pump clock time converted to UTC |  | under_review | HISTORY: follows the clock-change events. LOG: a few minutes off Tandem's own estimate, because the pump's clock runs slow. | yes | Worked out from the pump's clock changes, and empty when they were not captured. Corrects zones and wrong settings but not slow drift, so it can be several minutes early. |
| `action` | text | suspended or resumed |  | verified | Set by which log event it came from. | yes |  |
| `reason` | text | Why delivery stopped |  | verified | VENDOR names. HISTORY: alarm stops have a delivery alarm in the same second. | yes |  |
| `cartridge_units` | int | Insulin left in the cartridge | units | verified | HISTORY: falls between stops by the insulin delivered. | yes | The figure on the pump's screen, mostly in steps of 5. |
| `reminder_minutes` | int | Time until the pump reminds the user to resume | minutes | verified | HISTORY: the resume reminder fires this many minutes later. | yes |  |

## `events`

One row per `pump_serial`, `seqnum`.

| column | type | meaning | unit | status | how it was checked | new | notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified | VENDOR: the serial the log was requested for. |  | Identifies a device. Show only the last four characters. |
| `seqnum` | int | Position in the pump's own log |  | verified | HISTORY: always rises with the log, across clock changes too. |  | Always rises, even when the pump's clock goes back. |
| `timestamp` | ts | Pump clock time, labelled with the home time zone |  | verified | LOG: sensor readings land 5 minutes apart on it, and it matches the clock-change events. |  | Right for time of day. Off by the clock error when the pump's clock was wrong, or by the zone difference while travelling. Use timestamp_utc for elapsed time. The pump's clock also runs slow, by about a minute a month until it is next set. |
| `timestamp_utc` | ts | Pump clock time converted to UTC |  | under_review | HISTORY: follows the clock-change events. LOG: a few minutes off Tandem's own estimate, because the pump's clock runs slow. | yes | Worked out from the pump's clock changes, and empty when they were not captured. Corrects zones and wrong settings but not slow drift, so it can be several minutes early. |
| `event_type` | text | Kind of event |  | verified | Set by which log event it came from. |  |  |
| `event_subtype` | text | Which one, or the new state |  | verified | VENDOR names. HISTORY: the no-control state appears once per suspension. |  |  |
| `previous_state` | text | State before the change |  | verified | HISTORY: equals the state the event before it set, over 99% of the time. |  |  |
| `details` | json | Remaining contents |  | verified | Each key has its own label in DETAIL_FIELDS. |  |  |
| `forced_by_alarm` | bool | Site change step forced by a battery shutdown |  | under_review | Time window in config, waiting for approval. |  |  |

## `alarms`

One row per `pump_serial`, `seqnum`.

| column | type | meaning | unit | status | how it was checked | new | notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified | VENDOR: the serial the log was requested for. |  | Identifies a device. Show only the last four characters. |
| `seqnum` | int | Position in the pump's own log |  | verified | HISTORY: always rises with the log, across clock changes too. |  | Always rises, even when the pump's clock goes back. |
| `timestamp` | ts | Pump clock time, labelled with the home time zone |  | verified | LOG: sensor readings land 5 minutes apart on it, and it matches the clock-change events. |  | Right for time of day. Off by the clock error when the pump's clock was wrong, or by the zone difference while travelling. Use timestamp_utc for elapsed time. The pump's clock also runs slow, by about a minute a month until it is next set. |
| `timestamp_utc` | ts | Pump clock time converted to UTC |  | under_review | HISTORY: follows the clock-change events. LOG: a few minutes off Tandem's own estimate, because the pump's clock runs slow. | yes | Worked out from the pump's clock changes, and empty when they were not captured. Corrects zones and wrong settings but not slow drift, so it can be several minutes early. |
| `category` | text | alarm, alert, cgm_alert or malfunction |  | verified | Set by which log event it came from. |  |  |
| `action` | text | activated, cleared or ack |  | verified | Set by which log event it came from. |  |  |
| `alarm_id` | int | Code, unique only within its category |  | verified | VENDOR maps match for every code. |  |  |
| `alarm_name` | text | Name from core.alarm_registry |  | verified | Status per code is in PUMP_CODES.md. |  |  |
| `vendor_name` | text | Name used by tconnectsync |  | verified | A test compares it with the installed tconnectsync. | yes |  |
| `param1` | float | First raw parameter |  | verified | Checked per code. See PUMP_CODES.md. |  | Meaning depends on the alarm. Use core.alarm_registry.decode_params. |
| `param2` | float | Second raw parameter |  | verified | Checked per code. See PUMP_CODES.md. |  | As param1. |
| `ack_source` | text | Who dismissed it: user or software |  | under_review | VENDOR names. | yes |  |

## `alarm_annunciations`

One row per `pump_serial`, `seqnum`.

| column | type | meaning | unit | status | how it was checked | new | notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified | VENDOR: the serial the log was requested for. |  | Identifies a device. Show only the last four characters. |
| `seqnum` | int | Position in the pump's own log |  | verified | HISTORY: always rises with the log, across clock changes too. |  | Always rises, even when the pump's clock goes back. |
| `timestamp` | ts | Pump clock time, labelled with the home time zone |  | verified | LOG: sensor readings land 5 minutes apart on it, and it matches the clock-change events. |  | Right for time of day. Off by the clock error when the pump's clock was wrong, or by the zone difference while travelling. Use timestamp_utc for elapsed time. The pump's clock also runs slow, by about a minute a month until it is next set. |
| `timestamp_utc` | ts | Pump clock time converted to UTC |  | under_review | HISTORY: follows the clock-change events. LOG: a few minutes off Tandem's own estimate, because the pump's clock runs slow. | yes | Worked out from the pump's clock changes, and empty when they were not captured. Corrects zones and wrong settings but not slow drift, so it can be several minutes early. |
| `category` | text | alarm, alert or cgm_alert |  | verified | LOG: each follows an alarm, alert or sensor alert with the same id. | yes | Worked out from one day of raw log. |
| `alarm_id` | int | Code within the category |  | verified | LOG: as category. | yes |  |
| `alarm_name` | text | Name from core.alarm_registry |  | verified | As alarms.alarm_name. | yes |  |
| `pattern` | int | Sound or vibration pattern code |  | under_review | Not checked: no list of patterns exists. | yes |  |
| `volume` | int | Volume code |  | under_review | Not checked: no list of volume codes exists. | yes |  |

## `cgm_connection`

One row per `pump_serial`, `seqnum`.

| column | type | meaning | unit | status | how it was checked | new | notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified | VENDOR: the serial the log was requested for. |  | Identifies a device. Show only the last four characters. |
| `seqnum` | int | Position in the pump's own log |  | verified | HISTORY: always rises with the log, across clock changes too. |  | Always rises, even when the pump's clock goes back. |
| `timestamp` | ts | Pump clock time, labelled with the home time zone |  | verified | LOG: sensor readings land 5 minutes apart on it, and it matches the clock-change events. |  | Right for time of day. Off by the clock error when the pump's clock was wrong, or by the zone difference while travelling. Use timestamp_utc for elapsed time. The pump's clock also runs slow, by about a minute a month until it is next set. |
| `timestamp_utc` | ts | Pump clock time converted to UTC |  | under_review | HISTORY: follows the clock-change events. LOG: a few minutes off Tandem's own estimate, because the pump's clock runs slow. | yes | Worked out from the pump's clock changes, and empty when they were not captured. Corrects zones and wrong settings but not slow drift, so it can be several minutes early. |
| `result` | text | missed or connected |  | verified | LOG: live readings come with a connection and none with a miss. | yes | On the day checked, every live reading came with a connection and none with a miss. |
| `previous_state` | int | Scanner state before |  | under_review | Not checked: no list of scanner states exists. | yes |  |
| `current_state` | int | Scanner state after |  | under_review | Not checked: no list of scanner states exists. | yes |  |
| `fault_count` | int | Scanner faults |  | under_review | VENDOR name. | yes |  |

## `pump_status`

One row per `pump_serial`, `seqnum`.

| column | type | meaning | unit | status | how it was checked | new | notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified | VENDOR: the serial the log was requested for. |  | Identifies a device. Show only the last four characters. |
| `seqnum` | int | Position in the pump's own log |  | verified | HISTORY: always rises with the log, across clock changes too. |  | Always rises, even when the pump's clock goes back. |
| `timestamp` | ts | Pump clock time, labelled with the home time zone |  | verified | LOG: sensor readings land 5 minutes apart on it, and it matches the clock-change events. |  | Right for time of day. Off by the clock error when the pump's clock was wrong, or by the zone difference while travelling. Use timestamp_utc for elapsed time. The pump's clock also runs slow, by about a minute a month until it is next set. |
| `timestamp_utc` | ts | Pump clock time converted to UTC |  | under_review | HISTORY: follows the clock-change events. LOG: a few minutes off Tandem's own estimate, because the pump's clock runs slow. | yes | Worked out from the pump's clock changes, and empty when they were not captured. Corrects zones and wrong settings but not slow drift, so it can be several minutes early. |
| `iob_units` | float | Insulin on board by the pump's own model | units | verified | LOG: equals the bolus calculator's value to within the minutes between them. | yes |  |
| `basal_units_today` | float | Basal delivered since midnight, pump clock | units | verified | LOG: matches the basal rate added up since midnight. | yes |  |
| `last_basal_rate` | float | Rate running | units per hour | verified | LOG: equals the rate in force on nearly every row; the rest sit on a rate change. | yes |  |
| `battery_percent` | float | Battery charge | % | verified | LOG: tracks the battery voltage logged beside it. | yes |  |

## `bg_readings`

One row per `pump_serial`, `seqnum`.

| column | type | meaning | unit | status | how it was checked | new | notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified | VENDOR: the serial the log was requested for. |  | Identifies a device. Show only the last four characters. |
| `seqnum` | int | Position in the pump's own log |  | verified | HISTORY: always rises with the log, across clock changes too. |  | Always rises, even when the pump's clock goes back. |
| `timestamp` | ts | Pump clock time, labelled with the home time zone |  | verified | LOG: sensor readings land 5 minutes apart on it, and it matches the clock-change events. |  | Right for time of day. Off by the clock error when the pump's clock was wrong, or by the zone difference while travelling. Use timestamp_utc for elapsed time. The pump's clock also runs slow, by about a minute a month until it is next set. |
| `timestamp_utc` | ts | Pump clock time converted to UTC |  | under_review | HISTORY: follows the clock-change events. LOG: a few minutes off Tandem's own estimate, because the pump's clock runs slow. | yes | Worked out from the pump's clock changes, and empty when they were not captured. Corrects zones and wrong settings but not slow drift, so it can be several minutes early. |
| `bg_mgdl` | int | Glucose entered or carried into the calculator | mg/dL | verified | LOG: equals the last sensor reading on every sensor-filled entry. | yes |  |
| `entry` | text | manual or from_sensor |  | verified | VENDOR names. LOG: sensor-filled entries equal the sensor. | yes |  |
| `source` | text | pump or remote |  | under_review | VENDOR names. | yes |  |
| `iob` | float | Insulin on board | units | verified | LOG: equals the request that follows. | yes |  |
| `isf_mgdl_per_u` | float | Correction factor in force | mg/dL per unit | verified | LOG: equals the request that follows. | yes |  |
| `target_bg_mgdl` | int | Target glucose in force | mg/dL | verified | LOG: equals the request that follows. | yes |  |
| `is_calibration` | bool | Used to calibrate the sensor |  | under_review | VENDOR name. None in the log day. | yes |  |

## `pump_clock_changes`

One row per `pump_serial`, `seqnum`.

| column | type | meaning | unit | status | how it was checked | new | notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified | VENDOR: the serial the log was requested for. |  | Identifies a device. Show only the last four characters. |
| `seqnum` | int | Position in the pump's own log |  | verified | HISTORY: always rises with the log, across clock changes too. |  | Always rises, even when the pump's clock goes back. |
| `timestamp` | ts | Pump clock time, labelled with the home time zone |  | verified | LOG: sensor readings land 5 minutes apart on it, and it matches the clock-change events. |  | Right for time of day. Off by the clock error when the pump's clock was wrong, or by the zone difference while travelling. Use timestamp_utc for elapsed time. The pump's clock also runs slow, by about a minute a month until it is next set. |
| `kind` | text | time or date |  | verified | Set by which log event it came from. | yes |  |
| `wall_before` | wall | Pump clock before |  | verified | HISTORY: read from the change event. The error it corrected grows about a minute a month, as a slow clock would. | yes |  |
| `wall_after` | wall | Pump clock after |  | verified | HISTORY: as wall_before. | yes |  |
| `shift_minutes` | float | Change | minutes | verified | The two times subtracted. | yes |  |
| `utc_offset_minutes` | float | Offset from UTC after the change | minutes | under_review | HISTORY: real zone offsets come out, but rounding to 15 minutes hides clock drift. | yes |  |

## `pump_settings`

One row per `pump_serial`, `captured_at`, `profile_id`, `start_minute`.

| column | type | meaning | unit | status | how it was checked | new | notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified | VENDOR: the serial the log was requested for. |  | Identifies a device. Show only the last four characters. |
| `captured_at` | ts | Upload the settings came from |  | under_review | Not checked: no real settings upload has been read yet. | yes |  |
| `profile_id` | int | Pump's id for the profile |  | under_review | Not checked: no real settings upload has been read yet. | yes |  |
| `start_minute` | int | Minutes after midnight the segment starts |  | under_review | Not checked: no real settings upload has been read yet. | yes |  |
| `profile_name` | text | Profile name |  | under_review | Not checked: no real settings upload has been read yet. | yes | Typed by the user; may be personal. |
| `is_active` | bool | Profile in use at that upload |  | under_review | Not checked: no real settings upload has been read yet. | yes |  |
| `basal_u_hr` | float | Basal rate | units per hour | under_review | Not checked: no real settings upload has been read yet. | yes |  |
| `isf_mgdl_per_u` | float | Correction factor | mg/dL per unit | under_review | Not checked: no real settings upload has been read yet. | yes |  |
| `carb_ratio_g_per_u` | float | Carb ratio | g per unit | under_review | Not checked: no real settings upload has been read yet. | yes |  |
| `target_bg_mgdl` | int | Target glucose | mg/dL | under_review | Not checked: no real settings upload has been read yet. | yes |  |
| `insulin_duration_minutes` | int | Insulin duration setting | minutes | under_review | Not checked: no real settings upload has been read yet. | yes |  |

## `suspension`

One row per `pump_serial`, `start_seqnum`. Rebuilt from the pump's full history after each fetch.

| column | type | meaning | unit | status | how it was checked | new | notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified | VENDOR: the serial the log was requested for. |  | Identifies a device. Show only the last four characters. |
| `start_seqnum` | int | Log position of the event that opened the row |  | verified | Copied from the first event's seqnum. | yes |  |
| `suspend_timestamp` | ts | When delivery stopped, pump clock |  | verified | Time of the stop event. |  |  |
| `resume_timestamp` | ts | When delivery restarted, pump clock |  | verified | Time of the restart event paired with it. |  |  |
| `suspend_timestamp_utc` | ts | When delivery stopped, true time |  | under_review | As timestamp_utc. | yes |  |
| `resume_timestamp_utc` | ts | When delivery restarted, true time |  | under_review | As timestamp_utc. | yes |  |
| `duration_minutes` | float | Time without delivery | minutes | verified | The two times subtracted. |  |  |
| `suspend_reason` | text | User, alarm, malfunction or automatic |  | verified | VENDOR names. HISTORY: alarm stops have a delivery alarm in the same second. |  |  |
| `cartridge_units_at_suspend` | int | Insulin left in the cartridge | units | verified | HISTORY: falls between stops by the insulin delivered. |  | Stored as insulin_at_suspend before v5 and described as insulin on board. Mostly in steps of 5. |
| `pairing_status` | text | paired, open, replaced or resume_only |  | under_review | Rule in decision 0007, waiting for approval. |  |  |
| `pairing_suspect` | bool | The pair may not belong together |  | verified | Rule in decision 0007: set when another stop or an implausible length sits between the two. |  |  |
| `cause_category` | text | Alarm, alert or malfunction behind the stop |  | verified | HISTORY: the alarm logged in the same second as the stop. |  |  |
| `cause_id` | int | Its code |  | verified | As cause_category. |  |  |
| `cause_name` | text | Its name |  | verified | As cause_category. |  |  |

## `site_issues`

One row per `pump_serial`, `first_occlusion_ts`. Rebuilt from the pump's full history after each fetch.

| column | type | meaning | unit | status | how it was checked | new | notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified | VENDOR: the serial the log was requested for. |  | Identifies a device. Show only the last four characters. |
| `first_occlusion_ts` | ts | First occlusion in the run |  | verified | Computed from alarms 2 and 26. |  |  |
| `last_occlusion_ts` | ts | Last occlusion in the run |  | verified | Computed from alarms 2 and 26. |  |  |
| `occlusion_count` | int | Occlusions in the run |  | verified | Computed from alarms 2 and 26. |  |  |
| `resolved_by_site_change_ts` | ts | Next real site change |  | verified | Computed from site_changes. |  |  |
| `resolution_delay_minutes` | float | Time until that change | minutes | verified | The two times subtracted. |  |  |

## `site_changes`

One row per `pump_serial`, `start_seqnum`. Rebuilt from the pump's full history after each fetch.

| column | type | meaning | unit | status | how it was checked | new | notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified | VENDOR: the serial the log was requested for. |  | Identifies a device. Show only the last four characters. |
| `start_seqnum` | int | Log position of the first step |  | verified | Copied from the first event's seqnum. | yes |  |
| `started_at` | ts | First step |  | verified | Time of the first fill event. | yes |  |
| `completed_at` | ts | Last step |  | verified | Time of the last fill event. | yes |  |
| `steps` | text | Steps done, in order |  | verified | Fill events in log order. | yes |  |
| `kind` | text | full, cartridge_and_tubing, cannula_only and so on |  | under_review | Rule in decision 0009, waiting for approval. | yes |  |
| `cartridge_units` | float | The pump's first estimate of the fill | units | verified | HISTORY: takes only a few round values, and later cartridge readings plus delivery often exceed it. | yes | Not the amount loaded. It takes only 40, 60, 120, 180 or 240, and 240 means 240 or more. |
| `tubing_units` | float | Insulin used to fill the tubing | units | verified | HISTORY: sizes match a tubing fill. | yes |  |
| `cannula_units` | float | Insulin used to fill the cannula | units | verified | HISTORY: sizes match a cannula fill. | yes |  |
| `forced_by_alarm` | bool | Every step was forced by a battery shutdown |  | under_review | Time window in config, waiting for approval. | yes |  |

## `cgm_sessions`

One row per `pump_serial`, `start_seqnum`. Rebuilt from the pump's full history after each fetch.

| column | type | meaning | unit | status | how it was checked | new | notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified | VENDOR: the serial the log was requested for. |  | Identifies a device. Show only the last four characters. |
| `start_seqnum` | int | Log position of the session start |  | verified | Copied from the first event's seqnum. | yes |  |
| `started_at` | ts | Session joined or started |  | verified | HISTORY: the join events, which the vendor's maps name the same way. Readings around them were not compared. | yes |  |
| `ended_at` | ts | Session stopped |  | verified | HISTORY: readings run up to it and most often none follow within the hour. | yes |  |
| `duration_days` | float | Time between the two | days | verified | The two times subtracted. | yes |  |
| `sensor_type` | text | Sensor model |  | verified | Set by which log event it came from. | yes |  |
| `stop_reason_code` | int | Vendor's reason code |  | under_review | Not checked for G7. | yes | tconnectsync gives no names for these codes. |
| `end_cause` | text | Sensor alert at the end, if any |  | under_review | HISTORY: sensor alerts near the end of a session. The rule waits for approval. | yes |  |

## `cgm_gaps`

One row per `pump_serial`, `start_ts`, `kind`. Rebuilt from the pump's full history after each fetch.

| column | type | meaning | unit | status | how it was checked | new | notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified | VENDOR: the serial the log was requested for. |  | Identifies a device. Show only the last four characters. |
| `start_ts` | ts | Last reading before the gap |  | under_review | Rule in decision 0008, waiting for approval. |  |  |
| `kind` | text | missing: never recorded. late: arrived by backfill, so the pump could not see it at the time |  | under_review | Rule in decision 0008, waiting for approval. |  |  |
| `end_ts` | ts | First reading after the gap |  | under_review | Rule in decision 0008, waiting for approval. |  |  |
| `duration_minutes` | float | Length | minutes | under_review | Rule in decision 0008, waiting for approval. |  |  |
| `missing_readings` | int | Five-minute readings not seen in time |  | under_review | Rule in decision 0008, waiting for approval. |  |  |
| `cause` | text | Most specific sensor event found around the gap |  | under_review | Rule in decision 0008, waiting for approval. |  |  |
| `ongoing` | bool | No reading since |  | under_review | Rule in decision 0008, waiting for approval. |  |  |

## Inside `events.details`

One JSON object per row. The keys depend on `event_type`.

### `site_change`

| key | type | meaning | unit | status | how it was checked | new | notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `insulin_volume` | float | The pump's first estimate of the fill | units | verified | HISTORY: takes only a few round values, and later cartridge readings plus delivery often exceed it. |  | Not the amount loaded. It takes only 40, 60, 120, 180 or 240, and 240 means 240 or more. |
| `insulin_volume_v2` | float | Second fill figure from newer firmware | units | under_review | VENDOR name. No fill in the log day. | yes | May be the exact amount. |
| `prime_size` | float | Insulin used to fill the tubing or cannula | units | verified | HISTORY: sizes match a tubing or cannula fill. |  |  |
| `completion_status` | text | How the fill ended |  | under_review | VENDOR names. | yes |  |

### `cgm_session`

| key | type | meaning | unit | status | how it was checked | new | notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `sensor_type` | text | Sensor model |  | verified | Set by which log event it came from. | yes |  |
| `session_start_s` | float | Session start on the transmitter's own clock | seconds | under_review | VENDOR name. Older rows did not keep it. | yes | Not a date or a time of day. |
| `session_signature` | int | Number a G7 sends in place of a start time |  | under_review | Not checked: too few G7 joins seen. | yes |  |
| `session_stop_s` | float | Session stop on the transmitter's own clock | seconds | under_review | VENDOR name. | yes |  |
| `session_join_s` | float | Session join on the transmitter's own clock | seconds | under_review | VENDOR name. | yes |  |
| `sensor_clock_s` | float | Sensor's own clock at the event | seconds | under_review | VENDOR name. | yes | Probably seconds since a G7 was started. |
| `planned_duration_days` | float | Rated length of the session | days | under_review | VENDOR name. | yes |  |
| `join_reason_code` | int | Vendor's reason code |  | under_review | Not checked for G7. | yes |  |
| `stop_reason_code` | int | Vendor's reason code |  | under_review | Not checked for G7. | yes |  |
| `stop_session_code` | int | Vendor's reason code |  | under_review | Not checked. | yes |  |

### `mode_change`

| key | type | meaning | unit | status | how it was checked | new | notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `requested_action` | text | What the user or schedule asked for |  | verified | HISTORY: agrees with the mode before and after. |  |  |
| `exercise_time` | float | Exercise timer setting | minutes | verified | HISTORY: fixed choices only, and present on sleep changes too. |  | A setting copied onto every mode change. Not time spent exercising. |
| `exercise_choice` | text | Whether exercise mode was set to run on a timer |  | under_review | VENDOR names. | yes |  |
| `exercise_stopped_by_timer` | bool | The timer ended exercise mode |  | under_review | VENDOR name. | yes |  |
| `sleep_started_by_user` | bool | Sleep mode was started by hand, not by the schedule |  | under_review | VENDOR name. | yes |  |
| `eating_soon_stopped_by_timer` | bool | The timer ended eating-soon mode |  | under_review | VENDOR name. | yes |  |

### `pcm_change`

| key | type | meaning | unit | status | how it was checked | new | notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `pump_suspended` | bool | Delivery was suspended |  | verified | LOG: true in the no-control state. | yes |  |
| `cgm_available` | bool | Control-IQ had sensor data |  | verified | LOG: false in the state that waits for the sensor. | yes |  |
| `calculation_available` | bool | Control-IQ had a usable calculation |  | under_review | VENDOR name. | yes |  |
| `closed_loop_preferred` | bool | Control-IQ is switched on |  | verified | LOG: false in the open-loop state. | yes |  |
| `sufficient_closed_loop_params` | bool | The settings Control-IQ needs are filled in |  | under_review | VENDOR name. | yes |  |

### `daily_marker`

| key | type | meaning | unit | status | how it was checked | new | notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `commanded_basal_rate` | float | Basal rate at midnight | units per hour | verified | HISTORY: equals the rate in force on about 95% of days; the rest sit on a rate change. |  |  |
| `control_state` | text | Control-IQ state at the daily check |  | under_review | VENDOR names. |  |  |
| `user_mode` | text | Sleep, exercise or normal at the daily check |  | under_review | VENDOR names. |  |  |
