"""Orchestrates the full ingestion pipeline: fetch → build → store."""

from __future__ import annotations

import logging
from datetime import date, timedelta
from pathlib import Path

from core.schema import DERIVED_TABLES

from .builders import build_all, build_pump_settings_df
from .client import fetch_pump_events, get_api, get_pump_metadata
from .redaction import mask_serial
from .enrich import load_config
from .derive import known_clock_changes, rebuild_derived, refresh_stored_rows
from .pipeline_version import PIPELINE_VERSION
from .raw_log import RawArchive, clock_changes, parse_events
from . import storage as store
from .storage import load_fetch_state, read_pipeline_version, save_df, save_fetch_state

logger = logging.getLogger(__name__)


class StaleDataError(RuntimeError):
    """The files on disk were written by another pipeline version."""


class IncompleteFetchError(RuntimeError):
    """Some of the history could not be downloaded. What arrived is stored."""


def _require_current_data() -> None:
    """Refuse to add new rows to files with an older or unknown layout."""
    found = read_pipeline_version()
    if found is None and any(store.PROCESSED_DIR.glob("*.parquet")):
        raise StaleDataError(
            f"{store.PROCESSED_DIR} has tables but no readable version, so they may be in an "
            f"older layout. Run `uv run python main.py fetch --clean`, which keeps them."
        )
    if found not in (None, PIPELINE_VERSION):
        raise StaleDataError(
            f"data/processed was written by pipeline v{found}; this code writes "
            f"v{PIPELINE_VERSION}. Run `uv run python main.py fetch --clean`."
        )


def save_built(dfs: dict, serial: str, config: dict, changes: list | None = None) -> None:
    """Store one pump's new rows, then recompute what depends on them."""
    if changes is not None:
        for name in refresh_stored_rows(store._default_storage(), serial, dfs, changes, config):
            logger.info("  %s: stored rows corrected", name)
    for name, df in dfs.items():
        if name in DERIVED_TABLES:
            continue
        if not df.empty:
            save_df(name, df)
        logger.info("  %s: %d rows", name, len(df))
    for name, count in rebuild_derived(store._default_storage(), serial, config).items():
        logger.info("  %s: %d rows (rebuilt from full history)", name, count)


def rebuild_from_archive(archive: RawArchive, config: dict) -> list[str]:
    """Build every table again from archived raw logs, without the network.

    Writes to ``ingestion.storage.PROCESSED_DIR``. Returns the pumps built.
    """
    built = []
    for serial in archive.serials():
        window = archive.load(serial)
        logger.info("Pump %s: %d archived events", mask_serial(serial), len(window.events))
        dfs = build_all(
            parse_events(window.events), serial, config, clock_changes(window.clock_changes)
        )
        save_built(dfs, serial, config)
        built.append(serial)
    return built


def _finish(state: dict, missing: dict[str, list[str]], done: str) -> None:
    """Save the bookmarks, then fail if any part of the history is missing."""
    save_fetch_state(state)
    if not missing:
        logger.info(done)
        return
    parts = "; ".join(f"pump {p}: {', '.join(r)}" for p, r in missing.items())
    raise IncompleteFetchError(
        f"Not everything was downloaded ({parts}). What arrived is stored. "
        f"Run `uv run python main.py update` to fetch the rest."
    )


def run_full_fetch(*, clean: bool = False) -> Path | None:
    """Fetch ALL data from ALL pumps. Always additive (concat + dedup).

    With ``clean``, the stored files are first moved to a dated folder, which is
    returned. That happens only once the login and the pump list have worked.
    """
    if not clean:
        _require_current_data()
    api = get_api()
    metadata = get_pump_metadata(api)
    if clean and not metadata:
        raise IncompleteFetchError("Tandem lists no pumps with data. Nothing was changed.")
    kept = store.set_aside() if clean else None
    if kept:
        logger.info("Kept the previous files in %s", kept)
    missing: dict[str, list[str]] = {}
    state = load_fetch_state()
    config = load_config()

    logger.info("Found %d pumps on account", len(metadata))

    for pump in metadata:
        serial = str(pump["serialNumber"])
        device_id = pump["tconnectDeviceId"]
        start = pump["minDateWithEvents"][:10]
        end = pump["maxDateWithEvents"][:10]

        logger.info("Pump %s: fetching full range %s → %s", mask_serial(serial), start, end)
        # The bookmark is set again from this fetch, so a failed first part is
        # not hidden behind an older one.
        state.pop(serial, None)
        failed = _process_pump(api, device_id, serial, start, end, state, config, pump)
        save_fetch_state(state)
        if not failed and serial not in state:
            failed = [f"{start} → {end}"]  # answered, but without a single event
        if failed:
            missing[mask_serial(serial)] = failed

    _finish(state, missing, "Full fetch complete.")
    return kept


def run_incremental_fetch() -> None:
    """Fetch only new data since last fetch per pump."""
    _require_current_data()
    api = get_api()
    metadata = get_pump_metadata(api)
    state = load_fetch_state()
    config = load_config()

    logger.info("Incremental update: %d pumps", len(metadata))
    missing: dict[str, list[str]] = {}

    for pump in metadata:
        serial = str(pump["serialNumber"])
        device_id = pump["tconnectDeviceId"]
        max_date = pump["maxDateWithEvents"][:10]

        pump_state = state.get(serial, {})
        last_end = pump_state.get("last_successful_chunk_end")

        if last_end is None:
            # No state for this pump — do a full fetch
            start = pump["minDateWithEvents"][:10]
            logger.info("Pump %s: no prior state, fetching full range %s → %s", mask_serial(serial), start, max_date)
        else:
            # Overlap by 1 day for safety
            start = (date.fromisoformat(last_end) - timedelta(days=1)).isoformat()
            logger.info("Pump %s: incremental from %s → %s", mask_serial(serial), start, max_date)

        failed = _process_pump(api, device_id, serial, start, max_date, state, config, pump)
        save_fetch_state(state)
        if failed:
            missing[mask_serial(serial)] = failed

    _finish(state, missing, "Incremental update complete.")


def run_day_fetch(date_str: str) -> None:
    """Fetch a single day's data from the active pump (±1 day padding)."""
    target = date.fromisoformat(date_str)
    start = (target - timedelta(days=1)).isoformat()
    end = (target + timedelta(days=1)).isoformat()

    _require_current_data()
    api = get_api()
    metadata = get_pump_metadata(api)
    config = load_config()

    # Use the most recent pump (last in sorted-by-minDate list)
    pump = metadata[-1]
    serial = str(pump["serialNumber"])
    device_id = pump["tconnectDeviceId"]

    logger.info("Day fetch: pump %s, range %s → %s", mask_serial(serial), start, end)

    # Fetch and process without updating fetch state
    fetched = fetch_pump_events(api, device_id, start, end, pump_serial=serial)

    if not fetched.events:
        logger.info("No events returned for %s", date_str)
        return

    _archive(serial, fetched)
    changes = known_clock_changes(store._default_storage(), serial, fetched.clock_changes)
    save_built(build_all(fetched.events, serial, config, changes), serial, config, changes)

    logger.info("Day fetch complete for %s", date_str)


def _archive(serial: str, fetched) -> None:
    archive = RawArchive()
    for window_start, window_end, window in fetched.windows:
        archive.save(serial, window_start, window_end, window)


def _process_pump(
    api,
    device_id: int,
    serial: str,
    start: str,
    end: str,
    state: dict,
    config: dict | None = None,
    pump: dict | None = None,
) -> list[str]:
    """Fetch events for one pump, archive the raw log, build all DataFrames, and save.

    Returns the date ranges that could not be downloaded.
    """
    fetched = fetch_pump_events(
        api, device_id, start, end, pump_serial=serial,
    )
    events, last_successful_end = fetched.events, fetched.last_successful_end

    if not events:
        logger.warning("Pump %s: no events returned", mask_serial(serial))
        return fetched.failed_ranges

    _archive(serial, fetched)

    config = config or {}
    changes = known_clock_changes(store._default_storage(), serial, fetched.clock_changes)
    dfs = build_all(events, serial, config, changes)
    if pump is not None:
        dfs["pump_settings"] = build_pump_settings_df(pump)
    save_built(dfs, serial, config, changes)

    # Update fetch state
    if serial not in state:
        state[serial] = {}

    if last_successful_end:
        state[serial]["last_successful_chunk_end"] = last_successful_end

    # Track actual date ranges from the data
    all_timestamps = []
    for df in dfs.values():
        if not df.empty:
            ts_col = "timestamp" if "timestamp" in df.columns else "suspend_timestamp"
            if ts_col in df.columns:
                all_timestamps.extend(df[ts_col].dropna().tolist())

    if all_timestamps:
        state[serial]["actual_min_date"] = str(min(all_timestamps))[:10]
        state[serial]["actual_max_date"] = str(max(all_timestamps))[:10]

    logger.info("Pump %s: processing complete", mask_serial(serial))
    return fetched.failed_ranges
