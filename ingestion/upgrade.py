"""Bring stored files up to the current layout without a new download.

The result goes to its own folder and the original files are not touched. It
fixes what can be fixed from what was stored: names, bolus labels, suspension
causes, gaps, sensor sessions and site changes. Fields the old pipeline threw
away need a new fetch, so the folder keeps its old version number and
``update`` will refuse to add to it.
"""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

import pandas as pd

from core.schema import DERIVED_TABLES
from core.storage.parquet import PARQUET_FILES, ParquetStorage

from .derive import derive_tables, upgrade_v4_frames
from .enrich import enrich_events_df, enrich_requests_df

logger = logging.getLogger(__name__)

__all__ = ["read_frames", "upgrade_files", "upgrade_frames"]


def read_frames(folder: Path) -> dict[str, pd.DataFrame]:
    """Every table file in ``folder``, unchanged."""
    return {
        name: pd.read_parquet(folder / file)
        for name, file in PARQUET_FILES.items() if (folder / file).exists()
    }


def upgrade_frames(frames: dict[str, pd.DataFrame], config: dict) -> dict[str, pd.DataFrame]:
    """Current names, labels and derived tables for frames of any version."""
    out = upgrade_v4_frames(frames, config)
    requests, events = out.get("requests"), out.get("events")
    if requests is not None and not requests.empty and requests["bolus_category"].isna().all():
        out["requests"] = enrich_requests_df(requests)
    if events is not None and not events.empty:
        steps = events["event_type"] == "site_change"
        if events.loc[steps, "forced_by_alarm"].isna().any():
            out["events"] = enrich_events_df(
                events, out.get("alarms"), config.get("site_change_detection", {})
            )
            out.update(derive_tables(
                {n: out[n] for n in ("events", "alarms") if n in out and not out[n].empty}, config
            ))
    for name in DERIVED_TABLES:
        out.setdefault(name, pd.DataFrame())
    return out


def upgrade_files(source: Path, target: Path, config: dict) -> dict[str, tuple[int, int]]:
    """Write upgraded copies to ``target``. Returns rows before and after."""
    frames = read_frames(source)
    if not frames:
        raise FileNotFoundError(f"no table files in {source}")
    if target.exists() and any(target.iterdir()):
        raise FileExistsError(f"{target} already has files; move them away first")
    # Built beside the target and moved in at the end, so a stopped run is
    # never taken for a finished one.
    building = target.with_name(target.name + ".building")
    if building.exists():
        shutil.rmtree(building)
    building.mkdir(parents=True)
    counts = {}
    for name, df in upgrade_frames(frames, config).items():
        counts[name] = (len(frames.get(name, ())), len(df))
        if not df.empty:
            df.to_parquet(building / PARQUET_FILES[name], index=False)
    version = ParquetStorage(root=source).get_pipeline_version()
    if version is not None:
        ParquetStorage(root=building).set_pipeline_version(version)
    if target.exists():
        target.rmdir()
    building.rename(target)
    return counts
