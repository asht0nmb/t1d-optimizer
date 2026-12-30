# Dashboard: days with no pump worn

The metric suite now treats 24 hours or more without insulin from any pump as "not worn" (record 0205). The day page still drew that time as a zero rate and a long suspension.

- The day page hatches the time and names it "No pump worn". Basal reads "Not known" there, and the time is not called a suspension.
- A glucose gap mostly inside such a stretch gets the same name, unless the pump recorded a shutdown.
- `core.metrics.insulin.not_worn` returns the stretches, so the drawing and the totals share one rule. `daily_insulin` gives the same results as before.
- Whether boluses and carbs are known on a day now comes from `daily_insulin`. The dashboard's own version of that rule is gone. It adds one condition: they are also not known on a day with no known basal and no bolus.
- One test and one table row used a carb amount and times close to a real entry. They now use invented numbers.

## Checks

- `uv run pytest -q`: 1757 passed, 54 skipped.
- `apps/web`: 208 tests passed, `tsc` clean, lint 0 errors and 1 earlier warning, build passes.
- A made-up day with the pump off from 9:00 was opened at 1280 and 390 pixels wide.

## Not verified

The owner's computer was offline, so this has not been run on real data. Nobody has reviewed it separately.
