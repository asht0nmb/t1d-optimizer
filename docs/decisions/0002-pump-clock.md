# 0002: Pump clock and true time

Status: proposed
Date: 2026-12-26
Workstream: B (data foundation)

## Decision

`timestamp` is what the pump's clock showed, labelled with the home time zone from the config. `timestamp_utc` is the true instant, worked out from the clock changes the pump logs.

## Why

The pump stamps events with its own clock and no time zone. The clock is set by hand, so it is late for daylight saving, wrong after some battery deaths and different while travelling. v4 ignored the clock changes. The stored history has several places where the clock was set back by 2 to 12 hours, which makes hours repeat. tconnectsync also labels times with a time zone from an environment variable that defaults to New York, and fetches made without it are how the last days of retired pumps came to be stored twice in Supabase.

## Definition

Each clock change gives the wall time before and after, so the offset from UTC in one stretch follows from the next. The changes are chained. The one free constant is chosen so that the pump agrees with the home time zone for as much of its history as possible. Offsets within 10 minutes of a quarter hour are taken to be that quarter hour.

Events are placed in a stretch by their position in the pump's log (`seqnum`), which always rises. With no logged change there is nothing to anchor to, and `timestamp_utc` stays empty rather than guessed. Tandem sends the pump's whole clock history with each window; stored changes are read as well in case that stops.

A clock change can also move the true time of events stored earlier. Whenever the changes known for a pump grow, `timestamp_utc` is worked out again for all of its stored rows, so fetching in pieces gives the same rows as fetching at once.

The hour skipped in spring does not exist in the home time zone. If the pump shows 02:30 on that day, `timestamp` is stored as 03:30 while `timestamp_utc` stays right.

Use `timestamp` for time of day and `timestamp_utc` for elapsed time.

## Known-answer tests

In `tests/core/test_pump_clock.py`.

| Input | Expected output | Why |
| --- | --- | --- |
| Clock moved from 08:00 to 09:00 on March 13, four days late | 08:00 on March 12 is 16:00 UTC, 09:00 on March 13 is 16:00 UTC | UTC-8, then UTC-7 |
| Trip east in June and back, clock changed both ways | offsets -7, -7, -4, -7, -7 | home, away, home |
| 20:00 corrected to 08:00 in July | offset +5 before, -7 after | twelve hours fast |
| No clock changes | no true time | nothing to anchor |

## Alternatives considered

Assuming home time throughout is what v4 did. Guessing zones from the data was rejected because it fails without notice.

## Downstream effects

Every event table gains `timestamp_utc`. Durations, gaps and basal totals use it when it is there.

## Validation

Chained offsets were checked against one raw log with its clock history. After a new fetch, count events whose true time runs backwards within one pump. The answer should be zero.
