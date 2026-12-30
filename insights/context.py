"""Period-wide facts, data quality notes and the pump settings in effect."""

from __future__ import annotations

import pandas as pd

from core.metrics.compare import compare_suites
from core.metrics.registry import METRICS
from core.metrics.suite import MetricSuite
from insights.config import InsightsConfig
from insights.facts import Fact, show
from insights.tables import Frames

_REPORTED = (
    "time_in_range", "time_above_range", "time_below_range", "mean_glucose", "gmi", "cv",
    "low_episodes", "nocturnal_low_episodes", "total_daily_insulin", "basal_share",
    "auto_bolus_share", "carbs_per_day", "meals_per_day", "meal_peak_rise", "meal_return_share",
)
_N_UNIT = {"ranges": "readings", "average": "readings", "variability": "readings",
           "episodes": "readings", "insulin": "days", "meals": "meals"}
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
            display=show(m.value, m.unit), n=m.n, n_unit="days" if key.endswith("_per_day") else _N_UNIT[METRICS[key].group],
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
        {"id": key, "kind": "metric", "title": METRICS[key].title, "reason": suite.values[key].reason}
        for key in _REPORTED if suite.values[key].value is None
    ]


def quality(frames: Frames, suite: MetricSuite, days: int, cfg: InsightsConfig) -> dict:
    """Whether the period can be read at all, and what to know before reading it."""
    q, counts = suite.quality, frames.cleaning
    active, covered = min(q["coverage_pct"], 100.0), q["days_covered"]
    notes = []
    if active < cfg.min_active_share * 100:
        notes.append(f"Only {active:.0f}% of expected CGM readings are present.")
    if days < 21:
        notes.append("In less than three weeks, few patterns other than lows can be told from chance.")
    if covered < days:
        notes.append(f"{days - covered} of {days} days have no CGM readings.")
    if counts.no_reading_dropped:
        notes.append(
            f"{counts.no_reading_dropped} CGM rows held no usable value and were left out. Some may "
            "have been readings past the sensor's range, so highs and lows can be understated."
        )
    if q["days_with_two_pumps"]:
        notes.append(f"{q['days_with_two_pumps']} days have readings from two pumps.")
    if q["days_with_repeated_hours"]:
        notes.append(
            f"The pump's clock was set back on {q['days_with_repeated_hours']} of {days} days. "
            "Meals on those days were not compared."
        )
    if frames.raw["requests"].empty:
        notes.append("There are no carb entries, so meal patterns could not be checked.")
    if settings(frames) is None:
        notes.append("Pump settings for this period are not available.")
    elif len(_distinct_profiles(frames)) > 1:
        notes.append("Pump settings changed during this period. The latest are shown.")
    return {"usable": bool(active >= cfg.min_active_share * 100 and covered >= cfg.min_days), "notes": notes}


_COMPARED = (
    "time_in_range", "time_above_range", "time_below_range", "mean_glucose", "total_daily_insulin",
)


def changes(before: MetricSuite, after: MetricSuite, cfg: InsightsConfig, settings) -> dict | None:
    """How the main numbers moved since the previous period (decision 0208)."""
    if before.quality["coverage_pct"] < cfg.min_active_share * 100:
        return None
    result = compare_suites(before, after, settings=settings)
    items = []
    for key in _COMPARED:
        c = result.changes[key]
        if c.reason is not None or c.before is None or c.after is None:
            continue
        name = METRICS[key].title
        was, now = show(c.before, c.unit), show(c.after, c.unit)
        text = {
            "clear": f"{name} went from {was} to {now}.",
            "possible": f"{name} may have changed, from {was} to {now}.",
        }.get(c.verdict, f"{name} was {was} before and {now} in this period, a difference too small "
                         "to tell from usual day-to-day variation.")
        items.append({"id": key, "title": name, "text": text, "verdict": c.verdict,
                      "before": c.before, "after": c.after, "change": c.change,
                      "low": c.low, "high": c.high, "unit": c.unit})
    if not items:
        return None
    return {"previous_end": result.before.end_date.isoformat(), "days": result.before.days,
            "items": items, "cautions": list(result.cautions)}


def _active(frames: Frames) -> pd.DataFrame:
    """Active segments that applied to this period, from one pump.

    That is each snapshot taken during the period, and the last one before it.
    """
    s = frames.settings
    if s.empty:
        return s
    s = s[s["is_active"].astype(object).eq(True)]
    if s.empty:
        return s
    if "pump_serial" in s.columns:
        s = s[s["pump_serial"] == s.sort_values("captured_at")["pump_serial"].iloc[-1]]
    before = s.loc[s["captured_at"] <= frames.since, "captured_at"]
    return s[s["captured_at"] >= before.max()] if len(before) else s


def _distinct_profiles(frames: Frames) -> set:
    active = _active(frames)
    columns = ["start_minute", *(c for c, _, _ in _SETTINGS)]
    return {
        tuple(map(tuple, g.sort_values("start_minute")[columns].astype(object).fillna("").to_numpy()))
        for _, g in active.groupby("captured_at")
    } if len(active) else set()


def settings(frames: Frames) -> dict | None:
    """The latest active profile recorded by the period's end.

    None when any segment is incomplete: leaving one out would stretch its
    neighbour over the wrong hours.
    """
    active = _active(frames)
    if active.empty:
        return None
    latest = active[active["captured_at"] == active["captured_at"].max()]
    if latest[["start_minute", *(c for c, _, _ in _SETTINGS)]].isna().any(axis=None):
        return None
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
    return f"Pump profile recorded {active['captured_at'][:10]}, " + "; ".join(parts) + "."
