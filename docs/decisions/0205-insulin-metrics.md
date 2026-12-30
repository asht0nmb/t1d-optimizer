# 0205: Insulin metrics

Status: proposed
Date: 2026-12-26
Workstream: C (metrics)

## Decision

Total daily insulin is delivered bolus units plus basal rate multiplied by time. A basal rate counts for at most 15 minutes, and suspended time counts as zero. Averages use only days whose basal record is at least 95% known.

## Why

The existing daily total held each basal rate until the next record. A few non-zero rates are followed by gaps of an hour or more, some over 6 hours, and those were counted as delivery. It also lost the rate already running at midnight. Neither problem was visible in the output.

## Definition

- Each pump's records are taken in time order. A rate runs until the next record or for `basal_max_hold_minutes`, whichever comes first. Time after that is unknown.
- A record marked suspended runs until the next record, since it adds no insulin.
- Time inside a suspension is removed from delivery. One with no resume time ends at the next command above zero from any pump, because stale open ones are a known data fault. If there is none, it counts for 15 minutes and the time after is unknown, since the record may simply have stopped.
- The calculation itself is `core.insulin_delivery.basal_segments`, shared with the data layer.
- A stopped pump stops counting once another pump delivers.
- A stopped pump that nobody is wearing keeps writing a rate of zero, or falls silent with a stop as its last record. When every pump has logged zero for `pump_idle_hours` (24) or longer with no bolus, it was not being worn, so that time is unknown and its days are not complete. In the stored data the longest stop that looks worn is 11 hours and the next longest is 43.
- A day on which two pumps both deliver for more than 15 minutes is not complete, since nothing says which one was worn.
- A pump writes a command about every 5 minutes, so 12 an hour. An hour of the pump's clock holding more than 18 from one pump (`repeated_hour_commands`) was run twice, because the clock was set back. A day with more repeated time than `insulin_day_min_known_pct` leaves room for (72 minutes) is not complete: it holds more than 24 hours of boluses and carbs. One repeated hour, as at the autumn clock change, is allowed.
- Lengths are measured in true time once every command and suspension has it. Days are split at midnight on the pump's clock, as for boluses.
- Bolus units are what was delivered, on the day the bolus completed.
- A day with a bolus of unknown size is not complete.
- Boluses are known only from the first to the last local day of the bolus log, and carbs only from the first to the last day of the request log. Outside those days they are unknown, never zero, and the day is left out of the averages that need them. A day inside the log with nothing bolused counts as zero. The basal figures still use such a day. The log is what the caller passes in, so pass some days before and after the period.
- Automatic correction units come from boluses whose request is marked `auto`. A day with a dose that has no label is left out of the automatic share.
- Carbs are what was entered in the pump, not what was eaten.

## Known-answer tests

| Input | Expected output |
| --- | --- |
| 1.2 u/h every 5 minutes all day | 28.8 u, 0 unknown minutes |
| 1.2 u/h once, then nothing | 0.3 u, the rest of the day unknown |
| 1.2 u/h all day, suspended 10:00 to 12:00 | 26.4 u |
| 1 u/h, suspended at 12:00 and never resumed, no later records | 15 minutes at zero, then unknown |
| old pump suspended at 10:00, new pump delivers from 11:00 | 60 minutes with no basal |
| two pumps at 1 u/h all day | not complete |
| clock set back 2 hours at 14:00 | 120 repeated minutes, not complete |
| clock set back 1 hour at 14:00 | 60 repeated minutes, complete |
| 1.2 u/h, stopped for 30 hours from 06:00 on day 2, 5 u bolused on days 1 and 4 | days 2 and 3 not complete, 33.8 u a day over days 1 and 4 |
| 1.2 u/h, stopped for 11 hours | complete, 660 minutes with no basal |
| stopped 30 hours, bolus after 15 | complete where the record is, no time dropped |
| two days at 1.2 u/h, logs start on day 2 with 12 u and 80 g | 40.8 u a day, 12 u of boluses, 80 g, 1 meal, each from 1 day |
| 12 u on days 1 and 3, nothing on day 2 | day 2 is 0 u, 8 u of boluses a day |
| 1.2 u/h set at 23:55 the day before | the new day starts at 1.2 u/h |

## Alternatives considered

The pump's own daily basal total is a better check and is not stored yet. The data layer review asks for it.

## Downstream effects

New numbers. `detection/features.py` keeps its own insulin total until the owner decides whether to move it.

## Validation

Compare total daily insulin with the t:connect report for 14 days. Suggested tolerance 2%. Not done yet. The automatic share depends on `bolus_source`, a label the owner has not verified.
