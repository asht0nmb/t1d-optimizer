"""`main.py metrics`: read stored tables, print the suite and an optional comparison."""

import datetime as dt

import numpy as np
import pytest

from core.storage import InMemoryStorage
from scripts.metrics_report import build, render

from tests.core.metrics_suite.helpers import Config, cgm


@pytest.fixture
def storage():
    s = InMemoryStorage()
    days = np.repeat([100, 110] * 8 + [130, 140] * 8, 288)
    s.upsert_table("cgm", cgm("2026-04-01", days).assign(seqnum=range(len(days))))
    return s


def test_prints_values_units_and_reasons(storage):
    suite, comparison = build(storage, Config(), end=dt.date(2026, 5, 2), days=16)
    assert comparison is None
    text = render(suite)
    assert "2026-04-17 to 2026-05-02" in text
    assert "Mean glucose" in text and "135" in text and "mg/dL" in text
    assert "No bolus records" in text or "No day has a complete basal record" in text
    assert "Average of all readings." not in text
    assert "Average of all readings." in render(suite, explain=True)


def test_compares_with_the_period_just_before(storage):
    suite, comparison = build(storage, Config(), end=dt.date(2026, 5, 2), days=16, compare=True)
    assert comparison.before.end_date == dt.date(2026, 4, 16)
    text = render(suite, comparison)
    line = next(x for x in text.splitlines() if x.startswith("Mean glucose") and "->" in x)
    assert "105" in line and "135" in line and "+30" in line and "clear" in line


def test_default_end_is_the_last_full_day_stored(storage):
    suite, _ = build(storage, Config(), end=None, days=14)
    # the last reading is 2 May 23:55, so 1 May is the last day known to be over
    assert suite.window.end_date == dt.date(2026, 5, 1)
