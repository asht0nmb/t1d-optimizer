# 0207: Metric suite output

Status: proposed
Date: 2026-12-26
Workstream: E (metric suite)

## Decision

`compute_metric_suite(frames, config=..., window=...)` returns every metric with its unit, sample count and, when withheld, the reason. A registry holds each metric's plain definition, source, decision record and the unverified labels it depends on.

## Why

The dashboard and the AI layer need the same numbers, and need to know when not to trust one. A bare `None` does not say why.

## Definition

`MetricValue` has `key`, `value`, `unit`, `n`, `reason`. Exactly one of `value` and `reason` is set. `n` counts what the metric averages: readings, days, pairs or meals. The result also carries data quality counts, daily rows, time-of-day blocks (00-06, 06-12, 12-18, 18-24 local), episodes, meals and the AGP. `to_dict()` is JSON-safe.

Nothing here is advice. The suite describes data and does not recommend settings or doses.

## Known-answer tests

| Input | Expected output |
| --- | --- |
| no tables | every value withheld with a reason, no error |
| 13 full days | GMI withheld, mean present |

## Alternatives considered

Extending `CgmReport` with a reason field for every metric would double its size and break its web type.

## Downstream effects

New entry point. `compute_cgm_report` stays.

## Validation

Covered by 0200 to 0206.
