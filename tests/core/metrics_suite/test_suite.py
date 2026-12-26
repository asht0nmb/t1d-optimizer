"""Contract tests for docs/decisions/0207-metric-suite-output.md."""

import datetime as dt
import json

import numpy as np
import pandas as pd
import pytest

from core.metrics import ReportWindow, compute_cgm_report
from core.metrics.agp import agp_profile
from core.metrics.registry import METRICS
from core.metrics.settings import MetricSettings
from core.metrics.suite import compute_metric_suite

from .helpers import TZ, Config, basal, bolus, cgm, requests

END = dt.date(2026, 4, 14)


def _window(days):
    return ReportWindow(end_date=END, days=days, tz=TZ)


def _frames(days):
    start = END - dt.timedelta(days=days - 1)
    n = days * 288
    bg = 140 + 50 * np.sin(np.arange(n) * 2 * np.pi / 72)
    ds = [start + dt.timedelta(days=i) for i in range(days)]
    return {
        "cgm": cgm(str(start), bg),
        "basal": basal(str(start), str(END + dt.timedelta(days=1)), 1.0),
        "bolus": bolus([(f"{d} 12:01", i, 6.0) for i, d in enumerate(ds)]),
        "requests": requests([(f"{d} 12:00", i, 50, "user") for i, d in enumerate(ds)]),
    }


def test_no_tables_withholds_everything_with_a_reason():
    s = compute_metric_suite({}, config=Config(), window=_window(14))
    assert set(s.values) == set(METRICS)
    assert all(v.value is None and v.reason for v in s.values.values())
    json.dumps(s.to_dict(), allow_nan=False)


def test_full_window_returns_every_metric():
    s = compute_metric_suite(_frames(14), config=Config(), window=_window(14))
    missing = {k: v.reason for k, v in s.values.items() if v.value is None}
    assert missing == {}
    assert all(v.reason is None and v.n > 0 for v in s.values.values())
    assert s.values["total_daily_insulin"].value == pytest.approx(30.0)
    assert s.values["basal_share"].value == pytest.approx(80.0)
    assert s.values["carbs_per_day"].value == pytest.approx(50.0)
    json.dumps(s.to_dict(), allow_nan=False)


def test_thirteen_days_withholds_gmi_but_not_mean():
    s = compute_metric_suite(_frames(13), config=Config(), window=_window(13))
    assert s.values["gmi"].value is None and "14" in s.values["gmi"].reason
    assert s.values["mean_glucose"].value == pytest.approx(140.0, abs=0.5)


def test_suite_agrees_with_report():
    f = _frames(14)
    s = compute_metric_suite(f, config=Config(), window=_window(14)).values
    r = compute_cgm_report(f["cgm"], config=Config(), window=_window(14))
    for key, field in {
        "time_in_range": "tir", "gmi": "gmi", "gri": "gri", "lbgi": "lbgi",
        "mage": "mage", "modd": "modd", "conga_1h": "conga", "cv": "cv_pct",
    }.items():
        assert s[key].value == pytest.approx(getattr(r, field)), key


def test_report_ignores_zero_readings():
    df = cgm("2026-04-14", [0, 100] * 100)
    r = compute_cgm_report(df, config=Config(), window=_window(1))
    assert (r.tir, r.tbr2, r.mean_bg, r.n_readings) == (100.0, 0.0, 100.0, 100)


def test_daily_and_blocks_shapes():
    s = compute_metric_suite(_frames(14), config=Config(), window=_window(14))
    assert len(s.daily) == 14
    assert s.daily["coverage_pct"].tolist() == pytest.approx([100.0] * 14)
    assert s.time_blocks["block"].tolist() == ["00-06", "06-12", "12-18", "18-24"]
    assert len(s.meals) == 14
    assert {"start_minute", "p50", "n_days", "sparse"} <= set(s.agp.columns)
    assert not s.agp["sparse"].any()


def test_every_metric_is_documented():
    for m in METRICS.values():
        assert m.title and m.definition and m.source and m.group
        assert m.decision.startswith("02")


def test_agp_smoothing_does_not_bridge_empty_stretches():
    df = pd.concat([cgm("2026-04-14 06:00", [100]), cgm("2026-04-14 18:00", [300])])
    out = agp_profile(df, days=1, end_date=END, tz=TZ)
    assert out["p50"].tolist() == pytest.approx([100.0, 300.0])


def test_agp_ignores_zeros():
    out = agp_profile(cgm("2026-04-14 06:00", [0, 100, 100]), days=1, end_date=END, tz=TZ)
    assert out["p05"].tolist() == [100.0]


def test_settings_reject_unknown_keys():
    with pytest.raises(ValueError, match="basal_hold"):
        MetricSettings.from_config(Config(raw={"metrics": {"basal_hold": 3}}))


def test_user_config_states_every_setting():
    from dataclasses import fields

    from detection.config import load_config

    block = load_config().raw["metrics"]
    assert set(block) == {f.name for f in fields(MetricSettings)}
