"""Typed view of the ``insights`` block in ``config/user_config.yaml``."""

from __future__ import annotations

from dataclasses import dataclass, fields
from typing import Any


# The consensus target range. "Time in range" means exactly this in the metric
# suite, so it is a definition here and not a setting.
LOW, HIGH = 70.0, 180.0


@dataclass(frozen=True)
class ModelConfig:
    base_url: str = ""
    name: str = ""
    timeout_seconds: float = 300.0
    reword_findings: bool = False
    allow_personal_data_off_device: bool = False


@dataclass(frozen=True)
class InsightsConfig:
    tz: str
    blocks: dict[str, tuple[int, int]]
    min_block_coverage: float
    min_days: int
    min_active_share: float
    clear_p: float
    small_size_share: float
    clear_low_day_share: float
    max_insulin_off_minutes: float
    day_block: int
    min_group: int
    min_high_share: float
    min_low_days: int
    min_low_day_share: float
    min_fasting_rise: float
    min_recovery_difference: float
    min_rise_difference: float
    min_weekend_difference: float
    close_meal_minutes: float
    min_meal_carbs: float
    late_bolus_rise: float
    false_discovery_rate: float
    permutations: int
    model: ModelConfig

    @classmethod
    def from_app(cls, app: Any) -> "InsightsConfig":
        """Build from an ``AppConfig``. Raises on a missing or unknown key."""
        block = dict(app.raw["insights"])
        model = ModelConfig(**(block.pop("model", None) or {}))
        # A quoted "false" in YAML is a truthy string, and one of these flags
        # is the switch that lets health data leave the machine.
        for key in ("allow_personal_data_off_device", "reword_findings"):
            if not isinstance(getattr(model, key), bool):
                raise ValueError(f"insights.model.{key}: must be true or false")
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
            blocks=blocks,
            model=model,
            **block,
        )

    def block_of(self, hour: int) -> str:
        return next(k for k, (a, b) in self.blocks.items() if a <= hour < b)
