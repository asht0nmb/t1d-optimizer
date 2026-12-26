# 0302: Correction factor and carb ratio recovered from bolus calculations

Status: proposed (draft, awaiting the owner's review)
Date: 2026-12-26
Workstream: B (data foundation) and H

## Decision

`core/pump_settings.py` solves the pump's bolus calculator backwards for each user bolus: `ISF = (bg − target) / (correction + IOB)` and `carb ratio = carbs / food insulin`. Forecasting uses the median of the last five recovered values, carried forward.

## Why

The correction factor and carb ratio were not ingested. The data foundation thread will add them from the re-pull; until then this gives them for every past bolus, and afterwards it is a check on the re-pulled fields.

## Definition

- Automatic boluses are skipped: their `bg_mgdl` is not the current reading.
- ISF is solved only when the correction is at least 0.3 U and glucose is at least 30 mg/dL above the target and not above 400. Smaller corrections round to the pump's 0.01 U step.
- Carb ratio is solved only when carbs > 0 and food insulin is at least 1 U.
- The target comes from config (`forecasting.correction_target_mgdl`). A changed target would show up as recovered ISF values that stop landing on whole numbers.

## Known-answer tests

| Input | Expected | Test |
| --- | --- | --- |
| BG 210, target 110, correction 2, IOB 0, carbs 42, food 10 | ISF 50, ratio 4.2 | `test_solves_both_settings_from_one_bolus` |
| Correction 1.5, IOB 0.5 | ISF 50 | `test_adds_back_insulin_on_board` |
| Automatic bolus | Nothing | `test_skips_automatic_boluses_and_unsolvable_rows` |
| BG 120, correction 0.4 | No ISF, ratio still 4.2 | `test_a_bolus_near_target_cannot_pin_the_correction_factor` |

## Alternatives considered

Fitting ISF to glucose responses (biased by the closed loop). A single configured value (wrong across the years of history).

## Downstream effects

New core function, no schema change.

## Validation

On stored data the recovered ISF lands on a few whole numbers in almost every month, consistent with a calculator using programmed values. Compare against the re-pulled `ISF` field when it exists.
