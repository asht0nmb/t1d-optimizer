"""Shared view-mode loader for `check` / `viz` / `run_detection`.

Two modes — same helper so CLI commands and detection scripts never drift:

* ``original``: load parquets as-is, then strip known enrichment columns. The
  goal is a deterministic, pre-enrichment projection regardless of whether the
  on-disk parquets happen to already carry enriched columns. Helper-level
  tables that only exist post-enrichment (``site_issues``, ``cgm_gaps``) are
  **not** built in this mode — callers see whatever is on disk (or empty).

* ``enriched``: load parquets, then fill in any missing enrichment in memory
  (bolus labels, `forced_by_alarm`, and the tables from `ingestion.derive`). Mirrors the backfill that `scripts/run_detection.py` uses when
  invoked against pre-enrichment parquets — the canonical implementation
  lives here and `run_detection._ensure_enriched` delegates.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta
from typing import Literal

import pandas as pd

from detection.config import AppConfig, get_config
from core.bolus_labels import BOLUS_LABEL_COLUMNS
from core.metrics.insulin import daily_insulin
from core.metrics.settings import MetricSettings
from core.relabel import relabel
from ingestion.storage import PARQUET_FILES, load_df
from ingestion.upgrade import upgrade_frames

ViewMode = Literal["original", "enriched"]
VIEW_MODES: tuple[ViewMode, ...] = ("original", "enriched")

# Columns added by `ingestion/enrich.py` beyond what the raw builders emit.
# `strip_enriched_columns` drops these in "original" mode so the projection is
# stable regardless of what the parquet on disk happens to contain.
ENRICHED_COLUMNS: dict[str, tuple[str, ...]] = {
    "requests": ("bolus_category", *BOLUS_LABEL_COLUMNS),
    "events": ("forced_by_alarm",),
}


def strip_enriched_columns(
    name: str, df: pd.DataFrame | None
) -> pd.DataFrame | None:
    """Return a copy of ``df`` with known enrichment columns removed."""
    if df is None:
        return None
    cols_to_drop = [c for c in ENRICHED_COLUMNS.get(name, ()) if c in df.columns]
    if not cols_to_drop:
        return df
    return df.drop(columns=cols_to_drop)


def ensure_enriched(
    frames: dict[str, pd.DataFrame],
    config: AppConfig,
) -> dict[str, pd.DataFrame]:
    """Backfill enrichment columns and helper tables when they're missing.

    Safe to call on already-enriched frames — each check is guarded on
    the absence of the derived column/table, so repeat calls are no-ops.
    Never mutates the input dict or its frames.
    """
    return upgrade_frames(frames, config.raw)


def load_frames(
    mode: ViewMode = "original",
    config: AppConfig | None = None,
) -> dict[str, pd.DataFrame]:
    """Load every known parquet and project it into the requested view.

    Returns a dict keyed by `PARQUET_FILES` names (cgm, bolus, requests, ...)
    plus the helper tables (site_issues, cgm_gaps). Missing files become
    empty DataFrames so downstream code can branch on `.empty` uniformly.
    """
    if mode not in VIEW_MODES:
        raise ValueError(
            f"Unknown view mode {mode!r}; expected one of {VIEW_MODES}"
        )

    frames: dict[str, pd.DataFrame] = {}
    for name in PARQUET_FILES:
        df = load_df(name)
        if df is None:
            df = pd.DataFrame()
        frames[name] = relabel(name, df)

    if mode == "original":
        for name in list(frames):
            frames[name] = strip_enriched_columns(name, frames[name])
        return frames

    if config is None:
        config = get_config()
    return ensure_enriched(frames, config)


def basal_by_day(
    frames: dict[str, pd.DataFrame],
    days: Iterable[date],
    config: AppConfig | None = None,
) -> pd.DataFrame:
    """Basal units, minutes without delivery and unrecorded minutes per local day.

    Two pumps on one day are added up. ``complete`` is false when the day's
    total should not be trusted, such as when too much of it has no record.

    Every report and chart gets its basal total here, so they cannot disagree.
    Indexed by date.
    """
    config = config or get_config()
    tz = config.raw["ingestion"]["timezone"]
    basal = frames.get("basal")
    if basal is not None and not basal.empty:
        tz = basal["timestamp"].dt.tz or tz
    days = list(days)
    first, last = min(days), max(days)
    span = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    table = daily_insulin(
        frames, days=span, tz=str(tz), settings=MetricSettings.from_config(config)
    ).set_index("date")
    return table.loc[days].rename(columns={
        "basal_units": "units", "zero_basal_minutes": "no_delivery_minutes",
        "basal_unknown_minutes": "unknown_minutes",
    })[["units", "no_delivery_minutes", "unknown_minutes", "complete"]]
