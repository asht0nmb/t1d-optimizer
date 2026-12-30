# 0009: Site changes and sensor sessions

Status: proposed
Date: 2026-12-26
Workstream: B (data foundation)

## Decision

The cartridge, tubing and cannula steps of one site change are combined into one row of `site_changes`. Each sensor session is one row of `cgm_sessions`, with its start, end, length and reason for ending.

## Why

A site change was three unrelated events, so counting changes or measuring wear time meant grouping them again each time. Sensor starts and stops were stored without their details.

## Definition

Steps belong together while they follow the order cartridge, tubing, cannula (a step may repeat) and are at most 60 minutes apart. `kind` says which steps were done, for example `full` or `cartridge_and_tubing`. `forced_by_alarm` is true when every step followed a battery shutdown, because the pump then asks for a refill that is not a new site. `cartridge_units` is the pump's first estimate of the fill, in coarse steps that stop at 240, and is not the amount loaded.

A session runs from its start to its stop. Joining the same session again after a restart does not begin a new one. With no logged stop the end stays empty, because the next start is not when the last sensor stopped. `end_cause` is the sensor alert beside the stop.

The single steps stay in `events`.

## Known-answer tests

In `tests/test_derive.py`.

| Input | Expected output | Why |
| --- | --- | --- |
| Cartridge, tubing, cannula within the hour | one `full` change |  |
| A step after the window, or out of order | a new change |  |
| Start, join, stop two days later | one session of 2.0 days |  |
| Two starts with no stop | two sessions, first has no end | not guessed |

## Alternatives considered

Ending each session at the next start would overstate wear time whenever there was a break.

## Downstream effects

New tables. The dashboard and the wear-day research (0306) can read them directly.

## Validation

On the stored history 580 changes come from the single steps, 242 of them full. Ashton should confirm that a `cannula` step marks a new site.
