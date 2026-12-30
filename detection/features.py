"""Daily feature aggregation for clustering (plan §2.4).

`daily_features(frames, date, config)` slices the seven normalized/enriched
frames to a single day in the configured timezone and returns a dict of
14 features plus a ``date`` key (16 fields total) suitable for the Task 2.5
KMeans clustering pipeline.

Source-agnostic: no imports from ``ingestion/``; never references
tconnectsync. Every threshold comes from ``AppConfig``.

Documented choices (plan left these open):

* **Empty-frame defaults.** Counts/sums (``total_daily_insulin``,
  ``meal_count``, ``total_carbs_g``, ``alarm_count``,
  ``suspension_minutes``, ``out_of_range_minutes``) are ``0`` when their
  source frame is missing or empty. Ratios/means (``tir_*``,
  ``time_*``, ``mean_bg``, ``std_bg``, ``cv_bg``, ``basal_bolus_ratio``,
  ``overnight_dip``, ``mean_postprandial_peak``) are ``NaN`` — they are
  undefined, not zero.
* **``std_bg`` uses ``ddof=0``** (population std). Rationale: a single
  day is the whole population we care about for that day; ddof=1 would
  require ``n > 1`` and produce NaN on single-reading days. ``cv_bg``
  therefore matches the "pandas .std(ddof=0)" convention.
* **Ongoing CGM gaps** (``ongoing=True``, ``end_ts`` NaT) are treated as
  ending at the end of the slicing window for today's overlap
  calculation. This avoids dropping the last minutes of a live gap at
  run time.
* **Basal** comes from ``core.insulin_delivery``: nothing is counted
  while the pump was suspended or had no basal record.
* **Meals** are requests with carbs entered.
* **Overnight dip windows** (04:00–06:00 minus 00:00–02:00) are
  hardcoded per plan v1 simplification. They could move to
  ``AppConfig`` when the dip definition itself evolves.
* **``mean_postprandial_peak`` anchor.** The baseline BG at the bolus
  timestamp comes from the nearest CGM reading at or before the bolus
  (10-minute tolerance) — *not* ``requests.bg_mgdl``, which is a
  finger-stick value and often 0/missing. Meal rows without a nearby
  CGM anchor are skipped; if no meal rows remain, the feature is NaN.
"""

from __future__ import annotations

from datetime import date as _date
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from core.bolus_labels import is_meal
from core.cgm_quality import clean_cgm as clean_cgm_rows
from core.metrics.cgm_metrics import time_in_range
from core.metrics.insulin import daily_insulin
from core.metrics.settings import MetricSettings
from core.metrics.windows import local_day_bounds
from detection.config import AppConfig
from detection.readings import glucose_values

__all__ = ["daily_features"]


_BG_ANCHOR_TOLERANCE_MIN = 10.0
_POSTPRANDIAL_WINDOW_MIN = 120.0

# v1: hardcoded overnight dip windows (documented above).
_DIP_MORNING_START_HOUR = 4
_DIP_MORNING_END_HOUR = 6
_DIP_EARLY_START_HOUR = 0
_DIP_EARLY_END_HOUR = 2


def daily_features(
    frames: dict[str, pd.DataFrame],
    date: _date,
    config: AppConfig,
) -> dict:
    """Return one row of daily features for the given ``date``.

    See module docstring for semantics and documented defaults.
    """
    # Local midnight to local midnight: 23 or 25 hours on clock-change days.
    since, until = local_day_bounds(date, tz=config.timezone)
    tz = ZoneInfo(config.timezone)
    day_start = pd.Timestamp(since).tz_convert(tz)
    day_end = pd.Timestamp(until).tz_convert(tz)

    cgm = _slice(frames.get("cgm"), "timestamp", day_start, day_end)
    if "bg_mgdl" in cgm.columns:
        # The shared value rule (docs/decisions/0200): status applied, values
        # held to the sensor range, zeros with no status dropped.
        sensor = MetricSettings.from_config(config)
        cgm = clean_cgm_rows(cgm, sensor_low=sensor.sensor_low, sensor_high=sensor.sensor_high)
    bolus = _slice(frames.get("bolus"), "timestamp", day_start, day_end)
    basal = frames.get("basal")
    requests = _slice(frames.get("requests"), "timestamp", day_start, day_end)
    alarms = _slice(frames.get("alarms"), "timestamp", day_start, day_end)
    # Suspension + cgm_gaps use interval overlap; we keep the full frames
    # and compute overlap minutes against the day window.
    suspension = frames.get("suspension")
    cgm_gaps = frames.get("cgm_gaps")

    feats: dict = {"date": date}
    feats.update(_cgm_features(cgm, config))
    settings = MetricSettings.from_config(config)
    feats.update(_insulin_features(frames, bolus, date, config.timezone, settings))
    feats.update(_meal_features(requests))
    feats["overnight_dip"] = _overnight_dip(cgm, day_start)
    feats["mean_postprandial_peak"] = _postprandial_peak(cgm, requests)
    feats["alarm_count"] = _alarm_count(alarms)
    feats["suspension_minutes"] = _suspension_minutes(
        suspension, basal, day_start, day_end, settings.basal_max_hold_minutes
    )
    feats["out_of_range_minutes"] = _out_of_range_minutes(
        cgm_gaps, day_start, day_end
    )
    return feats


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _slice(
    df: pd.DataFrame | None,
    ts_col: str,
    day_start: pd.Timestamp,
    day_end: pd.Timestamp,
) -> pd.DataFrame:
    """Return rows whose ``ts_col`` lies in ``[day_start, day_end)``.

    Tolerant of ``None`` or empty frames; returns empty copies in those
    cases. The comparison is tz-aware: ``day_start`` / ``day_end`` are
    tz-aware and the frames' tz-aware columns compare correctly even
    when zones differ (pandas aligns on instants).
    """
    if df is None or df.empty or ts_col not in df.columns:
        return df if df is not None else pd.DataFrame()
    ts = df[ts_col]
    mask = (ts >= day_start) & (ts < day_end)
    return df.loc[mask]


def _cgm_features(cgm: pd.DataFrame, config: AppConfig) -> dict:
    if cgm is None or cgm.empty or "bg_mgdl" not in cgm.columns:
        return {
            "tir_70_180": float("nan"),
            "time_below_70": float("nan"),
            "time_above_180": float("nan"),
            "time_above_250": float("nan"),
            "mean_bg": float("nan"),
            "std_bg": float("nan"),
            "cv_bg": float("nan"),
        }

    # The shared cleaning rule (docs/decisions/0200): status, sensor range,
    # zeros, and copies of one reading.
    bg = glucose_values(cgm, config).to_numpy()
    if bg.size == 0:
        return _cgm_features(cgm.iloc[0:0], config)

    low = config.bg_targets.low
    high = config.bg_targets.high
    severe_high = 250

    total = float(bg.size)
    # TIR delegates to the shared core metric (percent → fraction). The
    # below/above/severe bands keep their config-driven cut points + the
    # hardcoded 250 severe edge, which the fixed-cutpoint time_in_bands would
    # not reproduce, so they stay inline here.
    tir = time_in_range(bg, low, high) / 100.0
    below = float((bg < low).sum()) / total
    above = float(((bg > high) & (bg <= severe_high)).sum()) / total
    severe = float((bg > severe_high).sum()) / total

    mean_bg = float(bg.mean())
    std_bg = float(bg.std(ddof=0))
    cv_bg = std_bg / mean_bg if mean_bg != 0 else float("nan")

    return {
        "tir_70_180": tir,
        "time_below_70": below,
        "time_above_180": above,
        "time_above_250": severe,
        "mean_bg": mean_bg,
        "std_bg": std_bg,
        "cv_bg": cv_bg,
    }


def _insulin_features(
    frames: dict[str, pd.DataFrame],
    bolus: pd.DataFrame,
    date: _date,
    tz: str,
    settings: MetricSettings,
) -> dict:
    """Bolus total plus basal from ``core.metrics.insulin.daily_insulin``.

    The metric suite builds basal pump by pump, so on a pump-swap day one
    pump's suspension never cancels the other's delivery. ``insulin_complete``
    is its ``complete`` flag: False when too much of the day's basal is
    unknown, or two pumps overlap, and the totals should not be averaged.
    """
    bolus_total = 0.0
    if bolus is not None and not bolus.empty and "insulin_units" in bolus.columns:
        bolus_total = float(bolus["insulin_units"].astype(float).sum())

    day = daily_insulin(
        {"basal": frames.get("basal"), "suspension": frames.get("suspension")},
        days=[date], tz=tz, settings=settings,
    ).iloc[0]
    basal_total = float(day["basal_units"])

    tdi = bolus_total + basal_total
    if bolus_total == 0:
        ratio = float("nan")
    else:
        ratio = basal_total / bolus_total
    return {
        "total_daily_insulin": tdi,
        "basal_bolus_ratio": ratio,
        "insulin_complete": bool(day["complete"]),
    }


def _meal_features(requests: pd.DataFrame) -> dict:
    if requests is None or requests.empty:
        return {"meal_count": 0, "total_carbs_g": 0}
    mask = is_meal(requests)
    meal_rows = requests.loc[mask]
    carbs = 0
    if "carbs_g" in meal_rows.columns:
        carbs = int(
            pd.to_numeric(meal_rows["carbs_g"], errors="coerce").fillna(0).sum()
        )
    return {
        "meal_count": int(mask.sum()),
        "total_carbs_g": carbs,
    }


def _overnight_dip(cgm: pd.DataFrame, day_start: pd.Timestamp) -> float:
    if cgm is None or cgm.empty or "bg_mgdl" not in cgm.columns:
        return float("nan")
    early_lo = day_start + pd.Timedelta(hours=_DIP_EARLY_START_HOUR)
    early_hi = day_start + pd.Timedelta(hours=_DIP_EARLY_END_HOUR)
    morning_lo = day_start + pd.Timedelta(hours=_DIP_MORNING_START_HOUR)
    morning_hi = day_start + pd.Timedelta(hours=_DIP_MORNING_END_HOUR)

    ts = cgm["timestamp"]
    early = cgm.loc[(ts >= early_lo) & (ts < early_hi), "bg_mgdl"]
    morning = cgm.loc[(ts >= morning_lo) & (ts < morning_hi), "bg_mgdl"]
    if early.empty or morning.empty:
        return float("nan")
    return float(morning.astype(float).mean() - early.astype(float).mean())


def _postprandial_peak(
    cgm: pd.DataFrame, requests: pd.DataFrame
) -> float:
    if requests is None or requests.empty:
        return float("nan")
    meal_rows = requests.loc[
        is_meal(requests)
    ]
    if meal_rows.empty:
        return float("nan")
    if cgm is None or cgm.empty or "bg_mgdl" not in cgm.columns:
        return float("nan")

    cgm_sorted = cgm.sort_values("timestamp").reset_index(drop=True)
    ts = cgm_sorted["timestamp"]
    bg = cgm_sorted["bg_mgdl"].astype(float)

    tolerance = pd.Timedelta(minutes=_BG_ANCHOR_TOLERANCE_MIN)
    window = pd.Timedelta(minutes=_POSTPRANDIAL_WINDOW_MIN)

    deltas: list[float] = []
    for bolus_ts in meal_rows["timestamp"]:
        # Anchor: nearest CGM at or before bolus_ts within tolerance.
        prior_mask = (ts <= bolus_ts) & (ts >= bolus_ts - tolerance)
        if not prior_mask.any():
            continue
        anchor_bg = float(bg[prior_mask].iloc[-1])
        # Peak: max BG in [bolus_ts, bolus_ts + 2h].
        peak_mask = (ts >= bolus_ts) & (ts <= bolus_ts + window)
        if not peak_mask.any():
            continue
        peak_bg = float(bg[peak_mask].max())
        deltas.append(peak_bg - anchor_bg)

    if not deltas:
        return float("nan")
    return float(np.mean(deltas))


def _alarm_count(alarms: pd.DataFrame) -> int:
    if alarms is None or alarms.empty or "action" not in alarms.columns:
        return 0
    return int((alarms["action"] == "activated").sum())


def _suspension_minutes(
    suspension: pd.DataFrame,
    basal: pd.DataFrame | None,
    day_start: pd.Timestamp,
    day_end: pd.Timestamp,
    hold_minutes: float,
) -> float:
    """Minutes of the day when a pump was suspended, overlaps counted once.

    A suspension with no resume ends at the next delivery by any pump, or
    after ``hold_minutes`` when none follows, and any pump's suspension ends
    once a different pump delivers. These are the rules ``core.metrics.insulin``
    uses: a record that simply stopped must not read as days without insulin,
    and a retired pump's last suspension does not cover the new pump's
    delivery.
    """
    if (
        suspension is None
        or suspension.empty
        or "suspend_timestamp" not in suspension.columns
    ):
        return 0.0
    on_rows = pd.DataFrame(columns=["at", "pump"])
    if basal is not None and not basal.empty and {"timestamp", "commanded_rate"} <= set(basal.columns):
        on = pd.to_numeric(basal["commanded_rate"], errors="coerce") > 0
        on_rows = pd.DataFrame({
            "at": pd.to_datetime(basal.loc[on, "timestamp"], utc=True),
            "pump": basal.loc[on, "pump_serial"] if "pump_serial" in basal.columns else "",
        }).dropna(subset=["at"]).sort_values("at")
    delivering = pd.DatetimeIndex(on_rows["at"], tz="UTC")
    hold = pd.Timedelta(minutes=hold_minutes)
    intervals = []
    for _, row in suspension.iterrows():
        start = row["suspend_timestamp"]
        end = row.get("resume_timestamp")
        if pd.isna(start):
            continue
        start_utc = pd.Timestamp(start).tz_convert("UTC")
        if pd.isna(end):
            i = delivering.searchsorted(start_utc, side="right")
            end = delivering[i] if i < len(delivering) else start + hold
        pump = row.get("pump_serial")
        if pump is not None and pd.notna(pump):
            # A stopped pump says nothing once another one is delivering.
            other = on_rows[(on_rows["pump"] != pump) & (on_rows["at"] > start_utc)]
            if len(other):
                end = min(pd.Timestamp(end), other["at"].iloc[0])
        lo, hi = max(pd.Timestamp(start), day_start), min(pd.Timestamp(end), day_end)
        if hi > lo:
            intervals.append((lo, hi))
    total, reach = 0.0, None
    for lo, hi in sorted(intervals):
        if reach is not None and lo < reach:
            lo = reach
        if hi > lo:
            total += (hi - lo).total_seconds() / 60.0
        reach = hi if reach is None else max(reach, hi)
    return float(total)


def _out_of_range_minutes(
    cgm_gaps: pd.DataFrame,
    day_start: pd.Timestamp,
    day_end: pd.Timestamp,
) -> float:
    if (
        cgm_gaps is None
        or cgm_gaps.empty
        or "start_ts" not in cgm_gaps.columns
    ):
        return 0.0
    total = 0.0
    for _, row in cgm_gaps.iterrows():
        start = row["start_ts"]
        end = row.get("end_ts")
        ongoing = bool(row.get("ongoing", False))
        if pd.isna(start):
            continue
        # Ongoing (open-ended) gaps: treat end as day_end for today's slice.
        if pd.isna(end) or ongoing:
            end = day_end
        total += _overlap_minutes(start, end, day_start, day_end)
    return float(total)


def _overlap_minutes(
    start: pd.Timestamp,
    end: pd.Timestamp,
    day_start: pd.Timestamp,
    day_end: pd.Timestamp,
) -> float:
    lo = max(start, day_start)
    hi = min(end, day_end)
    if hi <= lo:
        return 0.0
    return (hi - lo).total_seconds() / 60.0
