"""The pump log exactly as Tandem returns it: fetching, archiving, parsing.

tconnectsync's own ``pump_events`` throws away the contents of any code it has
no class for, and leaves out clock changes. Reading the response directly
keeps both, and saving it means later builder changes can be replayed without
another download.
"""

from __future__ import annotations

import gzip
import json
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable, Iterator

from tconnectsync.eventparser.generic import Event

from core.pump_clock import ClockChange

__all__ = ["RawArchive", "RawWindow", "clock_changes", "fetch_window", "parse_events"]

# The server refuses windows longer than about four weeks.
MAX_WINDOW_DAYS = 28

_TANDEM_EPOCH_DATE = date(2008, 1, 1)
_TIME_CHANGED, _DATE_CHANGED = 13, 14
# Identifies the account's device and is not needed to rebuild anything.
_DROPPED_KEYS = ("deviceAssignmentId",)


@dataclass
class RawWindow:
    """One response, with account identifiers removed."""

    events: list[dict[str, Any]] = field(default_factory=list)
    clock_changes: list[dict[str, Any]] = field(default_factory=list)


def _key(event: dict[str, Any]) -> tuple:
    return event.get("sequenceGroup"), event.get("sequenceNumber")


def _clean(event: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in event.items() if k not in _DROPPED_KEYS}


def _merge(into: list[dict], new: Iterable[dict], seen: set) -> None:
    for event in new:
        key = _key(event)
        if key not in seen:
            seen.add(key)
            into.append(_clean(event))


def fetch_window(api: Any, device_id: str, start: str, end: str) -> RawWindow:
    """Download every event code between two dates, inclusive."""
    out = RawWindow()
    seen_events: set = set()
    seen_changes: set = set()
    lo, last = date.fromisoformat(start), date.fromisoformat(end)
    while lo <= last:
        hi = min(lo + timedelta(days=MAX_WINDOW_DAYS - 1), last)
        resp = api.get_pump_logs(
            device_id, lo.isoformat(), hi.isoformat(), event_ids_filter=None
        )
        if not isinstance(resp, dict) or not isinstance(resp.get("events"), list):
            # An empty list is an answer. No list at all is a failed request,
            # and must not look like a stretch without events.
            raise ValueError("Tandem's reply has no list of events")
        _merge(out.events, resp["events"], seen_events)
        _merge(out.clock_changes, resp.get("clockChanges") or [], seen_changes)
        lo = hi + timedelta(days=1)
    return out


def parse_events(raw: Iterable[dict[str, Any]]) -> list[Any]:
    """Decode raw events with tconnectsync, keeping the contents alongside.

    Every returned event has ``props``: its raw contents, with lower-case keys.
    """
    out = []
    for item in raw:
        event = Event(item)
        event.props = {
            str(k).lower(): v for k, v in (item.get("eventProperties") or {}).items()
        }
        out.append(event)
    return out


def clock_changes(raw: Iterable[dict[str, Any]]) -> list[ClockChange]:
    """Turn raw time and date changes into before-and-after wall times.

    A time change gives milliseconds since midnight and a date change gives
    days since 2008-01-01; the other half comes from the event's own stamp.
    """
    out: list[ClockChange] = []
    for item in raw:
        props = item.get("eventProperties") or {}
        after = datetime.fromisoformat(item["pumpDateTime"]).replace(tzinfo=None)
        code = item.get("eventCode")
        if code == _TIME_CHANGED:
            shift = timedelta(milliseconds=props["timeAfter"] - props["timePrior"])
        elif code == _DATE_CHANGED:
            shift = timedelta(days=props["dateAfter"] - props["datePrior"])
        else:
            continue
        out.append(ClockChange(int(item["sequenceNumber"]), after - shift, after))
    return sorted(out, key=lambda c: c.seqnum)


class RawArchive:
    """Compressed raw windows on local disk, one folder per pump.

    Lives under ``data/`` (gitignored). It is never uploaded.
    """

    def __init__(self, root: Path | str = "data/raw") -> None:
        self.root = Path(root)

    def save(self, serial: str, start: str, end: str, window: RawWindow) -> Path:
        folder = self.root / serial
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{start}_{end}.json.gz"
        if path.exists():
            # Tandem may later return less than it once did, so a file only grows.
            kept = self._read(path)
            seen_events = {_key(e) for e in kept.events}
            seen_changes = {_key(c) for c in kept.clock_changes}
            _merge(kept.events, window.events, seen_events)
            _merge(kept.clock_changes, window.clock_changes, seen_changes)
            window = kept
        payload = {"events": window.events, "clockChanges": window.clock_changes}
        partial = path.with_suffix(".part")
        with gzip.open(partial, "wt", encoding="utf-8") as fh:
            json.dump(payload, fh)
        partial.replace(path)  # an interrupted save never leaves half a file
        return path

    def serials(self) -> list[str]:
        if not self.root.exists():
            return []
        return sorted(p.name for p in self.root.iterdir() if p.is_dir())

    def windows(self, serial: str) -> Iterator[RawWindow]:
        for path in sorted((self.root / serial).glob("*.json.gz")):
            yield self._read(path)

    @staticmethod
    def _read(path: Path) -> RawWindow:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            data = json.load(fh)
        return RawWindow(data["events"], data["clockChanges"])

    def load(self, serial: str) -> RawWindow:
        """Every archived window for one pump, without duplicates."""
        out = RawWindow()
        seen_events: set = set()
        seen_changes: set = set()
        for window in self.windows(serial):
            _merge(out.events, window.events, seen_events)
            _merge(out.clock_changes, window.clock_changes, seen_changes)
        out.events.sort(key=lambda e: (e.get("sequenceGroup") or 0, e["sequenceNumber"]))
        return out
