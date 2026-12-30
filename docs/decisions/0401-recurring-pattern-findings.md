# 0401: When a difference counts as a recurring pattern

Status: proposed
Date: 2026-12-26
Workstream: H (AI layer)

## Decision

A pattern is reported only when it has enough days behind it, is large enough to matter, points the same way in both halves of the period, and is unlikely to be chance after accounting for how many patterns were checked. Repeated lows are the exception and are reported on a count alone. Everything checked and not reported is listed with the reason.

## Why

Checking many hours and meal types against four weeks of data will always turn up something. A system that reports each one trains its reader to ignore it.

## Definition

Thresholds named below are in `insights` in `config/user_config.yaml`.

**Data used.** Readings are cleaned as in record 0200. Time of day comes from the pump's own clock, the one the user reads and the pump's profile follows. Lows come from record 0203 and meals from record 0206. The day is split into the blocks in `insights.blocks`, and a block counts on a given day only with `min_block_coverage` of its readings. If the period has under `min_active_share` of its readings, no patterns are looked for.

**Unit of evidence.** A day, or a meal compared with other meals on the same day. Readings five minutes apart are nearly copies of each other, so counting them would make weak evidence look strong.

| Kind | Compared | Size needed |
| --- | --- | --- |
| `block_high` | per day, share of the block above 180 mg/dL against the rest of that day | median share at least `min_high_share` |
| `fasting_rise` | per night, mean of 05:00 to 07:00 minus mean of 02:00 to 04:00. Nights with carbs entered from 22:00 to 07:00, or with a low, are left out | median at least `min_fasting_rise` |
| `meal_spacing` | minutes to get back in range, for meals that went above range, starting within `close_meal_minutes` of the previous meal against the others | medians differ by `min_recovery_difference` |
| `meal_block` | peak rise after meals in one block against other meals | medians differ by `min_rise_difference` |
| `late_bolus` | peak rise after meals where glucose had climbed `late_bolus_rise` or more in the 30 minutes before the bolus, against meals where it was within that amount of steady | medians differ by `min_rise_difference` |
| `weekend` | per day time in range, Saturday and Sunday against weekdays | medians differ by `min_weekend_difference` |
| `block_low` | days with at least 15 minutes of a low inside the block | at least `min_low_days` days and `min_low_day_share` of days |

**Meals.** A meal is left out if another starts within its window, if readings are missing, if fewer than `min_meal_carbs` grams were entered, or if insulin was off for `max_insulin_off_minutes` or more (Control-IQ's own low-glucose suspends don't count). Only days with both kinds of meal are used, and at least `min_group` such days are needed. The numbers shown come from the same meals that were tested.

**Direction.** For every kind except lows and weekends, the mean and median differences must point the same way, and the mean must point that way in each half of the period. For weekends the mean and median must agree. A result where the shown numbers contradict the test is not reported.

**Chance.** Day values use a sign-flip permutation test in which each run of `day_block` neighbouring days flips together, because one bad stretch is one piece of evidence. Meals are shuffled within their day. Weekends use a two-group shuffle. All p-values in one review go through Benjamini-Hochberg at `false_discovery_rate`.

**Lows.** They skip the chance test on purpose. A repeated low matters even in a small sample. A low that was seen counts even on a day with too few readings to judge, and any lows below the reporting bar are still listed with their count and lowest value. If more than half of the blocks qualify, they become one finding, `any_low`, because lows at all hours are not a time-of-day pattern.

**Small but consistent.** A difference that holds its direction, has an adjusted p-value of at most `clear_p`, and is at least `small_size_share` of the size needed is listed among the unreported patterns with its numbers. It is not a finding. In testing, most small planted patterns were missed for their size and not for weak evidence.

**Strength.** `clear` when the adjusted p-value is at most `clear_p`, or for lows when they occur on at least `clear_low_day_share` of days. Otherwise `moderate`.

A finding never says why something happened. It carries caveats naming other explanations the data can't rule out.

## Known-answer tests

| Input | Expected output | Why |
| --- | --- | --- |
| 5 paired differences, all +10, all 32 sign patterns | p = 2/32 = 0.0625 | only all-plus and all-minus are as extreme |
| groups [1,2] and [3,4], all 6 splits | p = 2/6 | only the two extreme splits tie |
| p-values 0.01, 0.02, 0.03, 0.5 | adjusted 0.04, 0.04, 0.04, 0.5 | Benjamini-Hochberg by hand |
| 65 for 15 minutes, then 100 | 1 low | meets the duration |
| 65 for 10 minutes, then 100 | 0 | too short |

## Alternatives considered

Fixed thresholds with no chance test. Simpler, but the false-finding rate would be unknown.

Treating days as independent. A separate review found that when bad days came in runs, 39 of 200 patients with no real pattern got a finding. Shuffling 3-day runs together and requiring both halves to agree brought that to 8 of 200.

Bayesian models. A better fit for small samples, but harder to check by hand.

## Downstream effects

None on stored tables.

## Validation

`insights-eval` plants patterns of known size in made-up patients and counts how often each is found, and counts findings in patients with nothing planted. Results are in `docs/operating_docs/INSIGHTS.md`.

Thresholds are starting points chosen by judgment, not clinical standards, and need the owner's review. Not being reported does not show a pattern is absent.
