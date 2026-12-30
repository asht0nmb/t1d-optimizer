"""Known-answer tests for the 5-minute grid (decision record 0300)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from forecasting.config import ForecastConfig
from forecasting.grid import active_pump_by_day, build_grid

T0 = pd.Timestamp("2026-01-01 00:00", tz="UTC")


def frames(**over):
    cgm = pd.DataFrame({
        "pump_serial": ["A"] * 12,
        "timestamp": [T0 + pd.Timedelta(minutes=5 * i) for i in range(12)],
        "bg_mgdl": [100 + 5 * i for i in range(12)],
        "backfilled": [False] * 12,
    })
    base = {
        "cgm": cgm,
        "bolus": pd.DataFrame({"pump_serial": ["A"], "timestamp": [T0 + pd.Timedelta(minutes=12)],
                               "insulin_units": [3.0]}),
        "requests": pd.DataFrame({"pump_serial": ["A"], "timestamp": [T0 + pd.Timedelta(minutes=12)],
                                  "carbs_g": [40], "bolus_source": ["user"], "total_requested": [3.0]}),
        "basal": pd.DataFrame({"pump_serial": ["A"], "timestamp": [T0], "commanded_rate": [1.2],
                               "rate_source": ["algorithm"]}),
        "events": pd.DataFrame(columns=["pump_serial", "timestamp", "event_type", "event_subtype"]),
    }
    base.update(over)
    return base


def test_reading_lands_in_the_step_that_contains_it():
    g = build_grid(frames(), ForecastConfig())
    # A reading stamped 00:05 belongs to the step ending 00:05, not the next one.
    assert g.loc[T0 + pd.Timedelta(minutes=5), "bg"] == 105


def test_a_dose_lands_in_the_step_that_contains_it_and_is_counted_once():
    g = build_grid(frames(), ForecastConfig())
    assert g["bolus"].sum() == pytest.approx(3.0)
    assert g.loc[T0 + pd.Timedelta(minutes=15), "bolus"] == pytest.approx(3.0)
    assert g.loc[T0 + pd.Timedelta(minutes=10), "bolus"] == 0.0


def test_basal_rate_becomes_units_per_step_and_stops_after_the_hold():
    g = build_grid(frames(), ForecastConfig(basal_hold_minutes=15))
    # 1.2 u/hr over five minutes is 0.1 units.
    assert g["basal_u"].iloc[1] == pytest.approx(0.1)
    assert g["basal_known"].iloc[1]
    assert not g["basal_known"].iloc[-1]
    assert g["basal_u"].iloc[-1] == 0.0


def test_no_future_reading_is_visible_before_its_own_step():
    f = frames()
    f["cgm"].loc[6, "bg_mgdl"] = 400
    g = build_grid(f, ForecastConfig())
    assert g["bg"].iloc[:6].max() < 400


def test_readings_outside_the_plausible_range_are_dropped_not_clipped():
    f = frames()
    f["cgm"].loc[3, "bg_mgdl"] = 0
    g = build_grid(f, ForecastConfig())
    assert np.isnan(g["bg"].iloc[3])


def test_only_the_days_active_pump_contributes_insulin():
    f = frames()
    f["bolus"] = pd.concat([f["bolus"], pd.DataFrame({
        "pump_serial": ["SPARE"], "timestamp": [T0 + pd.Timedelta(minutes=20)], "insulin_units": [9.0]})])
    g = build_grid(f, ForecastConfig())
    assert g["bolus"].sum() == pytest.approx(3.0)


def test_active_pump_is_the_one_with_the_most_readings_that_day():
    f = frames()
    f["cgm"] = pd.concat([f["cgm"], pd.DataFrame({
        "pump_serial": ["SPARE"] * 2, "timestamp": [T0 + pd.Timedelta(minutes=1), T0 + pd.Timedelta(minutes=2)],
        "bg_mgdl": [120, 121], "backfilled": [False, False]})])
    assert active_pump_by_day(f["cgm"]).iloc[0] == "A"


def test_a_clock_set_backwards_marks_the_day_suspect():
    f = frames()
    f["cgm"] = pd.concat([f["cgm"], f["cgm"].assign(
        timestamp=lambda d: d["timestamp"] + pd.Timedelta(seconds=30))]).sort_values("timestamp")
    g = build_grid(f, ForecastConfig(dense_cgm_rows_per_day=5))
    assert g["suspect"].all()


def test_an_override_bolus_without_carbs_is_recorded_separately():
    f = frames()
    f["requests"] = pd.DataFrame({"pump_serial": ["A"], "timestamp": [T0 + pd.Timedelta(minutes=12)],
                                  "carbs_g": [0], "bolus_source": ["override"], "total_requested": [6.0]})
    g = build_grid(f, ForecastConfig())
    assert g["override_u"].sum() == pytest.approx(6.0)
    assert g["carbs"].sum() == 0.0


def test_readings_at_the_sensor_limits_count_as_the_limits():
    # Record 0300 follows record 0200: 450 counts as 400, a zero marked high
    # counts as 400, a zero marked low as 40, a bare zero is dropped.
    f = frames()
    f["cgm"]["glucose_status"] = None
    f["cgm"].loc[2, "bg_mgdl"] = 450
    f["cgm"].loc[3, ["bg_mgdl", "glucose_status"]] = [0, "high"]
    f["cgm"].loc[4, ["bg_mgdl", "glucose_status"]] = [0, "low"]
    f["cgm"].loc[5, "bg_mgdl"] = 0
    g = build_grid(f, ForecastConfig())
    step = [T0 + pd.Timedelta(minutes=5 * i) for i in (2, 3, 4, 5)]
    assert g.loc[step[:3], "bg"].tolist() == [400.0, 400.0, 40.0]
    assert np.isnan(g.loc[step[3], "bg"])
