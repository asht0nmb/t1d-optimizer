"""One call for every metric. Output contract: docs/decisions/0207."""

from __future__ import annotations

import dataclasses
import datetime as dt
from typing import Any

import numpy as np
import pandas as pd

from core.metrics import cgm_metrics, risk_indices, variability, windows
from core.metrics.agp import agp_profile
from core.metrics.episodes import find_episodes
from core.metrics.insulin import daily_insulin
from core.metrics.meals import meal_table
from core.metrics.preprocess import (
    GRID_MINUTES, clean_cgm, segments, to_grid, true_bounds, wall_clock,
)
from core.metrics.registry import METRICS
from core.metrics.report import ReportWindow
from core.metrics.settings import MetricSettings

_AGP_BIN_MINUTES = 15
_READINGS_PER_WEEK = 7 * 24 * 60 // GRID_MINUTES
_BANDS = {
    "time_in_range": "tir", "time_in_tight_range": "titr", "time_very_low": "tbr2",
    "time_low": "tbr1", "time_below_range": "tbr_total", "time_high": "tar1",
    "time_very_high": "tar2", "time_above_range": "tar_total",
}
_BLOCKS = (("00-06", 0, 6), ("06-12", 6, 12), ("12-18", 12, 18), ("18-24", 18, 24))


@dataclasses.dataclass(frozen=True)
class MetricValue:
    """``value`` is ``None`` exactly when ``reason`` says why it is withheld."""

    key: str
    value: float | None
    unit: str
    n: int
    reason: str | None = None


@dataclasses.dataclass(frozen=True)
class MetricSuite:
    window: ReportWindow
    quality: dict[str, Any]
    values: dict[str, MetricValue]
    time_blocks: pd.DataFrame
    daily: pd.DataFrame
    episodes: pd.DataFrame
    meals: pd.DataFrame
    agp: pd.DataFrame

    def to_dict(self) -> dict[str, Any]:
        """JSON-safe form: NaN becomes ``null``, times become ISO strings."""
        return {
            "window": _plain(dataclasses.asdict(self.window)),
            "quality": _plain(self.quality),
            "values": {
                k: {"value": _plain(v.value), "unit": v.unit, "n": v.n, "reason": v.reason}
                for k, v in self.values.items()
            },
            **{
                name: [_plain(r) for r in getattr(self, name).to_dict("records")]
                for name in ("time_blocks", "daily", "episodes", "meals", "agp")
            },
        }


def _plain(x: Any) -> Any:
    if isinstance(x, dict):
        return {k: _plain(v) for k, v in x.items()}
    if x is None or x is pd.NaT:
        return None
    if isinstance(x, (dt.date, dt.datetime)):
        return x.isoformat()
    if isinstance(x, np.generic):
        x = x.item()
    if isinstance(x, float) and not np.isfinite(x):
        return None
    return x


class _Values:
    """Collects metric values and enforces value-or-reason."""

    def __init__(self) -> None:
        self.out: dict[str, MetricValue] = {}

    def put(self, key: str, value: float | None, n: int, reason: str) -> None:
        missing = value is None or not np.isfinite(value)
        self.out[key] = MetricValue(
            key=key,
            value=None if missing else float(value),
            unit=METRICS[key].unit,
            n=int(n),
            reason=reason if missing else None,
        )


def compute_metric_suite(
    frames: dict[str, pd.DataFrame], *, config: Any, window: ReportWindow
) -> MetricSuite:
    """Compute every registered metric for ``window``.

    ``frames`` maps table names (``cgm``, ``basal``, ``bolus``, ``requests``,
    ``suspension``) to DataFrames. Any may be missing. Rows from the day before
    the window and three hours after it are used when present: the first for the
    basal rate running at midnight, the second for the last meal.
    """
    settings = MetricSettings.from_config(config)
    tz = window.tz
    since, until = (
        pd.Timestamp(t) for t in windows.window_bounds(window.end_date, window.days, tz=tz)
    )
    days = [
        window.end_date - dt.timedelta(days=i) for i in range(window.days - 1, -1, -1)
    ]

    raw = frames.get("cgm")
    if raw is not None and not raw.empty and "timestamp" in raw.columns:
        raw_ts = pd.to_datetime(raw["timestamp"], utc=True)
        raw = raw[(raw_ts >= since) & (raw_ts < until)]
    clean, counts = clean_cgm(raw, settings)
    times, grid = to_grid(clean, *true_bounds(clean, since, until), settings)
    local = clean["wall"].dt.tz_convert(tz)
    bg = clean["bg"].to_numpy(dtype=float)

    out = _Values()
    daily = _daily_glucose(clean, local, days, tz)
    good = daily["coverage_pct"] >= settings.day_min_coverage_pct
    _, expected, coverage = windows.active_time(
        clean.rename(columns={"wall": "timestamp"}), since, until
    )
    days_covered = int((daily["n_readings"] > 0).sum())
    sufficient = windows.meets_sufficiency(days_covered, coverage)

    _glucose(out, bg, sufficient, days_covered, coverage)
    _variability(out, bg, grid, daily[good], _values_by_day(bg, local, set(daily.loc[good, "date"])))
    episodes = find_episodes(wall_clock(times, clean), grid, tz=tz)
    _episodes(out, episodes, int((~np.isnan(grid)).sum()))

    insulin = daily_insulin(frames, days=days, tz=tz, settings=settings)
    meals = meal_table(
        frames.get("requests"), frames.get("cgm"),
        tz=tz, high=float(config.bg_targets.high), settings=settings, bolus=frames.get("bolus"),
    )
    if not meals.empty:
        meals = meals[(meals["meal_start"] >= since) & (meals["meal_start"] < until)]
        meals = meals.reset_index(drop=True)
    _insulin(out, insulin, _has_doses(frames.get("bolus"), since, until))
    _meals(out, meals, insulin, frames, settings)

    pump_days = _two_pump_days(raw, tz) | set(
        insulin.loc[insulin["two_pump_minutes"] > settings.basal_max_hold_minutes, "date"]
    )
    quality = {
        "readings": len(clean),
        "expected_readings": expected,
        "coverage_pct": coverage,
        "days_covered": days_covered,
        "meets_sufficiency": sufficient,
        **dataclasses.asdict(counts),
        "days_with_two_pumps": len(pump_days),
        "days_with_repeated_hours": int((insulin["repeated_minutes"] > 0).sum()),
        "insulin_days_complete": int(insulin["complete"].sum()),
    }
    return MetricSuite(
        window=window,
        quality=quality,
        values={k: out.out[k] for k in METRICS},
        time_blocks=_time_blocks(bg, local),
        daily=daily.merge(insulin, on="date").rename(columns={"complete": "insulin_complete"}),
        episodes=episodes,
        meals=meals,
        agp=_agp(clean, local, window, settings),
    )


def _has_doses(bolus: pd.DataFrame | None, since: pd.Timestamp, until: pd.Timestamp) -> bool:
    if bolus is None or not {"timestamp", "insulin_units"} <= set(bolus.columns):
        return False
    at = pd.to_datetime(bolus["timestamp"], utc=True)
    return bool(((at >= since) & (at < until) & bolus["insulin_units"].notna()).any())


def _two_pump_days(raw: pd.DataFrame | None, tz: str) -> set[dt.date]:
    if raw is None or raw.empty or not {"timestamp", "pump_serial"} <= set(raw.columns):
        return set()
    day = pd.to_datetime(raw["timestamp"], utc=True).dt.tz_convert(tz).dt.date
    pumps = raw.groupby(day.to_numpy())["pump_serial"].nunique()
    return set(pumps.index[pumps > 1])


def _glucose(out: _Values, bg, sufficient: bool, days_covered: int, coverage: float) -> None:
    n = bg.size
    none = "No CGM readings in this period."
    bands = cgm_metrics.time_in_bands(bg)
    for key, band in _BANDS.items():
        out.put(key, bands[band] if n else None, n, none)
    mean, sd = cgm_metrics.mean_bg(bg), cgm_metrics.sd_bg(bg)
    two = "Needs at least 2 CGM readings."
    out.put("mean_glucose", mean, n, none)
    out.put("median_glucose", cgm_metrics.median_bg(bg), n, none)
    out.put("sd", sd, n, two)
    out.put("cv", cgm_metrics.cv_pct(bg), n, two)
    out.put("j_index", variability.j_index(mean, sd), n, two)
    out.put("lbgi", risk_indices.lbgi(bg) if n else None, n, none)
    out.put("hbgi", risk_indices.hbgi(bg) if n else None, n, none)
    gate = (
        f"Needs 14 days and 70% CGM coverage. This period has {days_covered} days "
        f"and {coverage:.0f}%."
    )
    out.put("gmi", cgm_metrics.gmi(mean) if sufficient else None, n, gate)
    gri = risk_indices.gri(**{k: bands[k] for k in ("tbr2", "tbr1", "tar1", "tar2")})
    out.put("gri", gri["gri"] if sufficient else None, n, gate)


def _values_by_day(bg, local: pd.Series, wanted: set) -> list[np.ndarray]:
    by_day = pd.Series(bg).groupby(local.dt.date.to_numpy())
    return [g.to_numpy() for day, g in by_day if day in wanted]


def _variability(out: _Values, bg, grid, good_days: pd.DataFrame, day_values: list) -> None:
    n_days = len(good_days)
    out.put("mage", variability.mage_segments(segments(grid), cgm_metrics.sd_bg(bg)),
            bg.size, "Needs a stretch of continuous CGM readings.")
    modd = variability.lagged_differences(grid, 24)
    out.put("modd", np.abs(modd).mean() if modd.size else None, modd.size,
            "Needs CGM readings on two days in a row.")
    conga = variability.lagged_differences(grid, 1)
    out.put("conga_1h", conga.std(ddof=1) if conga.size >= 2 else None, conga.size,
            "Needs more than an hour of CGM readings.")
    pairs = int((~np.isnan(np.diff(grid))).sum())
    out.put("mag", variability.mag(grid), pairs, "Needs CGM readings 5 minutes apart.")
    out.put("gvp", variability.gvp(grid), pairs, "Needs CGM readings 5 minutes apart.")
    out.put("sd_within_day", good_days["sd"].mean() if n_days else None, n_days,
            "Needs a day with enough CGM coverage.")
    out.put("sd_between_days", good_days["mean_glucose"].std(ddof=1) if n_days >= 2 else None,
            n_days, "Needs two days with enough CGM coverage.")
    out.put("adrr", risk_indices.adrr(day_values) if n_days >= 14 else None, n_days,
            f"Needs 14 days with enough CGM coverage. This period has {n_days}.")


def _episodes(out: _Values, episodes: pd.DataFrame, observed: int) -> None:
    kind = episodes["kind"]
    masks = {
        "low_episodes": kind == "low",
        "very_low_episodes": kind == "very_low",
        "nocturnal_low_episodes": (kind == "low") & episodes["nocturnal"].astype(bool),
        "high_episodes": kind == "high",
        "prolonged_very_high_episodes": (kind == "very_high") & episodes["prolonged"].astype(bool),
    }
    day = 24 * 60 // GRID_MINUTES
    for key, mask in masks.items():
        rate = mask.sum() * _READINGS_PER_WEEK / observed if observed >= day else None
        out.put(key, rate, observed, "Needs at least 24 hours of CGM data.")


def _insulin(out: _Values, insulin: pd.DataFrame, has_bolus: bool) -> None:
    done = insulin[insulin["complete"]]
    n = len(done)
    basal, bolus = done["basal_units"].sum(), done["bolus_units"].sum()
    why = "No day has a complete insulin record."
    if not has_bolus:
        why = "No bolus records in this period."
    ok = n > 0 and has_bolus
    out.put("total_daily_insulin", (basal + bolus) / n if ok else None, n, why)
    share = 100 * basal / (basal + bolus) if ok and basal + bolus > 0 else None
    out.put("basal_share", share, n, why if not ok else "No insulin was delivered.")
    out.put("bolus_per_day", bolus / n if ok else None, n, why)
    known = done[done["auto_bolus_units"].notna()]
    doses = known["bolus_units"].sum()
    out.put("auto_bolus_share",
            100 * known["auto_bolus_units"].sum() / doses if ok and doses > 0 else None,
            len(known), why if not ok else "No bolus requests to tell automatic from manual.")
    out.put("zero_basal_minutes", done["zero_basal_minutes"].mean() if n else None, n,
            "No day has a complete insulin record.")


def _meals(
    out: _Values, meals: pd.DataFrame, insulin: pd.DataFrame, frames: dict, settings: MetricSettings
) -> None:
    done = insulin[insulin["complete"]]
    n = len(done)
    ok = n > 0 and _present(frames, "requests") and done["carbs_g"].notna().all()
    why = "No bolus requests." if n else "No day has a complete pump record."
    out.put("carbs_per_day", done["carbs_g"].mean() if ok else None, n, why)
    on_done = 0
    if not meals.empty:
        on_done = int(meals["meal_start"].dt.date.isin(set(done["date"])).sum())
    out.put("meals_per_day", on_done / n if ok else None, n, why)

    clear = meals
    if not meals.empty:
        clear = meals[meals["coverage_ok"].astype(bool) & ~meals["next_meal_in_window"].astype(bool)]
    m = len(clear)
    enough = m >= settings.meal_min_count
    few = (
        f"Needs {settings.meal_min_count} meals with enough CGM data and no other meal "
        f"within the window. This period has {m}."
    )
    out.put("meal_peak_rise", clear["peak_rise"].median() if enough else None, m, few)
    out.put("meal_minutes_to_peak", clear["minutes_to_peak"].median() if enough else None, m, few)
    out.put("meal_return_share",
            100 * clear["returned_to_range"].astype(float).mean() if enough else None, m, few)


def _present(frames: dict, name: str) -> bool:
    df = frames.get(name)
    return df is not None and not df.empty


def _panel(values: np.ndarray) -> dict[str, Any]:
    """The same small set of numbers for a day or a block of hours."""
    n = len(values)
    bands = cgm_metrics.time_in_bands(values)
    return {
        "n_readings": n,
        "mean_glucose": cgm_metrics.mean_bg(values) if n else np.nan,
        "sd": cgm_metrics.sd_bg(values) if n > 1 else np.nan,
        "cv": cgm_metrics.cv_pct(values) if n > 1 else np.nan,
        **{key: bands[band] if n else np.nan for key, band in _BANDS.items()},
    }


def _daily_glucose(clean, local: pd.Series, days: list[dt.date], tz: str) -> pd.DataFrame:
    by_day = {k: g.to_numpy() for k, g in clean["bg"].groupby(local.dt.date.to_numpy())}
    rows = []
    for day in days:
        values = by_day.get(day, np.array([]))
        lo, hi = windows.local_day_bounds(day, tz=tz)
        expected = (hi - lo).total_seconds() / 60 / GRID_MINUTES
        rows.append(
            {
                "date": day,
                "coverage_pct": min(100 * len(values) / expected, 100.0),
                **_panel(values),
                "lbgi": risk_indices.lbgi(values) if len(values) else np.nan,
                "hbgi": risk_indices.hbgi(values) if len(values) else np.nan,
            }
        )
    return pd.DataFrame(rows)


def _time_blocks(bg: np.ndarray, local: pd.Series) -> pd.DataFrame:
    hour = local.dt.hour.to_numpy()
    return pd.DataFrame(
        [{"block": name, **_panel(bg[(hour >= a) & (hour < b)])} for name, a, b in _BLOCKS]
    )


def _agp(clean, local: pd.Series, window: ReportWindow, settings: MetricSettings) -> pd.DataFrame:
    profile = agp_profile(
        clean.rename(columns={"wall": "timestamp", "bg": "bg_mgdl"}),
        days=window.days, end_date=window.end_date, tz=window.tz,
        bucket_minutes=_AGP_BIN_MINUTES,
    )
    start = (profile["hour"].astype(float) * 60).round().astype(int)
    profile.insert(0, "start_minute", start)
    minute = (local.dt.hour * 60 + local.dt.minute) // _AGP_BIN_MINUTES * _AGP_BIN_MINUTES
    n_days = local.dt.date.groupby(minute.to_numpy()).nunique()
    profile["n_days"] = start.map(n_days).astype(int) if len(profile) else pd.Series(dtype=int)
    profile["sparse"] = profile["n_days"] < settings.agp_min_days_per_bin
    return profile
