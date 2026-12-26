"""Run the offline forecasting backtest and print the comparison tables.

    uv run --group ml python scripts/forecast_backtest.py --data data/processed --folds dev
    uv run --group ml python scripts/forecast_backtest.py --data data/processed --folds final

Reads the parquet tables, prints aggregate error tables only (no readings,
dates or settings), and writes per-forecast results under ``--out``, which
should stay inside the gitignored ``data/`` folder.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from core.storage.parquet import ParquetStorage
from forecasting.backtest import FOLDS, run_fold
from forecasting.config import load_research_config
from forecasting.evaluate import paired_bootstrap, score
from forecasting.grid import build_grid
from forecasting.physiology import add_physiology
from forecasting.settings import recover_settings, settings_on_grid

TABLES = ("cgm", "bolus", "requests", "basal", "events")
REFERENCE = "trees, CGM only"


def load_frames(root: Path) -> dict[str, pd.DataFrame]:
    store = ParquetStorage(root)
    since, until = datetime(2000, 1, 1, tzinfo=timezone.utc), datetime(2100, 1, 1, tzinfo=timezone.utc)
    return {name: store.read_table(name, since=since, until=until) for name in TABLES}


def prepared_grid(frames: dict[str, pd.DataFrame], start: str | None):
    cfg = load_research_config().forecast
    grid = build_grid(frames, cfg, start=pd.Timestamp(start, tz="UTC") if start else None)
    settings = settings_on_grid(recover_settings(frames["requests"], cfg), grid.index)
    return cfg, add_physiology(grid, settings, cfg)


def table(forecasts: pd.DataFrame, cfg) -> pd.DataFrame:
    day = forecasts.index.tz_convert(cfg.timezone).strftime("%Y-%m-%d")
    ref = ((forecasts[REFERENCE] - forecasts["actual"]) ** 2).to_numpy()
    rows = {}
    for name in forecasts.columns[2:]:
        s = score(forecasts["now"].to_numpy(), forecasts["actual"].to_numpy(), forecasts[name].to_numpy(),
                  cfg.low_mgdl, cfg.high_mgdl)
        sq = ((forecasts[name] - forecasts["actual"]) ** 2).to_numpy()
        d, lo, hi = paired_bootstrap(day, sq, ref)
        rows[name] = {**s, f"rmse vs {REFERENCE}": f"{d:+.2f} [{lo:+.2f}, {hi:+.2f}]"}
    return pd.DataFrame(rows).T


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, default=Path("data/processed"))
    ap.add_argument("--folds", choices=sorted(FOLDS), default="dev")
    ap.add_argument("--start", default="2022-11-18", help="first day of history to use (UTC)")
    ap.add_argument("--out", type=Path, default=Path("data/forecasting"))
    args = ap.parse_args()
    cfg, grid = prepared_grid(load_frames(args.data), args.start)
    args.out.mkdir(parents=True, exist_ok=True)
    for horizon in cfg.horizons_minutes:
        parts = [run_fold(grid, cfg, horizon, fold) for fold in FOLDS[args.folds]]
        forecasts = pd.concat(parts)
        forecasts.to_parquet(args.out / f"forecasts_{args.folds}_{horizon}.parquet")
        print(f"\n{horizon} minutes, {len(forecasts)} forecasts")
        print(table(forecasts, cfg).drop(columns=["n"]).to_string(float_format=lambda v: f"{v:.1f}"))


if __name__ == "__main__":
    np.seterr(all="ignore")
    main()
