# 0306: Glucose by day of infusion-set wear

Status: proposed (draft, awaiting the owner's review)
Date: 2026-12-26
Workstream: H (AI layer, offline research)

## Decision

`forecasting/site_age.py` splits history into sets, from one site-change event to the next, keeps sets lasting 2 to 7 days, drops each set's last 12 hours, and computes for each whole day of wear the mean of its 6-hour time-of-day block means. Each set's days are compared with its own day 0; the mean change and a 95% interval come from resampling sets.

## Why

Infusion-set wear is a known cause of rising glucose, and the owner's notes treat site failure as a key event. Comparing within each set removes differences between sets, balancing blocks removes time-of-day mix, and dropping the last hours removes the failing-set selection effect (a set is often changed because it has stopped working).

## Definition

- Events: `site_change` with subtype `cannula` (primary) or `tubing` (check). Forced refills after a battery shutdown are not yet excluded; the integration branch's `forced_by_alarm` should be applied once available.
- Suspect steps are excluded. A block with no readings is skipped, so a day's value is the mean of the blocks it has.

## Proposed checks (2026-12-29, not yet in code)

- Chance: compare with a null that keeps the real spacing of changes and shifts the whole sequence to random points in history. A null built from random change times gives sets of random length and shows a false day-2 rise, so it is not a valid test.
- Marker: cannula events are logged much less often than tubing events, so run the analysis on both and report both until the owner says which marks a new site.
- Compensation: report total insulin by wear day beside glucose, so a loop that gives more insulin as a set ages cannot hide a wear effect.

## Known-answer tests

| Input | Expected | Test |
| --- | --- | --- |
| Two sets at 100/130/160 and 200/230/260 | +30 on day 1, +60 on day 2, 2 sets | `test_each_set_is_compared_with_its_own_first_day` |
| A 1-day set | Left out | `test_a_set_shorter_than_the_minimum_is_left_out` |
| Evenings 40 higher | Each day is the mean of its blocks | `test_time_of_day_is_balanced_within_a_wear_day` |
| Last 12 hours at 300 | Not counted | `test_the_hours_before_a_change_are_left_out` |

## Alternatives considered

Pooling all readings by hours since change (mixes sets and time of day). Keeping the last hours (inflates late-wear effects; the estimate on stored data roughly halves when they are dropped).

## Downstream effects

None yet.

## Validation

Not validated against a reference. The owner can say whether the change events are reliable markers of a new site.
