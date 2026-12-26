# 0202: Variability metrics

Status: proposed
Date: 2026-12-26
Workstream: C (metrics)

## Decision

MODD, CONGA and MAGE are recomputed on the 5-minute grid from 0200. MAG, GVP, ADRR, within-day SD and between-day SD are added.

## Why

- MODD paired readings only when their clock time matched to the second on two days. Real readings drift. Over 28 recent days it used about 1,700 pairs where 5,800 exist, and about 40% of those were more than a day apart.
- MAGE listed every small wiggle as a turning point, so one large rise with a small dip in it was split into pieces that were measured or discarded separately.
- Both joined readings across gaps.

## Definition

- MODD: mean of |g(t) - g(t - 24 h)|.
- CONGA-1: sample SD of g(t) - g(t - 1 h).
- MAGE: walk the trace and accept a turning point only once glucose has reversed by more than 1 SD of the window. The rises and falls between accepted turning points are the excursions. MAGE is the average of the mean rise and the mean fall. A gap starts a new trace. No excursion above 1 SD gives 0.
- MAG: sum of |5-minute changes| divided by hours observed, mg/dL per hour.
- GVP: 100 x (length of the trace / length of a flat trace - 1), with minutes and mg/dL as the axes.
- ADRR: for each day the highest low-risk value plus the highest high-risk value, averaged over days. Uses days with at least 70% coverage and needs 14 of them.
- Within-day SD: mean of each day's SD. Between-day SD: SD of the daily means. Days need 70% coverage.

Service defined MAGE by hand in 1970 with the SD of a 24-hour period and one direction set by the first excursion. This version differs in using the whole window's SD and both directions, which removes the dependence on where the window starts.

ADRR was designed for a few fingersticks a day. On CGM it runs higher because the true extremes are always seen, so the published risk categories do not apply and are not shown.

Sources: [rGV formula reference](https://shiny.biostat.umn.edu/GV/README2.pdf); [MAGE definition](https://pmc.ncbi.nlm.nih.gov/articles/PMC5863323); [GVP](https://pmc.ncbi.nlm.nih.gov/articles/PMC5846572).

## Known-answer tests

| Input | Expected output | Why |
| --- | --- | --- |
| day 2 = day 1 + 20, clock 37 s later | MODD 20 | drift must not break pairing |
| days 1 and 3 only | MODD undefined | not consecutive |
| 100, 150, 145, 200, 100 | MAGE 100 | the 5-point dip is ignored |
| rises of 100 and 60, one fall of 80 | MAGE 80 | (80 + 80) / 2 |
| +10 every 5 minutes | MAG 120 | 12 steps an hour |
| +5 every 5 minutes | GVP 41.42 | sqrt(2) - 1 |

## Alternatives considered

The moving-average MAGE from the R package iglu. It is GPL-2 and needs two tuned window lengths. It is used here only as an outside check.

## Downstream effects

`modd`, `conga` and `mage` in `compute_cgm_report` change.

## Validation

Compared with iglu-python on synthetic traces by `scripts/validate_metrics_against_iglu.py`. Results are in `docs/updates/2026-12-26-metric-suite.md`.
