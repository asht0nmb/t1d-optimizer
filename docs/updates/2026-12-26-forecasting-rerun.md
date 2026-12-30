# 2026-12-26: Held-out forecasting results rerun on the cleaned grid

After `forecasting/grid.py` switched to the shared CGM rule, the final 2026
half-years were rerun at all four horizons. Error rises a little everywhere,
by 0.3 to 0.4 mg/dL at 60 minutes and up to about 2 mg/dL at 120. That is
expected, because the highest readings, which are the hardest to forecast,
are now counted rather than dropped. The comparisons hold. Insulin and carbs
still improve the trees by about 1.5 mg/dL at 60 to 120 minutes, and the
interval excludes zero at every horizon. The table in
`docs/forecasting/README.md` has been updated. The development-period tables
were not rerun.

The private copy of the data has no glucose status column, so zeros marked
high or low could not be told apart from empty readings in this rerun. Only
the 400 limit took effect. A rerun on the re-pulled data will cover both.
