# 0300: The 5-minute grid used for forecasting and patterns

Status: proposed (draft, awaiting the owner's review; code on branch follows it)
Date: 2026-12-26
Workstream: H (AI layer, offline research)

## Decision

All forecasting and pattern code reads one causal 5-minute grid built by `forecasting/grid.py`: the step ending at time `t` holds only records stamped in `(t − 5 min, t]`, from the pump with the most CGM rows that UTC day, and steps on known-bad days are marked `suspect` and never scored.

## Why

Interpolating CGM onto a grid uses the next reading, which leaks the future into forecast features. Spare pumps log stray basal rows while another is worn. Retired pumps have duplicated, clock-shifted rows on their final days (owner's data review, 2026-12-26).

## Definition

- CGM: the shared cleaning rule (record 0200, `core.cgm_quality.clean_cgm`) with `valid_bg_min`..`valid_bg_max` (40..400) as the sensor limits. Readings above 400 count as 400 and below 40 as 40, a zero whose status is high or low counts as 400 or 40, and bare zeros and do-not-show readings are dropped. Until 2026-12-26 this grid dropped everything outside 40..400 instead, which left out the highest readings, so results before that date lean low at the top of the range. The last valid reading in a step is kept. No interpolation.
- Bolus units and carbs entered are summed per step. Zero-carb override boluses are also summed separately as `override_u`.
- Basal: the commanded rate is held for up to `basal_hold_minutes` (60) after its last record, then unknown. Units per step are rate / 12. Net basal is the rate minus its trailing `basal_baseline_days` (7) median.
- Suspect: the last `retired_pump_tail_days` (3) of each pump that is not the latest; days with more than `dense_basal_rows_per_day` (100) basal rows under 200 s apart; days with more than `dense_cgm_rows_per_day` (10) live CGM readings under 200 s apart.
- Activity mode (sleeping, exercising) is carried forward from the last mode change.

## Known-answer tests

| Input | Expected | Test |
| --- | --- | --- |
| Reading at 00:05 | In the step ending 00:05 | `test_reading_lands_in_the_step_that_contains_it` |
| 3 U bolus at 00:12 | 3 U in the step ending 00:15, nowhere else | `test_a_dose_lands_in_the_step_that_contains_it_and_is_counted_once` |
| 1.2 U/hr | 0.1 U per step; unknown after the hold | `test_basal_rate_becomes_units_per_step_and_stops_after_the_hold` |
| Reading of 0 | Dropped, not 40 | `test_readings_outside_the_plausible_range_are_dropped_not_clipped` |
| 9 U on a spare pump | Not counted | `test_only_the_days_active_pump_contributes_insulin` |
| Every reading repeated 30 s later | Day marked suspect | `test_a_clock_set_backwards_marks_the_day_suspect` |

## Alternatives considered

Linear interpolation (leaks the future). Dropping only exact duplicates (misses clock-shifted copies). Summing all pumps (double-counts insulin on swap days).

## Downstream effects

Research code only. No table or `PIPELINE_VERSION` change. Once the integration branch's `timestamp_utc` lands, the grid should be built on it.

## Validation

Insulin-on-board from this grid tracks the pump's own reported IOB (record 0301).
