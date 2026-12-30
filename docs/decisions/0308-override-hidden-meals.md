# 0308: Likely meals behind zero-carb override boluses

Status: proposed (draft, awaiting the owner's review)
Date: 2026-12-26
Workstream: H (AI layer, offline research)

## Decision

`forecasting/override_meals.py` flags a zero-carb override bolus when the glucose that follows implies at least 15 g of carbs the model was not told about. The flag means glucose fell less than the dose predicts. A flagged bolus is called food-like only if glucose also rose at least `override_rise_mgdl` (20) above its starting value within `override_rise_minutes` (90).

For each bolus, the deviation (observed change minus the modelled insulin effect, record 0301) is measured against its trailing 24-hour median, as in record 0304, and summed over the 180 minutes after the 5-minute step that holds the bolus. The sum divided by the carb sensitivity at the bolus (correction factor over carb ratio, record 0302) gives implied grams.

A bolus is only scored when it is isolated and clean:

- No carbs were logged from 180 minutes before it to the end of its window, other than its own.
- The window has no suspect step (record 0300).
- At most 6 of its steps lack a deviation value.

The same score is computed for two groups whose answer is known from the log. The meal reference is user boluses with at least 15 g of carbs. The correction control is zero-carb user boluses entered at 180 mg/dL or above. The flag rate in each group gives how often the rule fires on real meals and on non-meals. `hidden_meal_share` solves `override rate = p × meal rate + (1 − p) × correction rate` for `p`, with a bootstrap interval. With the flag rates, `p` is an upper bound on the share of overrides that carried food. With the food-like rates, it is closer to a lower bound. Both are reported. Every threshold is in the `patterns` block of `config/user_config.yaml`.

## Why

The data foundation work found many override boluses with no carbs entered and left their meaning to this workstream. Calling them all meals or all corrections would bias every carb-based number downstream. The glucose that follows is the only evidence in the data, and the two known groups calibrate it without labels from the owner.

The owner's review (2026-12-29) pointed out that a zero-carb override given while high is often a deliberate larger correction, made because insulin is expected to act less: resistance while high, ketones, illness or a failing site. That leaves the same excess as unlogged food. The correction control cannot rule it out, because overrides are chosen for exactly those situations and plain corrections are not. The first version of this record read a higher flag rate after high starts as food. That reading is withdrawn. On stored data, flagged high overrides nearly always still fell, rarely rose, and fell about as much as plain corrections despite carrying more modelled insulin. So the rise test was added: food usually makes glucose climb, while insulin acting less only slows the fall. With it, the food-like rate for overrides does not depend on starting glucose.

Rules that were rejected:

- A fixed share for all overrides. It gives no per-event flag.
- Using the unexplained change, which subtracts logged carbs. Requiring isolation makes this the same as the deviation for scored boluses, and the deviation is simpler to explain.
- Scoring boluses with carbs logged nearby. A meal logged in a separate entry would be counted twice.

## Known-answer tests

| Input | Expected | Test |
| --- | --- | --- |
| Override, user meal, user high correction, user low no-carb, auto | Groups `zero_carb_override`, `meal`, `correction`, `other`, `other` | `test_groups_follow_source_carbs_and_glucose` |
| +2 mg/dL per step for 36 steps, sensitivity 5 mg/dL per g | 72 mg/dL, 14.4 g | `test_steady_extra_rise_after_the_bolus_converts_to_grams` |
| Glucose follows the model | 0 g | `test_a_fall_that_matches_the_model_implies_no_carbs` |
| 40 g logged 2 h before | Not isolated, not scored | `test_carbs_logged_two_hours_before_make_the_bolus_unusable` |
| Meal bolus with its own 40 g | Scored | `test_a_meal_bolus_is_isolated_despite_its_own_carbs` |
| Suspect step 1 h after | Not scored | `test_a_suspect_step_in_the_window_makes_the_bolus_unusable` |
| 7 steps missing | Not scored | `test_too_many_missing_deviation_steps_make_the_bolus_unusable` |
| Override 0.3, meal 0.7, correction 0.1 | Share 1/3; clipped to 0 and 1; NaN when the reference rates are equal | `test_hidden_meal_share_solves_the_two_group_mixture` |

## Limits

- Only about one in six overrides is isolated and clean enough to score. The share is an estimate for those, not for overrides given near logged meals.
- The correction control may itself hold some unlogged food. That would raise its flag rate and make the share an underestimate.
- A failing site, illness, ketones or resistance while high also leave glucose higher than expected. The flag alone cannot rule them out, and the rise test only partly does: a failing site can also make glucose rise.
- The rise test misses meals that start high. Logged meals at high starting glucose show the rise less often than meals that start in range, so the food-like share undercounts there.
- The insulin model's own fit is a candidate cause. If Control-IQ cuts basal after a large override in a way the model misses, the shortfall looks like excess. This has not been checked.
- The insulin model under-reads logged meals: the implied grams for meal boluses are well under the logged grams. The threshold is calibrated against the groups for that reason, and implied grams are not an estimate of how much was eaten.

## Downstream effects

None yet. Once reviewed, the flag could mark overrides in carb-based metrics and in the unexplained-rise episodes (record 0304). It is an observation about past data and is never used to judge a dose. The estimated share and the group rates are in the private findings file.
