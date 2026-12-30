# Insights: a pump taken off near the end of a period

2026-12-30. Record 0205 now treats a pump with no insulin for 24 hours or more as not worn, so that time is unknown instead of zero. The insights layer loaded only four hours after its period, which was too little to see that a stop on the last day went on that long. It now loads two days after. A day before the period was already enough.

When a period ends on the newest stored day there is nothing after it to load, so a pump taken off that day still counts as zero until later data arrives.

Two known-answer tests in `tests/insights/test_review.py` cover a long stop at each end of the period.
