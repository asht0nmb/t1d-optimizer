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
    cgm = flat(28)
    for day in range(28):
        set_bg(cgm, day, "18:00:00", 210, 220)  # 3.5 of the 7 evening hours
    found = by_id(run({"cgm": cgm}, cfg, days=28))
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


# -- found by review, 2026-12-26 -------------------------------------------------


def requests(cgm, rows):
    """rows: (day, "HH:MM:SS", carbs)."""
    start = cgm["timestamp"].iloc[0]
    df = pd.DataFrame([(start + pd.Timedelta(days=d) + pd.Timedelta(t), c) for d, t, c in rows],
                      columns=["timestamp", "carbs_g"])
    return df.assign(pump_serial="S", bolus_id=range(len(df)))


def meal(cgm, day, hhmm, rise):
    """Glucose ``rise`` above 120 from 30 to 90 minutes after ``hhmm``."""
    at = pd.Timedelta(hhmm) + pd.Timedelta(minutes=30)
    set_bg(cgm, day, str(at).split()[-1], 60, 120 + rise)


def test_low_across_midnight_counts_in_both_blocks(cfg):
    cgm = flat(28)
    for day in range(0, 27, 3):
        set_bg(cgm, day, "23:00:00", 240, 60)
    found = by_id(run({"cgm": cgm}, cfg, days=28))
    assert {"block_low.evening", "block_low.overnight"} <= set(found)
    assert found["block_low.overnight"].facts[0].display == "9 of 28 nights"
    assert "fasting_rise" not in found  # leaving a low is not a fasting rise


def test_low_before_a_sensor_gap_still_counts(cfg):
    cgm = flat(28)
    for day in range(0, 28, 2):
        set_bg(cgm, day, "02:00:00", 60, 48)
    t = cgm["timestamp"]
    gap = (t.dt.hour >= 3) & (t.dt.hour < 6) & (((t - t.iloc[0]).dt.days % 2) == 0)
    assert "block_low.overnight" in by_id(run({"cgm": cgm[~gap]}, cfg, days=28))


def test_few_lows_are_mentioned_even_when_not_reported(cfg):
    cgm = flat(28)
    for day in (3, 9):
        set_bg(cgm, day, "03:00:00", 30, 50)
    result = run({"cgm": cgm}, cfg, days=28)
    reason = {s.id: s.reason for s in result.not_reported}["block_low.overnight"]
    assert reason.startswith("There was a low overnight on 2 of 28 nights, reaching 50 mg/dL.")


def test_lowest_reading_is_a_reading(cfg):
    cgm = flat(28)
    cgm["timestamp"] += pd.Timedelta(minutes=2, seconds=30)
    for day in (3, 9, 15):
        set_bg(cgm, day, "03:00:00", 30, 60)
        set_bg(cgm, day, "03:15:00", 5, 44)
    assert by_id(run({"cgm": cgm}, cfg, days=28))["block_low.overnight"].facts[1].display == "44 mg/dL"


def test_lows_in_most_blocks_become_one_finding(cfg):
    cgm = flat(28)
    for day in range(0, 28, 4):
        for hhmm in ("03:00:00", "08:00:00", "14:00:00", "20:00:00"):
            set_bg(cgm, day, hhmm, 30, 60)
    result = run({"cgm": cgm}, cfg, days=28)
    assert [f.candidate.id for f in result.findings] == ["any_low"]
    assert result.findings[0].candidate.facts[0].display == "7 of 28 days"


def test_high_block_needs_medians_to_agree(cfg):
    # Evening is above range for less of a typical day than the rest, though its mean is higher.
    cgm = flat(28)
    for day in range(28):
        if day % 2:
            set_bg(cgm, day, "17:00:00", 420, 220)
        else:
            set_bg(cgm, day, "17:00:00", 160, 220)
            set_bg(cgm, day, "06:00:00", 660, 220)
    found = by_id(run({"cgm": cgm}, cfg, days=28))
    if "block_high.evening" in found:
        a, b = found["block_high.evening"].facts
        assert a.value > b.value


def test_meal_difference_must_hold_within_days(cfg):
    # Mornings rise 20 less than evenings on every day with both, but large
    # rises on morning-only days would make pooled mornings look worse.
    cgm, rows = flat(28), []
    for day in range(28):
        both = day < 14
        meal(cgm, day, "08:00:00", 40 if both else 150)
        rows.append((day, "08:00:00", 50))
        if both:
            meal(cgm, day, "18:00:00", 60)
            rows.append((day, "18:00:00", 50))
    found = by_id(run({"cgm": cgm, "requests": requests(cgm, rows)}, cfg, days=28))
    assert "meal_block.morning" not in found


def test_small_night_carbs_rule_a_night_out(cfg):
    frames = synthetic.patient("fasting_rise", 40, seed=1, end_date=END)
    assert "fasting_rise" in by_id(run(frames, cfg, days=28))
    nights = pd.date_range("2026-06-01 03:55", periods=28, freq="D", tz=TZ)
    extra = pd.DataFrame({"timestamp": nights, "carbs_g": 8, "pump_serial": "S",
                          "bolus_id": range(900, 928)})
    frames["requests"] = pd.concat([frames["requests"], extra], ignore_index=True)
    assert "fasting_rise" not in by_id(run(frames, cfg, days=28))


def test_streaks_of_similar_days_are_rarely_called_a_pattern(cfg):
    hits = 0
    for seed in range(20):
        found = by_id(run(synthetic.patient("streaky", seed=seed, end_date=END), cfg, days=28))
        hits += any(not i.startswith(("block_low", "any_low")) for i in found)
    assert hits <= 3


def test_time_of_day_uses_the_pump_clock(cfg):
    # The pump's clock runs three hours ahead of true time.
    frames = synthetic.patient("overnight_lows", 0.5, seed=1, end_date=END)
    for df in (frames["cgm"], frames["requests"]):
        df["timestamp_utc"] = df["timestamp"].dt.tz_convert("UTC") - pd.Timedelta(hours=3)
    assert list(by_id(run(frames, cfg, days=28))) == ["block_low.overnight"]


def test_small_consistent_difference_is_noted_not_reported(cfg):
    # 105 of 420 evening minutes is 25%: over half the 35% needed, but short of it.
    cgm = flat(28)
    for day in range(28):
        set_bg(cgm, day, "18:00:00", 105, 220)
    result = run({"cgm": cgm}, cfg, days=28)
    assert result.small == ["block_high.evening"] and not result.findings
    reason = next(s.reason for s in result.not_reported if s.id == "block_high.evening")
    assert reason.startswith("Smaller than the size reported as a pattern, but consistent.")
    assert "25% of the evening hours" in reason
