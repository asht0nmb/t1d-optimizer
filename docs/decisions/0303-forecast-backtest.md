# 0303: How forecasts are scored

Status: proposed (draft, awaiting the owner's review)
Date: 2026-12-26
Workstream: H (AI layer, offline research)

## Decision

Forecast models are compared by a rolling-origin backtest: each test half-year is predicted by models trained only on rows whose target falls at least one day before it starts. Model and feature choices are made on development half-years (2024H2 to 2025H2); the final half-years (2026) are run once and reported as they come out.

## Definition

- An origin is scored only if it has a reading now, at least 80% of readings in the last three hours, a reading (carried at most three steps) in each of the last seven steps, known insulin and settings, and is not suspect. Every model is scored on the same origins.
- The target is the reading exactly one horizon later; origins without one, or with a suspect one, are not scored.
- Models predict the change from now and are clipped to 40..400.
- Reported: RMSE, MAE, bias, MARD, MAE split by where glucose actually ended (below 70, 70 to 180, above 180).
- Differences between models: paired RMSE difference with a 95% interval from resampling whole local days.
- Lows: average precision for "any reading under 70 in the next 30 or 60 minutes", with unobserved windows unscored.
- Features never use doses or readings after the origin (tests in `tests/forecasting/test_features.py`).

## Known-answer tests

| Input | Expected | Test |
| --- | --- | --- |
| Forecast 110, 180 vs actual 100, 200 | RMSE √250, MAE 15, bias −5 | `test_scores_are_the_plain_definitions` |
| Two identical models | Difference 0 [0, 0] | `test_the_difference_in_error_is_zero_when_two_models_agree` |
| Later reading changed | No earlier feature changes | `test_changing_a_later_reading_changes_no_earlier_feature` |

## Alternatives considered

Random row splits (neighbouring rows leak across). One fixed split (no sense of how stable a gap is).

## Downstream effects

None outside `forecasting/`.

## Validation

Development and final periods agree on model order (README).
