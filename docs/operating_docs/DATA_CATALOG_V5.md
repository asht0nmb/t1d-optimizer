# Data catalog, pipeline v5

Generated from `core/field_labels.py` by `scripts/generate_data_docs.py`. Edit that file, not this one.

`status` says how far the label can be trusted: `verified` was checked against stored data or the raw pump log, `under_review` rests on the vendor's field name or on a rule waiting for approval, and `known_wrong` does not mean what its name says. "New" columns were dropped by v4 and stay empty until the data is fetched again.

## `cgm`

One row per `pump_serial`, `seqnum`.

| column | type | meaning | unit | status | new | notes |
| --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified |  | Identifies a device. Show only the last four characters. |
| `seqnum` | int | Position in the pump's own log |  | verified |  | Always rises, even when the pump's clock goes back. |
| `timestamp` | ts | Pump clock time, labelled with the home time zone |  | verified |  | Right for time of day. Off by the clock error when the pump's clock was wrong, or by the zone difference while travelling. Use timestamp_utc for elapsed time. |
| `timestamp_utc` | ts | True time |  | under_review | yes | Worked out from the pump's clock changes. Empty when they were not captured. |
| `bg_mgdl` | int | Sensor glucose as logged | mg/dL | verified |  | Uncleaned. A zero stands for a high or low reading, and newer pumps log values past the sensor's 40 to 400 range. Use core.cgm_quality.clean_cgm. |
| `glucose_status` | text | Whether the value is a number, 'high', 'low' or 'do not show' |  | verified | yes |  |
| `backfilled` | bool | Arrived late, after the sensor reconnected |  | verified |  |  |
| `received_timestamp` | ts | When the pump received a backfilled reading |  | verified |  | Stored as sensor_timestamp before v5, which said the opposite. |
| `trend_mgdl_per_min` | float | Rate of change reported by the sensor | mg/dL per minute | under_review | yes | Scale (a tenth) is from tconnectsync. |
| `algorithm_state` | int | Sensor's internal state code |  | under_review | yes |  |
| `sensor_type` | text | Sensor model: g6, g7, libre2 |  | verified | yes |  |

## `bolus`

One row per `pump_serial`, `bolus_id`.

| column | type | meaning | unit | status | new | notes |
| --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified |  | Identifies a device. Show only the last four characters. |
| `bolus_id` | int | Pump's id for the bolus |  | verified |  |  |
| `seqnum` | int | Position in the pump's own log |  | verified | yes |  |
| `timestamp` | ts | Pump clock time, labelled with the home time zone |  | verified |  | Right for time of day. Off by the clock error when the pump's clock was wrong, or by the zone difference while travelling. Use timestamp_utc for elapsed time. |
| `timestamp_utc` | ts | True time |  | under_review | yes | Worked out from the pump's clock changes. Empty when they were not captured. |
| `insulin_units` | float | Insulin delivered | units | verified |  |  |
| `insulin_requested` | float | Insulin requested | units | verified | yes |  |
| `iob_at_completion` | float | Insulin on board when the bolus ended | units | verified | yes |  |
| `completion_status` | text | How the bolus ended |  | verified | yes |  |
| `extended_units` | float | Part delivered over time | units | under_review | yes | Included in insulin_units. No extended bolus was available to test. |

## `requests`

One row per `pump_serial`, `bolus_id`.

| column | type | meaning | unit | status | new | notes |
| --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified |  | Identifies a device. Show only the last four characters. |
| `bolus_id` | int | Pump's id for the bolus |  | verified |  |  |
| `seqnum` | int | Position in the pump's own log |  | verified | yes |  |
| `timestamp` | ts | Pump clock time, labelled with the home time zone |  | verified |  | Right for time of day. Off by the clock error when the pump's clock was wrong, or by the zone difference while travelling. Use timestamp_utc for elapsed time. |
| `timestamp_utc` | ts | True time |  | under_review | yes | Worked out from the pump's clock changes. Empty when they were not captured. |
| `carbs_g` | int | Carbs entered | g | verified |  |  |
| `bg_mgdl` | int | Glucose used by the calculator | mg/dL | under_review |  | Not a fingerstick. On user boluses it follows the sensor. On automatic boluses it is a value from Control-IQ, not current glucose. Zero means none. |
| `iob` | float | Insulin on board used by the calculator | units | verified |  |  |
| `bolus_source` | text | Who sized the bolus: user, auto, override |  | verified |  |  |
| `request_type` | text | Standard, extended, quick, automatic, remote or late |  | verified | yes |  |
| `food_insulin` | float | Calculated dose for carbs | units | verified |  |  |
| `correction_insulin` | float | Calculated dose for glucose | units | verified |  |  |
| `total_requested` | float | Dose requested | units | verified |  |  |
| `carb_ratio_g_per_u` | float | Carb ratio in force | g per unit | verified | yes |  |
| `isf_mgdl_per_u` | float | Correction factor in force | mg/dL per unit | verified | yes |  |
| `target_bg_mgdl` | int | Target glucose in force | mg/dL | verified | yes |  |
| `correction_included` | bool | A correction was part of the bolus |  | under_review | yes |  |
| `declined_correction` | bool | The user turned the suggested correction down |  | under_review | yes |  |
| `extended_duration_minutes` | float | Length of the extended part | minutes | under_review | yes |  |
| `is_auto` | bool | Sized and started by Control-IQ |  | verified |  |  |
| `has_meal` | bool | Carbs were entered |  | verified |  |  |
| `has_correction` | bool | The calculator included a correction |  | verified |  |  |
| `is_override` | bool | The user changed the calculated dose |  | verified |  |  |
| `override_direction` | text | Whether the change was up, down or none |  | verified |  |  |
| `override_delta` | float | Units added or removed by the user | units | verified |  |  |
| `bolus_category` | text | Old single category |  | known_wrong |  | Hides meals and corrections inside overrides. Use the separate labels. |

## `basal`

One row per `pump_serial`, `seqnum`.

| column | type | meaning | unit | status | new | notes |
| --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified |  | Identifies a device. Show only the last four characters. |
| `seqnum` | int | Position in the pump's own log |  | verified |  | Always rises, even when the pump's clock goes back. |
| `timestamp` | ts | Pump clock time, labelled with the home time zone |  | verified |  | Right for time of day. Off by the clock error when the pump's clock was wrong, or by the zone difference while travelling. Use timestamp_utc for elapsed time. |
| `timestamp_utc` | ts | True time |  | under_review | yes | Worked out from the pump's clock changes. Empty when they were not captured. |
| `commanded_rate` | float | Rate the pump was told to run | units per hour | verified |  | Not the amount delivered. Use core.insulin_delivery. |
| `rate_source` | text | What set the rate |  | verified |  |  |
| `profile_basal_rate` | float | Rate in the active profile | units per hour | verified | yes |  |
| `algorithm_rate` | float | Rate Control-IQ asked for | units per hour | verified | yes | Empty when Control-IQ was not setting the rate. |
| `temp_rate` | float | Temporary rate | units per hour | under_review | yes |  |

## `pumping_events`

One row per `pump_serial`, `seqnum`.

| column | type | meaning | unit | status | new | notes |
| --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified |  | Identifies a device. Show only the last four characters. |
| `seqnum` | int | Position in the pump's own log |  | verified |  | Always rises, even when the pump's clock goes back. |
| `timestamp` | ts | Pump clock time, labelled with the home time zone |  | verified |  | Right for time of day. Off by the clock error when the pump's clock was wrong, or by the zone difference while travelling. Use timestamp_utc for elapsed time. |
| `timestamp_utc` | ts | True time |  | under_review | yes | Worked out from the pump's clock changes. Empty when they were not captured. |
| `action` | text | suspended or resumed |  | verified | yes |  |
| `reason` | text | Why delivery stopped |  | verified | yes |  |
| `cartridge_units` | int | Insulin left in the cartridge | units | verified | yes |  |
| `reminder_minutes` | int | Time until the pump reminds the user to resume | minutes | verified | yes |  |

## `events`

One row per `pump_serial`, `seqnum`.

| column | type | meaning | unit | status | new | notes |
| --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified |  | Identifies a device. Show only the last four characters. |
| `seqnum` | int | Position in the pump's own log |  | verified |  | Always rises, even when the pump's clock goes back. |
| `timestamp` | ts | Pump clock time, labelled with the home time zone |  | verified |  | Right for time of day. Off by the clock error when the pump's clock was wrong, or by the zone difference while travelling. Use timestamp_utc for elapsed time. |
| `timestamp_utc` | ts | True time |  | under_review | yes | Worked out from the pump's clock changes. Empty when they were not captured. |
| `event_type` | text | Kind of event |  | verified |  |  |
| `event_subtype` | text | Which one, or the new state |  | verified |  |  |
| `previous_state` | text | State before the change |  | verified |  |  |
| `details` | json | Remaining contents |  | verified |  |  |
| `forced_by_alarm` | bool | Site change step forced by a battery shutdown |  | under_review |  |  |

## `alarms`

One row per `pump_serial`, `seqnum`.

| column | type | meaning | unit | status | new | notes |
| --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified |  | Identifies a device. Show only the last four characters. |
| `seqnum` | int | Position in the pump's own log |  | verified |  | Always rises, even when the pump's clock goes back. |
| `timestamp` | ts | Pump clock time, labelled with the home time zone |  | verified |  | Right for time of day. Off by the clock error when the pump's clock was wrong, or by the zone difference while travelling. Use timestamp_utc for elapsed time. |
| `timestamp_utc` | ts | True time |  | under_review | yes | Worked out from the pump's clock changes. Empty when they were not captured. |
| `category` | text | alarm, alert, cgm_alert or malfunction |  | verified |  |  |
| `action` | text | activated, cleared or ack |  | verified |  |  |
| `alarm_id` | int | Code, unique only within its category |  | verified |  |  |
| `alarm_name` | text | Name from core.alarm_registry |  | verified |  |  |
| `vendor_name` | text | Name used by tconnectsync |  | verified | yes |  |
| `param1` | float | First raw parameter |  | verified |  | Meaning depends on the alarm. Use core.alarm_registry.decode_params. |
| `param2` | float | Second raw parameter |  | verified |  | As param1. |
| `ack_source` | text | Who dismissed it: user or software |  | verified | yes |  |

## `alarm_annunciations`

One row per `pump_serial`, `seqnum`.

| column | type | meaning | unit | status | new | notes |
| --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified |  | Identifies a device. Show only the last four characters. |
| `seqnum` | int | Position in the pump's own log |  | verified |  | Always rises, even when the pump's clock goes back. |
| `timestamp` | ts | Pump clock time, labelled with the home time zone |  | verified |  | Right for time of day. Off by the clock error when the pump's clock was wrong, or by the zone difference while travelling. Use timestamp_utc for elapsed time. |
| `timestamp_utc` | ts | True time |  | under_review | yes | Worked out from the pump's clock changes. Empty when they were not captured. |
| `category` | text | alarm, alert or cgm_alert |  | verified | yes | Worked out from one day of raw log. |
| `alarm_id` | int | Code within the category |  | verified | yes |  |
| `alarm_name` | text | Name from core.alarm_registry |  | verified | yes |  |
| `pattern` | int | Sound or vibration pattern code |  | under_review | yes |  |
| `volume` | int | Volume code |  | under_review | yes |  |

## `cgm_connection`

One row per `pump_serial`, `seqnum`.

| column | type | meaning | unit | status | new | notes |
| --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified |  | Identifies a device. Show only the last four characters. |
| `seqnum` | int | Position in the pump's own log |  | verified |  | Always rises, even when the pump's clock goes back. |
| `timestamp` | ts | Pump clock time, labelled with the home time zone |  | verified |  | Right for time of day. Off by the clock error when the pump's clock was wrong, or by the zone difference while travelling. Use timestamp_utc for elapsed time. |
| `timestamp_utc` | ts | True time |  | under_review | yes | Worked out from the pump's clock changes. Empty when they were not captured. |
| `result` | text | missed or connected |  | verified | yes | On the day checked, every live reading came with a connection and none with a miss. |
| `previous_state` | int | Scanner state before |  | under_review | yes |  |
| `current_state` | int | Scanner state after |  | under_review | yes |  |
| `fault_count` | int | Scanner faults |  | under_review | yes |  |

## `pump_status`

One row per `pump_serial`, `seqnum`.

| column | type | meaning | unit | status | new | notes |
| --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified |  | Identifies a device. Show only the last four characters. |
| `seqnum` | int | Position in the pump's own log |  | verified |  | Always rises, even when the pump's clock goes back. |
| `timestamp` | ts | Pump clock time, labelled with the home time zone |  | verified |  | Right for time of day. Off by the clock error when the pump's clock was wrong, or by the zone difference while travelling. Use timestamp_utc for elapsed time. |
| `timestamp_utc` | ts | True time |  | under_review | yes | Worked out from the pump's clock changes. Empty when they were not captured. |
| `iob_units` | float | Insulin on board by the pump's own model | units | verified | yes |  |
| `basal_units_today` | float | Basal delivered since midnight, pump clock | units | verified | yes |  |
| `last_basal_rate` | float | Rate running | units per hour | verified | yes |  |
| `battery_percent` | float | Battery charge | % | under_review | yes |  |

## `bg_readings`

One row per `pump_serial`, `seqnum`.

| column | type | meaning | unit | status | new | notes |
| --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified |  | Identifies a device. Show only the last four characters. |
| `seqnum` | int | Position in the pump's own log |  | verified |  | Always rises, even when the pump's clock goes back. |
| `timestamp` | ts | Pump clock time, labelled with the home time zone |  | verified |  | Right for time of day. Off by the clock error when the pump's clock was wrong, or by the zone difference while travelling. Use timestamp_utc for elapsed time. |
| `timestamp_utc` | ts | True time |  | under_review | yes | Worked out from the pump's clock changes. Empty when they were not captured. |
| `bg_mgdl` | int | Glucose entered or carried into the calculator | mg/dL | verified | yes |  |
| `entry` | text | manual or from_sensor |  | verified | yes |  |
| `source` | text | pump or remote |  | verified | yes |  |
| `iob` | float | Insulin on board | units | verified | yes |  |
| `isf_mgdl_per_u` | float | Correction factor in force | mg/dL per unit | verified | yes |  |
| `target_bg_mgdl` | int | Target glucose in force | mg/dL | verified | yes |  |
| `is_calibration` | bool | Used to calibrate the sensor |  | under_review | yes |  |

## `pump_clock_changes`

One row per `pump_serial`, `seqnum`.

| column | type | meaning | unit | status | new | notes |
| --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified |  | Identifies a device. Show only the last four characters. |
| `seqnum` | int | Position in the pump's own log |  | verified |  | Always rises, even when the pump's clock goes back. |
| `timestamp` | ts | Pump clock time, labelled with the home time zone |  | verified |  | Right for time of day. Off by the clock error when the pump's clock was wrong, or by the zone difference while travelling. Use timestamp_utc for elapsed time. |
| `kind` | text | time or date |  | verified | yes |  |
| `wall_before` | wall | Pump clock before |  | verified | yes |  |
| `wall_after` | wall | Pump clock after |  | verified | yes |  |
| `shift_minutes` | float | Change | minutes | verified | yes |  |
| `utc_offset_minutes` | float | Offset from UTC after the change | minutes | under_review | yes |  |

## `pump_settings`

One row per `pump_serial`, `captured_at`, `profile_id`, `start_minute`.

| column | type | meaning | unit | status | new | notes |
| --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified |  | Identifies a device. Show only the last four characters. |
| `captured_at` | ts | Upload the settings came from |  | verified | yes |  |
| `profile_id` | int | Pump's id for the profile |  | verified | yes |  |
| `start_minute` | int | Minutes after midnight the segment starts |  | verified | yes |  |
| `profile_name` | text | Profile name |  | verified | yes | Typed by the user; may be personal. |
| `is_active` | bool | Profile in use at that upload |  | verified | yes |  |
| `basal_u_hr` | float | Basal rate | units per hour | verified | yes |  |
| `isf_mgdl_per_u` | float | Correction factor | mg/dL per unit | verified | yes |  |
| `carb_ratio_g_per_u` | float | Carb ratio | g per unit | verified | yes |  |
| `target_bg_mgdl` | int | Target glucose | mg/dL | verified | yes |  |
| `insulin_duration_minutes` | int | Insulin duration setting | minutes | verified | yes |  |

## `suspension`

One row per `pump_serial`, `start_seqnum`. Rebuilt from the pump's full history after each fetch.

| column | type | meaning | unit | status | new | notes |
| --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified |  | Identifies a device. Show only the last four characters. |
| `start_seqnum` | int | Log position of the event that opened the row |  | verified | yes |  |
| `suspend_timestamp` | ts | When delivery stopped, pump clock |  | verified |  |  |
| `resume_timestamp` | ts | When delivery restarted, pump clock |  | verified |  |  |
| `suspend_timestamp_utc` | ts | When delivery stopped, true time |  | under_review | yes |  |
| `resume_timestamp_utc` | ts | When delivery restarted, true time |  | under_review | yes |  |
| `duration_minutes` | float | Time without delivery | minutes | verified |  |  |
| `suspend_reason` | text | User, alarm, malfunction or automatic |  | verified |  |  |
| `cartridge_units_at_suspend` | int | Insulin left in the cartridge | units | verified |  | Stored as insulin_at_suspend before v5 and described as insulin on board. |
| `pairing_status` | text | paired, open, replaced or resume_only |  | under_review |  |  |
| `pairing_suspect` | bool | The pair may not belong together |  | verified |  |  |
| `cause_category` | text | Alarm, alert or malfunction behind the stop |  | verified |  |  |
| `cause_id` | int | Its code |  | verified |  |  |
| `cause_name` | text | Its name |  | verified |  |  |

## `site_issues`

One row per `pump_serial`, `first_occlusion_ts`. Rebuilt from the pump's full history after each fetch.

| column | type | meaning | unit | status | new | notes |
| --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified |  | Identifies a device. Show only the last four characters. |
| `first_occlusion_ts` | ts | First occlusion in the run |  | verified |  |  |
| `last_occlusion_ts` | ts | Last occlusion in the run |  | verified |  |  |
| `occlusion_count` | int | Occlusions in the run |  | verified |  |  |
| `resolved_by_site_change_ts` | ts | Next real site change |  | verified |  |  |
| `resolution_delay_minutes` | float | Time until that change | minutes | verified |  |  |

## `site_changes`

One row per `pump_serial`, `start_seqnum`. Rebuilt from the pump's full history after each fetch.

| column | type | meaning | unit | status | new | notes |
| --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified |  | Identifies a device. Show only the last four characters. |
| `start_seqnum` | int | Log position of the first step |  | verified | yes |  |
| `started_at` | ts | First step |  | verified | yes |  |
| `completed_at` | ts | Last step |  | verified | yes |  |
| `steps` | text | Steps done, in order |  | verified | yes |  |
| `kind` | text | full, cartridge_and_tubing, cannula_only and so on |  | under_review | yes |  |
| `cartridge_units` | float | Insulin loaded | units | verified | yes |  |
| `tubing_units` | float | Insulin used to fill the tubing | units | verified | yes |  |
| `cannula_units` | float | Insulin used to fill the cannula | units | verified | yes |  |
| `forced_by_alarm` | bool | Every step was forced by a battery shutdown |  | under_review | yes |  |

## `cgm_sessions`

One row per `pump_serial`, `start_seqnum`. Rebuilt from the pump's full history after each fetch.

| column | type | meaning | unit | status | new | notes |
| --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified |  | Identifies a device. Show only the last four characters. |
| `start_seqnum` | int | Log position of the session start |  | verified | yes |  |
| `started_at` | ts | Session joined or started |  | verified | yes |  |
| `ended_at` | ts | Session stopped |  | verified | yes |  |
| `duration_days` | float | Time between the two | days | verified | yes |  |
| `sensor_type` | text | Sensor model |  | verified | yes |  |
| `stop_reason_code` | int | Vendor's reason code |  | under_review | yes | tconnectsync gives no names for these codes. |
| `end_cause` | text | Sensor alert at the end, if any |  | under_review | yes |  |

## `cgm_gaps`

One row per `pump_serial`, `start_ts`, `kind`. Rebuilt from the pump's full history after each fetch.

| column | type | meaning | unit | status | new | notes |
| --- | --- | --- | --- | --- | --- | --- |
| `pump_serial` | text | Pump the row came from |  | verified |  | Identifies a device. Show only the last four characters. |
| `start_ts` | ts | Last reading before the gap |  | under_review |  |  |
| `kind` | text | missing: never recorded. late: arrived by backfill, so the pump could not see it at the time |  | under_review |  |  |
| `end_ts` | ts | First reading after the gap |  | under_review |  |  |
| `duration_minutes` | float | Length | minutes | under_review |  |  |
| `missing_readings` | int | Five-minute readings not seen in time |  | under_review |  |  |
| `cause` | text | Most specific sensor event found around the gap |  | under_review |  |  |
| `ongoing` | bool | No reading since |  | under_review |  |  |
