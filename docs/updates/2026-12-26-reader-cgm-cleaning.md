# 2026-12-26: Quick summaries use the shared CGM cleaning

Several surfaces outside `core/metrics` computed day stats from the stored
`bg_mgdl` values directly. The daily features dropped only zeros. The local
dashboard's day stats and the Telegram digest kept zeros in the mean and the
reading count while their TIR left zeros out. None of them applied glucose
status or removed a backfilled or second-pump copy of a reading.

`detection/readings.glucose_values` now returns the readings `core/metrics`
uses (record 0200, via `core.metrics.preprocess.clean_cgm`). The daily
features, `apps/local/chart_prep`, `apps/local/metrics`, the TIR trend chart,
and the Telegram digest, `/trends` and assistant context use it. No metric
definition changed. These surfaces now match the existing rule.

`scripts/ci_tandem_smoke.py` now reports every table `build_all` returns,
plus a count of fields with no value in any row, so v5 tables are covered.
Counts only.

Checks: `uv run pytest -q` gave 1677 passed, 50 skipped. The new tests are
in `tests/detection/test_readings.py` and `tests/test_ci_tandem_smoke.py`.
