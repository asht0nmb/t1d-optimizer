# 0500: Review bundle and display rules

Status: proposed
Date: 2026-12-26
Workstream: E (metric suite)

## Decision

The dashboard draws one exported file, the review bundle, and computes no metric itself. Python writes the bundle from `compute_metric_suite` plus the display rules below, which decide how missing time, suspended insulin and uncertain labels are shown.

## Why

The old pages calculated some figures in TypeScript and some in Python, so two screens could disagree. The owner's review also found that the recorded values are right and many labels are not. A page that shows a figure without saying its label is in doubt would hide that.

## Definition

- **Days** are local calendar days in the configured time zone. A day with a clock change is measured on the wall clock.
- **Gap:** more than 15 minutes between readings, or between a reading and the edge of the period. Gaps come from the readings themselves, not from out-of-range alarms. The trace is broken there and the time is hatched. Exactly 15 minutes is joined up.
- **Gap cause:** a pump shutdown, a sensor change or a signal loss when a recorded event overlaps the gap, otherwise "unexplained".
- **Suspension:** cut at local midnight so each day holds its own part. One with no resume runs to the end of the data and is marked as open.
- **Basal:** the drawn rate is zero while suspended. A record counts for at most 15 minutes, as in decision 0205. After that the rate is unknown and nothing is drawn, because a silent log is not proof of zero.
- **Bolus purpose:** a bolus with carbs entered is a meal even if the dose was overridden. Otherwise it is a correction, an automatic correction, or unknown when no request matches it.
- **Daily insulin** is shown as not known when the day's basal record is incomplete.
- **Uncertain labels** are listed in `apps/review/labels.yaml` as wrong, missing, unchecked or fixed. A figure that rests on one gets a "Check label" button that explains it.
- **Comparison** with the previous period appears only when the bundle holds the whole of it.
- **Privacy:** no pump serial, account ID or event sequence number is written to the bundle.

## Known-answer tests

These are in `tests/review/test_bundle.py`.

| Input | Expected output | Why |
| --- | --- | --- |
| Readings 15 minutes apart | No gap | The limit is not a gap |
| Readings 16 minutes apart | One gap | Over the limit |
| Suspension 23:30 to 00:20 | 30 minutes on one day and 20 on the next | Cut at local midnight |
| Overridden bolus with carbs | Meal | An override does not remove the meal |
| Bolus with no matching request | Unknown | Nothing says what it was for |
| Basal log silent for hours | Unknown, not zero | Missing is not zero |
| Clock change day, full readings | 100% coverage | The day is 23 or 25 hours long |

## Alternatives considered

Reading Supabase directly from each page was rejected for now. Production still has the old column names, and the figures would have to be computed in the browser or stored first. Joining up gaps with a dashed line was rejected because it suggests values nobody recorded.

## Downstream effects

`main.py review` and the review pages in `apps/web`. No stored table changes, so `PIPELINE_VERSION` stays as it is. The hosted site keeps its old pages until there is an agreed place to store a bundle.

## Validation

Not yet done on real data. Pick three days, open them with `uv run python main.py review --open`, and compare the trace, boluses and basal with t:connect for the same days.
