"""Prepare single-day slices and summary stats for interactive charts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

import pandas as pd

from core.alarm_registry import ALARMS, OCCLUSION_NAMES
from core.metrics.cgm_metrics import time_in_range
from detection.readings import glucose_values
from ingestion.view_data import ViewMode, basal_by_day
from scripts.daily_viz import (
    _cluster_boluses,
    _filter_day,
    _overlap_with_day,
)

MAJOR_ALARM_LABELS: dict[str, str] = {
    "battery_shutdown_alarm": "Battery",
    **dict.fromkeys(sorted(OCCLUSION_NAMES), "Occlusion"),
    "pump_reset_alarm": "Reset",
    "empty_cartridge_alarm": "Empty",
    **{s.name: "Cartridge" for s in ALARMS.values() if s.name.startswith("cartridge_")},
}


@dataclass(frozen=True)
class DayStats:
    tir_pct: float
    avg_bg: float
    sd_bg: float
    tdd_bolus: float
    tdd_basal: float
    tdd: float
    total_carbs: float


@dataclass
class DaySlice:
    target: date
    view: ViewMode
    low: float
    high: float
    cgm: pd.DataFrame
    bolus: pd.DataFrame
    requests: pd.DataFrame
    basal: pd.DataFrame
    suspension: pd.DataFrame
    events: pd.DataFrame
    alarms: pd.DataFrame
    site_issues_day: pd.DataFrame
    cgm_gaps_day: pd.DataFrame
    clusters: list[dict]
    stats: DayStats


def slice_day_frames(
    frames: dict[str, pd.DataFrame],
    target: date,
    *,
    view: ViewMode,
    low: float,
    high: float,
) -> DaySlice | None:
    """Slice loaded frames to one calendar day. Returns ``None`` if no CGM."""
    cgm = _filter_day(frames.get("cgm"), target)
    if cgm.empty:
        return None

    bolus = _filter_day(frames.get("bolus"), target)
    requests = _filter_day(frames.get("requests"), target)
    basal = _filter_day(frames.get("basal"), target)
    suspension = _filter_day(
        frames.get("suspension"), target, ts_col="suspend_timestamp"
    )
    events = _filter_day(frames.get("events"), target)
    alarms = _filter_day(frames.get("alarms"), target)
    site_issues_day = _overlap_with_day(
        frames.get("site_issues"),
        target,
        start_col="first_occlusion_ts",
        end_col="last_occlusion_ts",
    )
    cgm_gaps_day = _overlap_with_day(
        frames.get("cgm_gaps"),
        target,
        start_col="start_ts",
        end_col="end_ts",
    )
    clusters = _cluster_boluses(bolus, requests)
    stats = _compute_stats(
        cgm, bolus, basal_by_day(frames, [target]).loc[target, "units"], requests,
        low=low, high=high,
    )
    return DaySlice(
        target=target,
        view=view,
        low=low,
        high=high,
        cgm=cgm,
        bolus=bolus,
        requests=requests,
        basal=basal,
        suspension=suspension,
        events=events,
        alarms=alarms,
        site_issues_day=site_issues_day,
        cgm_gaps_day=cgm_gaps_day,
        clusters=clusters,
        stats=stats,
    )


def _compute_stats(
    cgm: pd.DataFrame,
    bolus: pd.DataFrame,
    tdd_basal: float,
    requests: pd.DataFrame,
    *,
    low: float,
    high: float,
) -> DayStats:
    # The shared cleaning rule (docs/decisions/0200): no zeros in the mean, and
    # one value per reading.
    bg = glucose_values(cgm)
    tir = time_in_range(bg, low, high)
    tdd_bolus = bolus["insulin_units"].sum() if not bolus.empty else 0.0
    meals = requests[requests["carbs_g"] > 0] if not requests.empty else pd.DataFrame()
    total_carbs = meals["carbs_g"].sum() if not meals.empty else 0.0
    sd = float(bg.std()) if len(bg) > 1 else 0.0
    if pd.isna(sd):
        sd = 0.0
    return DayStats(
        tir_pct=float(tir),
        avg_bg=float(bg.mean()) if len(bg) else float("nan"),
        sd_bg=sd,
        tdd_bolus=float(tdd_bolus),
        tdd_basal=float(tdd_basal),
        tdd=float(tdd_bolus + tdd_basal),
        total_carbs=float(total_carbs),
    )


def day_xlim(target: date, cgm: pd.DataFrame | None = None) -> tuple[datetime, datetime]:
    """Wall-clock x-axis bounds for Plotly subplots on ``target``.

    When ``cgm`` is provided, match its timezone so Plotly axes align with traces.
    """
    if cgm is not None and not cgm.empty and "timestamp" in cgm.columns:
        ts = pd.to_datetime(cgm["timestamp"])
        tz = ts.dt.tz
        if tz is not None:
            start = pd.Timestamp(target, tz=tz)
            end = start + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)
            return start.to_pydatetime(), end.to_pydatetime()
    start = datetime(target.year, target.month, target.day)
    end = start + timedelta(days=1) - timedelta(seconds=1)
    return start, end


def format_bolus_hover(cluster: dict, category: str | None = None) -> str:
    """Plain-text hover line for a bolus cluster."""
    ts = cluster["time"]
    time_s = pd.Timestamp(ts).strftime("%H:%M")
    parts = [
        f"<b>Bolus</b> {time_s}",
        f"{cluster['total_units']:.1f} U",
    ]
    if cluster["count"] > 1:
        parts.append(f"×{cluster['count']}")
    if cluster.get("carbs", 0) > 0:
        parts.append(f"{int(cluster['carbs'])}g carbs")
    if category:
        parts.append(category)
    return "<br>".join(parts)
