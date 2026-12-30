# Metric suite: fixes from a separate review

2026-12-26. A separate review agent read `core/metrics`, `core/insulin_delivery.py` and the records, and reproduced nine defects. All are fixed. Each has a test in `tests/core/metrics_suite/test_review_2026_12_26.py`; 20 of its 22 cases failed before the fixes.

## The one that mattered in stored data

A retired pump often has a suspension that was never closed. It was treated as running forever, so every later day looked fully recorded, and time with no basal was overstated. Over the full local history (1,965 days):

- 136 days had been marked complete although basal was mostly unknown. They no longer count toward averages.
- Time with no basal was wrong on 1,165 of the other 1,623 complete days.
- Basal units, bolus units, automatic units and carbs did not change on any of those 1,623 days.
- None of the metrics for the latest 13 four-week periods changed.

## The others

- Days for basal follow the pump's clock, as they already did for boluses.
- Basal commands and suspensions always use the same clock.
- Two pumps logging the same sensor no longer double the coverage.
- A day with two pumps delivering is not complete.
- Missing labels, carbs or bolus sizes withhold the metric. Before, they could show as 0.
- An open suspension with no later delivery is unknown after 15 minutes.
- A day's completeness does not depend on where the chosen period ends.
- Undated or repeated requests no longer add to a meal, and readings set by `glucose_status` are counted in data quality.

`daily` gained a `two_pump_minutes` column. In `daily`, units and carbs are now empty when unknown.

The fixes themselves have not had a second review.
