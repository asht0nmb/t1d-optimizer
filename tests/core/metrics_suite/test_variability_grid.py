"""Known answers from docs/decisions/0202-variability-metrics.md."""

import numpy as np
import pandas as pd
import pytest

from core.metrics import variability as v

from .helpers import TZ, cgm


def test_modd_pairs_days_whose_clock_drifted():
    df = pd.concat(
        [cgm("2026-04-13 00:00:00", [120] * 288), cgm("2026-04-14 00:00:37", [140] * 287)]
    )
    # One grid point at midnight falls between the two days' levels.
    assert v.modd(df, tz=TZ) == pytest.approx(20.0, abs=0.01)


def test_modd_ignores_non_consecutive_days():
    df = pd.concat([cgm("2026-04-13", [120] * 288), cgm("2026-04-15", [140] * 288)])
    assert v.modd(df, tz=TZ) is None


def test_mage_ignores_a_dip_smaller_than_one_sd():
    assert v.mage([100, 150, 145, 200, 100]) == pytest.approx(100.0)


def test_mage_averages_mean_rise_and_mean_fall():
    # rises 100 and 60 (mean 80), fall 80
    assert v.mage([100, 200, 120, 180]) == pytest.approx(80.0)


def test_mage_does_not_join_segments():
    # Joined, 100 -> 300 would look like a rise of 200.
    out = v.mage_segments([np.full(5, 100.0), np.full(5, 300.0)])
    assert out == 0.0


def test_mag_known_slope():
    assert v.mag(np.arange(100.0, 200.0, 10.0)) == pytest.approx(120.0)


def test_gvp_known_slope():
    assert v.gvp(np.arange(100.0, 200.0, 5.0)) == pytest.approx(100 * (2**0.5 - 1))


def test_mag_and_gvp_skip_gaps():
    x = np.array([100.0, 100.0, np.nan, 300.0, 300.0])
    assert v.mag(x) == 0.0
    assert v.gvp(x) == pytest.approx(0.0)


def test_mag_gvp_undefined_without_pairs():
    assert v.mag(np.array([100.0, np.nan])) is None
    assert v.gvp(np.array([])) is None


def test_adrr_is_mean_of_daily_extreme_risks():
    from core.metrics.risk_indices import adrr, hbgi, lbgi

    days = [np.array([50.0, 112.0, 300.0]), np.array([112.5, 200.0])]
    expected = ((lbgi([50.0]) + hbgi([300.0])) + hbgi([200.0])) / 2
    assert adrr(days) == pytest.approx(expected, abs=1e-6)
    assert adrr([]) is None
