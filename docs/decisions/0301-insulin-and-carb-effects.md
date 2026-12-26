# 0301: Insulin and carb effects for forecasting

Status: proposed (draft, awaiting the owner's review)
Date: 2026-12-26
Workstream: H (AI layer, offline research)

## Decision

Insulin on board, the insulin effect per step (oref's BGI) and deviation are computed on the grid by convolving doses with the trio-oref exponential curve already ported in `detection/iob.py`, with a 5-hour duration and 65-minute peak. Logged carbs absorb after a 10-minute delay over 180 minutes on a symmetric curve. `unexplained = deviation − carb effect`.

## Why

The row-by-row implementation in `detection/deviation.py` is too slow for four years of history; convolution is exact for a linear dose response and runs in under a second.

## Definition

- Dose per step = bolus + net basal (record 0300). A dose is taken as given 2.5 minutes before its step ends.
- `iob[k]` = sum of earlier doses times the fraction still on board. `insulin_effect[k] = −(iob[k−1] + dose[k] − iob[k]) × ISF[k]`.
- Carbs left after `m` minutes: 1 before the delay, then `1 − 2x²` for `x < 0.5` and `2(1 − x)²` after, with `x` the share of the absorption time elapsed.
- `deviation[k] = bg[k] − bg[k−1] − insulin_effect[k]`, with the previous reading carried at most one step.
- Where basal was unknown for more than 10% of the last insulin duration, or the ISF is unknown, IOB, insulin effect and deviation are NaN, not zero.
- Duration and peak were chosen by matching the pump's reported IOB at each user bolus. 5 h and 65 min gave a mean absolute difference of 0.54 U and correlation 0.96; the 4 h, 75 min pair was within 0.03 U.

## Known-answer tests

| Input | Expected | Test |
| --- | --- | --- |
| One dose, t = 0 and t = duration | Fraction 1 and 0 | `test_a_dose_starts_whole_and_ends_at_nothing` |
| Carbs at 100 min (delay 10, absorption 180) | Half left | `test_carbs_absorb_over_the_configured_time_after_the_delay` |
| 5 U, ISF 20, flat glucose | Total insulin effect −100 mg/dL; deviation positive after the dose | `test_insulin_lowers_the_expected_glucose_and_flat_glucose_reads_as_a_rise` |
| Same case through `detection/deviation.py` | Insulin effect agrees within 0.35 mg/dL per step | `test_matches_the_row_by_row_implementation_in_detection_deviation` |
| A dose after now | No effect on earlier steps | `test_looking_ahead_uses_only_doses_already_given` |

## Alternatives considered

Bilinear curve (oref's legacy option). Fitting a personal curve to glucose (confounded by Control-IQ responding to glucose; see the README).

## Downstream effects

Research only. Redo the duration and peak check against the pump's own five-minute IOB once the re-pull adds it.

## Validation

As above against pump IOB. The long-run mean of `unexplained` is above zero in this data, which the README discusses.
