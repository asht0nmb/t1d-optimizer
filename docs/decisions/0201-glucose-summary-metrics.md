# 0201: Glucose summary metrics

Status: proposed
Date: 2026-12-26
Workstream: C (metrics)

## Decision

Time in ranges, mean, SD, CV, GMI, LBGI, HBGI and GRI use their published formulas on readings cleaned by 0200. GMI and GRI are withheld below 14 days or 70% coverage.

## Why

These formulas already existed and were right when checked against the sources below. Their input was not: zeros counted as very low glucose, duplicates counted twice, and coverage counted zeros as data.

## Definition

- Bands (mg/dL): below 54, 54 to 69, 70 to 180, 181 to 250, above 250, each as a share of readings. Tight range is 70 to 140.
- CV = 100 x SD / mean, sample SD. The consensus stability line is 36%.
- GMI = 3.31 + 0.02392 x mean.
- eA1c = (mean + 46.7) / 28.7. Kept for the old report only. It often disagrees with GMI, so the suite reports GMI alone.
- Risk transform f = 1.509 x (ln(glucose)^1.084 - 5.381). LBGI is the mean of 10 f^2 where f < 0, HBGI the mean of 10 f^2 where f > 0, both divided by all readings.
- GRI = 3.0 x (below 54) + 2.4 x (54 to 69) + 1.6 x (above 250) + 0.8 x (181 to 250), capped at 100. Zone letters are not reported because no source read here states their numeric cut points.
- Coverage = cleaned readings / readings expected at one per 5 minutes, using the true length of the window across clock changes, capped at 100%.

Sources: [Battelino 2023 consensus](https://www.binasss.sa.cr/bibliotecas/bhm/ene23/46.pdf) for bands, coverage and CV; [rGV formula reference](https://shiny.biostat.umn.edu/GV/README2.pdf) for GMI, LBGI and HBGI; [GRI review](https://pmc.ncbi.nlm.nih.gov/articles/PMC10563532).

## Known-answer tests

| Input | Expected output | Why |
| --- | --- | --- |
| mean 150 | GMI 6.898 | 3.31 + 3.588 |
| 2% / 5% / 10% / 3% in very low, low, high, very high | GRI 30.8 | 6 + 12 + 8 + 4.8 |
| zeros mixed with 100s | 100% in range | zeros removed |

## Alternatives considered

Weighting each reading by the time until the next one. The consensus counts readings, and so does Clarity.

## Downstream effects

`compute_cgm_report` keeps its fields and may return different numbers where zeros or duplicates were present.

## Validation

Same as 0200.
