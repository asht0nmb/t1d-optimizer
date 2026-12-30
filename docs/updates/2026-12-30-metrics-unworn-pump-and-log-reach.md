# Metrics: days that were wrongly counted as zero insulin

Two faults made the suite count unknown insulin as zero. Record 0205 now covers both.

## Days the bolus or request log does not reach

Found by the independent review of the combined branch. With basal on two days and the logs starting on the second, the suite averaged boluses, carbs and meals over both days. Such days are now unknown (NaN) in `daily_insulin`, and each average and comparison uses only the days on which its figures are known. A day inside the log with nothing bolused still counts as zero.

The log is the one the caller passes in. If a period's first or last day has no bolus, pass some days on each side so the suite can tell a quiet day from a missing log.

## Days when no pump was worn

Found while measuring the first fix. A stopped pump in a drawer goes on logging a rate of zero, or falls silent with a stop as its last record. The suite read both as known time without insulin, so those days were complete. Now, when every pump gives no basal and no bolus for 24 hours or more, the time is unknown. The setting is `metrics.pump_idle_hours`. In the stored data the longest shorter stop is 11 hours and the next is 43, so any value between them gives the same result.

## Effect on the stored history

- Days with no basal at all no longer count as complete. The number of days is left out here because it describes a person.
- Most four-week periods are unchanged. In the few that changed, daily insulin rose, because the unworn days no longer pull the average down. The latest periods did not change.
- Every change comes from the second rule. The first changed no four-week figure when tested alone.
- Before, two periods gave different insulin figures depending on how many days either side of them were passed in. Now passing 1 day or 60 gives the same figures in all 70.

## Checks

11 of 12 tests in `test_log_span.py` and 3 of 6 in `test_idle_pump.py` failed before the fixes. One insights test expected a day after a 60-hour stop to be complete, and now expects those hours to be unknown. `test_null_rate_source_is_accepted` used a full day of zeros and now uses half a day.

## Not verified

- The 24-hour rule is a proposal for the owner to accept or change. Insulin taken by injection while no pump is worn is not in the data.
- Neither fix has had a second review.
