"""Forecasters, from "nothing changes" to gradient-boosted trees.

Every model predicts the change in glucose from now to the horizon.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd


class Persistence:
    """Glucose stays where it is. The baseline every model has to beat."""

    def fit(self, x, y):
        return self

    def predict(self, x):
        return np.zeros(len(x))


@dataclass
class DampedTrend:
    """Continue the 15-minute slope, shrunk by one factor fitted on training data."""

    k: float = 0.0

    def fit(self, x, y):
        d = x["d3"].to_numpy(float)
        self.k = float(d @ y / (d @ d))
        return self

    def predict(self, x):
        return self.k * x["d3"].to_numpy(float)


@dataclass
class OrefStyle:
    """oref's no-new-carbs projection plus its logged-carb term. Nothing is fitted.

    Known insulin acts in full, the current deviation fades linearly to zero over
    an hour (``determine-basal.js``), and logged carbs absorb on the assumed curve.
    """

    horizon: int

    def fit(self, x, y):
        return self

    def predict(self, x):
        steps = np.arange(1, self.horizon // 5 + 1)
        weight = np.clip(1 - steps / 12, 0, None).sum()
        # Carbs being absorbed now are already inside the deviation, so take the
        # larger of the two upward terms instead of adding them.
        dev = x["dev_30"].fillna(0).to_numpy(float) * weight
        carbs = x["carbs_ahead"].to_numpy(float)
        return x["insulin_ahead"].to_numpy(float) + np.where(dev < 0, dev + carbs, np.maximum(dev, carbs))


@dataclass
class Ridge:
    """Linear regression with an L2 penalty on standardised features."""

    columns: list[str]
    alpha: float = 10.0
    coef: np.ndarray = field(default=None, repr=False)

    def _z(self, x):
        z = (x[self.columns].to_numpy(float) - self.mean) / self.sd
        return np.nan_to_num(z)

    def fit(self, x, y):
        a = x[self.columns].to_numpy(float)
        self.mean, self.sd = np.nanmean(a, 0), np.nanstd(a, 0) + 1e-9
        z = self._z(x)
        self.y0 = float(np.mean(y))
        self.coef = np.linalg.solve(z.T @ z + self.alpha * np.eye(z.shape[1]), z.T @ (y - self.y0))
        return self

    def predict(self, x):
        return self._z(x) @ self.coef + self.y0

    def per_unit(self) -> pd.Series:
        """Coefficients back in original units (mg/dL per unit of feature)."""
        return pd.Series(self.coef / self.sd, index=self.columns)


TREE_PARAMS = {
    "n_estimators": 400, "learning_rate": 0.04, "num_leaves": 31, "min_child_samples": 200,
    "subsample": 0.8, "subsample_freq": 1, "colsample_bytree": 0.6, "reg_lambda": 5.0,
    "verbose": -1, "seed": 0, "deterministic": True, "force_row_wise": True,
}

# Direction a feature is allowed to move the forecast. ``insulin_ahead`` is
# already negative mg/dL, so "more insulin lowers glucose" is +1 on it.
MONOTONE = {"insulin_ahead": 1, "carbs_ahead": 1}


@dataclass
class Trees:
    """LightGBM. ``physical`` drops the features that let insulin act backwards."""

    columns: list[str]
    physical: bool = False
    objective: str = "regression"
    quantile: float | None = None
    params: dict = field(default_factory=dict)

    # With these present the model can route "a bolus just happened" around the constraint.
    _LEAKS = ("bolus_", "carbs_0", "carbs_3", "carbs_6", "carbs_12", "carbs_24", "basal_u_", "override_", "iob", "cob",
              "insulin_effect", "dev_")

    def fit(self, x, y):
        import lightgbm as lgb

        cols = [c for c in self.columns if not (self.physical and c.startswith(self._LEAKS))]
        self.used = cols
        p = {**TREE_PARAMS, "objective": self.objective, **self.params}
        if self.quantile is not None:
            p.update(objective="quantile", alpha=self.quantile)
        if self.physical:
            p["monotone_constraints"] = [MONOTONE.get(c, 0) for c in cols]
        kind = lgb.LGBMClassifier if self.objective == "binary" else lgb.LGBMRegressor
        self.model = kind(**p).fit(x[cols], y)
        return self

    def predict(self, x):
        if self.objective == "binary":
            return self.model.predict_proba(x[self.used])[:, 1]
        return self.model.predict(x[self.used])
