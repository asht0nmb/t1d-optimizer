# 0001: CGM values

Status: proposed
Date: 2026-12-26
Workstream: B (data foundation)

## Decision

The `cgm` table keeps every reading exactly as the pump logged it. Every metric, chart and detector reads it through `core.cgm_quality.clean_cgm`, which is the only cleaning rule.

## Why

The same table was filtered differently by different callers, and zeros reached some averages as real values. The pump logs 0 when the sensor says only "high" or "low". v4 dropped the status field that tells the two apart (`glucoseValueStatusRaw`), so a stored zero could be either. Newer pumps also log numbers outside the range the sensor reports.

## Definition

Applied in this order:

1. Status `high`, or a value over 400, counts as 400. Status `low`, or a value from 1 to 40, counts as 40.
2. Status `do_not_show` is excluded.
3. A zero with no status is excluded, because nothing in the row says which end it stands for.
4. Readings are sorted by true time (`timestamp_utc` when every row has it, otherwise the pump clock). A reading less than 150 seconds after the previous one is a second copy and is dropped, also when it came from another pump, because one person wears one sensor. A live copy is kept over a backfilled one.

The logged value stays in `bg_mgdl_raw`. An empty table returns an empty table. The limits are in the `metrics` block of the config. Record 0200 covers how metrics use the result.

## Known-answer tests

In `tests/core/test_cgm_quality.py`.

| Input | Expected output | Why |
| --- | --- | --- |
| 12, 39, 40, 400, 520 | 40, 40, 40, 400, 400 | clipped, not dropped |
| 0 `high`, 0 `low`, 0 with no status, 100 | 400, 40, 100 | the third zero is unexplained |
| 100 `value`, 110 `do_not_show` | 100 | the pump hid it |
| 90 backfilled, 100 live a minute later | 100 | same reading twice |
| 120 on one pump, 121 on another a minute later | 120 | one sensor, two pumps |
| 16:00, 16:55, 17:01 true time, clock set back an hour before the last | all three | the clock repeated, the readings did not |

## Alternatives considered

Dropping values outside 40 to 400 would remove the most extreme highs and lows and flatter every average. Dropping near copies in the builder, as v4 did, loses data that cannot be recovered without a new fetch.

## Downstream effects

All glucose metrics, charts and detectors. Time high and time low rise slightly once the status field is fetched, because zeros can then be counted.

## Validation

28 stored days agree with the t:connect export (`docs/updates/2026-12-26-tconnect-export-check.md`). Still to do after a new fetch: compare time in range with Dexcom Clarity over 14 days, within one percentage point.
