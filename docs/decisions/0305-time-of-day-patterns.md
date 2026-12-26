# 0305: Time-of-day patterns with a false-discovery rate

Status: proposed (draft, awaiting the owner's review)
Date: 2026-12-26
Workstream: H (AI layer, offline research)

## Decision

Over a 28-day window, each 3-hour local block's mean of a metric (mean glucose, time below 70, time above 180, or excess unexplained change) is tested against the overall mean by shuffling block labels within each day 1,000 times. Blocks are reported only if they survive Benjamini-Hochberg at q = 0.05, and only with at least 14 days of data. A block-day counts only with at least 60% of its readings.

## Why

"Mornings are high" from the worst of eight blocks is a finding every month even with no pattern. The test controls that, so the AI layer only hears about patterns that are more than noise.

## Known-answer tests

| Input | Expected | Test |
| --- | --- | --- |
| No real difference, noise SD 30 | Nothing significant | `test_a_block_with_no_real_difference_is_not_reported` |
| Midnight block 230, others 150 | Midnight block first and significant | `test_a_real_overnight_difference_is_reported` |
| p = 0.001, 0.2, 0.01, 0.9 at q 0.05 | First and third kept | `test_the_false_discovery_rule_keeps_the_run_of_smallest_p_values` |
| Midnight 230, others 150 | `rest` for midnight 150 | `test_the_rest_of_the_day_is_the_mean_of_the_other_blocks` |

## Alternatives considered

t-tests per block (days are not independent of the block structure); no correction (eight chances a window).

## Downstream effects

None yet.

## Validation

Shuffle test checked on synthetic data above. On real windows some months show nothing significant, as they should.
