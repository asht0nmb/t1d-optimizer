"""Tunable parameters of the metric suite, read from ``metrics:`` in user_config.yaml.

Published clinical cut points (54, 70, 180, 250, the 36% CV line, the 15-minute
episode rule) are definitions, not settings, so they stay next to the formulas.
"""

from __future__ import annotations

import dataclasses
from typing import Any


@dataclasses.dataclass(frozen=True)
class MetricSettings:
    """Defaults apply when the config has no ``metrics`` block."""

    sensor_low: float = 40.0
    sensor_high: float = 400.0
    duplicate_window_seconds: float = 150.0
    interpolate_max_gap_minutes: float = 15.0
    day_min_coverage_pct: float = 70.0
    agp_min_days_per_bin: int = 5
    basal_max_hold_minutes: float = 15.0
    insulin_day_min_known_pct: float = 95.0
    repeated_hour_commands: int = 18
    pump_idle_hours: float = 24.0
    meal_merge_minutes: float = 30.0
    meal_window_minutes: float = 180.0
    meal_baseline_max_age_minutes: float = 15.0
    meal_min_coverage_pct: float = 70.0
    meal_min_count: int = 5
    compare_min_days: int = 7

    @classmethod
    def from_config(cls, config: Any) -> MetricSettings:
        """Read ``config.raw["metrics"]``. Unknown keys raise ``ValueError``."""
        block = (getattr(config, "raw", None) or {}).get("metrics") or {}
        unknown = set(block) - {f.name for f in dataclasses.fields(cls)}
        if unknown:
            raise ValueError(f"unknown metrics settings: {sorted(unknown)}")
        out = cls(**block)
        for f in dataclasses.fields(cls):
            if not getattr(out, f.name) > 0:
                raise ValueError(f"metrics.{f.name} must be > 0")
        if out.sensor_low >= out.sensor_high:
            raise ValueError("metrics.sensor_low must be below metrics.sensor_high")
        return out
