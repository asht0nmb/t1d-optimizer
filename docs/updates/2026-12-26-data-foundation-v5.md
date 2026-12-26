# Data foundation: pipeline v5

The pump builders were rewritten so that stored columns mean what their names say, dropped fields are kept, and tables that combine events are built from the full history. Findings, matched to Ashton's notes, are in `docs/operating_docs/DATA_REVIEW_2026-12-26.md`. The rules are records 0001 to 0010.

## What changed

- `ingestion/raw_log.py` reads and archives the raw pump log. `ingestion/builders.py` turns it into tables, and `ingestion/derive.py` rebuilds suspensions, gaps, sensor sessions and site changes from everything stored for a pump.
- `core/` gained one module per rule: `cgm_quality`, `pump_clock`, `insulin_delivery`, `bolus_labels`, `alarm_registry`, `event_codes`, `field_labels`, `relabel` and `data_audit`.
- Every report, chart and detector uses those modules. Basal totals change because suspensions and silence no longer count as delivery, and meal counts change because a meal needs carbs.
- New commands: `upgrade`, `rebuild` and `audit`. `fetch --clean` keeps the previous files.
- After `upgrade`, the commands that only read use `data/upgraded` without being told. `--data` picks another folder.
- The nightly sync refuses a database of another pipeline version and fails when a fetch returns nothing.
- Migration 0004 and its rollback are written and not applied.
- Next.js went from 16.4.0 to 16.4.6 for published security advisories.

This branch also holds the metric suite, forecasting research, AI insights and review dashboard, each with its own entry for this date.

## What was not verified

No fetch from Tandem was run, because no login was available. The builders ran on one real raw day and on made-up events. `upgrade` and `audit` ran on a copy of the stored history. True times, the restored fields and the comparison with the pump's basal counter over many days wait for the first full download.
