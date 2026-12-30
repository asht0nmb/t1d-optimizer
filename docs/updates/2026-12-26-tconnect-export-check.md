# Stored data checked against a t:connect export

2026-12-26. The first check of the stored tables against an official report: one 28-day t:connect CSV export. The export is personal and stays out of the repo.

`scripts/compare_tconnect_export.py` repeats the check on any export and prints counts only.

## Result

| | Official rows | Found in storage | Same value |
| --- | --- | --- | --- |
| CGM readings | 7,406 | 7,381 (99.7%) | 7,333 (99.4% of those found), 7,363 within 5 mg/dL |
| Boluses | 237 | 237 | delivered units, carbs and the automatic label agree on all rows compared |

The script matches 235 of the 237 boluses. The other two were settled by hand. One falls on the spring clock-change day, where the export and the stored row are an hour apart. The other came after the last row in the extract used for this check, and a stored bolus exists in the minutes after its listed time; its units were not compared.

Stored bolus timing, delivered units, carbs and the automatic or manual split are therefore sound for this period. Total bolus insulin differs only by the export's rounding.

## What the export does differently

- It cuts amounts of 10 units or more to one decimal.
- It lists a bolus when it was requested. The stored time is when delivery finished, usually one to four minutes later.
- It omits boluses cancelled before any insulin was delivered.
- It includes CGM values below 40 and above 400, which supports decision 0200 (count them at the limit, do not drop them).

## Problem found

`requests.food_insulin` and `requests.correction_insulin` hold what the calculator proposed, not what was delivered. They differ from the delivered split for stopped boluses, and for overrides the correction column holds the calculator's figure. Summing them gives the wrong total. The metric suite uses `bolus.insulin_units` and is not affected.

## Still open

- 86 stored CGM readings, all backfilled and on four days, are not in the export. The cause is not known.
- 25 official readings have no stored match, about half of them on the clock-change day.
- The export has no basal, so it says nothing about basal totals or total daily insulin.
- One period on one pump. Other pumps, and the days around a pump change, are not covered.
