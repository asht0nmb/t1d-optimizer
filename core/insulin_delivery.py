"""The one calculation of delivered basal insulin.

The ``basal`` table is a stream of commanded rates. A rate only says what was
delivered until the next command, and only while the pump was delivering.
:func:`basal_segments` cuts each rate at the next command, at any suspension,
and at a maximum hold time, after which delivery is unknown.

Decision record: ``docs/decisions/0003-delivered-basal.md``.
"""

from __future__ import annotations

import pandas as pd

__all__ = [
    "SEGMENT_COLUMNS",
    "basal_segments",
    "basal_summary",
    "has_true_times",
    "suspension_intervals",
]

SEGMENT_COLUMNS = ["start", "end", "state", "rate_u_per_hr", "units"]


def has_true_times(basal: pd.DataFrame | None, suspension: pd.DataFrame | None) -> bool:
    """True when every command, suspend and logged resume has its true instant.

    Mixing true instants with wall clock times would put a suspension over the
    wrong commands, so it is all or nothing.
    """
    if basal is not None and not basal.empty:
        if "timestamp_utc" not in basal.columns or basal["timestamp_utc"].isna().any():
            return False
    if suspension is not None and not suspension.empty:
        for name in ("suspend_timestamp", "resume_timestamp"):
            if f"{name}_utc" not in suspension.columns:
                return False
            if (suspension[name].notna() & suspension[f"{name}_utc"].isna()).any():
                return False
    return True


def suspension_intervals(
    suspension: pd.DataFrame | None,
    open_end: pd.Timestamp,
    delivering_at: pd.Series | None = None,
    use_utc: bool | None = None,
) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """Merged, sorted intervals during which the pump delivered nothing.

    An open suspension ends at the first later instant in ``delivering_at``
    (commands above zero), because some stored ones were resumed but never
    closed. Without one it runs to ``open_end``. A resume whose suspend was never
    logged has no known start, so it contributes no interval.
    """
    if suspension is None or suspension.empty:
        return []
    df = suspension
    if "pairing_status" in df.columns:
        df = df[df["pairing_status"] != "resume_only"]
    if df.empty:
        return []
    if use_utc is None:
        use_utc = has_true_times(None, df)
    suffix = "_utc" if use_utc else ""
    starts = pd.to_datetime(df[f"suspend_timestamp{suffix}"], utc=True)
    ends = pd.to_datetime(df[f"resume_timestamp{suffix}"], utc=True)
    commands = None if delivering_at is None else delivering_at.sort_values().reset_index(drop=True)

    def close(start: pd.Timestamp) -> pd.Timestamp:
        if commands is not None:
            i = int(commands.searchsorted(start, side="right"))
            if i < len(commands):
                return commands.iloc[i]
        return open_end

    merged: list[tuple[pd.Timestamp, pd.Timestamp]] = []
    pairs = [
        (a, close(a) if pd.isna(b) else b) for a, b in zip(starts, ends) if pd.notna(a)
    ]
    for start, end in sorted(pairs):
        if end <= start:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def basal_segments(
    basal: pd.DataFrame | None,
    suspension: pd.DataFrame | None,
    start: pd.Timestamp,
    end: pd.Timestamp,
    *,
    max_hold_minutes: float = 15.0,
) -> pd.DataFrame:
    """Split ``[start, end)`` for one pump into delivered, suspended and unknown.

    Pass rows from a little before ``start`` so the rate already running at
    ``start`` is known. A zero rate marked ``suspended`` holds until the next
    command, since a stopped pump logs nothing new. ``units`` is empty for unknown segments: an unknown
    amount is not zero.
    """
    start = pd.Timestamp(start).tz_convert("UTC")
    end = pd.Timestamp(end).tz_convert("UTC")
    rows: list[tuple] = []
    if end <= start:
        return pd.DataFrame(rows, columns=SEGMENT_COLUMNS)

    running: list[tuple[pd.Timestamp, pd.Timestamp, float, bool]] = []
    delivering_at = None
    use_utc = has_true_times(basal, suspension)
    if basal is not None and not basal.empty:
        at = basal["timestamp_utc" if use_utc else "timestamp"]
        df = basal.assign(_at=pd.to_datetime(at, utc=True))
        order = ["_at"] + (["seqnum"] if "seqnum" in df.columns else [])
        df = df.sort_values(order, kind="stable").drop_duplicates("_at", keep="last")
        hold = pd.Timedelta(minutes=max_hold_minutes)
        ats = df["_at"].tolist()
        rates = df["commanded_rate"].astype(float)
        delivering_at = df.loc[rates > 0, "_at"]
        stopped = (
            (rates == 0) & (df["rate_source"] == "suspended").fillna(False).astype(bool)
            if "rate_source" in df.columns
            else rates != rates
        )
        for i, (at, rate, off) in enumerate(zip(ats, rates, stopped)):
            until = at + hold
            if i + 1 < len(ats):
                until = ats[i + 1] if off else min(until, ats[i + 1])
            lo, hi = max(at, start), min(until, end)
            if hi > lo:
                running.append((lo, hi, rate, off))

    stops = [
        (max(a, start), min(b, end))
        for a, b in suspension_intervals(suspension, end, delivering_at, use_utc)
        if min(b, end) > max(a, start)
    ]

    cuts = sorted({start, end, *(t for r in running for t in r[:2]),
                   *(t for s in stops for t in s)})
    r = s = 0
    for lo, hi in zip(cuts, cuts[1:]):
        while s < len(stops) and stops[s][1] <= lo:
            s += 1
        while r < len(running) and running[r][1] <= lo:
            r += 1
        if s < len(stops) and stops[s][0] <= lo:
            rows.append((lo, hi, "suspended", 0.0, 0.0))
        elif r < len(running) and running[r][0] <= lo:
            rate = running[r][2]
            if running[r][3]:
                rows.append((lo, hi, "suspended", 0.0, 0.0))
                continue
            hours = (hi - lo).total_seconds() / 3600.0
            rows.append((lo, hi, "delivering", rate, rate * hours))
        else:
            rows.append((lo, hi, "unknown", float("nan"), float("nan")))
    return pd.DataFrame(rows, columns=SEGMENT_COLUMNS)


def basal_summary(segments: pd.DataFrame) -> dict[str, float]:
    """Totals for a window: known units, and minutes in each state."""
    out = {"units": 0.0, "delivering_minutes": 0.0,
           "suspended_minutes": 0.0, "unknown_minutes": 0.0}
    if segments.empty:
        return out
    minutes = (segments["end"] - segments["start"]).dt.total_seconds() / 60.0
    for state in ("delivering", "suspended", "unknown"):
        out[f"{state}_minutes"] = float(minutes[segments["state"] == state].sum())
    out["units"] = float(segments["units"].sum(skipna=True))
    return out
