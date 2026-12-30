"""Known answers from docs/decisions/0203-glucose-episodes.md."""

import numpy as np
import pandas as pd

from core.metrics.episodes import find_episodes

from .helpers import TZ


def _find(values, start="2026-04-13 12:00"):
    t = pd.date_range(pd.Timestamp(start, tz=TZ), periods=len(values), freq="5min")
    return find_episodes(t, np.asarray(values, float), tz=TZ)


def test_ten_minutes_low_is_not_an_episode():
    assert _find([100, 65, 65, 100, 100, 100]).empty


def test_fifteen_minutes_low_is_one_episode():
    ep = _find([100, 65, 60, 65, 100, 100, 100])
    assert len(ep) == 1
    row = ep.iloc[0]
    assert (row["kind"], row["duration_minutes"], row["extreme_bg"]) == ("low", 15.0, 60.0)
    assert not row["cut_by_gap"] and not row["nocturnal"]


def test_ten_minutes_back_does_not_end_it():
    ep = _find([100, 65, 65, 65, 100, 100, 65, 65, 65, 100, 100, 100])
    assert ep["duration_minutes"].tolist() == [40.0]


def test_gap_ends_episode_and_flags_it():
    ep = _find([100, 65, 65, 65, np.nan, 65, 65, 65, 100, 100, 100])
    assert ep["duration_minutes"].tolist() == [15.0, 15.0]
    assert ep["cut_by_gap"].tolist() == [True, True]


def test_very_low_is_reported_inside_low():
    ep = _find([100, 50, 50, 50, 100, 100, 100])
    assert sorted(ep["kind"]) == ["low", "very_low"]


def test_high_thresholds_are_exclusive():
    assert _find([100] + [180] * 5 + [100] * 3).empty
    assert _find([100] + [181] * 5 + [100] * 3)["kind"].tolist() == ["high"]


def test_prolonged_boundaries():
    # low must exceed 120 minutes, very high counts from 120
    assert not _find([100] + [65] * 24 + [100] * 3).iloc[0]["prolonged"]
    assert _find([100] + [65] * 25 + [100] * 3).iloc[0]["prolonged"]
    vh = _find([100] + [260] * 24 + [100] * 3)
    assert vh.loc[vh["kind"] == "very_high", "prolonged"].tolist() == [True]


def test_nocturnal_uses_local_start_hour():
    assert _find([100, 60, 60, 60, 100, 100, 100], "2026-04-13 05:50").iloc[0]["nocturnal"]
    assert not _find([100, 60, 60, 60, 100, 100, 100], "2026-04-13 05:55").iloc[0]["nocturnal"]
