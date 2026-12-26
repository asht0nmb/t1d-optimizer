"""Typed view of the ``insights`` block in ``config/user_config.yaml``."""

from __future__ import annotations

from dataclasses import dataclass, fields
from typing import Any


@dataclass(frozen=True)
class ModelConfig:
    base_url: str = ""
    name: str = ""
    timeout_seconds: float = 300.0
    allow_personal_data_off_device: bool = False


@dataclass(frozen=True)
class InsightsConfig:
    tz: str
    low: float
    high: float
    blocks: dict[str, tuple[int, int]]
    min_block_coverage: float
    min_days: int
    min_group: int
    min_high_share: float
    min_low_days: int
    min_low_day_share: float
    min_fasting_rise: float
    min_recovery_difference: float
    min_rise_difference: float
    min_weekend_difference: float
    close_meal_minutes: float
    meal_merge_minutes: float
    min_meal_carbs: float
    meal_window_minutes: int
    late_bolus_rise: float
    false_discovery_rate: float
    permutations: int
    model: ModelConfig

    @classmethod
    def from_app(cls, app: Any) -> "InsightsConfig":
        """Build from an ``AppConfig``. Raises on a missing or unknown key."""
        block = dict(app.raw["insights"])
        model = ModelConfig(**(block.pop("model", None) or {}))
        # A quoted "false" in YAML is a truthy string, and this flag is the
        # switch that lets health data leave the machine.
        if not isinstance(model.allow_personal_data_off_device, bool):
            raise ValueError(
                "insights.model.allow_personal_data_off_device: must be true or false"
            )
        blocks = {k: (int(a), int(b)) for k, (a, b) in block.pop("blocks").items()}
        hours = sorted(h for a, b in blocks.values() for h in range(a, b))
        if hours != list(range(24)):
            raise ValueError("insights.blocks: must cover each hour of the day once")
        known = {f.name for f in fields(cls)}
        unknown = set(block) - known
        if unknown:
            raise ValueError(f"insights: unknown keys {sorted(unknown)}")
        return cls(
            tz=app.timezone,
            low=float(app.bg_targets.low),
            high=float(app.bg_targets.high),
            blocks=blocks,
            model=model,
            **block,
        )

    def block_of(self, hour: int) -> str:
        return next(k for k, (a, b) in self.blocks.items() if a <= hour < b)
