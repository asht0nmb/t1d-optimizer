"""Daily insulin and carb totals. Definition: docs/decisions/0205."""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd

from core.insulin_delivery import basal_segments, has_true_times
from core.metrics.settings import MetricSettings
from core.metrics.windows import local_day_bounds

DAILY_COLUMNS = [
    "date", "basal_units", "bolus_units", "auto_bolus_units", "total_units",
    "carbs_g", "basal_unknown_minutes", "zero_basal_minutes", "two_pump_minutes",
    "repeated_minutes", "complete",
]


def _ns(series: pd.Series) -> np.ndarray:
    return pd.to_datetime(series, utc=True).dt.as_unit("ns").astype("int64").to_numpy()


def _usable(df: pd.DataFrame | None, *columns: str) -> bool:
    return df is not None and not df.empty and set(columns) <= set(df.columns)


def _basal_segments(frames, since, until, settings: MetricSettings) -> pd.DataFrame:
    """Known delivery of every pump on ``[since, until)``, on the pumps' own clocks.

    Lengths are measured in true time when it is stored. Each stretch is then
    placed by what the pump's clock showed at its start.
    """
    empty = pd.DataFrame(columns=["pump", "start", "end", "rate"])
    basal, suspension = frames.get("basal"), frames.get("suspension")
    if not _usable(basal, "timestamp", "commanded_rate"):
        return empty
    basal = basal.dropna(subset=["timestamp", "commanded_rate"])
    basal = basal.assign(
        _pump=basal["pump_serial"] if "pump_serial" in basal.columns else "",
        _wall=pd.to_datetime(basal["timestamp"], utc=True),
    )
    # A clock can be off by up to 14 hours, so look a day past both ends.
    lo, hi = since - pd.Timedelta(days=1), until + pd.Timedelta(days=1)
    near = basal[(basal["_wall"] >= lo) & (basal["_wall"] < hi)]
    if near.empty:
        return empty
    sus = _suspensions(suspension, hi)
    true_time = has_true_times(near, sus)
    suffix = "_utc" if true_time else ""
    basal = basal.assign(timestamp=pd.to_datetime(basal[f"timestamp{suffix}"], utc=True))
    basal = basal.dropna(subset=["timestamp"]).drop(columns="timestamp_utc", errors="ignore")
    basal = basal.sort_values("timestamp", kind="stable")
    delivering = basal[basal["commanded_rate"].astype(float) > 0]
    if sus is not None:
        sus = _close(sus, suffix, delivering["timestamp"], settings.basal_max_hold_minutes)

    parts = []
    for pump, rows in basal.groupby("_pump", sort=False):
        rows = _around(rows, lo, hi)
        own = sus
        if sus is not None and "pump_serial" in sus.columns and "pump_serial" in basal.columns:
            own = sus[sus["pump_serial"] == pump]
        seg = basal_segments(rows, own, lo, hi, max_hold_minutes=settings.basal_max_hold_minutes)
        seg = seg[seg["state"] != "unknown"]
        if seg.empty:
            continue
        start, end = _ns(seg["start"]), _ns(seg["end"])
        # A stopped pump says nothing once another one is delivering.
        others = _ns(delivering.loc[delivering["_pump"] != pump, "timestamp"])
        if len(others):
            i = np.searchsorted(others, start, side="right")
            takeover = np.where(i < len(others), others[np.minimum(i, len(others) - 1)], end)
            stopped = (seg["state"] == "suspended").to_numpy()
            end = np.where(stopped, np.minimum(end, takeover), end)
        at = _ns(rows["timestamp"])
        behind = at - _ns(rows["_wall"])
        shift = behind[np.maximum(np.searchsorted(at, start, side="right") - 1, 0)]
        rate = seg["rate_u_per_hr"].to_numpy(dtype=float)
        parts.append(
            pd.DataFrame({"pump": pump, "start": start - shift, "end": end - shift, "rate": rate})
        )
    return pd.concat(parts, ignore_index=True) if parts else empty


def _suspensions(suspension: pd.DataFrame | None, hi: pd.Timestamp) -> pd.DataFrame | None:
    if not _usable(suspension, "suspend_timestamp", "resume_timestamp"):
        return None
    start = pd.to_datetime(suspension["suspend_timestamp"], utc=True)
    return suspension[start < hi]


def _close(sus, suffix: str, delivering_at: pd.Series, hold_minutes: float) -> pd.DataFrame:
    """Give open suspensions an end: the next delivery by any pump.

    With no delivery after it, a suspension is known only for the hold time. The
    record may simply have stopped, and that must not read as days of no insulin.
    """
    start = pd.to_datetime(sus[f"suspend_timestamp{suffix}"], utc=True)
    end = pd.to_datetime(sus[f"resume_timestamp{suffix}"], utc=True)
    times = pd.DatetimeIndex(delivering_at)
    after = [
        times[i] if pd.notna(t) and (i := times.searchsorted(t, side="right")) < len(times)
        else t + pd.Timedelta(minutes=hold_minutes)
        for t in start
    ]
    end = end.where(end.notna(), pd.Series(after, index=sus.index, dtype=start.dtype))
    keep = sus.drop(
        columns=["suspend_timestamp_utc", "resume_timestamp_utc"], errors="ignore"
    )
    return keep.assign(suspend_timestamp=start, resume_timestamp=end)


def _around(rows: pd.DataFrame, lo: pd.Timestamp, hi: pd.Timestamp) -> pd.DataFrame:
    """Rows in ``[lo, hi)`` plus the nearest one on each side, already sorted by time."""
    t = _ns(rows["timestamp"])
    first, last = np.searchsorted(t, [lo.as_unit("ns").value, hi.as_unit("ns").value])
    return rows.iloc[max(first - 1, 0) : last + 1]


def _covered(start: np.ndarray, end: np.ndarray) -> float:
    """Length of the union of intervals, so two pumps are not counted twice."""
    total, reach = 0, None
    for lo, hi in sorted(zip(start.tolist(), end.tolist())):
        if reach is None or lo > reach:
            total, reach = total + hi - lo, hi
        elif hi > reach:
            total, reach = total + hi - reach, hi
    return float(total)


def _idle(seg: pd.DataFrame, doses: np.ndarray, idle_hours: float) -> np.ndarray:
    """True for segments in long stretches in which no pump gave any insulin.

    A pump that is not worn goes on logging a rate of zero, or falls silent with
    a stop as its last record. Between two moments
    of delivery, zeros reaching over ``idle_hours`` or more mean nobody wore it,
    so they say nothing about the insulin taken.
    """
    start, end = seg["start"].to_numpy(dtype="int64"), seg["end"].to_numpy(dtype="int64")
    off = seg["rate"].to_numpy(dtype=float) == 0
    given = np.sort(np.concatenate([start[~off], doses]))
    stretch = pd.Series(np.searchsorted(given, start[off], side="right"))
    reach = pd.Series(end[off]).groupby(stretch).transform("max") - pd.Series(
        start[off]
    ).groupby(stretch).transform("min")
    idle = np.zeros(len(seg), dtype=bool)
    idle[off] = (reach >= idle_hours * 3.6e12).to_numpy()
    return idle


def _doses(bolus: pd.DataFrame | None) -> np.ndarray:
    if not _usable(bolus, "timestamp", "insulin_units"):
        return np.array([], dtype="int64")
    given = pd.to_numeric(bolus["insulin_units"], errors="coerce") > 0
    return _ns(bolus.loc[given & bolus["timestamp"].notna(), "timestamp"])


def not_worn(
    frames: dict[str, pd.DataFrame], *, days: list[dt.date], tz: str, settings: MetricSettings
) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """Stretches ``daily_insulin`` treats as no pump worn, for the same ``days``.

    On the pump's clock, and up to a day past either end of the period.
    """
    since, until = (
        pd.Timestamp(local_day_bounds(days[0], tz=tz)[0]),
        pd.Timestamp(local_day_bounds(days[-1], tz=tz)[1]),
    )
    seg = _basal_segments(frames, since, until, settings)
    if seg.empty:
        return []
    seg = seg[_idle(seg, _doses(frames.get("bolus")), settings.pump_idle_hours)]
    out: list[list[int]] = []
    for a, b in sorted(zip(seg["start"].astype("int64"), seg["end"].astype("int64"))):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(pd.Timestamp(a, unit="ns", tz="UTC"), pd.Timestamp(b, unit="ns", tz="UTC")) for a, b in out]


def _repeated_hours(basal: pd.DataFrame | None, limit: int) -> np.ndarray:
    """Start of each clock hour one pump ran twice, once per pump and hour.

    A pump whose clock is set back writes twice the usual commands in the hours
    it goes through again.
    """
    if not _usable(basal, "timestamp"):
        return np.array([], dtype="int64")
    hour = pd.to_datetime(basal["timestamp"], utc=True).dt.floor("h")
    pump = basal["pump_serial"] if "pump_serial" in basal.columns else pd.Series("", basal.index)
    count = hour.groupby([pump, hour]).size()
    return pd.DatetimeIndex(count.index[count > limit].get_level_values(1)).as_unit("ns").asi8


def _log_reach(at: np.ndarray, tz: str) -> tuple[int, int]:
    """From the start of a log's first local day to the end of its last one.

    A log says nothing about days before it starts or after it stops.
    """
    at = at[at != pd.NaT.value]
    if not len(at):
        return 0, 0
    first, last = (
        pd.Timestamp(t, unit="ns", tz="UTC").tz_convert(tz).date() for t in (at.min(), at.max())
    )
    return (
        pd.Timestamp(local_day_bounds(first, tz=tz)[0]).value,
        pd.Timestamp(local_day_bounds(last, tz=tz)[1]).value,
    )


def daily_insulin(
    frames: dict[str, pd.DataFrame],
    *,
    days: list[dt.date],
    tz: str,
    settings: MetricSettings,
) -> pd.DataFrame:
    """One row per local day; ``days`` must be consecutive.

    ``complete`` marks days whose basal record is fit for averaging and that hold
    no dose of unknown size. Units and carbs are NaN when the records needed to
    know them are missing, never zero. That includes days the bolus or request log
    passed in does not reach, so an average also has to skip NaN.
    """
    since, until = (
        pd.Timestamp(local_day_bounds(days[0], tz=tz)[0]),
        pd.Timestamp(local_day_bounds(days[-1], tz=tz)[1]),
    )
    seg = _basal_segments(frames, since, until, settings)
    bolus, requests = frames.get("bolus"), frames.get("requests")
    if not seg.empty:
        seg = seg[~_idle(seg, _doses(bolus), settings.pump_idle_hours)]
    seg_start, seg_end = seg["start"].to_numpy(dtype="int64"), seg["end"].to_numpy(dtype="int64")
    rate, seg_pump = seg["rate"].to_numpy(dtype=float), seg["pump"].to_numpy()
    repeated = _repeated_hours(frames.get("basal"), settings.repeated_hour_commands)
    bolus_ns = units = auto = None
    bolus_from = bolus_to = carbs_from = carbs_to = 0
    if _usable(bolus, "timestamp", "insulin_units"):
        bolus_ns = _ns(bolus["timestamp"])
        bolus_from, bolus_to = _log_reach(bolus_ns, tz)
        units = pd.to_numeric(bolus["insulin_units"], errors="coerce").to_numpy(dtype=float)
        # NaN where the label is missing, so an unlabelled dose makes the day unknown
        auto = np.where(units == 0, 0.0, units * _auto_flag(bolus, requests))
    carb_ns = carbs = None
    if _usable(requests, "timestamp", "carbs_g"):
        carb_ns = _ns(requests["timestamp"])
        carbs_from, carbs_to = _log_reach(carb_ns, tz)
        carbs = pd.to_numeric(requests["carbs_g"], errors="coerce").fillna(0).to_numpy(float)

    rows = []
    for day in days:
        lo, hi = (pd.Timestamp(t).value for t in local_day_bounds(day, tz=tz))
        a, b = np.maximum(seg_start, lo), np.minimum(seg_end, hi)
        inside = b > a
        a, b, r, pump = a[inside], b[inside], rate[inside], seg_pump[inside]
        basal_units = float((r * (b - a)).sum() / 3.6e12)
        known_min = _covered(a, b) / 60e9
        on = r > 0
        zero_min = known_min - _covered(a[on], b[on]) / 60e9
        per_pump = sum(_covered(a[on & (pump == p)], b[on & (pump == p)]) for p in set(pump))
        two_pumps = per_pump / 60e9 - _covered(a[on], b[on]) / 60e9
        length = (hi - lo) / 60e9
        repeated_min = 60.0 * np.count_nonzero((repeated >= lo) & (repeated < hi))

        bolus_units = auto_units = np.nan
        bolus_logged = bolus_from <= lo < bolus_to
        if bolus_logged:
            m = (bolus_ns >= lo) & (bolus_ns < hi)
            bolus_units, auto_units = float(units[m].sum()), float(auto[m].sum())
        carbs_g = np.nan
        if carbs_from <= lo < carbs_to:
            carbs_g = float(carbs[(carb_ns >= lo) & (carb_ns < hi)].sum())
        rows.append(
            {
                "date": day,
                "basal_units": basal_units,
                "bolus_units": bolus_units,
                "auto_bolus_units": auto_units,
                "total_units": basal_units + bolus_units,
                "carbs_g": carbs_g,
                "basal_unknown_minutes": max(length - known_min, 0.0),
                "zero_basal_minutes": zero_min,
                "two_pump_minutes": two_pumps,
                "repeated_minutes": repeated_min,
                "complete": bool(
                    100 * known_min / length >= settings.insulin_day_min_known_pct
                    and 100 * repeated_min / length <= 100 - settings.insulin_day_min_known_pct
                    and two_pumps <= settings.basal_max_hold_minutes
                    and (not bolus_logged or np.isfinite(bolus_units))
                ),
            }
        )
    return pd.DataFrame(rows, columns=DAILY_COLUMNS)


def _auto_flag(bolus: pd.DataFrame, requests: pd.DataFrame | None) -> np.ndarray:
    """1 for automatic, 0 for the user's own, NaN when no request says which."""
    unknown = np.full(len(bolus), np.nan)
    if not _usable(requests, "bolus_source", "bolus_id") or "bolus_id" not in bolus.columns:
        return unknown
    keys = [
        k for k in ("pump_serial", "bolus_id") if k in bolus.columns and k in requests.columns
    ]
    labels = requests.dropna(subset=["bolus_source"]).drop_duplicates(keys, keep="last")
    source = bolus[keys].merge(labels[[*keys, "bolus_source"]], on=keys, how="left")["bolus_source"]
    return (source == "auto").astype(float).where(source.notna()).to_numpy(dtype=float)
