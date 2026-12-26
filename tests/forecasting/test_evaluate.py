"""Known-answer tests for scoring."""

from __future__ import annotations

import numpy as np
import pytest

from forecasting.evaluate import average_precision, paired_bootstrap, score


def test_scores_are_the_plain_definitions():
    actual = np.array([100.0, 200.0])
    forecast = np.array([110.0, 180.0])
    got = score(np.array([100.0, 200.0]), actual, forecast)
    assert got["rmse"] == pytest.approx(np.sqrt((100 + 400) / 2))
    assert got["mae"] == pytest.approx(15.0)
    assert got["bias"] == pytest.approx(-5.0)
    assert got["mard"] == pytest.approx((0.1 + 0.1) / 2 * 100)


def test_errors_are_reported_by_the_range_glucose_was_actually_in():
    actual = np.array([60.0, 150.0, 250.0])
    forecast = np.array([70.0, 150.0, 230.0])
    got = score(actual, actual, forecast)
    assert got["mae_low"] == pytest.approx(10.0)
    assert got["mae_in_range"] == pytest.approx(0.0)
    assert got["mae_high"] == pytest.approx(20.0)


def test_the_difference_in_error_is_zero_when_two_models_agree():
    sq = np.array([4.0, 9.0, 16.0, 25.0])
    point, lo, hi = paired_bootstrap(np.array(["a", "a", "b", "b"]), sq, sq, reps=50)
    assert (point, lo, hi) == (0.0, 0.0, 0.0)


def test_a_perfect_ranking_scores_one():
    assert average_precision(np.array([1, 1, 0, 0]), np.array([4.0, 3.0, 2.0, 1.0])) == pytest.approx(1.0)
    assert average_precision(np.array([0, 1]), np.array([2.0, 1.0])) == pytest.approx(0.5)
