"""Known answers for docs/decisions/0205: how a commanded rate becomes delivery."""

import pandas as pd
import pytest

from core.insulin_delivery import basal_segments, basal_summary

TZ = "America/Los_Angeles"


def _t(hhmm):
    return pd.Timestamp(f"2026-04-13 {hhmm}", tz=TZ)


def _basal(*rows):
    """rows: (HH:MM, rate, source)."""
    return pd.DataFrame(
        [{"timestamp": _t(t), "commanded_rate": r, "rate_source": s} for t, r, s in rows]
    )


def _steady(start, end, rate=1.2):
    ts = pd.date_range(_t(start), _t(end), freq="5min", inclusive="left")
    return pd.DataFrame({"timestamp": ts, "commanded_rate": rate, "rate_source": "algorithm"})


def _suspension(*rows):
    return pd.DataFrame(
        {
            "suspend_timestamp": [_t(a) for a, _ in rows],
            "resume_timestamp": [_t(b) if b else pd.NaT for _, b in rows],
        }
    )


def _summary(basal, suspension=None, end="12:00"):
    return basal_summary(basal_segments(basal, suspension, _t("10:00"), _t(end)))


def test_rate_is_held_15_minutes_then_unknown():
    s = _summary(_basal(("10:00", 1.2, "algorithm")))
    assert s["units"] == pytest.approx(0.3)
    assert s["unknown_minutes"] == pytest.approx(105)


def test_closed_suspension_is_cut_out():
    s = _summary(_steady("10:00", "12:00"), _suspension(("10:30", "11:00")))
    assert s["units"] == pytest.approx(1.8)
    assert s["suspended_minutes"] == pytest.approx(30)


def test_stale_open_suspension_ends_at_next_positive_command():
    basal = pd.concat([_basal(("10:00", 0.0, "suspended")), _steady("11:00", "12:00")])
    s = _summary(basal, _suspension(("10:00", None)))
    assert s["units"] == pytest.approx(1.2)
    assert s["suspended_minutes"] == pytest.approx(60)


def test_open_suspension_without_later_delivery_runs_to_window_end():
    s = _summary(_steady("10:00", "10:30"), _suspension(("10:30", None)))
    assert s["units"] == pytest.approx(0.6)
    assert s["suspended_minutes"] == pytest.approx(90)


def test_suspended_zero_rate_holds_until_next_command():
    basal = pd.concat([_basal(("10:00", 0.0, "suspended")), _steady("11:00", "12:00")])
    s = _summary(basal)
    assert (s["suspended_minutes"], s["unknown_minutes"]) == (60, 0)


def test_last_suspended_zero_rate_is_known_only_for_the_hold_time():
    s = _summary(_basal(("10:00", 0.0, "suspended")))
    assert (s["suspended_minutes"], s["unknown_minutes"]) == (15, 105)


def test_algorithm_zero_rate_is_not_a_suspension():
    s = _summary(_basal(("10:00", 0.0, "algorithm"), ("11:00", 0.0, "algorithm")))
    assert s["suspended_minutes"] == 0
    assert s["delivering_minutes"] == pytest.approx(30)
