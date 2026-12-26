# Needs Ashton

One list for all the overnight threads. Each entry says what is blocked or undecided, what was done in the meantime, and what to do to settle it. The repo is public, so no personal health values, dates tied to readings, or identifiers here.

## Data foundation

## Metrics

- Undecided: are the definitions in `docs/decisions/0200` to `0208` right? They are marked proposed and the code already follows them. To settle: read them, then mark each accepted or say what to change. The two most open to opinion are 0200 (values beyond 40 to 400 are counted as 40 or 400, not dropped) and 0206 (a meal needs entered carbs, so an override without carbs is not a meal).
- Partly settled: stored glucose readings and boluses were checked against the t:connect CSV in the project folder and agree (`docs/updates/2026-12-26-tconnect-export-check.md`). Still wanted: a Dexcom Clarity summary and a t:connect summary that shows basal and total daily insulin, for the same 14 days. Do not commit them.

## Glucose algorithms

## AI insights

## Dashboard
