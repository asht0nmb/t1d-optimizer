"""Findings checked on hand-built data and on made-up patients."""

import dataclasses
import datetime as dt

import pandas as pd
import pytest

from insights import patterns, synthetic, tables
from insights.config import InsightsConfig

END = dt.date(2026, 6, 28)
TZ = synthetic.TZ


@pytest.fixture
def cfg(default_config):
    return dataclasses.replace(InsightsConfig.from_app(default_config), permutations=1000)


def flat(days=14, level=120):
    start = pd.Timestamp(END - dt.timedelta(days=days - 1), tz=TZ)
    time = pd.date_range(start, periods=days * 288, freq="5min")
    return pd.DataFrame({"pump_serial": "S", "seqnum": range(len(time)), "timestamp": time,
                         "bg_mgdl": level, "backfilled": False})


def run(frames, cfg, days=14):
    loaded = tables.load(frames, end_date=END, days=days, tz=TZ)
    return patterns.find_patterns(loaded, cfg, window="")


def by_id(result):
    return {f.candidate.id: f.candidate for f in result.findings}


def set_bg(cgm, day_from_start, hhmm, minutes, value):
    t = cgm["timestamp"].iloc[0] + pd.Timedelta(days=day_from_start) + pd.Timedelta(hhmm)
    inside = (cgm["timestamp"] >= t) & (cgm["timestamp"] < t + pd.Timedelta(minutes=minutes))
    cgm.loc[inside, "bg_mgdl"] = value


@pytest.mark.parametrize("minutes, found", [(15, True), (10, False)])
def test_low_needs_fifteen_minutes(cfg, minutes, found):
    cgm = flat()
    for day in (1, 4, 8):
        set_bg(cgm, day, "03:00:00", minutes, 65)
    assert ("block_low.overnight" in by_id(run({"cgm": cgm}, cfg))) is found


def test_low_counts_and_lowest_reading_by_hand(cfg):
    cgm = flat()
    for day, value in ((1, 65), (4, 58), (8, 62)):
        set_bg(cgm, day, "03:00:00", 30, value)
    low = by_id(run({"cgm": cgm}, cfg))["block_low.overnight"]
    assert [f.display for f in low.facts] == ["3 of 14 nights", "58 mg/dL"]


def test_two_lows_are_not_a_pattern(cfg):
    cgm = flat()
    for day in (1, 8):
        set_bg(cgm, day, "03:00:00", 30, 60)
    assert by_id(run({"cgm": cgm}, cfg)) == {}


def test_evening_highs_by_hand(cfg):
    cgm = flat()
    for day in range(14):
        set_bg(cgm, day, "18:00:00", 210, 220)  # 3.5 of the 7 evening hours
    found = by_id(run({"cgm": cgm}, cfg))
    assert list(found) == ["block_high.evening"]
    assert [f.display for f in found["block_high.evening"].facts] == ["50%", "0%"]


def test_flat_glucose_gives_nothing(cfg):
    result = run({"cgm": flat()}, cfg)
    assert result.findings == []


def test_no_data_and_missing_tables_do_not_crash(cfg):
    assert run({}, cfg).findings == []
    assert run({"cgm": pd.DataFrame(), "requests": pd.DataFrame()}, cfg).checked == 0


def test_too_few_days_is_reported_not_hidden(cfg):
    result = run({"cgm": flat(days=5)}, cfg, days=5)
    assert result.findings == []
    assert "Needs at least 10 days; this period has 5." in {s.reason for s in result.skipped}


def test_recovery_that_never_ends_is_shown_as_a_minimum(cfg):
    frames = synthetic.patient("meal_spacing", 90, seed=1, end_date=END)
    spacing = by_id(run(frames, cfg, days=28))["meal_spacing"]
    assert spacing.facts[0].display == "180 minutes or more"
    assert spacing.facts[1].value < 180


def test_meals_during_an_insulin_stop_are_left_out(cfg):
    frames = synthetic.patient("breakfast_rises", 60, seed=1, end_date=END)
    starts = frames["requests"].loc[
        frames["requests"]["timestamp"].dt.hour.between(6, 10), "timestamp"]
    frames["suspension"] = pd.DataFrame({
        "suspend_timestamp": starts, "resume_timestamp": starts + pd.Timedelta(hours=1),
        "suspend_reason": "alarm"})
    assert "meal_block.morning" not in by_id(run(frames, cfg, days=28))
    frames["suspension"]["suspend_reason"] = "plgs_auto"
    assert "meal_block.morning" in by_id(run(frames, cfg, days=28))


@pytest.mark.parametrize("scenario", synthetic.PLANTED)
def test_large_planted_pattern_is_found(cfg, scenario):
    target, sizes = synthetic.PLANTED[scenario]
    found = [target in by_id(run(synthetic.patient(scenario, sizes[-1], seed=s, end_date=END),
                                 cfg, days=28)) for s in range(3)]
    assert all(found)


@pytest.mark.parametrize("scenario", synthetic.NULLS)
def test_nothing_planted_gives_nothing(cfg, scenario):
    for seed in range(3):
        assert by_id(run(synthetic.patient(scenario, seed=seed, end_date=END), cfg, days=28)) == {}


def test_autumn_clock_change_does_not_crash(cfg):
    end = dt.date(2026, 11, 8)
    frames = synthetic.patient("overnight_lows", 0.5, seed=1, end_date=end)
    loaded = tables.load(frames, end_date=end, days=28, tz=TZ)
    assert patterns.find_patterns(loaded, cfg, window="").findings
