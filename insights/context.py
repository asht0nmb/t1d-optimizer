"""Period-wide facts, data quality notes and the pump settings in effect."""

from __future__ import annotations

import pandas as pd

from core.metrics.registry import METRICS
from core.metrics.suite import MetricSuite
from insights.config import InsightsConfig
from insights.facts import Fact, show
from insights.tables import Frames

_MIN_ACTIVE = 70.0
_REPORTED = (
    "time_in_range", "time_above_range", "time_below_range", "mean_glucose", "gmi", "cv",
    "low_episodes", "nocturnal_low_episodes", "total_daily_insulin", "basal_share",
    "auto_bolus_share", "carbs_per_day", "meals_per_day", "meal_peak_rise", "meal_return_share",
)
_N_UNIT = {"ranges": "readings", "average": "readings", "variability": "readings",
           "episodes": "readings", "insulin": "days", "meals": "days or meals"}
_ANCHORS = {
    "time_in_range": ("time in range", "in range"),
    "time_above_range": ("time above range", "above range"),
    "time_below_range": ("time below range", "below range"),
}
_SETTINGS = (
    ("basal_u_hr", "basal rate", "U/hr"),
    ("carb_ratio_g_per_u", "carb ratio", "g/U"),
    ("isf_mgdl_per_u", "correction factor", "mg/dL per U"),
    ("target_bg_mgdl", "target glucose", "mg/dL"),
)


def metric_facts(suite: MetricSuite, window: str) -> list[Fact]:
    """Whole-period numbers from the metric suite, never recomputed here."""
    return [
        Fact(
            id=key, label=METRICS[key].title, value=round(m.value, 2), unit=m.unit,
            display=show(m.value, m.unit), n=m.n, n_unit=_N_UNIT[METRICS[key].group],
            window=window, source="core.metrics.suite",
            method=f"{METRICS[key].definition} Decision record {METRICS[key].decision}.",
            anchors=_ANCHORS.get(key, ()), depends_on_unverified=METRICS[key].unverified_labels,
        )
        for key, m in suite.values.items()
        if key in _REPORTED and m.value is not None
    ]


def missing_metrics(suite: MetricSuite) -> list[dict]:
    """Reported metrics that were withheld, with the suite's reason."""
    return [
        {"id": key, "kind": "metric", "reason": suite.values[key].reason}
        for key in _REPORTED if suite.values[key].value is None
    ]


def quality(frames: Frames, suite: MetricSuite, days: int, cfg: InsightsConfig) -> dict:
    """Whether the period can be read at all, and what to know before reading it."""
    q, counts = suite.quality, frames.cleaning
    active, covered = min(q["coverage_pct"], 100.0), q["days_covered"]
    notes = []
    if active < _MIN_ACTIVE:
        notes.append(f"Only {active:.0f}% of expected CGM readings are present.")
    if covered < days:
        notes.append(f"{days - covered} of {days} days have no CGM readings.")
    if counts.no_reading_dropped:
        notes.append(
            f"{counts.no_reading_dropped} CGM rows held no usable value and were left out. Some may "
            "have been readings past the sensor's range, so highs and lows can be understated."
        )
    if q["days_with_two_pumps"]:
        notes.append(f"{q['days_with_two_pumps']} days have readings from two pumps.")
    if frames.raw["requests"].empty:
        notes.append("There are no carb entries, so meal patterns could not be checked.")
    if frames.settings.empty:
        notes.append("Pump settings for this period are not available.")
    elif len(_distinct_profiles(frames)) > 1:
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
