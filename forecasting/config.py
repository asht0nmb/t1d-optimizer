"""Typed view of the ``forecasting`` and ``patterns`` blocks in user_config.yaml."""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

import yaml

DEFAULT_PATH = Path(__file__).resolve().parents[1] / "config" / "user_config.yaml"


@dataclass(frozen=True)
class ForecastConfig:
    timezone: str = "America/Los_Angeles"
    dia_hours: float = 5.0
    peak_minutes: float = 65.0
    carb_absorption_minutes: float = 180.0
    carb_delay_minutes: float = 10.0
    correction_target_mgdl: float = 110.0
    basal_baseline_days: int = 7
    basal_hold_minutes: int = 60
    valid_bg_min: int = 40
    valid_bg_max: int = 400
    bg_fill_steps: int = 3
    retired_pump_tail_days: int = 3
    dense_basal_rows_per_day: int = 100
    dense_cgm_rows_per_day: int = 10
    horizons_minutes: tuple[int, ...] = (30, 60, 90, 120)
    low_mgdl: float = 70.0
    high_mgdl: float = 180.0


@dataclass(frozen=True)
class PatternConfig:
    # Unlogged-rise episodes
    rise_window_minutes: int = 45
    rise_deviation_mgdl: float = 45.0
    rise_merge_minutes: int = 90
    carb_lookback_minutes: int = 180
    carb_lookahead_minutes: int = 60
    # Recurring time-of-day patterns
    block_hours: int = 3
    window_days: int = 28
    min_days: int = 14
    fdr_q: float = 0.05
    permutations: int = 1000
    # Likely meals behind zero-carb override boluses
    override_horizon_minutes: int = 180
    override_isolation_minutes: int = 180
    override_max_missing_steps: int = 6
    override_implied_carbs_g: float = 15.0
    override_rise_minutes: int = 90
    override_rise_mgdl: float = 20.0
    correction_min_bg_mgdl: float = 180.0
    meal_min_carbs_g: float = 15.0


@dataclass(frozen=True)
class ResearchConfig:
    forecast: ForecastConfig = field(default_factory=ForecastConfig)
    patterns: PatternConfig = field(default_factory=PatternConfig)


def _build(cls: type, block: dict[str, Any], name: str):
    known = {f.name for f in fields(cls)}
    unknown = set(block) - known
    if unknown:
        raise ValueError(f"{name}: unknown keys {sorted(unknown)}")
    clean = {k: tuple(v) if isinstance(v, list) else v for k, v in block.items()}
    return cls(**clean)


def load_research_config(path: Path | None = None) -> ResearchConfig:
    raw = yaml.safe_load((path or DEFAULT_PATH).read_text()) or {}
    block = dict(raw.get("forecasting") or {})
    block.setdefault("timezone", (raw.get("ingestion") or {}).get("timezone", "America/Los_Angeles"))
    fc = _build(ForecastConfig, block, "forecasting")
    if not 0 < fc.peak_minutes < fc.dia_hours * 30:
        raise ValueError("forecasting: require 0 < peak_minutes < half of the insulin duration")
    return ResearchConfig(fc, _build(PatternConfig, dict(raw.get("patterns") or {}), "patterns"))
