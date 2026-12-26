# 0008: CGM gaps

Status: proposed
Date: 2026-12-26
Workstream: B (data foundation)

## Decision

A gap is a stretch of 15 minutes or more between readings, found from the readings themselves.

## Why

v4 built `cgm_gaps` from the signal-loss alert. 98% of the readings inside those gaps had arrived later by backfill, so most were not missing at all. 296 of the 308 stretches of 30 minutes or more with nothing recorded had no row.

## Definition

`missing`: no reading was ever recorded. `late`: the pump had nothing at the time and the readings came by backfill, so Control-IQ could not act on them. One stretch can have both.

`cause` is the most specific event from 5 minutes before the gap to its end: a sensor or transmitter fault, a sensor or pump restart, a session change, then plain signal loss. `unknown` means nothing was logged, which is usual for a gap of 15 to 20 minutes because the alert needs 20. A gap of a day or more in which the pump wrote under half its usual basal rows gets `pump_not_in_use`.

A gap still open at the pump's latest event is `ongoing`. Limits are in the `cgm_gaps` block of the config.

## Known-answer tests

In `tests/test_derive.py`.

| Input | Expected output | Why |
| --- | --- | --- |
| Readings at 0, 5, 40 | one `missing` gap, 35 minutes, 6 readings |  |
| Readings at 0 and 40, seven backfilled between | one `late` gap, 40 minutes, 7 readings | recorded, but late |
| Readings at 0 and 10 | none | under 15 minutes |
| Two days without readings, basal rows for 10 minutes | `pump_not_in_use` | not worn |

## Alternatives considered

A 30-minute limit would hide short losses that still blind Control-IQ. The number is one line in the config.

## Downstream effects

`cgm_gaps` grows from about 2,200 rows to 7,300 on the stored history, mostly short `late` ones. Shading on charts changes to match.

## Validation

Compare `missing` gaps on three days with the breaks t:connect draws.
