# 2026-12-26: Offline glucose forecasting and pattern detection

Overnight research thread, on `claude/project-thread-3taybq`, branched from the integration branch `claude/project-thread-nso5tj`.

- Added `forecasting/`: a causal 5-minute grid, convolution-based insulin and carb effects, recovered pump settings, nested feature sets, ten forecasters from persistence to direction-constrained gradient-boosted trees, a rolling-origin backtest with day-level bootstrap, a low-risk classifier, unexplained-rise episodes and time-of-day pattern tests.
- Added `core/pump_settings.py`, recovering correction factor and carb ratio from each user bolus calculation, for the data layer to use as a fallback and a check.
- Added `scripts/forecast_backtest.py` and draft decision records 0300 to 0307.
- Added glucose by day of infusion-set wear (`forecasting/site_age.py`) and day-level drift outside meals (`forecasting/drift.py`).
- Results and caveats: `docs/forecasting/README.md`. In short, insulin and carbs add about 1.5 mg/dL at 60 to 120 minutes over glucose history alone; unconstrained models learn insulin's direction wrong on about a quarter of rows; a low-specific classifier ranks lows clearly better than any point forecast.
- Checks: `uv run pytest -q tests/forecasting tests/core/test_pump_settings.py` (63 passed). The full suite on this branch has collection errors and one failure that come from work in progress on the integration branch, not from these files.
- Not verified: labels (pending the data review), clock changes that move forward, and the IOB model against the pump's five-minute IOB (needs the re-pull).
