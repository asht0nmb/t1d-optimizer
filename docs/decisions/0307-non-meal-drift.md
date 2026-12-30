# 0307: Day-level drift outside meals

Status: proposed (draft, awaiting the owner's review)
Date: 2026-12-26
Workstream: H (AI layer, offline research)

## Decision

`forecasting/drift.py` reports, per local day, the median deviation (record 0301) over steps with no carbs logged in the last 3 hours and under 1 g still being absorbed, in mg/dL per hour. Positive deviations while glucose is under 80 count as 0. Days with under 8 hours of such steps are left out. It is paired with a persistence check: the correlation of each day's value with the next day's and the next week's.

## Why

The idea is oref's autosens. The clamping and the conversion into a sensitivity ratio are left out, because they exist to change dosing and this system never doses. The persistence check says whether a day's number carries any signal before anything is built on it.

## Proposed checks (2026-12-29, not yet in code)

- Report the correlation of each day's drift with that day's total insulin. If the modelled insulin effect is too large, drift rises with insulin given, and then it measures dosing as much as sensitivity. On stored data it does, so a per-unit-of-insulin variant should be reported alongside it.
- As a check on validity, report drift by day of set wear, a known cause of change.

## Known-answer tests

| Input | Expected | Test |
| --- | --- | --- |
| Deviation 0.5 per step all day | 6 mg/dL per hour | `test_drift_is_the_median_non_meal_deviation_per_hour` |
| Carbs at step 100, high deviation after | Excluded, still 6 | `test_steps_near_logged_carbs_are_left_out_of_drift` |
| Glucose 70, deviation +3 | 0 | `test_a_rise_out_of_a_low_counts_as_zero` |
| Repeating signal vs noise | Persistence above 0.9 vs near 0 | `test_persistence_is_one_for_a_repeating_signal_and_low_for_noise` |

## Downstream effects

None. On stored data the day-level value barely predicts the next day, so it should not be shown as a daily figure yet (see the private findings file).
