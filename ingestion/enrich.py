"""Source-agnostic enrichment layer.

Runs after `builders.build_all` to add derived columns and helper tables
that the detection engine depends on. Every function is a pure transform
over normalized DataFrames — no API calls, no I/O.

Tables that combine several rows into one live in :mod:`ingestion.derive`.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pandas as pd

from core.alarm_registry import OCCLUSION_NAMES
from core.bolus_labels import OVERRIDE_EPSILON_UNITS, add_bolus_labels
from detection.config import get_config as _get_app_config
from detection.config import load_config as _load_app_config

logger = logging.getLogger(__name__)


def load_config(path: Path | None = None) -> dict:
    """Return the raw config dict.

    Thin back-compat shim over `detection.config.load_config`. The fetch
    pipeline (`ingestion/fetch.py`) and the enrichment functions in this
    module accept a raw dict (e.g. `config["site_change_detection"]`), so
    we expose `AppConfig.raw` here. Detection code should import
    `detection.config.get_config` directly for the typed `AppConfig`.
    """
    if path is None:
        return _get_app_config().raw
    return _load_app_config(path).raw

BATTERY_SHUTDOWN = "battery_shutdown_alarm"


def enrich_requests_df(df: pd.DataFrame) -> pd.DataFrame:
    """Add the independent bolus labels, and the old single category.

    ``bolus_category`` picks one word per bolus, so ``override_up`` hides any
    meal or correction inside it. It stays for old readers; new code uses the
    labels from :mod:`core.bolus_labels`.
    """
    out = add_bolus_labels(df)
    num = {
        col: pd.to_numeric(out[col], errors="coerce").fillna(0.0)
        for col in ("carbs_g", "food_insulin", "correction_insulin", "total_requested")
    }
    delta = num["total_requested"] - (num["food_insulin"] + num["correction_insulin"])
    out["bolus_category"] = pd.Series(
        [
            _categorize(*row)
            for row in zip(
                out["bolus_source"], num["carbs_g"], num["food_insulin"],
                num["correction_insulin"], delta,
            )
        ],
        index=out.index, dtype="object",
    )
    return out


def _categorize(src: str, carbs: float, food: float, correction: float, delta: float) -> str:
    if src == "auto":
        return "auto_correction"
    if src == "override":
        if delta > OVERRIDE_EPSILON_UNITS:
            return "override_up"
        if delta < -OVERRIDE_EPSILON_UNITS:
            return "override_down"
        # Override that net-zero'd out: fall back to the user-branch semantics.
        return _user_branch(carbs, food, correction)
    if src == "user":
        return _user_branch(carbs, food, correction)
    return "unknown"


def _user_branch(carbs: float, food: float, correction: float) -> str:
    has_carbs = carbs > 0
    has_food = food > 0
    has_correction = correction > 0
    if has_carbs and has_food and has_correction:
        return "user_meal_and_correction"
    if has_carbs and has_food:
        return "user_meal"
    if not has_carbs and has_correction:
        return "user_correction_only"
    return "unknown"


# ---------------------------------------------------------------------------
# Forced-site-change tagging (DATA_NOTES §2)
# ---------------------------------------------------------------------------

def enrich_events_df(
    events_df: pd.DataFrame,
    alarms_df: pd.DataFrame | None,
    config: dict,
) -> pd.DataFrame:
    """Tag firmware-forced site changes after a battery shutdown alarm.

    Adds a `forced_by_alarm` column to `events_df`:
      - `True` if `event_type == "site_change"` falls inside
        `[shutdown_ts, shutdown_ts + forced_window_minutes]` of any activated
        battery shutdown alarm, subject to the cartridge volume override below.
      - `False` for site_change rows outside that window (or when no such
        alarm exists).
      - `pd.NA` for non-site_change rows.

    Cartridge volume override (DATA_NOTES §2): a `cartridge` subtype inside
    the window whose `details.insulin_volume` is `>= cartridge_real_fill_threshold`
    is treated as a real site change (`forced_by_alarm = False`). Missing /
    malformed volumes default to forced. `tubing` and `cannula` subtypes carry
    no volume signal and are always forced when inside the window.
    """
    out = events_df.copy()
    out["forced_by_alarm"] = pd.Series(pd.NA, index=out.index, dtype="object")

    if out.empty:
        return out

    site_mask = out["event_type"] == "site_change"
    if not site_mask.any():
        return out

    out.loc[site_mask, "forced_by_alarm"] = False

    if alarms_df is None or alarms_df.empty:
        return out

    shutdowns = alarms_df.loc[
        (alarms_df["alarm_name"] == BATTERY_SHUTDOWN)
        & (alarms_df["action"] == "activated"),
        "timestamp",
    ].tolist()
    if not shutdowns:
        return out

    window = pd.Timedelta(minutes=config["forced_window_minutes"])
    threshold = config.get("cartridge_real_fill_threshold")

    def _in_forced_window(event_ts) -> bool:
        return any(s <= event_ts <= s + window for s in shutdowns)

    for idx in out.index[site_mask]:
        event_ts = out.at[idx, "timestamp"]
        if not _in_forced_window(event_ts):
            continue

        subtype = out.at[idx, "event_subtype"]
        if subtype == "cartridge" and threshold is not None:
            volume = _parse_insulin_volume(out.at[idx, "details"])
            if volume is not None and volume >= threshold:
                # Large fill after pump-death → genuine site change.
                continue

        out.at[idx, "forced_by_alarm"] = True

    return out


def _parse_insulin_volume(details) -> float | None:
    """Extract `insulin_volume` from a site_change details JSON string.

    Returns None for missing keys, non-string inputs, malformed JSON, or
    values that can't be coerced to float. Callers treat None as "no signal"
    and fall back to the timestamp-only heuristic (i.e., forced).
    """
    if not isinstance(details, str):
        return None
    try:
        payload = json.loads(details)
    except (ValueError, TypeError):
        return None
    if not isinstance(payload, dict):
        return None
    raw = payload.get("insulin_volume")
    if raw is None:
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Occlusion clustering → site_issues (DATA_NOTES §1)
# ---------------------------------------------------------------------------

_SITE_ISSUES_COLUMNS = [
    "first_occlusion_ts",
    "last_occlusion_ts",
    "occlusion_count",
    "resolved_by_site_change_ts",
    "resolution_delay_minutes",
    "pump_serial",
]


def build_site_issues_df(
    alarms_df: pd.DataFrame,
    events_df: pd.DataFrame,
    config: dict,
) -> pd.DataFrame:
    """Cluster occlusion activations (alarms 2 and 26) into suspected site-failure episodes.

    A cluster is a run of activated occlusion rows within
    `occlusion_cluster_window_minutes` of the previous alarm. Only clusters
    with `occlusion_count >= min_occlusions_for_cluster` are emitted
    (per DATA_NOTES §1: a single isolated occlusion is not clinically
    significant; 2+ together indicate a failing site).

    Resolution is the first `site_change` event (any subtype) strictly after
    `last_occlusion_ts` whose `forced_by_alarm != True` — firmware-forced
    cartridge refills tagged by `enrich_events_df` do not count as real site
    rotations. If `events_df` lacks a `forced_by_alarm` column (e.g.
    enrichment hasn't run yet), all site_change rows are treated as
    non-forced; unresolved clusters leave NaT / NaN.
    """
    window = pd.Timedelta(minutes=config.get("occlusion_cluster_window_minutes", 180))
    min_count = config.get("min_occlusions_for_cluster", 2)

    empty = _empty_site_issues()
    if alarms_df is None or alarms_df.empty:
        return empty

    occl = alarms_df[
        alarms_df["alarm_name"].isin(OCCLUSION_NAMES)
        & (alarms_df["action"] == "activated")
    ].sort_values("timestamp")
    if occl.empty:
        return empty

    real_site_changes = _real_site_changes(events_df).sort_values("timestamp")

    clusters: list[dict] = []
    current: list[pd.Series] | None = None
    prev_ts: pd.Timestamp | None = None

    for _, row in occl.iterrows():
        ts = row["timestamp"]
        if current is None or (ts - prev_ts) > window:
            if current is not None:
                clusters.append(_summarize_cluster(current, real_site_changes))
            current = [row]
        else:
            current.append(row)
        prev_ts = ts

    if current is not None:
        clusters.append(_summarize_cluster(current, real_site_changes))

    filtered = [c for c in clusters if c["occlusion_count"] >= min_count]
    if not filtered:
        return empty

    return pd.DataFrame(filtered, columns=_SITE_ISSUES_COLUMNS)


def _real_site_changes(events_df: pd.DataFrame) -> pd.DataFrame:
    """Return site_change rows eligible to resolve an occlusion cluster.

    Firmware-forced fills (`forced_by_alarm == True`) are excluded. If the
    column is absent, assume enrichment hasn't run and accept everything.
    """
    if events_df is None or events_df.empty:
        return pd.DataFrame(columns=["timestamp"])
    site = events_df[events_df["event_type"] == "site_change"]
    if site.empty:
        return site
    if "forced_by_alarm" in site.columns:
        site = site[site["forced_by_alarm"] != True]  # noqa: E712
    return site


def _summarize_cluster(rows: list[pd.Series], site_changes: pd.DataFrame) -> dict:
    first_ts = rows[0]["timestamp"]
    last_ts = rows[-1]["timestamp"]
    pump_serial = rows[0]["pump_serial"]

    resolver_ts = pd.NaT
    delay = float("nan")
    if not site_changes.empty:
        after = site_changes[site_changes["timestamp"] > last_ts]
        if not after.empty:
            resolver_ts = after.iloc[0]["timestamp"]
            delay = (resolver_ts - last_ts).total_seconds() / 60.0

    return {
        "first_occlusion_ts": first_ts,
        "last_occlusion_ts": last_ts,
        "occlusion_count": len(rows),
        "resolved_by_site_change_ts": resolver_ts,
        "resolution_delay_minutes": delay,
        "pump_serial": pump_serial,
    }


def _empty_site_issues() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "first_occlusion_ts": pd.Series(dtype="datetime64[ns, UTC]"),
            "last_occlusion_ts": pd.Series(dtype="datetime64[ns, UTC]"),
            "occlusion_count": pd.Series(dtype="int64"),
            "resolved_by_site_change_ts": pd.Series(dtype="datetime64[ns, UTC]"),
            "resolution_delay_minutes": pd.Series(dtype="float64"),
            "pump_serial": pd.Series(dtype="object"),
        },
        columns=_SITE_ISSUES_COLUMNS,
    )


# ---------------------------------------------------------------------------
# Top-level orchestrator
# ---------------------------------------------------------------------------

def enrich_all(frames: dict[str, pd.DataFrame], config: dict) -> dict[str, pd.DataFrame]:
    """Add labels and derived tables to one set of frames.

    Returns a new dict; the input is not changed. Missing frames are fine. The
    derived tables only see the rows passed in, so callers that store data
    rebuild them with :func:`ingestion.derive.rebuild_derived`.
    """
    from .derive import derive_tables  # derive imports from this module

    out = dict(frames)
    if "requests" in out:
        out["requests"] = enrich_requests_df(out["requests"])
    if "events" in out:
        out["events"] = enrich_events_df(
            out["events"], out.get("alarms"), config.get("site_change_detection", {})
        )
    out.update(derive_tables(out, config))
    return out
