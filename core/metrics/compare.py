"""Change between two periods, with uncertainty. Definition: docs/decisions/0208."""

from __future__ import annotations

import dataclasses
import datetime as dt
import math
from collections.abc import Callable
from typing import Any

import numpy as np
import pandas as pd

from core.metrics.cgm_metrics import gmi
from core.metrics.preprocess import GRID_MINUTES
from core.metrics.registry import METRICS
from core.metrics.report import ReportWindow
from core.metrics.settings import MetricSettings
from core.metrics.suite import MetricSuite

_ALPHA = 0.05
_MAX_DAY_CORRELATION = 0.8
_TIR_POINTS_THAT_MATTER = 5.0  # Battelino 2023, panel 4: one person
_COVERAGE_GAP_POINTS = 10.0
_READINGS_PER_WEEK = 7 * 24 * 60 // GRID_MINUTES

CLEAR, POSSIBLE, USUAL = "clear", "possible", "within_usual_variation"

Totals = dict[str, np.ndarray]


@dataclasses.dataclass(frozen=True)
class MetricChange:
    """``change`` is ``after - before``. When ``reason`` is set it is withheld."""

    key: str
    unit: str
    before: float | None = None
    after: float | None = None
    change: float | None = None
    low: float | None = None
    high: float | None = None
    days_before: int = 0
    days_after: int = 0
    verdict: str | None = None
    large_enough_to_matter: bool | None = None
    reason: str | None = None


@dataclasses.dataclass(frozen=True)
class SuiteComparison:
    before: ReportWindow
    after: ReportWindow
    changes: dict[str, MetricChange]
    cautions: list[str]

    def to_dict(self) -> dict[str, Any]:
        def window(w: ReportWindow) -> dict[str, Any]:
            return {"end_date": w.end_date.isoformat(), "days": w.days, "tz": w.tz}

        return {
            "before": window(self.before),
            "after": window(self.after),
            "changes": {k: dataclasses.asdict(v) for k, v in self.changes.items()},
            "cautions": list(self.cautions),
        }


def _ratio(top: str, bottom: str, scale: float = 1.0) -> Callable[[Totals], np.ndarray]:
    return lambda t: scale * t[top] / t[bottom]


def _cv(t: Totals) -> np.ndarray:
    mean = t["sum"] / t["n"]
    variance = (t["squares"] - t["n"] * mean**2) / (t["n"] - 1)
    return 100 * np.sqrt(np.maximum(variance, 0)) / mean


def _gri(t: Totals) -> np.ndarray:
    raw = 3 * t["time_very_low"] + 2.4 * t["time_low"] + 1.6 * t["time_very_high"] + 0.8 * t["time_high"]
    return np.clip(raw / t["n"], 0, 100)


_GLUCOSE: dict[str, Callable[[Totals], np.ndarray]] = {
    **{
        key: _ratio(key, "n")
        for key in (
            "time_in_range", "time_in_tight_range", "time_below_range", "time_very_low",
            "time_above_range", "time_very_high", "lbgi", "hbgi",
        )
    },
    "mean_glucose": _ratio("sum", "n"),
    "gmi": lambda t: gmi(t["sum"] / t["n"]),
    "cv": _cv,
    "gri": _gri,
    **{
        key: _ratio(key, "n", _READINGS_PER_WEEK)
        for key in ("low_episodes", "nocturnal_low_episodes", "high_episodes")
    },
}
_INSULIN: dict[str, Callable[[Totals], np.ndarray]] = {
    "total_daily_insulin": _ratio("total_units", "one"),
    "basal_share": _ratio("basal_units", "total_units", 100),
    "bolus_per_day": _ratio("bolus_units", "one"),
    "auto_bolus_share": _ratio("auto_bolus_units", "bolus_units", 100),
    "zero_basal_minutes": _ratio("zero_basal_minutes", "one"),
    "carbs_per_day": _ratio("carbs_g", "one"),
}

_INSULIN_COLUMNS = {
    "total_daily_insulin": ["total_units"],
    "basal_share": ["total_units"],
    "bolus_per_day": ["bolus_units"],
    "auto_bolus_share": ["auto_bolus_units", "bolus_units"],
    "carbs_per_day": ["carbs_g"],
}


def compare_suites(
    before: MetricSuite, after: MetricSuite, *, settings: MetricSettings | None = None
) -> SuiteComparison:
    """How each main metric changed from ``before`` to ``after``."""
    settings = settings or MetricSettings()
    if _first_day(before.window) <= after.window.end_date and (
        _first_day(after.window) <= before.window.end_date
    ):
        raise ValueError("the two periods overlap")

    changes: dict[str, MetricChange] = {}
    p_values: dict[str, float] = {}
    for table, daily_totals in ((_GLUCOSE, _glucose_days), (_INSULIN, _insulin_days)):
        all_a, all_b = daily_totals(before, settings), daily_totals(after, settings)
        for key, formula in table.items():
            a, b = all_a, all_b
            if key in _INSULIN_COLUMNS:  # days on which these are unknown can't count
                a, b = (d.dropna(subset=_INSULIN_COLUMNS[key]) for d in (a, b))
            changes[key], p = _change(key, formula, before, after, a, b, settings)
            if p is not None:
                p_values[key] = p
    for key in _holm(p_values):
        changes[key] = dataclasses.replace(changes[key], verdict=CLEAR)
    return SuiteComparison(before.window, after.window, changes, _cautions(before, after, changes))


def _first_day(window: ReportWindow) -> dt.date:
    return window.end_date - dt.timedelta(days=window.days - 1)


def _glucose_days(suite: MetricSuite, settings: MetricSettings) -> pd.DataFrame:
    d = suite.daily[suite.daily["coverage_pct"] >= settings.day_min_coverage_pct]
    n, mean = d["n_readings"].astype(float), d["mean_glucose"]
    out = pd.DataFrame(
        {
            "date": d["date"], "n": n, "sum": n * mean,
            "squares": (n - 1) * d["sd"] ** 2 + n * mean**2,
            **{k: n * d[k] for k in d.columns if k.startswith("time_")},
            "lbgi": n * d["lbgi"], "hbgi": n * d["hbgi"],
        }
    )
    ep = suite.episodes
    night = ep["nocturnal"].astype(bool)
    for key, mask in {
        "low_episodes": ep["kind"] == "low",
        "nocturnal_low_episodes": (ep["kind"] == "low") & night,
        "high_episodes": ep["kind"] == "high",
    }.items():
        starts = pd.Series([t.date() for t in ep.loc[mask, "start"]], dtype=object)
        out[key] = out["date"].map(starts.value_counts()).fillna(0).astype(float)
    return out


def _insulin_days(suite: MetricSuite, settings: MetricSettings) -> pd.DataFrame:
    return suite.daily[suite.daily["insulin_complete"].astype(bool)].assign(one=1.0)


def _change(key, formula, before, after, a, b, settings) -> tuple[MetricChange, float | None]:
    base = MetricChange(key, METRICS[key].unit, days_before=len(a), days_after=len(b))

    def withheld(reason: str) -> tuple[MetricChange, None]:
        return dataclasses.replace(base, reason=reason), None

    for suite in (before, after):
        if suite.values[key].reason:
            return withheld(suite.values[key].reason)
    need = settings.compare_min_days
    if min(len(a), len(b)) < need:
        return withheld(
            f"Needs {need} days with enough data in each period. "
            f"These have {len(a)} and {len(b)}."
        )
    (value_a, z_a), (value_b, z_b) = _influence(formula, a), _influence(formula, b)
    if not (np.isfinite(z_a).all() and np.isfinite(z_b).all()):
        return withheld("Rests on a single day.")
    change = value_b - value_a
    _, low, high, p = _difference(
        (z_a, a["date"].to_numpy()), (z_b, b["date"].to_numpy()), change=change
    )
    if p is None:
        return withheld("Neither period varies from day to day, so the change can't be judged.")
    matters = abs(change) >= _TIR_POINTS_THAT_MATTER if key == "time_in_range" else None
    row = dataclasses.replace(
        base, before=value_a, after=value_b, change=change, low=low, high=high,
        verdict=POSSIBLE if p < _ALPHA else USUAL, large_enough_to_matter=matters,
    )
    return row, p


def _influence(formula, days: pd.DataFrame) -> tuple[float, np.ndarray]:
    """The period value and each day's jackknife pseudo-value."""
    columns = {c: days[c].to_numpy(dtype=float) for c in days.columns if c != "date"}
    total = {c: v.sum() for c, v in columns.items()}
    n = len(days)
    with np.errstate(divide="ignore", invalid="ignore"):
        value = float(formula(total))
        without = formula({c: total[c] - v for c, v in columns.items()})
    return value, n * value - (n - 1) * without


def _difference(a, b, *, change: float | None = None):
    """``(change, low, high, p)`` for two ``(pseudo-values, dates)`` pairs.

    When nothing varies there is no interval, and ``p`` is 1 for equal values
    and ``None`` for different ones.
    """
    if change is None:
        change = float(np.mean(b[0]) - np.mean(a[0]))
    (var_a, df_a), (var_b, df_b) = _mean_variance(*a), _mean_variance(*b)
    variance = var_a + var_b
    if math.sqrt(variance) < 1e-9 * max(1.0, abs(np.mean(a[0])), abs(np.mean(b[0]))):
        return change, None, None, 1.0 if abs(change) < 1e-9 else None
    df = variance**2 / (var_a**2 / df_a + var_b**2 / df_b)
    half = _t_quantile(1 - _ALPHA / 2, df) * math.sqrt(variance)
    return change, change - half, change + half, _t_p_value(change / math.sqrt(variance), df)


def _mean_variance(z: np.ndarray, dates: np.ndarray) -> tuple[float, float]:
    """Variance of the mean and its degrees of freedom, allowing for alike neighbours."""
    n = len(z)
    e = z - z.mean()
    squares = float(e @ e)
    if squares == 0:
        return 0.0, n - 1.0
    neighbours = np.array([(y - x).days == 1 for x, y in zip(dates[:-1], dates[1:])])
    pairs = int(neighbours.sum())
    r = 0.0
    if pairs:
        r = float((e[1:] * e[:-1])[neighbours].sum()) / squares * (n - 1) / pairs
    r = min(max(r + (1 + 4 * r) / n, 0.0), _MAX_DAY_CORRELATION)
    f = (1 + r) / (1 - r)
    return squares / (n - 1) / n * f, max(n / f - 1, 2.0)


def _t_table(df: float) -> tuple[np.ndarray, np.ndarray]:
    """Angles and P(|T| < sqrt(df) * tan(angle)) for Student's t."""
    angle = np.linspace(0, math.pi / 2, 20001)
    density = np.cos(angle) ** (df - 1)
    area = np.concatenate([[0.0], np.cumsum((density[1:] + density[:-1]) / 2)])
    return angle, area / area[-1]


def _t_quantile(q: float, df: float) -> float:
    angle, inside = _t_table(df)
    return math.sqrt(df) * math.tan(np.interp(2 * q - 1, inside, angle))


def _t_p_value(t: float, df: float) -> float:
    angle, inside = _t_table(df)
    return 1 - float(np.interp(math.atan(abs(t) / math.sqrt(df)), angle, inside))


def _holm(p_values: dict[str, float]) -> list[str]:
    """Metrics whose change survives Holm's correction for looking at them all."""
    kept = []
    for i, (key, p) in enumerate(sorted(p_values.items(), key=lambda kv: kv[1])):
        if p >= _ALPHA / (len(p_values) - i):
            break
        kept.append(key)
    return kept


def _cautions(before: MetricSuite, after: MetricSuite, changes: dict) -> list[str]:
    out = []
    a, b = before.quality["coverage_pct"], after.quality["coverage_pct"]
    if abs(a - b) > _COVERAGE_GAP_POINTS:
        out.append(f"CGM coverage differs: {a:.0f}% before and {b:.0f}% after.")
    pumps = before.quality["days_with_two_pumps"] + after.quality["days_with_two_pumps"]
    if pumps:
        out.append(f"{pumps} days have readings from two pumps, which can count data twice.")
    labels = [
        METRICS[k].title for k, c in changes.items()
        if c.reason is None and METRICS[k].unverified_labels
    ]
    if labels:
        out.append("These rest on labels that are not verified yet: " + ", ".join(labels) + ".")
    return out
