"""Fetching a log in pieces must end with the same rows as fetching it at once."""

from __future__ import annotations

from datetime import datetime

import pandas as pd
import pytest

from core.schema import DERIVED_TABLES
from core.storage import InMemoryStorage, ParquetStorage
from ingestion.builders import build_all
from ingestion.derive import known_clock_changes, refresh_stored_rows
from ingestion.raw_log import clock_changes, parse_events
from tests.raw_events import CONFIG, raw, reading
from tests.raw_events import at_minutes as at

SERIAL = "TEST1234"


@pytest.fixture(params=["memory", "parquet"])
def storage(request, tmp_path):
    return InMemoryStorage() if request.param == "memory" else ParquetStorage(root=tmp_path)


def _store(storage, events, changes=()):
    known = known_clock_changes(storage, SERIAL, clock_changes(changes))
    dfs = build_all(parse_events(events), SERIAL, CONFIG, known)
    rewritten = refresh_stored_rows(storage, SERIAL, dfs, known, CONFIG)
    for name, df in dfs.items():
        if name not in DERIVED_TABLES and not df.empty:
            storage.upsert_table(name, df)
    return rewritten


def _read(storage, name):
    return storage.read_table(
        name, since=pd.Timestamp("2020-01-01", tz="UTC"),
        until=pd.Timestamp("2040-01-01", tz="UTC"), pump_serial=SERIAL,
    )


def test_a_later_clock_change_gives_older_rows_their_true_time(storage):
    """The clock goes from 09:00 to 10:00, so 08:00 before it was an hour slow."""
    first = [reading(1, at(0), 100)]
    later = [reading(3, at(125), 110)]
    change = raw(13, 2, at(60), timePrior=9 * 3_600_000, timeAfter=10 * 3_600_000)
    _store(storage, first)
    assert _read(storage, "cgm")["timestamp_utc"].isna().all()

    assert "cgm" in _store(storage, later, [change])
    pieces = _read(storage, "cgm")
    whole = InMemoryStorage()
    _store(whole, first + later, [change])
    expected = _read(whole, "cgm")
    assert pieces["timestamp_utc"].notna().all()
    assert pieces["timestamp_utc"].tolist() == expected["timestamp_utc"].tolist()
    assert pieces["timestamp"].tolist() == expected["timestamp"].tolist()
    elapsed = pieces["timestamp_utc"].diff().iloc[1]
    assert elapsed == pd.Timedelta(minutes=65)  # 125 on the clock, 60 of them skipped

    # Nothing new to say, so nothing is written again.
    assert _store(storage, later, [change]) == []


def _bolus_part(code, seq, minutes, units):
    return raw(code, seq, at(minutes), bolusId=7, completionStatus=3, insulinDelivered=units,
               insulinRequested=units, iob=units)


def test_an_extended_bolus_stored_early_gets_its_second_part(storage):
    """2 U now and 3 U over the next two hours is one bolus of 5 U."""
    _store(storage, [_bolus_part(20, 1, 0, 2.0)])
    assert _store(storage, [_bolus_part(21, 2, 120, 3.0)]) == ["bolus"]
    row = _read(storage, "bolus").iloc[0]
    assert (row["insulin_units"], row["extended_units"]) == (5.0, 3.0)
    # The same window again must not add the second part twice.
    assert _store(storage, [_bolus_part(20, 1, 0, 2.0), _bolus_part(21, 2, 120, 3.0)]) == []
    assert _read(storage, "bolus")["insulin_units"].tolist() == [5.0]


def test_a_time_in_the_skipped_spring_hour_keeps_its_true_time(storage):
    """A pump not yet moved to summer time shows 02:30, which Los Angeles skips."""
    spring = [reading(1, datetime(2031, 3, 9, 2, 30), 100)]
    change = raw(13, 2, datetime(2031, 3, 9, 8), timePrior=8 * 3_600_000, timeAfter=9 * 3_600_000)
    _store(storage, spring, [change])
    before = _read(storage, "cgm")["timestamp_utc"].iloc[0]
    assert before == pd.Timestamp("2031-03-09 10:30", tz="UTC")

    autumn = raw(13, 9, datetime(2031, 11, 2, 9), timePrior=9 * 3_600_000, timeAfter=8 * 3_600_000)
    assert "cgm" in _store(storage, [reading(8, datetime(2031, 11, 2, 7), 100)], [change, autumn])
    assert _read(storage, "cgm")["timestamp_utc"].iloc[0] == before
