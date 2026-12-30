"""Tests for the raw pump log: clock changes, fetching, and the local archive.

Synthetic events only (tests/raw_events.py).
"""

from __future__ import annotations

import gzip
import json
from datetime import datetime, timedelta

import pytest

from ingestion.raw_log import (
    RawArchive,
    RawWindow,
    clock_changes,
    fetch_window,
    parse_events,
)
from tests.raw_events import at_minutes as at
from tests.raw_events import raw, reading

# ---------------------------------------------------------------- clock changes


def test_a_time_change_gives_wall_times_before_and_after():
    (c,) = clock_changes([raw(13, 7, at(0), timePrior=9 * 3_600_000, timeAfter=8 * 3_600_000)])
    assert c.seqnum == 7
    assert c.wall_after == at(0)
    assert c.wall_before == at(60)
    assert c.shift == timedelta(hours=-1)


def test_a_date_change_shifts_by_whole_days():
    (c,) = clock_changes([raw(14, 3, at(0), datePrior=8414, dateAfter=8416)])
    assert c.shift == timedelta(days=2)
    assert c.wall_before == at(0) - timedelta(days=2)


def test_other_codes_are_ignored_and_changes_come_back_in_log_order():
    out = clock_changes([
        raw(13, 9, at(0), timePrior=0, timeAfter=60_000),
        raw(81, 5, at(0), iob=1.0),
        raw(14, 2, at(0), datePrior=1, dateAfter=2),
    ])
    assert [c.seqnum for c in out] == [2, 9]


def test_a_zoned_pump_time_is_read_as_wall_time():
    event = raw(13, 1, at(0), timePrior=0, timeAfter=60_000)
    event["pumpDateTime"] = "2031-01-15T08:00:00-05:00"
    (c,) = clock_changes([event])
    assert c.wall_after == datetime(2031, 1, 15, 8, 0) and c.wall_after.tzinfo is None  # noqa: DTZ001


# ---------------------------------------------------------------- parsing


def test_parsed_events_keep_their_raw_contents_with_lower_case_keys():
    (event,) = parse_events([raw(219, 1, at(0), scanningEvent=3, previousScannerState=2)])
    assert event.props == {"scanningevent": 3, "previousscannerstate": 2}


# ---------------------------------------------------------------- fetching


class FakeApi:
    """Answers each request from a fixed log; records what was asked for."""

    def __init__(self, events, changes=()):
        self.events, self.changes, self.calls = list(events), list(changes), []

    def get_pump_logs(self, device_id, start, end, event_ids_filter=None):
        self.calls.append((start, end))
        lo, hi = datetime.fromisoformat(start), datetime.fromisoformat(end) + timedelta(days=1)

        def inside(e):
            return lo <= datetime.fromisoformat(e["pumpDateTime"]) < hi
        # Like the server, repeat the boundary day's events and every clock change.
        return {"events": [e for e in self.events if inside(e)] + self.events[:1],
                "clockChanges": self.changes}


def test_fetch_splits_long_ranges_and_drops_repeats_and_identifiers():
    day = datetime(2031, 1, 1, 12)  # noqa: DTZ001 (pump wall time)
    events = [reading(i, day + timedelta(days=i), 100) for i in range(40)]
    changes = [raw(13, 100, day, timePrior=0, timeAfter=60_000)]
    api = FakeApi(events, changes)
    window = fetch_window(api, "device", "2031-01-01", "2031-02-09")
    assert api.calls == [("2031-01-01", "2031-01-28"), ("2031-01-29", "2031-02-09")]
    assert [e["sequenceNumber"] for e in window.events] == list(range(40))
    assert len(window.clock_changes) == 1
    assert all("deviceAssignmentId" not in e for e in window.events + window.clock_changes)


def test_a_reply_without_an_event_list_is_a_failure():
    class Broken:
        def get_pump_logs(self, *args, **kwargs):
            return {"message": "try later"}

    with pytest.raises(ValueError, match="no list of events"):
        fetch_window(Broken(), "device", "2031-01-01", "2031-01-02")


# ---------------------------------------------------------------- archive


def test_archive_round_trip_merges_windows_in_log_order(tmp_path):
    archive = RawArchive(tmp_path)
    a = RawWindow([reading(3, at(10), 110), reading(1, at(0), 100)],
                  [raw(13, 2, at(5), timePrior=0, timeAfter=60_000)])
    b = RawWindow([reading(3, at(10), 110), reading(4, at(15), 120)],
                  [raw(13, 2, at(5), timePrior=0, timeAfter=60_000)])
    archive.save("TEST1234", "2031-01-15", "2031-01-15", a)
    archive.save("TEST1234", "2031-01-16", "2031-01-16", b)
    assert archive.serials() == ["TEST1234"]
    loaded = archive.load("TEST1234")
    assert [e["sequenceNumber"] for e in loaded.events] == [1, 3, 4]
    assert len(loaded.clock_changes) == 1
    assert not list(tmp_path.rglob("*.part"))


def test_a_shorter_reply_does_not_shrink_the_archive(tmp_path):
    archive = RawArchive(tmp_path)
    dates = ("TEST1234", "2031-01-15", "2031-01-15")
    archive.save(*dates, RawWindow([reading(1, at(0), 100), reading(2, at(5), 105)], []))
    archive.save(*dates, RawWindow([reading(2, at(5), 105), reading(3, at(10), 110)], []))
    assert [e["sequenceNumber"] for e in archive.load("TEST1234").events] == [1, 2, 3]


def test_archive_load_removes_identifiers_from_old_files(tmp_path):
    folder = tmp_path / "TEST1234"
    folder.mkdir()
    with gzip.open(folder / "2031-01-15_2031-01-15.json.gz", "wt", encoding="utf-8") as fh:
        json.dump({"events": [reading(1, at(0), 100)], "clockChanges": []}, fh)
    loaded = RawArchive(tmp_path).load("TEST1234")
    assert "deviceAssignmentId" not in loaded.events[0]


def test_an_empty_archive_has_no_pumps(tmp_path):
    assert RawArchive(tmp_path / "missing").serials() == []
