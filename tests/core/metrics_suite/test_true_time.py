"""``timestamp_utc`` is used for elapsed time, the pump's wall clock for time of day."""

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from core.metrics import ReportWindow
from core.metrics.meals import meal_table
from core.metrics.preprocess import clean_cgm
from core.metrics.settings import MetricSettings
from core.metrics.suite import compute_metric_suite

from .helpers import TZ, Config, requests

DAY = dt.date(2026, 4, 14)


def shifted(bg, *, hours_behind, start="2026-04-14 00:00"):
    """Readings 5 minutes apart. The wall clock trails true home time by ``hours_behind``."""
    true = pd.date_range(pd.Timestamp(start, tz=TZ), periods=len(bg), freq="5min")
    behind = pd.to_timedelta(np.broadcast_to(hours_behind, len(bg)), unit="h")
    return pd.DataFrame(
        {
            "timestamp": true.tz_convert("UTC") - behind,
            "timestamp_utc": true.tz_convert("UTC"),
            "bg_mgdl": np.asarray(bg, dtype=float),
            "backfilled": False,
            "pump_serial": "PUMP1",
        }
    )


def suite(cgm):
    return compute_metric_suite(
        {"cgm": cgm}, config=Config(), window=ReportWindow(end_date=DAY, days=1, tz=TZ)
    )


def test_clock_set_back_an_hour_loses_nothing():
    # noon to 1 pm happens twice on the pump's clock
    behind = np.where(np.arange(276) < 156, 0.0, 1.0)
    bg = 100 + np.arange(276) * 0.5
    frame = shifted(bg, hours_behind=behind)
    clean, counts = clean_cgm(frame, MetricSettings())
    assert counts.duplicates_dropped == 0 and len(clean) == 276
    s = suite(frame)
    # a steady climb of 0.5 per reading is 6 mg/dL per hour, clock change or not
    assert s.values["mag"].value == pytest.approx(6.0)


def test_night_is_judged_by_the_clock_on_the_pump():
    bg = np.full(276, 120.0)
    bg[120:132] = 60  # true home time 10:00 to 11:00, pump clock 02:00 to 03:00
    s = suite(shifted(bg, hours_behind=8.0))
    low = s.episodes[s.episodes["kind"] == "low"]
    assert low["start"].dt.hour.tolist() == [2]
    assert low["nocturnal"].tolist() == [True]


def test_meal_response_uses_true_time_and_reports_pump_time():
    bg = np.full(120, 100.0)
    bg[60:72] = 160  # an hour after the meal, true time
    cgm = shifted(bg, hours_behind=8.0)
    req = requests([("2026-04-13 20:00", 1, 40, "user")])  # pump clock
    req["timestamp_utc"] = pd.Timestamp("2026-04-14 04:00", tz=TZ).tz_convert("UTC")
    m = meal_table(req, cgm, tz=TZ, high=180.0, settings=MetricSettings()).iloc[0]
    assert m["minutes_to_peak"] == 60 and m["peak_rise"] == 60
    assert m["meal_start"] == pd.Timestamp("2026-04-13 20:00", tz=TZ)


def test_true_time_on_only_some_rows_falls_back_to_the_wall_clock():
    frame = shifted(np.full(276, 120.0), hours_behind=8.0)
    frame.loc[3, "timestamp_utc"] = pd.NaT
    clean, _ = clean_cgm(frame, MetricSettings())
    assert (clean["ts"] == clean["wall"]).all()
