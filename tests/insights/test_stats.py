"""Known answers from docs/decisions/0401."""

import numpy as np
import pytest

from insights import stats


def test_sign_flip_exact():
    # 32 sign patterns; only all-plus and all-minus are as extreme.
    assert stats.sign_flip_p([10] * 5, permutations=1) == 2 / 32


def test_two_group_exact():
    # Six ways to split four values in two pairs; two are as extreme.
    assert stats.two_group_p([1, 2], [3, 4], permutations=1) == pytest.approx(2 / 6)


def test_benjamini_hochberg_by_hand():
    assert stats.benjamini_hochberg([0.03, 0.01, 0.5, 0.02]) == pytest.approx([0.04, 0.04, 0.5, 0.04])
    assert stats.benjamini_hochberg([]) == []


def test_within_day_ignores_differences_between_days():
    # Group members sit only on days that ran 100 higher; within a day nothing differs.
    values = [200, 200, 100, 100] * 6
    group = [True, False, False, False] * 6
    days = np.repeat(np.arange(12), 2)
    assert stats.within_day_p(values, group, days, permutations=500) == 1.0


def test_within_day_finds_a_difference_inside_days():
    values = [150, 100] * 10
    group = [True, False] * 10
    # Chance of all ten days pointing one way, either way: 2/1024.
    p = stats.within_day_p(values, group, np.repeat(np.arange(10), 2), permutations=20000)
    assert p == pytest.approx(2 / 1024, abs=0.0015)


def test_empty_input_is_never_evidence():
    assert stats.sign_flip_p([], permutations=10) == 1.0
    assert stats.two_group_p([], [1.0], permutations=10) == 1.0
