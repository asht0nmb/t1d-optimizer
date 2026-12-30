# 0007: Suspensions

Status: proposed
Date: 2026-12-26
Workstream: B (data foundation)

## Decision

Suspends and resumes are stored unpaired as the pump logged them. The `suspension` table is rebuilt from the pump's full history after every fetch.

## Why

v4 paired them inside one fetch window. A resume whose suspend came earlier was thrown away, and a suspend still open at the end of a window stayed open for good. The cause was matched by timestamp to the first alarm in the same second, which was often alarm 23. That alarm only says delivery stopped.

## Definition

Each suspend is paired with the next resume in log order. `pairing_status`:

- `paired`: a suspend and its resume
- `open`: no resume yet
- `replaced`: the pump was stopped again first; the row ends there and the next carries on
- `resume_only`: the suspend is not in the data, so the length is empty

Duration uses true time when both ends have it. `pairing_suspect` marks `replaced` rows and anything over 24 hours.

For a stop the pump blames on an alarm or malfunction, the cause is the fault logged within 5 seconds. When alarm 23 is there, its parameter names the cause. Alerts were checked and left out, because an alert does not stop delivery.

## Known-answer tests

In `tests/test_derive.py`.

| Input | Expected output | Why |
| --- | --- | --- |
| Resume at 10 with no suspend | `resume_only`, no length | start unknown |
| Suspend at 0, resume at 10 | `paired`, 10 minutes |  |
| Suspend at 0, suspend at 20, resume at 30 | 20 `replaced`, 10 `paired` | stopped throughout |
| Suspend, clock set back an hour, resume 20 clock minutes later | 80 minutes | true time |

## Alternatives considered

A wider fetch window makes the lost pairs rarer without removing them.

## Downstream effects

The `suspension` and `pumping_events` tables, basal totals and time without insulin.

## Validation

On the stored history every one of the 808 alarm stops now has a cause, none overlap, and the only two open ones are each the last on their pump (`main.py audit`).
