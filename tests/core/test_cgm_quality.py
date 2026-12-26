"""Known answers from docs/decisions/0001-cgm-values.md."""

import pandas as pd

from core.cgm_quality import clean_cgm

T0 = pd.Timestamp("2031-01-01 08:00", tz="UTC")


def _cgm(values, *, minutes=5, **cols):
    n = len(values)
    return pd.DataFrame({
        "timestamp": [T0 + pd.Timedelta(minutes=minutes * i) for i in range(n)],
        "bg_mgdl": values, "pump_serial": ["P1"] * n, "backfilled": [False] * n, **cols,
    })


def test_values_outside_the_sensor_range_are_kept_at_its_ends():
    out = clean_cgm(_cgm([12, 39, 40, 400, 520]))
    assert out["bg_mgdl"].tolist() == [40, 40, 40, 400, 400]
    assert out["bg_mgdl_raw"].tolist() == [12, 39, 40, 400, 520]


def test_zero_is_used_only_when_its_status_is_known():
    out = clean_cgm(_cgm([0, 0, 0, 100], glucose_status=["high", "low", None, "value"]))
    assert out["bg_mgdl"].tolist() == [400, 40, 100]


def test_a_missing_status_changes_nothing_in_string_columns():
    status = pd.array([None, "high"], dtype="string")
    assert clean_cgm(_cgm([100, 0], glucose_status=status))["bg_mgdl"].tolist() == [100, 400]


def test_do_not_show_is_excluded():
    out = clean_cgm(_cgm([100, 110], glucose_status=["value", "do_not_show"]))
    assert out["bg_mgdl"].tolist() == [100]


def test_live_copy_beats_backfilled_copy():
    df = _cgm([90, 100], minutes=1)
    df["backfilled"] = [True, False]
    assert clean_cgm(df)["bg_mgdl"].tolist() == [100]


def test_the_same_reading_on_two_pumps_counts_once():
    """During a pump swap both pumps can log the one sensor being worn."""
    df = _cgm([120, 121], minutes=1)
    df["pump_serial"] = ["P1", "P2"]
    assert clean_cgm(df)["bg_mgdl"].tolist() == [120]


def test_repeated_clock_hour_keeps_both_readings() -> None:
    """The pump clock goes 08:55, then back to 08:01. True time runs on."""
    utc = pd.to_datetime(
        ["2026-01-10 16:00", "2026-01-10 16:55", "2026-01-10 17:01"], utc=True
    )
    wall = pd.to_datetime(
        ["2026-01-10 08:00", "2026-01-10 08:55", "2026-01-10 08:01"]
    ).tz_localize("America/Los_Angeles")
    df = pd.DataFrame({
        "timestamp": wall, "timestamp_utc": utc, "bg_mgdl": [110, 120, 130],
        "pump_serial": "P1",
    })
    assert clean_cgm(df)["bg_mgdl"].tolist() == [110, 120, 130]
    # Without true time the third reading looks like a copy of the first.
    assert len(clean_cgm(df.drop(columns="timestamp_utc"))) == 2
