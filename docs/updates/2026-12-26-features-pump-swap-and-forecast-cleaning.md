# 2026-12-26: Daily features on swap and clock-change days; forecasting grid cleaning

An independent review of the integration branch at f764532 found four faults
in this workstream's files. All four are fixed here, with known-answer tests.

- `detection/features.py` now takes basal from `core.metrics.insulin.daily_insulin`.
  That function builds basal pump by pump, so on a pump-swap day the old
  pump's suspension no longer cancels the new pump's basal. The test case
  gives 32 U, where the old code gave 14. A new `insulin_complete` field
  carries its `complete` flag.
- The day runs from local midnight to local midnight (`local_day_bounds`):
  23 hours in spring and 25 in autumn.
- `suspension_minutes` closes an open suspension at the next delivery by any
  pump, or after the 15-minute hold if none follows. A pump's suspension also
  ends once a different pump delivers, and overlapping suspensions count once.
  An unclosed suspension no longer fills later days.
- `forecasting/grid.py` now applies the shared CGM rule (record 0200). Readings
  past 400 and zeros with a high status count as 400 instead of being dropped.
  Record 0300 has been updated to say so. Results in `docs/forecasting/README.md`
  predate this change, so they lean low at the top of the range and will be
  rerun.
- Owner statistics have been taken out of `docs/forecasting/README.md` and
  record 0308. The methods are kept, and the numbers stay in the private
  findings file.

Tests: `tests/detection/test_features_days_and_pumps.py` and a new case in
`tests/forecasting/test_grid.py`.
