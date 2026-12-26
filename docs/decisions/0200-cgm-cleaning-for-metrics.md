# 0200: CGM cleaning before metrics

Status: proposed
Date: 2026-12-26
Workstream: C (metrics)

## Decision

Before any glucose metric is computed, readings of 0 or less are removed, readings outside 40 to 400 mg/dL are counted as 40 or 400, and readings closer than 150 seconds to the one before are reduced to one, preferring a live reading over a backfilled one. Stored data is never changed.

## Why

The October 2026 review found that zeros reached the metrics. A check of the stored data (row counts only) on 2026-12-26 showed three separate things:

- Zeros exist only on the three oldest pumps, 1,217 rows, usually in runs. They are "no reading" markers.
- Values above 400 (about 1,550) and from 1 to 39 (about 770) exist only on newer pumps. More than 90% of them sit within 25 mg/dL (highs) or 15 mg/dL (lows) of a reading less than 7 minutes earlier, so they behave like real glucose.
- About 2,000 rows arrive less than a minute after another row, mostly a live reading next to a backfilled one.

Dropping everything outside 40 to 400, which the decision template uses as its example, would delete the most severe highs and lows and make time in range look better than it was.

## Definition

1. Remove rows whose glucose is missing or `<= 0`.
2. Clip the rest to `[sensor_low, sensor_high]`, 40 and 400. Dexcom reports anything beyond these as LOW or HIGH, so this puts old and new pumps on one scale. Clipping cannot move a reading into another time-in-range band.
3. Sort by time. Walk forward and drop a reading less than `duplicate_window_seconds` after the last kept one. If the kept one was backfilled and the new one is live, the live one replaces it.

Metrics that compare readings a fixed time apart also need an even 5-minute grid. Grid values are linear interpolation between neighbouring readings when those are at most 15 minutes apart (2.5 minutes of clock jitter allowed). Longer gaps stay empty.

The pump's clock is set by hand, so it can jump. Once every reading in a window has `timestamp_utc`, that true time is used for duplicates, gaps, episodes and every metric based on elapsed time. The day and the time of day always come from `timestamp`, the clock shown on the pump. If any reading lacks `timestamp_utc`, `timestamp` is used for both. Meals use true time only when requests and CGM both have it.

Copies are dropped whichever pump logged them, since one person wears one sensor. When a reading carries a `glucose_status`, `high` counts as 400, `low` as 40 and `do_not_show` is dropped.

Every removal and clip is counted and returned as data quality.

## Known-answer tests

| Input | Expected output | Why |
| --- | --- | --- |
| 0, 100, 200 | mean 150, 2 readings | 0 is not a glucose value |
| 30, 100, 500 | 40, 100, 400 | clipped, still very low and very high |
| backfilled 90 at 12:00:00, live 100 at 12:00:30 | one reading, 100 | live wins |
| 100 at 12:00, 130 at 12:15 | grid 100, 110, 120, 130 | 15-minute gap is filled |
| 100 at 12:00, 160 at 12:30 | grid 100, empty x5, 160 | 30-minute gap is not |
| steady climb of 6 mg/dL per hour, pump clock set back 1 hour at 13:00 | no duplicates dropped, MAG 6.0 | the repeated hour is real data |
| 60 mg/dL for an hour, pump clock showing 02:00 while home time is 10:00 | one night low | time of day is the wearer's |

## Alternatives considered

Dropping values outside 40 to 400 biases results toward looking better. Keeping raw extremes would let the pump model change the mean and SD.

## Downstream effects

All glucose metrics. No `PIPELINE_VERSION` bump, because stored tables do not change. Two readings hours apart that were stored under the wrong time zone cannot be detected here; that repair belongs to the data layer.

## Validation

Compare mean, SD and time in range with Dexcom Clarity for the same 14 days. Suggested tolerance: 1 mg/dL and 1 percentage point. Not done yet.
