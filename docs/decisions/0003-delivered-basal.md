# 0003: Delivered basal and time without insulin

Status: proposed
Date: 2026-12-26
Workstream: B (data foundation)

## Decision

Basal is totalled in one place, `core.insulin_delivery.basal_segments`. Time without insulin means time suspended. Time when Control-IQ set the rate to zero is counted as delivery at zero and reported apart.

## Why

Three calculations disagreed. `sanity_check.py`, the daily chart and the insulin chart multiplied each row by five minutes. The hosted page and the clustering features ran the last rate of a day on to midnight. None of them subtracted suspensions or noticed when the pump was off, so a dead battery looked like steady delivery.

## Definition

A commanded rate counts until the next record, for at most 15 minutes. After that the state is `unknown`, with no units. A suspension overrides the commanded rate. A zero rate marked `suspended` holds until the next command. A suspension that was never closed ends at the first later command above zero.

Every minute is therefore in one of three states: `delivering`, `suspended` or `unknown`. Record 0205 covers daily totals built on this.

## Known-answer tests

In `tests/core/test_insulin_delivery.py`.

| Input | Expected output | Why |
| --- | --- | --- |
| 1.2 U/h at 10:00, nothing after, until 12:00 | 0.3 U and 105 minutes unknown | held for 15 minutes |
| 1.2 U/h from 10:00 to 12:00, suspended 10:30 to 11:00 | 1.8 U and 30 minutes suspended | 90 minutes at 1.2 |
| Zero from Control-IQ at 10:00 and 11:00 | 30 minutes at zero, none suspended | the algorithm chose it |

## Alternatives considered

Treating Control-IQ zero rates as time without insulin was rejected. In the stored data they add up to about twice the suspended time, and they mean the pump was working. They are still available as `rate_source = algorithm` with a rate of 0.

## Downstream effects

`check`, `viz`, the local dashboard, the review dashboard, the metric suite, the AI insights, `daily_features` and the hosted insulin page. The hosted page follows the 15-minute rule in SQL and does not read the suspension table.

## Validation

On one raw day the total was within half a percent of the pump's own running counter over the same span. `main.py audit` repeats that comparison for every day once the counter is stored, with a 5% limit.
