"""Model behaviour, including the direction insulin is allowed to act."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from forecasting import models

# LightGBM is in the optional ``ml`` group: uv sync --group ml
pytest.importorskip("lightgbm")


def training_set(n=4000, seed=0):
    """Insulin lowers glucose, but is given when glucose is already rising.

    This is the correlation that makes an unconstrained model learn insulin's
    effect backwards, reported in Scientific Reports 13, 16865 (2023).
    """
    rng = np.random.default_rng(seed)
    rise = rng.normal(0, 20, n)
    insulin = np.clip(rise, 0, None) / 10 + rng.normal(0, 0.2, n)
    y = rise - 15 * insulin + rng.normal(0, 5, n)
    x = pd.DataFrame({"d3": rise, "insulin_ahead": -15 * insulin, "carbs_ahead": np.zeros(n),
                      "bolus_0_30": insulin, "iob": insulin, "dev_30": rise / 3})
    return x, y


def test_an_unconstrained_model_can_learn_insulin_backwards():
    x, y = training_set()
    m = models.Trees(list(x.columns), params={"n_estimators": 60}).fit(x, y)
    more = x.assign(insulin_ahead=x["insulin_ahead"] - 30, bolus_0_30=x["bolus_0_30"] + 2, iob=x["iob"] + 2)
    effect = m.predict(more) - m.predict(x)
    assert (effect > 0).mean() > 0.1, "this dataset no longer reproduces the failure the constraint is for"


def test_the_constrained_model_never_raises_the_forecast_when_insulin_is_added():
    x, y = training_set()
    m = models.Trees(list(x.columns), physical=True).fit(x, y)
    more = x.assign(insulin_ahead=x["insulin_ahead"] - 30)
    assert (m.predict(more) - m.predict(x) <= 1e-9).all()


def test_the_constrained_model_never_lowers_the_forecast_when_carbs_are_added():
    x, y = training_set()
    m = models.Trees(list(x.columns), physical=True).fit(x, y)
    more = x.assign(carbs_ahead=x["carbs_ahead"] + 40)
    assert (m.predict(more) - m.predict(x) >= -1e-9).all()


def test_persistence_predicts_no_change():
    x, _ = training_set(50)
    assert (models.Persistence().predict(x) == 0).all()


def test_damped_trend_fits_one_factor_and_shrinks_the_slope():
    x = pd.DataFrame({"d3": np.array([-10.0, 0.0, 10.0, 20.0])})
    m = models.DampedTrend().fit(x, np.array([-5.0, 0.0, 5.0, 10.0]))
    assert m.k == pytest.approx(0.5)
    assert m.predict(x) == pytest.approx([-5.0, 0.0, 5.0, 10.0])


def test_the_oref_style_projection_follows_insulin_down_with_no_deviation():
    x = pd.DataFrame({"insulin_ahead": [-30.0], "carbs_ahead": [0.0], "dev_30": [0.0]})
    assert models.OrefStyle(60).predict(x) == pytest.approx([-30.0])


def test_the_oref_style_projection_fades_a_rise_over_an_hour():
    x = pd.DataFrame({"insulin_ahead": [0.0], "carbs_ahead": [0.0], "dev_30": [2.0]})
    # Weights 11/12 ... 0 over twelve steps sum to 5.5, so a 2 mg/dL deviation gives 11.
    assert models.OrefStyle(60).predict(x) == pytest.approx([11.0])
