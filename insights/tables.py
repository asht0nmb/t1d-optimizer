"""The one place that knows stored table and column names.

Everything downstream uses the frames returned here, so a rename in the data
layer is a change to this file only.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any, Mapping

import pandas as pd

from core.metrics.windows import window_bounds

# CGM sensors report 40 to 400 mg/dL. Zeros are sentinels in the stored data.
_BG_MIN, _BG_MAX = 40, 400
# What a reading marked beyond the sensor's range counts as (schema v5).
_BEYOND = {"high": 401, "low": 39}
_NAMES = ("cgm", "requests", "bolus", "suspension", "events", "pump_settings")
_TIME = {"suspension": "suspend_timestamp", "pump_settings": "captured_at"}
_SETTING_COLUMNS = {
    "start_minute", "basal_u_hr", "isf_mgdl_per_u", "carb_ratio_g_per_u",
    "target_bg_mgdl", "is_active", "captured_at",
}


@dataclass(frozen=True)
class Frames:
    """Period data in local time.

    ``glucose`` is a Series of mg/dL on a five-minute grid, indexed by local
    timestamp, holding only slots that have a reading.
    """

    raw_cgm: pd.DataFrame
    glucose: pd.Series
    requests: pd.DataFrame
    suspension: pd.DataFrame
    settings: pd.DataFrame
    ignored_readings: int


def load(source: Any, *, end_date: dt.date, days: int, tz: str) -> Frames:
    """Read the period from a ``Storage`` or a dict of frames."""
    since, until = window_bounds(end_date, days, tz=tz)
    # A meal late on the last day is followed only to the end of the period, so
    # nothing outside [since, until) is read, except settings (latest wins).
    frames = {n: _read(source, n, since, until) for n in _NAMES}
    cgm = frames["cgm"]
    glucose, ignored = _grid(cgm, tz)
    requests = _local(frames["requests"], "timestamp", tz)
    suspension = _local(frames["suspension"], "suspend_timestamp", tz)
    if "resume_timestamp" in suspension:
        suspension = suspension.assign(
            resume_timestamp=pd.to_datetime(
                suspension["resume_timestamp"], utc=True
            ).dt.tz_convert(tz)
        )
    settings = _local(frames["pump_settings"], "captured_at", tz)
    if not _SETTING_COLUMNS <= set(settings.columns):
        settings = pd.DataFrame()
    return Frames(cgm, glucose, requests, suspension, settings, ignored)


def _read(source: Any, name: str, since: dt.datetime, until: dt.datetime) -> pd.DataFrame:
    column = _TIME.get(name, "timestamp")
    if isinstance(source, Mapping):
        df = source.get(name)
        if df is None or df.empty or column not in df.columns:
            return pd.DataFrame()
        ts = pd.to_datetime(df[column], utc=True)
        keep = ts < pd.Timestamp(until)
        if name != "pump_settings":
            keep &= ts >= pd.Timestamp(since)
        return df.loc[keep]
    from core.schema import TABLES

    if name not in TABLES:  # pump_settings does not exist in every version
        return pd.DataFrame()
    if name == "pump_settings":
        since = dt.datetime(2000, 1, 1, tzinfo=dt.timezone.utc)
    return source.read_table(name, since=since, until=until)


def _local(df: pd.DataFrame, column: str, tz: str) -> pd.DataFrame:
    if df.empty or column not in df.columns:
        return pd.DataFrame()
    ts = pd.to_datetime(df[column], utc=True).dt.tz_convert(tz)
    return df.assign(**{column: ts}).sort_values(column).reset_index(drop=True)


def _grid(cgm: pd.DataFrame, tz: str) -> tuple[pd.Series, int]:
    if cgm.empty or "bg_mgdl" not in cgm.columns:
        return pd.Series(dtype=float, index=pd.DatetimeIndex([], tz=tz)), 0
    bg = pd.to_numeric(cgm["bg_mgdl"], errors="coerce")
    ok = bg.between(_BG_MIN, _BG_MAX)
    if "glucose_status" in cgm.columns:
        status = cgm["glucose_status"]
        bg = bg.where(~status.isin(list(_BEYOND)), status.map(_BEYOND))
        ok = (ok | status.isin(list(_BEYOND))) & (status != "do_not_show")
    # Floor in UTC: flooring local time is ambiguous in the repeated DST hour.
    slot = pd.to_datetime(cgm.loc[ok, "timestamp"], utc=True).dt.floor("5min")
    series = bg[ok].astype(float).groupby(slot.to_numpy()).median()
    # One fixed resolution: joins in core.metrics fail when resolutions differ.
    series.index = pd.DatetimeIndex(series.index, tz="UTC").as_unit("us").tz_convert(tz)
    return series, int((~ok).sum())
