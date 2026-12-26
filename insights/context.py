"""Period-wide facts, data quality notes and the pump settings in effect."""

from __future__ import annotations

import datetime as dt
from typing import Any

import pandas as pd

from core.metrics.report import ReportWindow, compute_cgm_report
from insights.config import InsightsConfig
from insights.facts import Fact, show
from insights.tables import Frames

_MIN_ACTIVE = 70.0
_SETTINGS = (
    ("basal_u_hr", "basal rate", "U/hr"),
    ("carb_ratio_g_per_u", "carb ratio", "g/U"),
    ("isf_mgdl_per_u", "correction factor", "mg/dL per U"),
    ("target_bg_mgdl", "target glucose", "mg/dL"),
)


def overview_facts(
    frames: Frames, app_config: Any, cfg: InsightsConfig, end_date: dt.date, days: int, window: str
) -> list[Fact]:
    """Whole-period numbers, taken from the project's metrics, not recomputed."""
    cgm = pd.DataFrame({"timestamp": frames.glucose.index, "bg_mgdl": frames.glucose.to_numpy()})
    report = compute_cgm_report(
        cgm, config=app_config, window=ReportWindow(end_date, days, cfg.tz)
    )
    if report.n_readings == 0:
        return []
    below = report.tbr_total
    rows = [
        ("tir", "Time in range (70 to 180 mg/dL)", report.tir, "%", ("time in range", "in range")),
        ("tar", "Time above range", report.tar_total, "%", ("time above range", "above range")),
        ("tbr", "Time below range", below, "%", ("time below range", "below range")),
        ("mean_glucose", "Mean glucose", report.mean_bg, "mg/dL", ("mean", "average")),
        ("cv", "Glucose variability (CV)", report.cv_pct, "%", ("variability", "cv")),
        ("gmi", "Glucose management indicator (GMI)", report.gmi, "%", ("gmi", "management indicator")),
        ("cgm_active", "Share of expected CGM readings present", min(report.active_pct, 100.0), "%",
         ("readings", "coverage")),
    ]
    return [
        Fact(id=i, label=label, value=round(float(v), 2), unit=u, display=show(float(v), u),
             n=report.n_readings, n_unit="readings", window=window, source="cgm",
             method="core.metrics.report.compute_cgm_report", anchors=a)
        for i, label, v, u, a in rows
        if v is not None
    ]


def quality(frames: Frames, facts: list[Fact], days: int, cfg: InsightsConfig) -> dict:
    """Whether the period can be read at all, and what to know before reading it."""
    active = next((f.value for f in facts if f.id == "cgm_active"), 0.0)
    covered = len({t.date() for t in frames.glucose.index})
    notes = []
    if active < _MIN_ACTIVE:
        notes.append(f"Only {active:.0f}% of expected CGM readings are present.")
    if covered < days:
        notes.append(f"{days - covered} of {days} days have no CGM readings.")
    if frames.ignored_readings:
        notes.append(
            f"{frames.ignored_readings} CGM readings of 0 or outside 40 to 400 mg/dL were ignored. "
            "If some were out-of-range highs or lows, those times are missing here."
        )
    if frames.requests.empty:
        notes.append("There are no carb entries, so meal patterns could not be checked.")
    if frames.settings.empty:
        notes.append("Pump settings for this period are not available.")
    elif frames.settings["captured_at"].nunique() > 1 and len(_distinct_profiles(frames)) > 1:
        notes.append("Pump settings changed at least once. The latest are shown.")
    return {"usable": bool(active >= _MIN_ACTIVE and covered >= cfg.min_days), "notes": notes}


def _active(frames: Frames) -> pd.DataFrame:
    s = frames.settings
    return s[s["is_active"].astype(bool)] if not s.empty else s


def _distinct_profiles(frames: Frames) -> set:
    columns = ["start_minute", *(c for c, _, _ in _SETTINGS)]
    return {
        tuple(map(tuple, g.sort_values("start_minute")[columns].to_numpy()))
        for _, g in _active(frames).groupby("captured_at")
    }


def settings(frames: Frames) -> dict | None:
    """The active profile from the latest snapshot at or before the period's end."""
    active = _active(frames)
    if active.empty:
        return None
    latest = active[active["captured_at"] == active["captured_at"].max()]
    segments = []
    for r in latest.sort_values("start_minute").to_dict("records"):
        m = int(r["start_minute"])
        segments.append({
            "start": f"{m // 60:02d}:{m % 60:02d}",
            "start_minute": m,
            **{c: float(r[c]) for c, _, _ in _SETTINGS},
        })
    return {"captured_at": latest["captured_at"].iloc[0].isoformat(), "segments": segments}


def settings_during(active: dict | None, start_hour: int, end_hour: int) -> str | None:
    """Plain sentence naming the profile segments that cover these hours."""
    if not active:
        return None
    segs = active["segments"]
    parts = []
    for i, s in enumerate(segs):
        seg_end = segs[i + 1]["start_minute"] if i + 1 < len(segs) else 1440
        if s["start_minute"] < end_hour * 60 and seg_end > start_hour * 60:
            values = ", ".join(f"{name} {s[c]:g} {unit}" for c, name, unit in _SETTINGS)
            parts.append(f"from {s['start']}: {values}")
    return "Profile in effect " + "; ".join(parts) + "." if parts else None
