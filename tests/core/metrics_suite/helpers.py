"""Synthetic frame builders shared by the metric suite tests."""

from __future__ import annotations

import dataclasses

import numpy as np
import pandas as pd

TZ = "America/Los_Angeles"


@dataclasses.dataclass(frozen=True)
class Targets:
    low: int = 70
    high: int = 180
    target: int = 110


@dataclasses.dataclass(frozen=True)
class Config:
    bg_targets: Targets = dataclasses.field(default_factory=Targets)
    timezone: str = TZ
    raw: dict = dataclasses.field(default_factory=dict)


def cgm(start: str, values, *, minutes: float = 5, tz: str = TZ, backfilled=False, pump="PUMP1"):
    ts = pd.date_range(pd.Timestamp(start, tz=tz), periods=len(values), freq=pd.Timedelta(minutes=minutes))
    return pd.DataFrame(
        {
            "timestamp": ts,
            "bg_mgdl": np.asarray(values, dtype=float),
            "backfilled": backfilled,
            "pump_serial": pump,
        }
    )


def basal(start: str, end: str, rate: float, *, source="algorithm", tz: str = TZ, pump="PUMP1"):
    ts = pd.date_range(
        pd.Timestamp(start, tz=tz), pd.Timestamp(end, tz=tz), freq="5min", inclusive="left"
    )
    return pd.DataFrame(
        {"timestamp": ts, "commanded_rate": rate, "rate_source": source, "pump_serial": pump}
    )


def requests(rows, *, tz: str = TZ, pump="PUMP1"):
    """rows: (timestamp, bolus_id, carbs_g, bolus_source)."""
    return pd.DataFrame(
        [
            {
                "timestamp": pd.Timestamp(t, tz=tz),
                "bolus_id": i,
                "carbs_g": c,
                "bolus_source": s,
                "pump_serial": pump,
            }
            for t, i, c, s in rows
        ]
    )


def bolus(rows, *, tz: str = TZ, pump="PUMP1"):
    """rows: (timestamp, bolus_id, insulin_units)."""
    return pd.DataFrame(
        [
            {
                "timestamp": pd.Timestamp(t, tz=tz),
                "bolus_id": i,
                "insulin_units": u,
                "pump_serial": pump,
            }
            for t, i, u in rows
        ]
    )
