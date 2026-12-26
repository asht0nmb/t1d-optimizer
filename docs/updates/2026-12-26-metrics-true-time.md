# Metrics use true time once it is stored

2026-12-26. The metric suite now measures elapsed time with `timestamp_utc` when every row has it, and keeps the pump's clock for days and time of day (`docs/decisions/0200`). Today's stored data has no `timestamp_utc`, so results on it do not change.

Before this, the hour repeated when a pump clock is set back would have been treated as duplicate readings and dropped, and a night low while travelling would have been judged by home time after conversion.

Daily insulin still assigns boluses and carbs to days by the pump's clock while basal segments use true time. On a day when the pump clock is off, up to that offset of basal can fall in the neighbouring day.

Checked with four new tests in `tests/core/metrics_suite/test_true_time.py` and a repeat of the iglu comparison, which is unchanged. It has not run on real `timestamp_utc` values, because none are stored yet.
