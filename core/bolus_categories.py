"""Which boluses without carbs count as corrections.

Whether a bolus covers a meal is decided by ``core.bolus_labels.is_meal``, from
the carbs entered. The old set of "food-carrying" categories included
``override_up``, and most of those had no carbs at all.
"""

from __future__ import annotations

import pandas as pd

from core.bolus_labels import is_meal

__all__ = ["RESOLUTION_BY_CATEGORY", "correction_rows"]

# Applied only to rows with no carbs. An override there is the user choosing a
# dose by hand, so it is a user correction.
RESOLUTION_BY_CATEGORY: dict[str, str] = {
    "auto_correction": "auto_correction",
    "user_correction_only": "user_correction",
    "override_up": "user_correction",
    "override_down": "user_correction",
}


def correction_rows(requests: pd.DataFrame) -> pd.Series:
    """True where insulin was requested with no carbs entered."""
    return ~is_meal(requests) & requests["bolus_category"].isin(RESOLUTION_BY_CATEGORY)
