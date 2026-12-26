# Comparing two periods

2026-12-26. `core.metrics.compare.compare_suites(before, after)` takes two metric suites and returns the change in 21 metrics with a 95% interval, a verdict and, for time in range, whether the change reaches the 5-point consensus threshold for one person. Definition: `docs/decisions/0208-comparing-two-periods.md` (proposed). The setting is `metrics.compare_min_days`. The suite's daily rows gained `lbgi` and `hbgi`.

## Checks

- Hand cases, the t-table and simulated coverage are in `tests/core/metrics_suite/test_compare.py`.
- In simulation the interval held the true change 95 to 97% of the time for 14-day periods, with neighbouring days unrelated or moderately alike. A plain t-test fell to 80% in the second case.
- Stored data, read only, 1,129 days. After shuffling the days inside each pair of periods, so that no real change could remain, six glucose metrics were flagged `possible` 0 to 5.4% of the time. The target is 5%, so the method errs slightly toward caution.
- Once slow drift is removed, neighbouring days in the stored data are almost unrelated (correlation 0.05 or less). A month therefore holds close to a month's worth of separate evidence.

## Limits

- Fourteen days is often too short to see a modest change. Read the interval before saying nothing changed.
- `clear` means the numbers differ. It does not say why.
- MAGE, MODD, CONGA and the meal metrics are not compared, because they cannot be rebuilt from daily rows.
- On the integration branch, 97 ingestion, schema and bootstrap tests fail and 5 test files do not import while the v5 builders are being changed. None of the failures is in a metrics test.
