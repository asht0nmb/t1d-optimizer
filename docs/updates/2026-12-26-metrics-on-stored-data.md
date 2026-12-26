# The metric suite on the owner's local data

2026-12-26. `build` and `render` from `scripts/metrics_report.py`, the code behind `main.py metrics`, ran on read-only copies of the parquet files for 13 consecutive 28-day periods, each compared with the one before. The copies were deleted afterwards. This follows up the "not run" note in `2026-12-26-metrics-command.md`.

- Every period completed without an error. One period with its comparison took 1.4 seconds.
- Metrics were withheld only in periods with under 70% CGM coverage, as designed.
- Nine of the 13 comparisons had no `clear` change after the correction for many metrics, or could not be judged on more than a few metrics. Changes marked `clear` were concentrated in two neighbouring comparisons.

This shows the code runs on real data in its current v4 form. It does not verify the values. That rests on the iglu and t:connect checks and, for basal, on labels that are still being corrected.
