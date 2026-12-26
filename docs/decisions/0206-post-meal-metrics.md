# 0206: Post-meal response

Status: proposed
Date: 2026-12-26
Workstream: C (metrics)

## Decision

A meal is a bolus request with carbs above 0. Requests within 30 minutes of the first are one meal. The response is read from the following 3 hours of CGM.

## Why

`FOOD_CARRYING` treats every `override_up` bolus as food. In the stored data only 22 of 1,341 of those have any food insulin, so using that label would count about 1,300 non-meals.

## Definition

- `bg_start`: last reading at or before the meal, at most 15 minutes old.
- `peak_bg`, `minutes_to_peak`: highest reading in the 3 hours after, first one if tied.
- `peak_rise`: peak minus start. Can be negative.
- `minutes_to_range`: from the meal to the first reading at or below the high target after the peak. 0 when the peak never passed the target. Empty when it did not return, with `returned_to_range` false.
- `next_meal_in_window`: another meal began within the 3 hours, so the response is mixed.
- `coverage_ok`: at least 70% of the window has CGM and `bg_start` exists.
- Summary medians use meals with good coverage and no other meal in the window, and need at least 5.

Meals eaten without entering carbs are invisible here.

## Known-answer tests

| Input | Expected output |
| --- | --- |
| start 100, peak 220 at 60 min, 180 at 100 min | rise 120, peak at 60, back in range at 100 |
| requests at 12:00 (40 g) and 12:20 (10 g) | one meal, 50 g |
| override with 0 g | not a meal |

## Alternatives considered

Cutting the window at the next meal gives windows of different lengths that cannot be compared.

## Downstream effects

New table, used by the insights layer. Depends on entered carbs, not on `bolus_category`.

## Validation

Read ten meals by eye against the day view. Not done yet.
