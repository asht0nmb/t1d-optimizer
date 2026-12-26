# 0204: One AGP definition

Status: proposed
Date: 2026-12-26
Workstream: C (metrics)

## Decision

The AGP is the 5th, 25th, 50th, 75th and 95th percentile of cleaned readings in 15-minute bins of local time, smoothed across neighbouring bins including across midnight. Python computes it and every surface displays that result.

## Why

The web app computed hourly, unsmoothed percentiles in SQL while Python used 15-minute smoothed ones, so the two charts disagreed. Zeros were included in both. Smoothing also treated bins on either side of an empty stretch as neighbours.

## Definition

Percentiles use linear interpolation. Smoothing is a 5-bin triangular average (weights 1, 2, 3, 2, 1). Empty bins get no weight and are not filled in. The suite adds the number of distinct days in each bin and marks a bin sparse below `agp_min_days_per_bin`, 5.

The sources read here fix the percentiles but not the bin width or the smoothing, so those two are choices of this project. Curves can differ slightly from Clarity.

## Known-answer tests

| Input | Expected output |
| --- | --- |
| 100, 110, 120 in one bin, no smoothing | p05 101, p50 110, p95 119 |
| 100 at 06:00, 300 at 18:00, nothing else | 100 and 300, unchanged by smoothing |

## Alternatives considered

Keeping a second implementation in SQL and testing them against each other. One implementation cannot drift.

## Downstream effects

The web AGP query should be retired. The local dashboard changes slightly.

## Validation

Visual comparison with a Clarity AGP over the same dates. Not done yet.
