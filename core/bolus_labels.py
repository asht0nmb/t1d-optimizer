"""Additive bolus labels.

One bolus can be a meal, a correction and an override at once. The old
``bolus_category`` forced a single choice, so an override hid the meal inside
it. These labels are independent of each other.

Decision record: ``docs/decisions/0004-bolus-labels.md``.
"""

from __future__ import annotations

import pandas as pd

__all__ = ["BOLUS_LABEL_COLUMNS", "add_bolus_labels", "dose_breakdown", "is_meal", "is_correction_only"]

BOLUS_LABEL_COLUMNS = [
    "is_auto", "has_meal", "has_correction", "is_override",
    "override_direction", "override_delta",
]

# Msg3 reports sizes as 32-bit floats, so equal doses can differ slightly.
OVERRIDE_EPSILON_UNITS = 0.01


def _num(df: pd.DataFrame, col: str) -> pd.Series:
    if col not in df.columns:
        return pd.Series(float("nan"), index=df.index, dtype="float64")
    return pd.to_numeric(df[col], errors="coerce").astype("float64")


def is_meal(requests: pd.DataFrame) -> pd.Series:
    """True where carbs were entered, whoever or whatever sized the dose."""
    return _num(requests, "carbs_g").fillna(0) > 0


def is_correction_only(requests: pd.DataFrame, *, auto: bool) -> pd.Series:
    """True where insulin was requested without carbs, by the pump or the user."""
    is_auto = requests["bolus_source"] == "auto"
    corr = _num(requests, "correction_insulin").fillna(0) > 0
    raised = _num(requests, "total_requested").fillna(0) > 0
    # A user can also dose with no carbs by overriding a calculator zero.
    dosed = corr | (raised & (requests["bolus_source"] == "override"))
    return ~is_meal(requests) & (is_auto if auto else ~is_auto & dosed)


def add_bolus_labels(requests: pd.DataFrame) -> pd.DataFrame:
    """Add :data:`BOLUS_LABEL_COLUMNS`.

    ``override_delta`` is ``total_requested`` minus the calculator's
    ``food_insulin + correction_insulin``. It is empty when the bolus was not
    an override or any of the three parts is missing.
    """
    out = requests.copy()
    source = out["bolus_source"]
    food, corr = _num(out, "food_insulin"), _num(out, "correction_insulin")
    delta = _num(out, "total_requested") - (food + corr)
    out["is_auto"] = source == "auto"
    out["has_meal"] = is_meal(out)
    out["has_correction"] = corr.fillna(0).abs() > 0
    out["is_override"] = source == "override"
    out["override_delta"] = delta.where(out["is_override"])
    direction = pd.Series(None, index=out.index, dtype="object")
    known = out["is_override"] & delta.notna()
    direction[known] = "none"
    direction[known & (delta > OVERRIDE_EPSILON_UNITS)] = "up"
    direction[known & (delta < -OVERRIDE_EPSILON_UNITS)] = "down"
    out["override_direction"] = direction
    return out


def dose_breakdown(requests: pd.DataFrame) -> pd.DataFrame:
    """Share of each requested dose from food, correction and override.

    The three shares add up to 1. A share can be negative, for example when
    the user lowered the dose. Empty when nothing was requested.
    """
    labelled = add_bolus_labels(requests)
    total = _num(labelled, "total_requested")
    total = total.where(total > 0)
    return pd.DataFrame({
        "food_share": _num(labelled, "food_insulin") / total,
        "correction_share": _num(labelled, "correction_insulin") / total,
        "override_share": labelled["override_delta"].fillna(0).where(total.notna()) / total,
    })
