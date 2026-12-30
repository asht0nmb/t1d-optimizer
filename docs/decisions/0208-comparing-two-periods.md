# 0208: Comparing two periods

Status: proposed
Date: 2026-12-26
Workstream: E (metric suite)

## Decision

`compare_suites(before, after)` reports how each main metric changed between two separate periods, with a 95% interval and a verdict: `clear`, `possible` or `within_usual_variation`. Days are the unit of evidence, not readings.

## Why

A month has about 8,000 readings, so treating each as separate evidence makes almost any difference look certain. Readings minutes apart are nearly the same number. Without an interval, the dashboard or an LLM would describe ordinary ups and downs as progress or decline.

## Definition

**Days used.** Glucose metrics use days with at least `metrics.day_min_coverage_pct` CGM coverage. Insulin metrics use days whose basal record is complete (0205). Each period needs `metrics.compare_min_days` (7) such days. A metric withheld by either suite stays withheld here, with the same reason. Values can differ slightly from the suite's, which uses every reading.

**Value.** Each metric is computed from daily totals (readings, readings in each band, sum and sum of squares of glucose, insulin units), so a period value weights each reading equally.

**Uncertainty.** Leaving out one day at a time gives each day's influence (jackknife pseudo-values `z`). For `n` days, `r` is the correlation of `z` between neighbouring calendar days, corrected for its known small-sample bias, `r + (1 + 4r)/n`, and held within 0 to 0.8. Then

- `f = (1 + r) / (1 - r)`
- variance `= var(z) / n * f`
- effective degrees of freedom `= max(n / f - 1, 2)`

The two periods are combined as in Welch's t-test. The interval is `change ± t(0.975) * SE`.

**Verdict.** `possible` when p < 0.05 for that metric alone. `clear` when it still holds after Holm's correction across every metric compared, since 20 metrics give about one false alarm by chance. Otherwise `within_usual_variation`, which means "cannot tell", not "the same". The interval shows how large a change could still be hidden.

**Size.** For time in range only, `large_enough_to_matter` says whether the change is at least 5 percentage points, the consensus threshold for one person (Battelino 2023, panel 4). Being clear and being large are separate questions.

**Withheld or refused.** Overlapping periods raise `ValueError`. If neither period varies from day to day, a change of 0 is `within_usual_variation` with no interval and any other change is withheld. Two periods with no very low readings do not prove the risk is exactly equal.

**Cautions** list what could make the periods unlike each other: a CGM coverage gap over 10 points, days with two pumps, and metrics that rest on unverified labels.

A verdict says the numbers differ. It never says why, and it is not advice.

## Known-answer tests

| Input | Expected output | Why |
| --- | --- | --- |
| Daily mean 100, 110 alternating for 8 days, then 130, 140 | change 30 | mean 105 to 135 |
| Same distribution, 2,000 random pairs | interval holds the true change in 93 to 99% | nominal 95% |
| Overlapping windows | `ValueError` | shared days are not independent |
| 6 good days in one period | withheld, reason names 7 | too few days |
| t quantile, 10 degrees of freedom, 97.5% | 2.228 | standard table |

## Alternatives considered

- Testing readings directly: false certainty, as above.
- A plain t-test on daily values: right only if neighbouring days are unrelated. In simulation its 95% interval held the truth 80% of the time when neighbouring days correlated at 0.4. The chosen method held 94 to 95%.
- Block bootstrap: random output, slower, and weak with 14 days.
- Medians and rank tests: do not match the metrics people read.

## Downstream effects

New module `core/metrics/compare.py`, one setting, and `lbgi` and `hbgi` columns in the suite's daily rows. No pipeline change.

Finding recurring patterns among groups of days or meals inside a period belongs to the AI layer (0400 series).

## Validation

Simulation in `tests/core/metrics_suite/test_compare.py`. On stored data, read only: neighbouring periods with nothing planted should rarely be called `clear`.
