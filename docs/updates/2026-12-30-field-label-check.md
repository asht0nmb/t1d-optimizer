# Field label check, 2026-12-30

The owner asked whether mislabeled data beyond their own notes had been looked for. It had been in places, but no pass had covered every column, and `core/field_labels.py` called a label `verified` unless someone said otherwise. This change covers every stored column, every key inside `events.details` and the parameters of every alarm code. Each was compared with one full day of raw pump log, with several years of stored rows, or with both. Where neither could test a label, it now says so.

## Labels that were wrong

| Field | Said | Is |
| --- | --- | --- |
| `alarms.param2` on alerts 0 and 17 and alarm 8 | units left in the cartridge | tenths of a unit. The alerts fire just under 20 and 5 units, and the alarm under 1 |
| `site_changes.cartridge_units`, `insulin_volume` | insulin loaded | the pump's first estimate, in steps of 40, 60, 120, 180 and 240, where 240 means 240 or more |
| `cgm.trend_mgdl_per_min` on backfilled rows | 0, which reads as flat | not sent by the pump. Now empty |
| `bolus.timestamp` | pump clock time | when the bolus finished. `requests.timestamp` is when it was asked for |
| `timestamp_utc` | true time | the pump's time converted to UTC. The pump's clock runs slow, so this can be several minutes early |
| `alarms.param1` on alarm 23 | cause of the stop | the alarm it came with, which is often only the reminder that delivery is still off |
| sensor alerts 12 and 22 | session ends in 24 or 2 hours | the rated 10 days end then, and readings go on for a 12-hour grace period |
| `exercise_time` in `events.details` | no label | the timer setting, copied onto every mode change |
| `requests.bg_mgdl` on automatic boluses | a value from Control-IQ | not known. It matches neither current glucose nor glucose 30 minutes later |

`bolus.iob_at_completion` includes the bolus itself, and the label now says so. `pump_status.battery_percent`, `requests.correction_included` and sensor alerts 31 and 32 moved to verified.

## Labels that lost their verified status

`cgm.glucose_status`, `bolus.completion_status`, `alarms.ack_source`, `bg_readings.source` and all of `pump_settings` rest on the vendor's names only. They stay `under_review` until a full download has rows that can test them.

## What changed in the code

- `core/field_checks.py` records what each label was compared with. A test fails when a `verified` label has no entry.
- `DETAIL_FIELDS` labels every key in `events.details`, and a test fails when a builder adds one without a label.
- `decode_params` divides the cartridge reading by ten.
- Three things the builders dropped are kept in `events.details`: the exercise choice, the eating-soon timer flag, and the sensor's own clock when a session starts or ends (`sensor_clock_s`).

## Not verified

The log day had no extended bolus, temporary rate, cartridge change, calibration or G7 session start. G6 trend scale, scanner states, announcement patterns, G7 stop codes and everything in `pump_settings` are untested for the same reason.
