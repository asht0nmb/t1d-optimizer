"""Glucose values for quick summaries, cleaned by the one shared rule.

Summaries outside ``core.metrics`` (daily features, the local dashboard's day
stats and TIR trend, the Telegram digests) used to take ``cgm["bg_mgdl"]`` as
stored. That counted zeros in means, dropped readings whose status says high
or low, and counted a backfilled copy of a reading next to the live one. This
helper hands them the readings ``core.metrics`` itself uses.

Decision record: ``docs/decisions/0200-cgm-cleaning-for-metrics.md``.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from core.cgm_quality import clean_cgm as clean_rows
from core.metrics.preprocess import clean_cgm
from core.metrics.settings import MetricSettings

__all__ = ["glucose_values"]


def glucose_values(cgm: pd.DataFrame | None, config: Any = None) -> pd.Series:
    """Cleaned glucose values in mg/dL, in time order, as floats.

    With a ``timestamp`` column this is exactly what ``core.metrics`` keeps:
    status applied, values held to the sensor range, zeros with no status
    dropped, and copies within the duplicate window removed even across pumps.
    Without timestamps only the value rule can apply. ``config`` is the app
    config; its ``metrics`` block sets the sensor range and duplicate window.
    """
    if cgm is None or cgm.empty or "bg_mgdl" not in cgm.columns:
        return pd.Series(dtype=float)
    settings = MetricSettings.from_config(config) if config is not None else MetricSettings()
    if "timestamp" in cgm.columns:
        clean, _ = clean_cgm(cgm, settings)
        return clean["bg"].reset_index(drop=True)
    rows = clean_rows(cgm, sensor_low=settings.sensor_low, sensor_high=settings.sensor_high)
    return rows["bg_mgdl"].astype(float).reset_index(drop=True)
