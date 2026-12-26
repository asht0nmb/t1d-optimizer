# 2026-12-26: Likely meals behind zero-carb override boluses

Added `forecasting/override_meals.py` and draft record 0308. It scores each isolated zero-carb override bolus by the carbs implied by the glucose after it, and calibrates the threshold on logged meal boluses and on zero-carb corrections entered while high. New thresholds are in the `patterns` block of `config/user_config.yaml`. `excess_unexplained` in `forecasting/episodes.py` now takes the column to measure, with the old default.

Checks run: `uv run pytest -q tests/forecasting tests/core/test_pump_settings.py` gave 72 passed. The rule was run once on the stored history in a private copy; results stay in the private findings file. Not verified: any owner labels, since none exist yet. The result is provisional on the current bolus-source and carb labels.
