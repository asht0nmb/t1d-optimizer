"""Known answers from docs/decisions/0002-pump-clock.md. All dates invented."""

from datetime import datetime, timedelta

import pandas as pd

from core.pump_clock import ClockChange, PumpClock, build_segments, changes_from_frame

LA = "America/Los_Angeles"


def _change(seq, before, after):
    return ClockChange(seq, datetime.fromisoformat(before), datetime.fromisoformat(after))


def _offsets(changes, home=LA):
    return [s.utc_offset.total_seconds() / 3600 for s in build_segments(changes, home)]


def test_no_changes_gives_no_corrected_time():
    clock = PumpClock(build_segments([], LA))
    assert not clock
    assert clock.to_utc(datetime(2031, 1, 1), 5) is pd.NaT


def test_late_daylight_saving_change():
    # The pump stayed on winter time (UTC-8) for four days in March.
    clock = PumpClock(build_segments([_change(100, "2031-03-13T08:00", "2031-03-13T09:00")], LA))
    assert clock.to_utc(datetime(2031, 3, 12, 8, 0), 99) == pd.Timestamp("2031-03-12 16:00", tz="UTC")
    assert clock.to_utc(datetime(2031, 3, 13, 9, 0), 100) == pd.Timestamp("2031-03-13 16:00", tz="UTC")


def test_trip_east_and_back():
    changes = [
        _change(10, "2031-04-01T08:00", "2031-04-01T08:00:30"),
        _change(20, "2031-06-10T09:00", "2031-06-10T12:00"),
        _change(30, "2031-06-20T12:00", "2031-06-20T09:00"),
        _change(40, "2031-08-01T09:00", "2031-08-01T09:01"),
    ]
    assert _offsets(changes) == [-7, -7, -4, -7, -7]


def test_wrong_half_of_the_day():
    changes = [
        _change(10, "2031-07-01T20:00", "2031-07-01T08:00"),
        _change(20, "2031-09-01T08:00", "2031-09-01T08:02"),
    ]
    assert _offsets(changes) == [5, -7, -7]  # 12 hours ahead before the fix


def test_wrong_date():
    changes = [
        _change(10, "2031-07-02T08:00", "2031-07-01T08:00"),
        _change(20, "2031-09-01T08:00", "2031-09-01T08:01"),
    ]
    assert _offsets(changes)[0] == 24 - 7


def test_elapsed_time_across_a_change():
    clock = PumpClock(build_segments([_change(100, "2031-03-13T08:00", "2031-03-13T09:00")], LA))
    before = clock.to_utc(datetime(2031, 3, 13, 7, 55), 99)
    after = clock.to_utc(datetime(2031, 3, 13, 9, 5), 101)
    assert after - before == timedelta(minutes=10)


def test_label_keeps_the_clock_reading():
    from zoneinfo import ZoneInfo

    clock = PumpClock((), LA)
    out = clock.label(datetime(2031, 1, 1, 7, tzinfo=ZoneInfo("America/New_York")))
    assert (out.hour, out.utcoffset()) == (7, timedelta(hours=-8))


def test_round_trip_through_a_frame():
    changes = [_change(3, "2031-01-01T00:00", "2031-01-01T01:00")]
    df = pd.DataFrame([vars(c) for c in changes])
    assert changes_from_frame(df) == changes
