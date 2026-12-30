# 0006: Field labels

Status: proposed
Date: 2026-12-26
Workstream: B (data foundation)

## Decision

`core/field_labels.py` describes every stored column: type, meaning, unit, and whether the label has been checked. Converters, the migration, the catalog and the dashboard's data page are generated from it.

## Why

The stored values were right and several names were wrong. `sensor_timestamp` held the time the pump received a reading. `insulin_at_suspend` held units left in the cartridge. Column lists were kept by hand in five places.

## Definition

Status is `verified` (checked against stored data or the raw log), `under_review` (rests on the vendor's field name or an unapproved rule) or `known_wrong`. A column can only be `verified` when `core/field_checks.py` says what it was compared with, and a test enforces this. The first version treated `verified` as the default, which hid several wrong labels until the check of 2026-12-30.

The keys inside `events.details` have labels of their own in `DETAIL_FIELDS`.

`core/relabel.py` turns v4 frames into v5 names without changing a value. Columns v4 never stored come back empty. A v5 frame passes through unchanged.

## Known-answer tests

In `tests/core/test_field_labels.py`.

| Input | Expected output | Why |
| --- | --- | --- |
| v4 `insulin_at_suspend` = 88 | `cartridge_units_at_suspend` = 88 | renamed only |
| Relabelling twice | same as once | safe to always call |

## Alternatives considered

Correcting names in each reader leaves the stored tables misleading for anyone who opens them.

## Downstream effects

Pipeline version 5 and migration `0004_schema_v5.sql`, which is written and not applied.

## Validation

`SCHEMA_V5.md` lists each rename. Columns still marked `under_review` are in `DATA_CATALOG_V5.md`.
