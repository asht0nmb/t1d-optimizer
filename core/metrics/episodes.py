"""Low and high glucose episodes. Definition: docs/decisions/0203."""

from __future__ import annotations

import numpy as np
import pandas as pd

from core.metrics.preprocess import GRID_MINUTES

_RUN = 15 // GRID_MINUTES  # consensus: 15 consecutive minutes to start and to end
_PROLONGED_MINUTES = 120.0
_NIGHT_END_HOUR = 6

EPISODE_COLUMNS = [
    "kind", "start", "end", "duration_minutes", "extreme_bg", "mean_bg",
    "prolonged", "nocturnal", "cut_by_gap",
]
_KINDS = {
    "low": lambda v: v < 70,
    "very_low": lambda v: v < 54,
    "high": lambda v: v > 180,
    "very_high": lambda v: v > 250,
}


def find_episodes(times: pd.DatetimeIndex, values: np.ndarray, *, tz: str) -> pd.DataFrame:
    """Return one row per episode from a gridded series (see ``to_grid``).

    ``times`` labels each point with the clock that decides the time of day.
    """
    local = times.tz_convert(tz)
    rows = []
    for kind, test in _KINDS.items():
        for first, last, cut in _runs(values, test):
            part = values[first:last]
            minutes = float((last - first) * GRID_MINUTES)
            start = local[first]
            rows.append(
                {
                    "kind": kind,
                    "start": start,
                    "end": start + pd.Timedelta(minutes=minutes),
                    "duration_minutes": minutes,
                    "extreme_bg": float(part.min() if "low" in kind else part.max()),
                    "mean_bg": float(part.mean()),
                    "prolonged": minutes >= _PROLONGED_MINUTES
                    if kind == "very_high"
                    else minutes > _PROLONGED_MINUTES,
                    "nocturnal": start.hour < _NIGHT_END_HOUR,
                    "cut_by_gap": cut,
                }
            )
    out = pd.DataFrame(rows, columns=EPISODE_COLUMNS)
    return out.sort_values(["start", "kind"]).reset_index(drop=True)


def _runs(values: np.ndarray, test) -> list[tuple[int, int, bool]]:
    """``(first, last_exclusive, cut_by_gap)`` for each qualifying run."""
    out = []
    n = len(values)
    known = ~np.isnan(values)
    with np.errstate(invalid="ignore"):
        past = test(values) & known
    start, i, count = None, 0, 0
    back = 0  # consecutive points on the normal side
    for i in range(n + 1):
        gap = i == n or not known[i]
        if gap:
            if start is not None:
                out.append((start, i - back, True))
            start, count, back = None, 0, 0
            continue
        if start is None:
            count = count + 1 if past[i] else 0
            if count == _RUN:
                start, back = i - _RUN + 1, 0
        elif past[i]:
            back = 0
        else:
            back += 1
            if back == _RUN:
                first = i - _RUN + 1
                opened_at_edge = start == 0 or not known[start - 1]
                out.append((start, first, opened_at_edge))
                start, count, back = None, 0, 0
    return out
