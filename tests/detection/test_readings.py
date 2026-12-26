"""Known answers for the cleaned glucose values every quick summary uses (record 0200)."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from apps.local.chart_prep import _compute_stats
from apps.personal.telegram.digest import build_day_digest
from detection.features import daily_features
from detection.readings import glucose_values

T0 = pd.Timestamp("2031-01-15 08:00", tz="America/Los_Angeles")


def cgm(values, *, status=None, pumps=None, backfilled=None, minutes=None):
    n = len(values)
    minutes = minutes if minutes is not None else [5 * i for i in range(n)]
    return pd.DataFrame({
        "timestamp": [T0 + pd.Timedelta(minutes=m) for m in minutes],
        "bg_mgdl": values,
        "glucose_status": status if status is not None else [None] * n,
        "pump_serial": pumps if pumps is not None else ["A"] * n,
        "backfilled": backfilled if backfilled is not None else [False] * n,
    })


def test_values_follow_the_shared_rule():
    out = glucose_values(cgm(
        [100, 0, 450, 30, 0, 0, 120],
        status=[None, None, None, None, "high", "low", "do_not_show"],
    ))
    # zero dropped, 450 held at 400, 30 at 40, high and low statuses at the ends,
    # do-not-show dropped
    assert out.tolist() == [100.0, 400.0, 40.0, 400.0, 40.0]


def test_a_backfilled_copy_counts_once():
    out = glucose_values(cgm([100, 101], backfilled=[False, True], minutes=[0, 1]))
    assert out.tolist() == [100.0]


def test_a_copy_logged_by_a_second_pump_counts_once():
    out = glucose_values(cgm([100, 100, 110], pumps=["A", "B", "A"], minutes=[0, 1, 5]))
    assert out.tolist() == [100.0, 110.0]


def test_without_timestamps_only_the_value_rule_applies():
    out = glucose_values(pd.DataFrame({"bg_mgdl": [100, 0, 500]}))
    assert out.tolist() == [100.0, 400.0]


def test_nothing_in_gives_nothing_out():
    assert glucose_values(None).empty
    assert glucose_values(pd.DataFrame()).empty


def test_digest_mean_and_count_leave_out_zeros_and_copies():
    text = build_day_digest(
        label="Today", day=date(2031, 1, 15),
        cgm=cgm([100, 0, 200, 201], backfilled=[False, False, False, True],
                minutes=[0, 5, 10, 11]),
        bolus=pd.DataFrame(), requests=pd.DataFrame(), alert_count=0, low=70, high=180,
    )
    assert "Mean BG: 150 mg/dL (2 readings)" in text
    assert "TIR (70–180): <b>50%</b>" in text


def test_local_day_stats_leave_out_zeros():
    empty = pd.DataFrame()
    stats = _compute_stats(cgm([100, 0, 200]), empty, 0.0, empty, low=70, high=180)
    assert stats.avg_bg == pytest.approx(150.0)
    assert stats.tir_pct == pytest.approx(50.0)


def test_daily_features_count_a_high_status_reading_as_high(default_config):
    day = date(2031, 1, 15)
    frames = {"cgm": cgm([100, 0, 0], status=[None, "high", None])}
    f = daily_features(frames, day, default_config)
    assert f["mean_bg"] == pytest.approx(250.0)  # (100 + 400) / 2; the bare zero is dropped
    assert f["time_above_250"] == pytest.approx(0.5)
