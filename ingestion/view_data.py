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
from core.insulin_delivery import basal_segments, basal_summary
from core.relabel import relabel
from core.schema import DERIVED_TABLES
from ingestion.derive import derive_tables, upgrade_v4_frames
from ingestion.enrich import enrich_events_df, enrich_requests_df
from ingestion.storage import PARQUET_FILES, load_df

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
    raw = config.raw
    out = upgrade_v4_frames(frames, raw)
    requests, events = out.get("requests"), out.get("events")
    if requests is not None and not requests.empty and requests["bolus_category"].isna().all():
        out["requests"] = enrich_requests_df(requests)
    if events is not None and not events.empty:
        steps = events["event_type"] == "site_change"
        if events.loc[steps, "forced_by_alarm"].isna().any():
            out["events"] = enrich_events_df(
                events, out.get("alarms"), raw.get("site_change_detection", {})
            )
            out.update(derive_tables(
                {n: out[n] for n in ("events", "alarms") if n in out and not out[n].empty}, raw
            ))
    for name in DERIVED_TABLES:
        out.setdefault(name, pd.DataFrame())
    return out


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
    """Basal units, suspended minutes and unrecorded minutes per local day.

    Every report and chart gets its basal total here, so they cannot disagree.
    Indexed by date.
    """
    raw = (config or get_config()).raw
    hold = raw["metrics"]["basal_max_hold_minutes"]
    tz = raw["ingestion"]["timezone"]
    basal, suspension = frames.get("basal"), frames.get("suspension")
    if basal is not None and not basal.empty:
        tz = basal["timestamp"].dt.tz or tz
    rows = {}
    for day in days:
        start = pd.Timestamp(day).tz_localize(tz)
        end = pd.Timestamp(day + timedelta(days=1)).tz_localize(tz)
        rows[day] = basal_summary(
            basal_segments(basal, suspension, start, end, max_hold_minutes=hold)
        )
    return pd.DataFrame.from_dict(rows, orient="index")
