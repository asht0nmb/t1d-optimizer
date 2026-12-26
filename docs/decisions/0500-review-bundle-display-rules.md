# 0500: Review bundle and display rules

Status: proposed
Date: 2026-12-26
Workstream: E (metric suite)

## Decision

The dashboard draws one exported file, the review bundle, and computes no metric itself. Python writes the bundle from `compute_metric_suite` plus the display rules below, which decide how missing time, suspended insulin and uncertain labels are shown.

## Why

The old pages calculated some figures in TypeScript and some in Python, so two screens could disagree. The owner's review also found that the recorded values are right and many labels are not. A page that shows a figure without saying its label is in doubt would hide that.

## Definition

- **Days** are local calendar days in the configured time zone. On a day when the clocks change, every interval is cut at the change, so no length is measured across it.
- **Gap:** more than 15 minutes between readings, or between a reading and the edge of the period. Gaps come from the readings themselves, not from out-of-range alarms. The trace is broken there and the time is hatched. Exactly 15 minutes is joined up. Time after the last reading in the data is marked as such and is not counted as a gap.
- **Clock:** days and times of day follow the pump's own clock, like the daily figures. True time measures only how long something lasted. When the pump clock moves ahead by more than 15 minutes with no time lost, the empty stretch is named as a clock change, not as missing readings.
- **Gap cause:** pump off when a recorded shutdown covers more than half the gap, a sensor change when a session ended in it, no signal when the pump raised its out-of-range alert, otherwise unexplained. A suspension alone does not explain a gap.
- **Suspension:** cut at local midnight so each day holds its own part. One with no recorded resume is marked as open and ends at the next record of insulin flowing on any pump, or at that pump's last record if that came first. It never carries over to another pump.
- **Basal:** the drawn rate is zero while suspended. A record counts for at most 15 minutes, as in decision 0205. After that the rate is unknown and nothing is drawn, because a silent log is not proof of zero.
- **Bolus purpose:** a bolus with carbs entered is a meal even if the dose was overridden. Otherwise it is automatic or a correction when the request says so. Anything else is unknown.
- **Daily insulin** is shown as not known when the day's basal record is incomplete. Boluses are known only between the first and last day of the bolus log, and carbs only between the first and last day of the request log. Outside those days they are not known, never zero. The average day uses days on which all insulin is known.
- **Two pumps:** a day on which two pumps logged basal for the same hours has no basal line and no basal total.
- **Carbs** for a day are counted when they were entered. A bolus entered before midnight and delivered after it is listed on the next day.
- **Uncertain labels** are listed in `apps/review/labels.yaml` as wrong, missing, unchecked or fixed. A figure that rests on one gets a "Check label" button that explains it.
- **Comparison** with the previous period appears only when the stored data reaches back over the whole of it and both periods have readings for at least 70% of the time. Changes and their ranges come from decision 0208, and a sentence about a change takes its size and its verdict from there. "Within usual variation" is worded as "Can't tell from this much data".
- **Privacy:** no pump serial, account ID or event sequence number is written to the bundle.

## Known-answer tests

These are in `tests/review/test_bundle.py`.

| Input | Expected output | Why |
| --- | --- | --- |
| Readings 15 minutes apart | No gap | The limit is not a gap |
| Readings 16 minutes apart | One gap | Over the limit |
| Suspension 23:30 to 00:45 | 30 minutes on one day and 45 on the next | Cut at local midnight |
| Overridden bolus with carbs | Meal | An override does not remove the meal |
| Bolus with no matching request | Unknown | Nothing says what it was for |
| Basal log silent for hours | Unknown, not zero | Missing is not zero |
| Suspension 01:45 PDT to 01:15 PST | Two pieces of 15 minutes | Cut at the clock change |
| Open suspension at 01:00, insulin flowing at 01:40 | 40 minutes, marked open | Insulin flowing proves it ended |
| Data ending at 14:00 | 14:00 to midnight marked as after the last reading | Not recorded is not "on time" |
| Gap inside a user suspension | Unexplained | Suspending does not turn the pump off |
| Readings missing 23:00 to 00:00:30 | Half a minute on the next day, not 24 hours | The end belongs to the new day |
| Pump clock three hours fast | Curve, boluses and totals on the same clock | One clock per chart |
| Basal logged, bolus log empty | Boluses not known | Missing is not zero |
| Clock change day, full readings | 100% coverage | The day is 23 or 25 hours long |

## Alternatives considered

Reading Supabase directly from each page was rejected for now. Production still has the old column names, and the figures would have to be computed in the browser or stored first. Joining up gaps with a dashed line was rejected because it suggests values nobody recorded.

## Downstream effects

`main.py review` and the review pages in `apps/web`. No stored table changes, so `PIPELINE_VERSION` stays as it is. The hosted site keeps its old pages until there is an agreed place to store a bundle.

## Validation

Not yet done on real data. Pick three days, open them with `uv run python main.py review --open`, and compare the trace, boluses and basal with t:connect for the same days.
