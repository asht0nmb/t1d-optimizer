"""Known answers from docs/decisions/0004-bolus-labels.md."""

import pandas as pd
import pytest

from core.bolus_labels import add_bolus_labels, dose_breakdown


def _req(source, carbs, food, corr, total):
    return pd.DataFrame([{
        "bolus_source": source, "carbs_g": carbs, "food_insulin": food,
        "correction_insulin": corr, "total_requested": total,
    }])


def test_one_bolus_can_be_meal_correction_and_override():
    row = add_bolus_labels(_req("override", 40, 4.0, 1.0, 6.0)).iloc[0]
    assert row[["has_meal", "has_correction", "is_override", "is_auto"]].tolist() == [True, True, True, False]
    assert row["override_direction"] == "up"
    assert row["override_delta"] == pytest.approx(1.0)


def test_override_without_carbs_is_not_a_meal():
    row = add_bolus_labels(_req("override", 0, 0.0, 0.0, 2.0)).iloc[0]
    assert not row["has_meal"]
    assert row["override_direction"] == "up"


def test_override_with_a_missing_part_has_no_direction():
    row = add_bolus_labels(_req("override", 40, None, 1.0, 6.0)).iloc[0]
    assert row["is_override"]
    assert pd.isna(row["override_direction"]) and pd.isna(row["override_delta"])


@pytest.mark.parametrize("total,direction", [(4.0, "down"), (5.0, "none")])
def test_directions(total, direction):
    assert add_bolus_labels(_req("override", 40, 4.0, 1.0, total)).iloc[0]["override_direction"] == direction


def test_dose_shares_add_up_to_one():
    row = dose_breakdown(_req("override", 40, 4.0, 1.0, 10.0)).iloc[0]
    assert row.tolist() == pytest.approx([0.4, 0.1, 0.5])
