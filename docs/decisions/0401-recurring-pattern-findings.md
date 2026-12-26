# 0401: When a difference counts as a recurring pattern

Status: proposed
Date: 2026-12-26
Workstream: H (AI layer)

## Decision

A pattern is reported only when it has enough days or meals behind it, is large enough to matter, and is unlikely to be chance after accounting for how many patterns were checked. Everything that couldn't be judged is listed with the reason.

## Why

Checking many hours and meal types against two to four weeks of data will always turn up something. A system that reports each one trains its reader to ignore it.

## Definition

The unit of evidence is a day or a meal, never a single reading. Readings five minutes apart are nearly copies of each other, so counting them would make weak evidence look strong.

Periods are whole local days. The day is split into the blocks in `insights.blocks`. A block on a given day counts only if it has `min_block_coverage` of its expected readings. Glucose values of 0 or outside 40 to 400 are ignored.

| Kind | Compared | Reported when |
| --- | --- | --- |
| `block_high` | per day, share of the block above the high target, minus the share for the rest of that day | median share at least `min_high_share`, and the difference passes the chance test |
| `block_low` | days with a low episode in the block | at least `min_low_days` days and at least `min_low_day_share` of valid days. No chance test |
| `fasting_rise` | per night, mean of 05:00 to 07:00 minus mean of 02:00 to 04:00, on nights with no carbs from 22:00 to 07:00 | median at least `min_fasting_rise`, and passes the chance test |
| `meal_spacing` | minutes to get back in range, meals starting within `close_meal_minutes` of the previous meal against the others | median difference at least `min_recovery_difference`, and passes the chance test |
| `meal_block` | peak rise after meals in one block against meals in the other blocks | median difference at least `min_rise_difference`, and passes the chance test |
| `late_bolus` | peak rise after meals where glucose was already climbing at the bolus, against the others | same as `meal_block` |
| `weekend` | per day time in range, Saturday and Sunday against weekdays | median difference at least `min_weekend_difference`, and passes the chance test |

A low episode is at least 15 minutes below the low target, following the international consensus definition (Danne et al. 2017, Battelino et al. 2019). It ends after 15 minutes at or above it.

Lows skip the chance test on purpose. A repeated low matters even when the sample is small, so the rule leans towards showing it.

Chance test: a sign-flip permutation test for paired day values, and a label-shuffle permutation test for two groups, both on the mean, two-sided, with a fixed seed. Meals are shuffled within the same day where a day has both groups, because meals on one day resemble each other. All p-values from one review go through Benjamini-Hochberg at `false_discovery_rate`.

Strength is a label for the reader: `clear` when the adjusted p-value is at most 0.01 (for lows, at least half of valid days), otherwise `moderate`.

A finding never says why something happened. It carries caveats naming other explanations the data can't rule out.

## Known-answer tests

| Input | Expected output | Why |
| --- | --- | --- |
| 5 paired differences, all +10, all 32 sign patterns | p = 2/32 = 0.0625 | only all-plus and all-minus are as extreme |
| groups [1,2] and [3,4], all 6 splits | p = 2/6 | only the two extreme splits tie |
| p-values 0.01, 0.02, 0.03, 0.5 | adjusted 0.04, 0.04, 0.04, 0.5 | Benjamini-Hochberg by hand |
| 65 for 15 minutes, then 100 | 1 low episode | meets the duration |
| 65 for 10 minutes, then 100 | 0 | too short |

## Alternatives considered

Fixed thresholds with no chance test: simpler, but the false-finding rate would be unknown. Bayesian models: a better fit for small samples, but harder for the owner to check by hand.

## Downstream effects

None on stored tables.

## Validation

On synthetic patients with a pattern planted, count how often it is found. On synthetic patients with none, count how often anything is reported. Thresholds are starting points chosen by judgment, not clinical standards, and need the owner's review on real data.
