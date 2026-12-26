# 2026-12-26: Validated metric suite

Decision records 0200 to 0207 hold the definitions. All are marked proposed. They were written before the code but not reviewed before it, because the owner asked for autonomous overnight work on a separate branch.

## What was wrong

- Zeros, the pump's "no reading" marker, were counted as very low glucose on the three oldest pumps. In a 28-day window around the day with the most zeros, time very low was reported about four times too high.
- MAGE split large swings at every small wiggle. On recent data it came out about 27% too low.
- MODD paired readings only when their clock times matched to the second. Over 28 recent days it used about 1,700 of 5,800 possible pairs, about 40% of them more than a day apart.
- The AGP was hourly and unsmoothed on the web and 15-minute and smoothed in Python.
- GMI, LBGI, HBGI, GRI, CV and the range formulas were already correct.

## What was added

`core.metrics.suite.compute_metric_suite` returns 40 metrics with units, sample counts and a reason whenever a value is withheld, plus daily rows, time-of-day blocks, episodes, meals and the AGP. `core.metrics.registry` holds a plain definition and source for each. New groups are episodes, insulin and post-meal response. Settings are in the `metrics:` block of `config/user_config.yaml`.

`compute_cgm_report` keeps its signature and fields. `detection/features.py` now ignores zeros.

## Checks

Every rule has hand-checkable tests in `tests/core/metrics_suite/`.

`scripts/validate_metrics_against_iglu.py` compares the suite with iglu-python 0.4.3, a port of the R package iglu, on 24 synthetic 14-day traces:

| Metric | Largest difference, no gaps | Largest difference, with gaps |
| --- | --- | --- |
| Time in range, GMI, CV, LBGI, HBGI, GRI | 0.00% | 0.00% |
| ADRR, MODD, CONGA, MAG, GVP | 0.05% | 0.05% |
| MAGE | 0.02% | 3.96% |
| High and low episode counts | 0.03% | 0.03% |

MAGE differs with gaps because iglu fills gaps up to 45 minutes, starts a new trace only after 3 hours, and gives each trace its own SD. The MAGE methods were developed separately, so the close match is real evidence that both follow the same definition.

The same comparison on two 28-day windows of stored data, read only, agreed within 1% for every glucose metric. Episode counts agreed within 3%, again because of gap handling.

## Not verified

- Nothing has been compared with Dexcom Clarity or the t:connect report. iglu checks the formulas, not whether the stored data is right.
- Insulin totals have no outside reference yet. The pump's own daily basal total is not stored.
- Metrics that rest on labels the owner has not confirmed list them in `unverified_labels`: the automatic correction share, basal totals and time with no basal.
- Rows stored twice under a shifted time zone on retired pumps pass through. Windows that include those days are not reliable until the data layer is repaired.
- Elapsed time uses `timestamp`. Once `timestamp_utc` exists, MODD, CONGA and episodes should use it near a pump clock change.
- eA1c remains in the old report but not in the suite.
