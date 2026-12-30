# 0304: Unexplained-rise episodes

Status: proposed (draft, awaiting the owner's review)
Date: 2026-12-26
Workstream: H (AI layer, offline research)

## Decision

An episode opens when the unexplained change (record 0301), minus its trailing 24-hour median, summed over the last 45 minutes, reaches 45 mg/dL. Crossings within 90 minutes join one episode. Each episode records the logged carbs from three hours before its start to one hour after its end, and is marked `logged` if there are any.

## Why

Retrospective prior art for the paused live meal-rise detector, and a candidate input for the AI layer ("rises without logged carbs"). Recorded as observations: an unlogged meal, a failing site, illness and stress look alike.

## Definition

Thresholds are in `patterns` in `config/user_config.yaml`. Suspect steps never open an episode. The trailing median needs 12 hours of values.

## Proposed checks (2026-12-29, not yet in code)

- Threshold sensitivity: the episode rate and the no-carb share at 30, 45 and 60 mg/dL.
- Recall: hide the carbs of isolated logged meals and count how many open an episode within 90 minutes.
- Noise: episodes starting on quiet nights (no carbs in 4 hours, no bolus in 3).
- Site failure: site changes in the 12 hours after an episode, compared with logged-meal episodes.
- All of these inherit the question of whether the correction factor overstates insulin's effect while glucose is high. Only owner labels can separate that from unlogged food.

## Known-answer tests

| Input | Expected | Test |
| --- | --- | --- |
| 8 mg/dL per step for 9 steps, else 0 | One episode, rise 72, not logged | `test_a_sustained_unexplained_rise_opens_one_episode` |
| 4 mg/dL per step for 9 steps | No episode | `test_a_rise_below_the_threshold_opens_nothing` |
| 50 g carbs 25 minutes before | Logged, 50 g | `test_carbs_logged_before_the_rise_mark_the_episode_as_logged` |
| Constant 6 mg/dL per step | No episode | `test_a_steady_upward_drift_is_not_an_episode` |

## Alternatives considered

Raw glucose slope (the paused live detector's approach; fires on every logged meal too). Deviation without removing carbs (fires on every logged meal). Comparing with zero (the long-run mean is above zero, so the threshold drifts).

## Downstream effects

None yet. No table.

## Validation

Not validated against ground truth: there is no record of unlogged meals. The owner could label a sample of episodes; precision on that sample is the number that matters.
