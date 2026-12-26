# 0004: Bolus labels

Status: proposed
Date: 2026-12-26
Workstream: B (data foundation)

## Decision

A bolus carries separate yes or no labels: `is_auto`, `has_meal`, `has_correction` and `is_override`, with `override_direction` and `override_delta`. A meal is any bolus with carbs entered.

## Why

`bolus_category` allowed one value. Changing the dose therefore hid whether it was a meal or a correction. Code that wanted meals counted every `override_up`, and most of those had no carbs.

## Definition

`has_meal`: `carbs_g > 0`. `has_correction`: the calculator proposed a non-zero correction. `is_auto`: Control-IQ sized it. `is_override`: the user changed the dose.

`override_delta` is `total_requested - (food_insulin + correction_insulin)`. It is empty when the bolus was not an override or a part is missing. Differences up to 0.01 U are `none`, because the pump stores sizes as 32-bit numbers.

`dose_breakdown` splits a request into food, correction and override shares that add up to 1. `food_insulin` and `correction_insulin` are what the calculator proposed. Delivered insulin is `bolus.insulin_units`. An extended bolus is one row, with the later part in `extended_units`.

v5 also stores the carb ratio, correction factor and target in force at each request.

## Known-answer tests

In `tests/core/test_bolus_labels.py`.

| Input | Expected output | Why |
| --- | --- | --- |
| Override, 40 g, food 4, correction 1, requested 6 | meal, correction and override up by 1.0 | all at once |
| Override, 0 g, requested 2 | not a meal, override up | no carbs |
| Override, food missing | override, no direction | cannot be worked out |
| Requested 10, food 4, correction 1 | shares 0.4, 0.1, 0.5 | add up to 1 |

## Alternatives considered

More category values would need one for every combination and still break each time a new one appeared.

## Downstream effects

Meal counts and carb totals in the digest, features, calibration, insights and dashboard. `bolus_category` stays for old readers.

## Validation

Relabelled on the stored history without losing a row. No extended bolus exists in the data checked, so that path is tested only on made-up events.
