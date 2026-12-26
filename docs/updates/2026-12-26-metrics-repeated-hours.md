# Metrics: days when the pump's clock was set back

Setting a pump's clock back makes it run some hours twice. The local day then holds more than 24 hours of boluses and carbs. The suite counted such days as complete, so they raised total daily insulin and carbs per day. Basal was not doubled on stored data, because it is cut at the next record.

Record 0205 now has a rule for this. An hour in which one pump wrote more than 18 basal commands was run twice (12 is normal). In the stored data nearly every hour has 15 or fewer, repeated ones have 20 to 25, and only two hours (17 and 18) fall between. A day with more than 72 repeated minutes is not complete. The threshold is `metrics.repeated_hour_commands`.

`suite.daily` gained `repeated_minutes` and `suite.quality` gained `days_with_repeated_hours`.

## Effect on the full stored history

14 days have a repeated hour. On 8 of them it is one hour, which is allowed. The other 6 no longer count, so complete days go from 1,623 to 1,617.

## Also checked

- Stored files rewritten with v5 names by `main.py upgrade` give the same value for every metric in 70 consecutive four-week periods.
- The iglu comparison is unchanged: MAGE within 4.0% on traces with gaps, everything else within 0.05%.

## Not verified

- The rule on real `timestamp_utc` values. Stored rows have none until the data is fetched again. Tests cover it with made-up data.
- Glucose on these days still uses the pump's clock for elapsed time until then. Near-duplicate readings from the two passes are dropped, so coverage and time in range on those 14 days are approximate.
