# `main.py metrics`

2026-12-26. `uv run python main.py metrics` prints the metric suite for locally stored data, with `--days`, `--end`, `--compare` and `--explain`. `docs/metrics/README.md` explains how to read it and which file does what.

Tested on synthetic data in `tests/scripts/test_metrics_report.py`. Not run on the owner's parquet files, which are only on their machine.
