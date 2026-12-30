"""Print the metric suite for a period of locally stored data.

    uv run python main.py metrics --days 14 --compare --explain

Output holds personal health data. It is for the owner's own terminal and must
not run in a public workflow.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

import pandas as pd

from core.metrics import ReportWindow, window_bounds
from core.metrics.compare import SuiteComparison, compare_suites
from core.metrics.registry import METRICS
from core.metrics.settings import MetricSettings
from core.metrics.suite import MetricSuite, compute_metric_suite
from core.storage import Storage

_TABLES = ("cgm", "basal", "bolus", "requests", "suspension")
_GROUPS = {
    "ranges": "Time in ranges", "average": "Average glucose", "variability": "Variability",
    "risk": "Risk indices", "episodes": "Episodes", "insulin": "Insulin", "meals": "Meals",
}
_VERDICTS = {
    "clear": "clear", "possible": "possible",
    "within_usual_variation": "can't tell from this much data",
}


def build(
    storage: Storage, config: Any, *, end: dt.date | None, days: int, compare: bool = False
) -> tuple[MetricSuite, SuiteComparison | None]:
    """The suite for ``days`` days up to ``end``, and its change from the days before."""
    end = end or _last_full_day(storage, config.timezone)
    suite = _suite(storage, config, end, days)
    if not compare:
        return suite, None
    before = _suite(storage, config, end - dt.timedelta(days=days), days)
    return suite, compare_suites(before, suite, settings=MetricSettings.from_config(config))


def _last_full_day(storage: Storage, tz: str) -> dt.date:
    cgm = storage.read_all_table("cgm")
    if cgm.empty:
        raise ValueError("no CGM data is stored")
    last = pd.to_datetime(cgm["timestamp"], utc=True).max().tz_convert(tz)
    return last.date() - dt.timedelta(days=1)


def _suite(storage: Storage, config: Any, end: dt.date, days: int) -> MetricSuite:
    since, until = window_bounds(end, days, tz=config.timezone)
    # The week before finds a suspension still running at the start; the day after
    # finds how the last one ended and how the last meal went.
    since, until = since - dt.timedelta(days=7), until + dt.timedelta(days=1)
    frames = {t: storage.read_table(t, since=since, until=until) for t in _TABLES}
    window = ReportWindow(end_date=end, days=days, tz=config.timezone)
    return compute_metric_suite(frames, config=config, window=window)


def render(
    suite: MetricSuite, comparison: SuiteComparison | None = None, *, explain: bool = False
) -> str:
    out = [f"Metrics for {_span(suite.window)}"]
    q = suite.quality
    out.append(
        f"{q['readings']:,} readings, {q['coverage_pct']:.0f}% coverage, "
        f"{q['days_covered']} days with data, {q['insulin_days_complete']} with a full pump record"
    )
    for group, heading in _GROUPS.items():
        out += ["", heading]
        for key, spec in METRICS.items():
            if spec.group != group:
                continue
            v = suite.values[key]
            shown = f"{_number(v.value)} {v.unit}" if v.reason is None else f"withheld: {v.reason}"
            mark = " *" if spec.unverified_labels and v.reason is None else ""
            out.append(f"  {spec.title:<38}{shown.rstrip()}{mark}")
            if explain:
                out.append(f"      {spec.definition} (record {spec.decision})")
    out += ["", "* rests on a data label that has not been verified yet"]
    if comparison is not None:
        out += ["", *_comparison(comparison)]
    return "\n".join(out)


def _comparison(c: SuiteComparison) -> list[str]:
    out = [f"Change from {_span(c.before)}", "The range in brackets holds the true change 95% of the time."]
    for key, row in c.changes.items():
        title = f"{METRICS[key].title:<38}"
        if row.reason:
            out.append(f"{title}withheld: {row.reason}")
            continue
        if row.low is None:
            out.append(f"{title}{_number(row.before)} {row.unit}".rstrip() + " in both periods")
            continue
        out.append(
            f"{title}{_number(row.before)} -> {_number(row.after)} {row.unit}".rstrip()
            + f", {_number(row.change, '+')} [{_number(row.low, '+')} to {_number(row.high, '+')}], "
            + _VERDICTS[row.verdict]
        )
    return out + [f"Note: {x}" for x in c.cautions]


def _span(window: ReportWindow) -> str:
    first = window.end_date - dt.timedelta(days=window.days - 1)
    return f"{first} to {window.end_date}"


def _number(x: float, sign: str = "") -> str:
    return f"{x:{sign}.0f}" if abs(x) >= 100 else f"{x:{sign}.1f}"
