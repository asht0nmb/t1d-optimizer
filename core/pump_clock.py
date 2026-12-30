"""Recover true instants from a pump clock that is set by hand.

The pump stamps every event with its own wall clock and no time zone. The
clock is changed for daylight saving, for travel and to fix mistakes, usually
late. Labelling every wall time with one home time zone therefore puts some
stretches at the wrong instant.

The pump logs each change with the time before and after, so the offset from
UTC in one stretch follows from the next one: moving the clock forward by an
hour moves the offset by an hour. :func:`build_segments` chains the changes,
then picks the single constant that makes the pump agree with the home time
zone for as much of the history as possible.

Decision record: ``docs/decisions/0002-pump-clock.md``.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Iterable
from zoneinfo import ZoneInfo

import pandas as pd

__all__ = [
    "ClockChange",
    "ClockSegment",
    "PumpClock",
    "build_segments",
    "changes_from_frame",
    "true_times",
]


@dataclass(frozen=True)
class ClockChange:
    """One clock change. ``wall_after`` is the pump's time just after it."""

    seqnum: int
    wall_before: datetime
    wall_after: datetime

    @property
    def shift(self) -> timedelta:
        return self.wall_after - self.wall_before


@dataclass(frozen=True)
class ClockSegment:
    """Events from ``start_seqnum`` up to the next segment share one offset."""

    start_seqnum: int
    utc_offset: timedelta


def _snap(offset: timedelta, grid_minutes: int, tolerance_minutes: int) -> timedelta:
    """Round to the time-zone grid when close; people set clocks a bit off."""
    minutes = offset.total_seconds() / 60.0
    nearest = round(minutes / grid_minutes) * grid_minutes
    if abs(minutes - nearest) <= tolerance_minutes:
        return timedelta(minutes=nearest)
    return offset


def _home_offset(wall: datetime, home: ZoneInfo) -> timedelta:
    return wall.replace(tzinfo=home).utcoffset() or timedelta(0)


def build_segments(
    changes: Iterable[ClockChange],
    home_timezone: str,
    *,
    snap_minutes: int = 15,
    snap_tolerance_minutes: int = 10,
) -> list[ClockSegment]:
    """Return the UTC offset of every stretch between clock changes.

    With no changes there is nothing to anchor, so the result is empty and
    callers get no corrected instant instead of a guessed one.
    """
    ordered = sorted(changes, key=lambda c: c.seqnum)
    if not ordered:
        return []
    home = ZoneInfo(home_timezone)

    def chain(anchor: int) -> list[timedelta]:
        # offsets[i] applies after ordered[i-1]; offsets[0] is before any change.
        offsets: list[timedelta] = [timedelta(0)] * (len(ordered) + 1)
        offsets[anchor] = _snap(
            _home_offset(ordered[anchor - 1].wall_after, home),
            snap_minutes, snap_tolerance_minutes,
        )
        for i in range(anchor, len(ordered)):
            offsets[i + 1] = _snap(
                offsets[i] + ordered[i].shift, snap_minutes, snap_tolerance_minutes
            )
        for i in range(anchor - 1, -1, -1):
            offsets[i] = _snap(
                offsets[i + 1] - ordered[i].shift, snap_minutes, snap_tolerance_minutes
            )
        return offsets

    def agreement(offsets: list[timedelta]) -> float:
        """Seconds of history after which the pump was set to home time."""
        total = 0.0
        for i in range(1, len(ordered) + 1):
            start = ordered[i - 1].wall_after
            if offsets[i] != _home_offset(start, home):
                continue
            if i < len(ordered):
                total += max((ordered[i].wall_before - start).total_seconds(), 0.0)
            else:
                total += 1.0  # open-ended: breaks ties toward the latest setting
        return total

    best = max(
        (chain(a) for a in range(1, len(ordered) + 1)), key=agreement
    )
    segments = [ClockSegment(-1, best[0])]
    segments += [
        ClockSegment(c.seqnum, off) for c, off in zip(ordered, best[1:])
    ]
    return segments


class PumpClock:
    """Convert ``(wall time, seqnum)`` to a UTC instant for one pump.

    ``home_timezone`` is the label for wall times. Without it they keep the
    zone they came with, which tconnectsync takes from an environment variable
    that defaults to New York.
    """

    def __init__(
        self, segments: Iterable[ClockSegment] = (), home_timezone: str | None = None
    ) -> None:
        self._home = ZoneInfo(home_timezone) if home_timezone else None
        self.segments = sorted(segments, key=lambda s: s.start_seqnum)
        self._starts = [s.start_seqnum for s in self.segments]

    def __bool__(self) -> bool:
        return bool(self.segments)

    def offset(self, seqnum: int | None) -> timedelta | None:
        if not self.segments or seqnum is None:
            return None
        return self.segments[bisect_right(self._starts, seqnum) - 1].utc_offset

    def label(self, wall: datetime) -> datetime:
        """The same clock reading, labelled with the home time zone."""
        return wall if self._home is None else wall.replace(tzinfo=self._home)

    def to_utc(self, wall: datetime | None, seqnum: int | None) -> pd.Timestamp:
        """``NaT`` when the wall time, the seqnum or the clock is unknown."""
        off = self.offset(seqnum)
        if wall is None or off is None or pd.isna(wall):
            return pd.NaT
        return pd.Timestamp(wall.replace(tzinfo=None) - off, tz="UTC")


def true_times(rows: pd.DataFrame, before: PumpClock, after: PumpClock) -> pd.Series:
    """``timestamp_utc`` for stored rows under a newer reading of the clock.

    Worked out from the pump's own time and the log position, so running it
    twice gives the same answer. The hour skipped in spring cannot be written in
    the home time zone and is stored an hour late; there ``before`` tells which
    hour the pump showed.
    """
    label = rows["timestamp"]
    if after._home is not None:
        label = label.dt.tz_convert(after._home)
    wall = label.dt.tz_localize(None)

    def offsets(clock: PumpClock) -> pd.Series:
        found = [clock.offset(None if pd.isna(s) else int(s)) for s in rows["seqnum"]]
        return pd.Series(pd.to_timedelta(found), index=rows.index)

    hour = pd.Timedelta(hours=1)
    if after._home is not None and "timestamp_utc" in rows:
        skipped = (wall - hour).dt.tz_localize(
            after._home, nonexistent="NaT", ambiguous=False
        ).isna() & wall.notna()
        if skipped.any():
            old = pd.to_datetime(rows["timestamp_utc"], utc=True).dt.tz_localize(None)
            wall = wall.mask(skipped & (old + offsets(before) == wall - hour), wall - hour)
    return (wall - offsets(after)).dt.tz_localize("UTC")


def changes_from_frame(df: pd.DataFrame | None) -> list[ClockChange]:
    """Read :class:`ClockChange` rows back from a ``pump_clock_changes`` frame."""
    if df is None or df.empty:
        return []
    return [
        ClockChange(
            int(s),
            pd.Timestamp(b).to_pydatetime().replace(tzinfo=None),
            pd.Timestamp(a).to_pydatetime().replace(tzinfo=None),
        )
        for s, b, a in zip(df["seqnum"], df["wall_before"], df["wall_after"])
    ]
