"""Known answers from docs/decisions/0200-cgm-cleaning-for-metrics.md."""

import numpy as np
import pandas as pd
import pytest

from core.metrics.preprocess import clean_cgm, to_grid
from core.metrics.settings import MetricSettings

from .helpers import cgm

S = MetricSettings()


def test_zero_readings_are_removed_and_counted():
    out, q = clean_cgm(cgm("2026-04-13 12:00", [0, 100, 200]), S)
    assert out["bg"].tolist() == [100.0, 200.0]
    assert q.no_reading_dropped == 1


def test_extremes_are_clipped_not_dropped():
    out, q = clean_cgm(cgm("2026-04-13 12:00", [30, 100, 500]), S)
    assert out["bg"].tolist() == [40.0, 100.0, 400.0]
    assert (q.clipped_low, q.clipped_high) == (1, 1)


def test_live_reading_replaces_near_duplicate_backfill():
    df = pd.concat(
        [
            cgm("2026-04-13 12:00:00", [90], backfilled=True),
            cgm("2026-04-13 12:00:30", [100], backfilled=False),
        ]
    )
    out, q = clean_cgm(df, S)
    assert out["bg"].tolist() == [100.0]
    assert q.duplicates_dropped == 1


def test_first_live_reading_wins_over_later_live_duplicate():
    df = pd.concat([cgm("2026-04-13 12:00:00", [344]), cgm("2026-04-13 12:00:01", [136])])
    out, _ = clean_cgm(df, S)
    assert out["bg"].tolist() == [344.0]


def test_empty_and_missing_columns():
    for df in (None, pd.DataFrame(), pd.DataFrame({"x": [1]})):
        out, q = clean_cgm(df, S)
        assert out.empty and q.raw_rows == 0


def _grid(df, end):
    out, _ = clean_cgm(df, S)
    since = pd.Timestamp("2026-04-13 12:00", tz="America/Los_Angeles")
    return to_grid(out, since, pd.Timestamp(end, tz="America/Los_Angeles"), S)[1]


def test_grid_fills_a_15_minute_gap():
    got = _grid(cgm("2026-04-13 12:00", [100, 130], minutes=15), "2026-04-13 12:20")
    assert got.tolist() == pytest.approx([100, 110, 120, 130])


def test_grid_leaves_a_30_minute_gap_empty():
    got = _grid(cgm("2026-04-13 12:00", [100, 160], minutes=30), "2026-04-13 12:35")
    assert got[[0, 6]].tolist() == [100, 160]
    assert np.isnan(got[1:6]).all()
