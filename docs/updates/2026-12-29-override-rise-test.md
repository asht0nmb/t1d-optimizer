# 2026-12-29: Zero-carb overrides, flag no longer read as food on its own

The owner's review of record 0308 found a logic gap. An override given
while high is often a deliberate larger correction, because insulin is
expected to act less (resistance, ketones, a failing site). It leaves the
same excess as unlogged food. The earlier reading, that likely meals cluster
in overrides given while high, has been withdrawn.

- `forecasting/override_meals.implied_carbs` adds `rise_mgdl` (the highest
  reading in the 90 minutes after the bolus, minus the reading at it) and
  `food_like`, which is a flagged bolus followed by a rise of at least
  20 mg/dL. Both thresholds are in `patterns` in the config.
- Record 0308 and `docs/forecasting/README.md` now describe the flag as
  "fell less than predicted". They report the food share as a range, with
  the flag rate as the upper bound. The results stay in the private findings
  file.
- Tests: two new known-answer cases in `tests/forecasting/test_override_meals.py`.
  `uv run pytest -q tests/forecasting` gave 71 passed.
