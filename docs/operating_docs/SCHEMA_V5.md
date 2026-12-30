# Schema v5: corrected labels

Status: built and tested, waiting for the owner's review. It lives on `claude/project-thread-nso5tj` and nothing here has been applied to production. Production still has the v4 names.

The stored values are mostly right. v5 corrects what they are called, restores fields the builders dropped, and rebuilds the derived tables from full history instead of one fetch window at a time.

`core/field_labels.py` is the machine-readable version, with a status for every column: `verified`, `under_review` or `known_wrong`. `core/relabel.py::relabel(name, df)` converts a v4 frame (current parquet or production rows) to v5 names, so code written against v5 works on today's data. Fields that were never stored come back empty until the data is re-pulled.

## Renamed

| v4 | v5 | Why |
| --- | --- | --- |
| `cgm.sensor_timestamp` | `cgm.received_timestamp` | It holds the time the pump received a backfilled reading, not the sensor time. |
| `suspension.insulin_at_suspend` | `suspension.cartridge_units_at_suspend` | It is insulin left in the cartridge, not insulin on board. |
| `suspension.alarm_id`, `alarm_name` | `cause_category`, `cause_id`, `cause_name` | The cause can also be a malfunction. |
| `events.previous_mode` | `events.previous_state` | One encoding for user mode and Control-IQ state. |
| `alarms.alarm_name` values | canonical snake_case names | One convention for every source. The vendor's name is kept in `vendor_name`. |

## Added to existing tables

| Table | Columns |
| --- | --- |
| all event tables | `timestamp_utc`: the true instant after undoing pump clock changes. `timestamp` keeps its v4 meaning, the pump's wall clock labelled with the home time zone. Use `timestamp` for time of day, `timestamp_utc` for elapsed time and for joining other sources. |
| `cgm` | `glucose_status` (`value`, `high`, `low`, `do_not_show`), `trend_mgdl_per_min`, `algorithm_state`, `sensor_type` |
| `basal` | `seqnum` (now the key), `profile_basal_rate`, `algorithm_rate`, `temp_rate` |
| `bolus` | `seqnum`, `insulin_requested`, `iob_at_completion`, `completion_status`, `extended_units` |
| `requests` | `seqnum`, `carb_ratio_g_per_u`, `isf_mgdl_per_u`, `target_bg_mgdl`, `request_type`, `correction_included`, `declined_correction`, `extended_duration_minutes`, and the additive labels `is_auto`, `has_meal`, `has_correction`, `is_override`, `override_direction` |
| `suspension` | `start_seqnum` (now the key), `pairing_status` |
| `alarms` | `vendor_name`, `ack_source`; category `malfunction` |

`requests.bolus_category` stays as a summary for old callers. New code uses the additive labels, because an override can also be a meal and a correction.

## New tables

| Table | One row per |
| --- | --- |
| `pumping_events` | suspend or resume, unpaired |
| `pump_status` | five-minute pump snapshot: IOB, basal so far today, last basal rate, battery |
| `bg_readings` | glucose entered on the pump, with the ISF, target and IOB in force |
| `pump_clock_changes` | change to the pump's clock |
| `cgm_sessions` | sensor session, with start, end, duration and stop reason |
| `cgm_connection` | five-minute sensor connection attempt that failed or changed state (code 219) |
| `alarm_annunciations` | time the pump sounded or vibrated for an alarm (code 434) |
| `site_changes` | site change, combining the cartridge, tubing and cannula steps |
| `pump_settings` | profile segment: basal, ISF, carb ratio, target |

`cgm_gaps` is rebuilt from stretches with no readings. It gains `kind` (`missing`: never recorded; `late`: arrived by backfill, so the pump could not see it at the time) and `cause`.

`requests.food_insulin` and `requests.correction_insulin` are what the calculator proposed, not what was delivered. Delivered insulin is `bolus.insulin_units`.

`suspension.pairing_status` is `paired`, `open` (no resume yet), `replaced` (stopped again before a resume, so the next row carries on) or `resume_only` (the suspend is not in the data).

## Shared code

| Import | Use |
| --- | --- |
| `core.cgm_quality.clean_cgm(df)` | The one CGM cleaning rule. Values over 400 count as 400 and values under 40 as 40; the logged value stays in `bg_mgdl_raw`. Zeros with no status are excluded. The same reading logged twice counts once, also across pumps. |
| `core.insulin_delivery.basal_segments(...)` | The one delivered-basal calculation. |
| `core.bolus_labels.is_meal(df)` | `carbs_g > 0`. Replaces `FOOD_CARRYING`. |
| `core.alarm_registry` | Names, meanings and parameter decoding for every alarm code. |

## Decision record numbers

Data 0001 to 0099, metrics 0200 to 0299, glucose algorithms 0300 to 0399, AI insights 0400 to 0499, dashboard 0500 to 0599.

## Shared list for the owner

Add anything that needs the owner to `docs/NEEDS_ASHTON.md`, in your thread's section.
