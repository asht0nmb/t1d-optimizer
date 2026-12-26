"""Recurring patterns by time of day, tested rather than eyeballed.

Splitting a day into blocks and reporting the worst one finds something every
time, because eight blocks give eight chances. Each block's mean over the window
is compared with what shuffling block labels within each day produces, and the
set of blocks is held to a false-discovery rate, so a reported block means more
than "the largest of eight numbers".
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from forecasting.config import ForecastConfig, PatternConfig
from forecasting.episodes import excess_unexplained


def block_table(g: pd.DataFrame, fcfg: ForecastConfig, pcfg: PatternConfig) -> pd.DataFrame:
    """Per local day and time block: mean glucose, time low and high, mean deviation."""
    local = g.index.tz_convert(fcfg.timezone)
    frame = pd.DataFrame({
        "day": local.strftime("%Y-%m-%d"),
        "block": (local.hour // pcfg.block_hours) * pcfg.block_hours,
        "bg": g["bg"].to_numpy(),
        "unexplained": excess_unexplained(g).to_numpy(),
        "low": (g["bg"] < fcfg.low_mgdl).astype(float).where(g["bg"].notna()).to_numpy(),
        "high": (g["bg"] > fcfg.high_mgdl).astype(float).where(g["bg"].notna()).to_numpy(),
    })[~g["suspect"].to_numpy()]
    out = frame.groupby(["day", "block"]).agg(
        n=("bg", "count"), mean_bg=("bg", "mean"), low=("low", "mean"),
        high=("high", "mean"), unexplained=("unexplained", "mean"))
    expected = pcfg.block_hours * 12
    return out[out["n"] >= 0.6 * expected].reset_index()


def _fdr(p: np.ndarray, q: float) -> np.ndarray:
    """Benjamini-Hochberg: which hypotheses survive at false-discovery rate ``q``."""
    order = np.argsort(p)
    passed = p[order] <= q * (np.arange(1, len(p) + 1) / len(p))
    keep = np.zeros(len(p), bool)
    if passed.any():
        keep[order[: np.flatnonzero(passed)[-1] + 1]] = True
    return keep


def time_of_day_patterns(blocks: pd.DataFrame, pcfg: PatternConfig, metric: str = "mean_bg", seed: int = 0) -> pd.DataFrame:
    """Blocks whose value differs from the rest of the day by more than shuffling explains.

    Each day's block labels are shuffled within that day, which keeps day-to-day
    differences out of the comparison. For each block, the p-value is the share
    of shuffles in which that block's mean is at least as far from the overall
    mean as the real one. ``rest`` is the mean of the other blocks.
    """
    b = blocks.dropna(subset=[metric])
    days = b["day"].unique()
    if len(days) < pcfg.min_days:
        return pd.DataFrame(columns=["block", "value", "rest", "difference", "days", "p", "significant"])
    wide = b.pivot_table(index="day", columns="block", values=metric)
    real = wide.mean()
    values = wide.to_numpy(float)
    grand = np.nanmean(values)
    rest = pd.Series([real.drop(k).mean() for k in real.index], index=real.index)
    observed = (real - grand).abs()
    rng = np.random.default_rng(seed)
    extreme = np.zeros(len(real))
    for _ in range(pcfg.permutations):
        shuffled = np.array([rng.permutation(row) for row in values])
        means = np.nanmean(shuffled, 0)
        extreme += (np.abs(means - grand) >= observed.to_numpy() - 1e-12).astype(float)
    p = (extreme + 1) / (pcfg.permutations + 1)
    out = pd.DataFrame({
        "block": real.index, "value": real.to_numpy(),
        "rest": rest.to_numpy(), "difference": real.to_numpy() - grand,
        "days": wide.notna().sum().to_numpy(), "p": p,
    })
    out["significant"] = _fdr(out["p"].to_numpy(), pcfg.fdr_q)
    return out.sort_values("p").reset_index(drop=True)
