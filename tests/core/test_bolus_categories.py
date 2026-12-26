"""Meals are decided by carbs, and corrections are the rows without them."""

from __future__ import annotations

import pandas as pd

from core.bolus_categories import correction_rows
from core.bolus_labels import is_meal


def test_an_override_is_a_meal_only_if_carbs_were_entered() -> None:
    requests = pd.DataFrame({
        "bolus_category": [
            "override_up", "override_up", "user_correction_only",
            "auto_correction", "user_meal", "unknown",
        ],
        "carbs_g": [40, 0, 0, 0, 25, 0],
    })
    assert is_meal(requests).tolist() == [True, False, False, False, True, False]
    assert correction_rows(requests).tolist() == [False, True, True, True, False, False]
