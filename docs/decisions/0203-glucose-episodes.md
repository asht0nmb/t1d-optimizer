# 0203: Low and high episodes

Status: proposed
Date: 2026-12-26
Workstream: C (metrics)

## Decision

An episode starts with 15 consecutive minutes past a threshold and ends with 15 consecutive minutes back, as in the 2023 consensus.

## Why

Time below range does not say whether it was one long low or eight short ones.

## Definition

Kinds: low (below 70), very low (below 54), high (above 180), very high (above 250). A low episode includes any very low part, so the kinds overlap and must not be added together.

On the 5-minute grid, 15 minutes means three points in a row. The start is the first of the three. The end is the first point of the 15 minutes back. A data gap longer than 15 minutes ends the episode and sets `cut_by_gap`, because what happened next is unknown. The same flag is set at the edges of the window. A low is prolonged above 120 minutes. A very high is prolonged at 120 minutes or more. An episode is nocturnal when it starts from 00:00 to 05:59 local time.

Source: [Battelino 2023 consensus](https://www.binasss.sa.cr/bibliotecas/bhm/ene23/46.pdf). It gives two versions of extended hyperglycaemia; this uses the simpler one, 120 minutes.

## Known-answer tests

| Input, 5-minute readings | Expected output |
| --- | --- |
| 100, 65, 65, 100, 100, 100 | no episode, only 10 minutes |
| 100, 65, 60, 65, 100, 100, 100 | one low, 15 minutes, lowest 60 |
| 65 x3, 100 x2, 65 x3, 100 x3 | one low, 40 minutes, because 10 minutes back is not an end |

## Alternatives considered

Counting a gap as part of the episode invents data.

## Downstream effects

New table. Separate from the pump's own alarms, whose labels are still under review.

## Validation

Compared with iglu-python episode counts on synthetic traces.
