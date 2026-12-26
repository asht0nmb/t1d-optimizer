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
- Time inside a suspension is removed from delivery. One with no resume time ends at the pump's next command above zero, because stale open ones are a known data fault. If there is none, it runs to the end of the window.
- The calculation itself is `core.insulin_delivery.basal_segments`, shared with the data layer.
- Records are split at local midnight.
- Bolus units are what was delivered, on the day the bolus completed.
- Automatic correction units come from boluses whose request is marked `auto`.
- Carbs are what was entered in the pump, not what was eaten.

## Known-answer tests

| Input | Expected output |
| --- | --- |
| 1.2 u/h every 5 minutes all day | 28.8 u, 0 unknown minutes |
| 1.2 u/h once, then nothing | 0.3 u, the rest of the day unknown |
| 1.2 u/h all day, suspended 10:00 to 12:00 | 26.4 u |
| 1.2 u/h set at 23:55 the day before | the new day starts at 1.2 u/h |

## Alternatives considered

The pump's own daily basal total is a better check and is not stored yet. The data layer review asks for it.

## Downstream effects

New numbers. `detection/features.py` keeps its own insulin total until the owner decides whether to move it.

## Validation

Compare total daily insulin with the t:connect report for 14 days. Suggested tolerance 2%. Not done yet. The automatic share depends on `bolus_source`, a label the owner has not verified.
