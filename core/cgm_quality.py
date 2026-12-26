"""The one CGM cleaning rule.

The ``cgm`` table keeps every value the pump logged. Metrics, detection and
charts call :func:`clean_cgm` instead of filtering for themselves.

Decision record: ``docs/decisions/0001-cgm-values.md``.
"""

from __future__ import annotations

import pandas as pd

__all__ = ["SENSOR_MAX", "SENSOR_MIN", "clean_cgm"]

# Dexcom's reporting range. A reading outside it counts as the nearest end.
SENSOR_MIN = 40.0
SENSOR_MAX = 400.0


def clean_cgm(
    cgm: pd.DataFrame,
    *,
    near_duplicate_seconds: float = 150,
    sensor_low: float = SENSOR_MIN,
    sensor_high: float = SENSOR_MAX,
) -> pd.DataFrame:
    """Return usable readings, sorted by time, with a numeric ``bg_mgdl``.

    * status ``high``, or a value over ``sensor_high``, becomes ``sensor_high``
    * status ``low``, or a value from 1 up to ``sensor_low``, becomes ``sensor_low``
    * status ``do_not_show`` is excluded
    * a zero with no status is excluded: it stands for a high or a low and
      nothing in the row says which
    * a reading less than ``near_duplicate_seconds`` after the previous one on
      the same pump is a second copy; the live copy wins over the backfilled

    The untouched value is kept in ``bg_mgdl_raw``.
    """
    out = cgm.copy()
    if out.empty or "bg_mgdl" not in out.columns:
        return out

    raw = pd.to_numeric(out["bg_mgdl"], errors="coerce").astype("float64")
    status = (
        out["glucose_status"]
        if "glucose_status" in out.columns
        else pd.Series(None, index=out.index, dtype="object")
    )
    value = raw.where(raw > 0).clip(sensor_low, sensor_high)
    value = value.mask(status == "low", sensor_low)
    value = value.mask(status == "high", sensor_high)
    value = value.mask(status == "do_not_show")

    out["bg_mgdl_raw"] = out["bg_mgdl"]
    out["bg_mgdl"] = value
    out = out[value.notna()]
    if "timestamp" not in out.columns or out.empty:
        return out.reset_index(drop=True)
    return _drop_near_duplicates(out, near_duplicate_seconds)


def _drop_near_duplicates(df: pd.DataFrame, seconds: float) -> pd.DataFrame:
    # The pump clock repeats an hour when it is set back, so use true time.
    has_utc = "timestamp_utc" in df.columns and df["timestamp_utc"].notna().all()
    when = pd.to_datetime(df["timestamp_utc" if has_utc else "timestamp"], utc=True)
    df = df.assign(_when=when).sort_values("_when", kind="stable").reset_index(drop=True)
    stamps = df.pop("_when").tolist()
    late = (
        df["backfilled"].fillna(False).astype(bool).tolist()
        if "backfilled" in df.columns
        else [False] * len(df)
    )
    pumps = df["pump_serial"].tolist() if "pump_serial" in df.columns else [None] * len(df)
    limit = pd.Timedelta(seconds=seconds)
    kept: list[int] = []
    last: dict[object, int] = {}  # pump -> position in ``kept``
    for i, (ts, is_late, pump) in enumerate(zip(stamps, late, pumps)):
        slot = last.get(pump)
        if slot is not None and ts - stamps[kept[slot]] < limit:
            if late[kept[slot]] and not is_late:
                kept[slot] = i
            continue
        last[pump] = len(kept)
        kept.append(i)
    return df.iloc[sorted(kept)].reset_index(drop=True)
