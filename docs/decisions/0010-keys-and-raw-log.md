# 0010: Row keys and the raw log archive

Status: proposed
Date: 2026-12-26
Workstream: B (data foundation)

## Decision

Rows are identified by the pump and its log position (`seqnum`). Every response from Tandem is saved on the local disk, so tables can be rebuilt without another download.

## Why

`basal` and `suspension` were keyed by timestamp, so a day fetched twice under two time zones was stored twice. Two basal records in one second replaced each other. Every fix to a builder needed a full download, and codes tconnectsync cannot decode were lost.

## Definition

`seqnum` never repeats and never goes back on one pump. Boluses and requests are keyed by `bolus_id`, and tables without a log position by the columns listed in `core/schema.py`.

The archive is `data/raw/<pump>/<window>.json.gz`. It is ignored by git, never uploaded, and holds no account identifiers. `main.py rebuild` builds every table from it into a new folder. `fetch --clean` moves the old files to a dated folder instead of deleting them, since Tandem may not keep a retired pump's history.

## Known-answer tests

In `tests/test_builders.py` and `tests/test_raw_log.py`.

| Input | Expected output | Why |
| --- | --- | --- |
| One event in two overlapping windows | one row | same position |
| Archive two windows, then load | events once, in log order |  |
| An archived event | no `deviceAssignmentId` | identifier removed |

## Alternatives considered

Keeping timestamp keys and always setting the time zone leaves the clock-change collisions.

## Downstream effects

New primary keys in migration 0004. The nightly sync skips a retired pump that is already complete.

## Validation

A rebuild from the archive gives the same tables as the fetch that made it. This is tested on made-up events and still to be run on a real full fetch.
