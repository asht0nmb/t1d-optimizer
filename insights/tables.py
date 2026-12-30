"""The one place that knows how stored tables are read for a review."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any, Mapping

import pandas as pd

from core.metrics.preprocess import CleaningCounts, clean_cgm
from core.metrics.settings import MetricSettings
from core.metrics.windows import window_bounds
from core.schema import TABLES

_NAMES = ("cgm", "requests", "bolus", "basal", "suspension", "pump_settings")
_LONG_AGO = dt.datetime(2000, 1, 1, tzinfo=dt.timezone.utc)
_TIME = {"suspension": "suspend_timestamp", "pump_settings": "captured_at"}
_SETTING_COLUMNS = {
    "start_minute", "basal_u_hr", "isf_mgdl_per_u", "carb_ratio_g_per_u",
    "target_bg_mgdl", "is_active", "captured_at",
}


@dataclass(frozen=True)
class Frames:
    """One period's data.

    ``raw`` holds stored tables, with a day before the period and two days
    after it, which the metric suite uses at the edges. ``glucose`` is a Series
    of cleaned mg/dL inside the period, on a five-minute grid in local time,
    holding only slots that have a reading.
    """

    raw: dict[str, pd.DataFrame]
    since: pd.Timestamp
    until: pd.Timestamp
    glucose: pd.Series
    settings: pd.DataFrame
    cleaning: CleaningCounts


def load(
    source: Any, *, end_date: dt.date, days: int, tz: str,
    metric_settings: MetricSettings = MetricSettings(),
) -> Frames:
    """Read the period from a ``Storage`` or a dict of frames."""
    since, until = window_bounds(end_date, days, tz=tz)
    # A pump counts as not worn after 24 hours without insulin (decision 0205), so a stop
    # on the last day needs the time after it to be judged.
    early, late = since - dt.timedelta(days=1), until + dt.timedelta(days=2)
    raw = {n: _read(source, n, early, late) for n in _NAMES}
    settings = raw.pop("pump_settings")
    if _SETTING_COLUMNS <= set(settings.columns):
        captured = pd.to_datetime(settings["captured_at"], utc=True).dt.tz_convert(tz)
        settings = settings.assign(captured_at=captured)
        settings = settings[captured < pd.Timestamp(until)]
    else:
        settings = pd.DataFrame()

    # Requests outside the period give no meals here; the previous meal still counts.
    cgm = _between(raw["cgm"], since, until)
    clean, counts = clean_cgm(cgm, metric_settings)
    # The pump's own clock, since patterns are about time of day and meals carry it.
    slot = clean["wall"].dt.floor("5min")  # in UTC: local flooring is ambiguous in autumn
    glucose = clean["bg"].groupby(slot).median()
    glucose.index = pd.DatetimeIndex(glucose.index).tz_convert(tz)
    return Frames(raw, pd.Timestamp(since), pd.Timestamp(until), glucose, settings, counts)


def _read(source: Any, name: str, since: dt.datetime, until: dt.datetime) -> pd.DataFrame:
    if name == "suspension":  # one that began long before can still run into the period
        table = _select(source, name, _LONG_AGO, until)
        if table.empty or "resume_timestamp" not in table.columns:
            return table
        resumed = pd.to_datetime(table["resume_timestamp"], utc=True)
        # No resume recorded: the metric suite decides how long it lasted.
        return table[resumed.isna() | (resumed > pd.Timestamp(since))]
    if name == "pump_settings":  # the latest snapshot may be from long before
        return _select(source, name, _LONG_AGO, until)
    return _select(source, name, since, until)


def _select(source: Any, name: str, since: dt.datetime, until: dt.datetime) -> pd.DataFrame:
    if isinstance(source, Mapping):
        return _between(source.get(name), since, until, _TIME.get(name, "timestamp"))
    if name not in TABLES:  # pump_settings does not exist in every version
        return pd.DataFrame()
    return source.read_table(name, since=since, until=until)


def _between(
    df: pd.DataFrame | None, since: dt.datetime, until: dt.datetime, column: str = "timestamp"
) -> pd.DataFrame:
    if df is None or df.empty or column not in df.columns:
        return pd.DataFrame()
    ts = pd.to_datetime(df[column], utc=True)
    return df.loc[(ts >= pd.Timestamp(since)) & (ts < pd.Timestamp(until))]
