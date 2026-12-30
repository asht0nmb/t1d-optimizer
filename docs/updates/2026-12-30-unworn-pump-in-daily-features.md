# Unworn pump days in the daily features, 2026-12-30

The metric suite now treats 24 hours or more without any insulin as time when nobody wore the pump (record 0205). Every other place that adds up insulin by day was checked for the same fault.

- `ingestion.view_data.basal_by_day`, the local dashboard, `sanity_check.py` and `daily_viz.py` go through `daily_insulin`, so they already follow the rule. On stored history, 86 days computed one at a time, the edges of every long stop included, got the same completeness as in one full run.
- `detection/features.py` also goes through it but did not pass the boluses, so a bolus could not show that a stopped pump was being worn. It does now.
- `detection/clustering.py` never looked at `insulin_complete`. A day with an unknown total entered the clustering as a day of very little insulin. `select_features` now blanks the two insulin features on such days, and the existing median fill handles them. No stored model was refitted, so results in `docs/ml-notes/` predate this.

`basal.commanded_rate` has a note that a pump nobody wears keeps logging 0.
