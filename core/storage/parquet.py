"""Parquet-backed :class:`core.storage.protocol.Storage` implementation.

Wraps the local-files I/O logic that used to live in
``ingestion/storage.py`` (which is now a thin compatibility shim that
delegates here). On-disk layout, dedup behavior, fetch-state JSON
shape, and pipeline-version sidecar shape are preserved verbatim so
``ingestion.version_guard`` and any out-of-band tooling sees an
unchanged file format.

New parquets introduced by the Storage Protocol:

* ``alerts_sent.parquet`` — mirrors the Postgres ``alerts_sent`` table.
* ``detection_results.parquet`` — mirrors the (forthcoming) Postgres
  ``detection_results`` table; structure follows the minimal record
  shape in :class:`core.storage.records.DetectionResult`.

These are written into the same root directory as the existing data
parquets (``data/processed/`` by default).
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from core.schema import TABLES, get_spec
from core.storage.memory import _require_tz_aware
from core.storage.records import (
    AlertInsertResult,
    AlertRecord,
    DetectionResult,
    FetchState,
    UpsertResult,
    check_replacement,
)

logger = logging.getLogger(__name__)


def _isna(value: object) -> bool:
    """``pd.isna`` wrapped so it never raises on non-scalar values."""
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


# Logical name → parquet filename. Re-exported from ``ingestion.storage``.
PARQUET_FILES: dict[str, str] = {name: f"{name}.parquet" for name in TABLES}

# Columns that identify a row, from the schema registry.
DEDUP_KEYS: dict[str, list[str]] = {
    name: list(spec.primary_key) for name, spec in TABLES.items()
}

# Sidecar filenames (relative to root).
STATE_FILENAME = ".fetch_state.json"
PIPELINE_VERSION_FILENAME = ".pipeline_version.json"

# Parquet filenames for new (post-Protocol) tables.
ALERTS_FILENAME = "alerts_sent.parquet"
DETECTION_FILENAME = "detection_results.parquet"

_ALERT_COLS = (
    "id",
    "alert_kind",
    "event_ref",
    "sent_at",
    "payload",
    "pump_serial",
    "delivery",
)
_DETECTION_COLS = ("kind", "anchor_timestamp", "payload", "created_at")


def _write_parquet(df: pd.DataFrame, path: Path) -> None:
    """Write beside the file, then swap, so a crash never leaves half a table."""
    partial = path.with_name(path.name + ".part")
    df.to_parquet(partial, index=False)
    partial.replace(path)


def _write_text(path: Path, text: str) -> None:
    partial = path.with_name(path.name + ".part")
    partial.write_text(text)
    partial.replace(path)


class ParquetStorage:
    """Local-files :class:`Storage` implementation."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)

    # ── path helpers ────────────────────────────────────────────────

    def _table_path(self, name: str) -> Path:
        if name not in PARQUET_FILES:
            get_spec(name)  # raises ValueError with the canonical message
        return self.root / PARQUET_FILES[name]

    def _state_path(self) -> Path:
        return self.root / STATE_FILENAME

    def _version_path(self) -> Path:
        return self.root / PIPELINE_VERSION_FILENAME

    def _alerts_path(self) -> Path:
        return self.root / ALERTS_FILENAME

    def _detections_path(self) -> Path:
        return self.root / DETECTION_FILENAME

    def _read_or_empty(self, path: Path) -> pd.DataFrame:
        if path.exists():
            return pd.read_parquet(path)
        return pd.DataFrame()

    # ── data tables ─────────────────────────────────────────────────

    def read_table(
        self,
        name: str,
        *,
        since: datetime,
        until: datetime,
        pump_serial: str | None = None,
    ) -> pd.DataFrame:
        spec = get_spec(name)
        path = self._table_path(name)
        if not path.exists():
            return pd.DataFrame()
        df = pd.read_parquet(path)
        if df.empty:
            return df
        time_col = spec.time_column
        out = df[(df[time_col] >= since) & (df[time_col] < until)]
        if pump_serial is not None and "pump_serial" in out.columns:
            out = out[out["pump_serial"] == pump_serial]
        return out.reset_index(drop=True)

    def read_all_table(self, name: str) -> pd.DataFrame:
        path = self._table_path(name)
        return self._read_or_empty(path).reset_index(drop=True)

    def upsert_table(self, name: str, df: pd.DataFrame) -> UpsertResult:
        spec = get_spec(name)
        started = time.perf_counter()
        rows_received = len(df)

        if df.empty:
            return UpsertResult(
                rows_received=0,
                rows_inserted=0,
                rows_skipped=0,
                elapsed_seconds=time.perf_counter() - started,
            )

        self.root.mkdir(parents=True, exist_ok=True)
        path = self._table_path(name)

        if path.exists():
            existing = pd.read_parquet(path)
            before = len(existing)
            combined = pd.concat([existing, df], ignore_index=True)
        else:
            before = 0
            combined = df.copy()

        dedup_cols = DEDUP_KEYS[name]
        # A blank key identifies nothing, so such rows are never duplicates.
        keyed = combined[dedup_cols].notna().all(axis=1)
        combined = combined[~(keyed & combined.duplicated(dedup_cols, keep="first"))]

        combined = combined.sort_values(spec.time_column, kind="stable").reset_index(drop=True)

        _write_parquet(combined, path)
        logger.info(
            "Saved %s: %d rows → %s", name, len(combined), path
        )

        inserted = len(combined) - before
        skipped = rows_received - inserted
        return UpsertResult(
            rows_received=rows_received,
            rows_inserted=inserted,
            rows_skipped=skipped,
            elapsed_seconds=time.perf_counter() - started,
        )

    def delete_range(
        self,
        name: str,
        *,
        since: datetime | None = None,
        until: datetime | None = None,
        pump_serial: str | None = None,
    ) -> int:
        if since is None and until is None and pump_serial is None:
            raise ValueError(
                "delete_range requires at least one of since / until / pump_serial"
            )

        spec = get_spec(name)
        path = self._table_path(name)
        if not path.exists():
            return 0

        df = pd.read_parquet(path)
        if df.empty:
            return 0

        time_col = spec.time_column
        mask = pd.Series(True, index=df.index)
        if since is not None:
            mask &= df[time_col] >= since
        if until is not None:
            mask &= df[time_col] < until
        if pump_serial is not None and "pump_serial" in df.columns:
            mask &= df["pump_serial"] == pump_serial

        deleted = int(mask.sum())
        kept = df.loc[~mask].reset_index(drop=True)

        # Empty after delete → write the empty (but typed) frame back
        # rather than removing the file, so version_guard doesn't see
        # the table disappear.
        _write_parquet(kept, path)
        return deleted

    def replace_pump_rows(
        self, name: str, pump_serial: str, df: pd.DataFrame
    ) -> int:
        spec = get_spec(name)
        check_replacement(name, pump_serial, df, spec.primary_key)
        path = self._table_path(name)
        parts = [df]
        if path.exists():
            old = pd.read_parquet(path)
            if not old.empty:
                parts.insert(0, old[old["pump_serial"] != pump_serial])
        kept = [p for p in parts if not p.empty]
        out = (
            pd.concat(kept, ignore_index=True)
            .sort_values(spec.time_column, kind="stable").reset_index(drop=True)
            if kept else parts[0].iloc[:0]
        )
        self.root.mkdir(parents=True, exist_ok=True)
        _write_parquet(out, path)
        return len(df)

    # ── fetch state ─────────────────────────────────────────────────

    # On-disk format
    # --------------
    # `.fetch_state.json` is shared with the legacy
    # `ingestion.storage.load_fetch_state` dict-based shape:
    #     { "<arbitrary key>": <arbitrary value>, ... }
    # The Protocol layer maps this to FetchState records via the
    # convention: the legacy dict is stored as a single FetchState with
    # source_id="tandem" and the dict payload moved into FetchState.payload.
    # Multiple FetchState records are merged into a per-source mapping:
    #     {
    #       "<source_id>": {
    #         "last_cursor": ..., "last_fetched_at": ..., "payload": {...}
    #       },
    #       ...
    #     }
    # The shim in `ingestion/storage.py` preserves the legacy "flat dict"
    # interpretation by routing all writes through source_id="tandem".

    _LEGACY_SOURCE_ID = "tandem"

    def _read_state_file(self) -> dict[str, object]:
        path = self._state_path()
        if not path.exists():
            return {}
        try:
            return json.loads(path.read_text())
        except (json.JSONDecodeError, OSError):
            return {}

    def _write_state_file(self, payload: dict[str, object]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        _write_text(self._state_path(), json.dumps(payload, indent=2))
        logger.info("Fetch state saved → %s", self._state_path())

    @staticmethod
    def _decode_state(source_id: str, raw: object) -> FetchState:
        """Decode a per-source JSON value into a :class:`FetchState`."""
        if (
            isinstance(raw, dict)
            and "payload" in raw
            and (
                "last_cursor" in raw or "last_fetched_at" in raw
            )
        ):
            last_cursor = raw.get("last_cursor")
            last_fetched_at_str = raw.get("last_fetched_at")
            last_fetched_at: datetime | None
            if isinstance(last_fetched_at_str, str):
                last_fetched_at = datetime.fromisoformat(last_fetched_at_str)
            else:
                last_fetched_at = None
            # `source_kind` was added after the initial per-source state
            # JSON shape; older sidecars lack the key, so default to
            # ``"unknown"`` (matches the FetchState dataclass default).
            source_kind_raw = raw.get("source_kind", "unknown")
            source_kind = (
                source_kind_raw if isinstance(source_kind_raw, str) else "unknown"
            )
            return FetchState(
                source_id=source_id,
                last_cursor=last_cursor if isinstance(last_cursor, str) or last_cursor is None else str(last_cursor),
                last_fetched_at=last_fetched_at,
                payload=dict(raw.get("payload", {})) if isinstance(raw.get("payload"), dict) else {},
                source_kind=source_kind,
            )
        # Legacy flat dict shape: stored verbatim into payload, with the
        # other fields defaulted. Reached for the "tandem" source after
        # an old fetch wrote the JSON before the Protocol existed.
        payload = dict(raw) if isinstance(raw, dict) else {}
        return FetchState(
            source_id=source_id,
            last_cursor=None,
            last_fetched_at=None,
            payload=payload,
        )

    @staticmethod
    def _encode_state(state: FetchState) -> dict[str, object]:
        return {
            "last_cursor": state.last_cursor,
            "last_fetched_at": (
                state.last_fetched_at.isoformat()
                if state.last_fetched_at is not None
                else None
            ),
            "payload": dict(state.payload),
            "source_kind": state.source_kind,
        }

    def _load_state_map(self) -> tuple[dict[str, FetchState], list[str], dict[str, object] | None]:
        """Return ``(records, source_order, legacy_payload)``.

        ``legacy_payload`` is the flat dict if the file is in the legacy
        shape (no per-source nesting) and ``None`` otherwise. The shim
        uses it to support the historical ``load_fetch_state() -> dict``
        return shape.
        """
        raw = self._read_state_file()
        # Heuristic: if the file's top-level dict has any value that is
        # itself a dict containing both "payload" and either of
        # "last_cursor"/"last_fetched_at", treat it as nested. Else
        # treat as legacy flat dict (everything for "tandem").
        nested = any(
            isinstance(v, dict)
            and "payload" in v
            and ("last_cursor" in v or "last_fetched_at" in v)
            for v in raw.values()
        )
        if not raw:
            return {}, [], None
        if not nested:
            return (
                {self._LEGACY_SOURCE_ID: self._decode_state(self._LEGACY_SOURCE_ID, raw)},
                [self._LEGACY_SOURCE_ID],
                dict(raw),
            )
        records: dict[str, FetchState] = {}
        order: list[str] = []
        for source_id, value in raw.items():
            records[source_id] = self._decode_state(source_id, value)
            order.append(source_id)
        return records, order, None

    def get_fetch_state(self, source_id: str) -> FetchState | None:
        records, _, _ = self._load_state_map()
        return records.get(source_id)

    def set_fetch_state(self, source_id: str, state: FetchState) -> None:
        records, order, _ = self._load_state_map()
        if source_id not in records:
            order.append(source_id)
        records[source_id] = state
        payload = {sid: self._encode_state(records[sid]) for sid in order}
        self._write_state_file(payload)

    def list_fetch_state(self) -> list[FetchState]:
        records, order, _ = self._load_state_map()
        return [records[sid] for sid in order]

    # Legacy shim helpers — used by `ingestion.storage` to preserve the
    # dict-based load_fetch_state / save_fetch_state signatures.
    def _read_legacy_fetch_state(self) -> dict[str, object]:
        """Return the legacy flat-dict view of fetch state.

        When the on-disk file is in nested per-source format, the
        ``tandem`` source's ``payload`` is returned (preserving the
        legacy callers' expectation). When the file is in legacy flat
        format, return the file's contents verbatim.
        """
        records, _, legacy = self._load_state_map()
        if legacy is not None:
            return legacy
        tandem = records.get(self._LEGACY_SOURCE_ID)
        if tandem is None:
            return {}
        return dict(tandem.payload)

    def _write_legacy_fetch_state(self, state: dict[str, object]) -> None:
        """Write the legacy flat-dict file shape verbatim.

        This intentionally bypasses the per-source FetchState
        serialization so the on-disk file shape stays identical to the
        pre-Protocol layout (a flat dict). Callers can keep parsing
        with `json.loads(...)` without changes.
        """
        self.root.mkdir(parents=True, exist_ok=True)
        _write_text(self._state_path(), json.dumps(state, indent=2))
        logger.info("Fetch state saved → %s", self._state_path())

    # ── pipeline version ────────────────────────────────────────────

    def get_pipeline_version(self) -> int | None:
        path = self._version_path()
        if not path.exists():
            return None
        try:
            payload = json.loads(path.read_text())
        except (json.JSONDecodeError, OSError):
            return None
        version = payload.get("version") if isinstance(payload, dict) else None
        if isinstance(version, int):
            return version
        return None

    def set_pipeline_version(self, version: int) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": int(version),
            "written_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        _write_text(self._version_path(), json.dumps(payload, indent=2))

    # ── alerts ──────────────────────────────────────────────────────

    def _load_alerts(self) -> list[AlertRecord]:
        path = self._alerts_path()
        if not path.exists():
            return []
        df = pd.read_parquet(path)
        records: list[AlertRecord] = []
        for r in df.to_dict(orient="records"):
            payload = r.get("payload") or {}
            if isinstance(payload, str):
                try:
                    payload = json.loads(payload)
                except json.JSONDecodeError:
                    payload = {}
            sent_at = r["sent_at"]
            if isinstance(sent_at, pd.Timestamp):
                sent_at = sent_at.to_pydatetime()
            # `pump_serial` and `delivery` were added after the initial
            # alerts parquet shape; older files lack the columns, so
            # `r.get(...)` defaults them. Treat a stored NaN identically
            # to a missing column.
            pump_serial_raw = r.get("pump_serial")
            pump_serial = (
                None if pump_serial_raw is None or _isna(pump_serial_raw)
                else str(pump_serial_raw)
            )
            delivery_raw = r.get("delivery", "pending")
            delivery = (
                "pending" if delivery_raw is None or _isna(delivery_raw)
                else str(delivery_raw)
            )
            records.append(
                AlertRecord(
                    id=r.get("id"),
                    alert_kind=r["alert_kind"],
                    event_ref=r.get("event_ref"),
                    sent_at=sent_at,
                    payload=dict(payload) if isinstance(payload, dict) else {},
                    pump_serial=pump_serial,
                    delivery=delivery,
                )
            )
        return records

    def _write_alerts(self, records: list[AlertRecord]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        if not records:
            empty = pd.DataFrame(columns=list(_ALERT_COLS))
            _write_parquet(empty, self._alerts_path())
            return
        rows = [
            {
                "id": r.id,
                "alert_kind": r.alert_kind,
                "event_ref": r.event_ref,
                "sent_at": r.sent_at,
                "payload": json.dumps(r.payload),
                "pump_serial": r.pump_serial,
                "delivery": r.delivery,
            }
            for r in records
        ]
        _write_parquet(pd.DataFrame(rows), self._alerts_path())

    def record_alert(self, alert: AlertRecord) -> AlertInsertResult:
        _require_tz_aware(alert.sent_at, "AlertRecord.sent_at")
        records = self._load_alerts()
        if alert.event_ref is not None:
            for r in records:
                if (
                    r.alert_kind == alert.alert_kind
                    and r.event_ref == alert.event_ref
                ):
                    return AlertInsertResult(record=r, inserted=False)
        rec = AlertRecord(
            id=alert.id if alert.id is not None else uuid.uuid4().hex,
            alert_kind=alert.alert_kind,
            event_ref=alert.event_ref,
            sent_at=alert.sent_at,
            payload=dict(alert.payload),
            pump_serial=alert.pump_serial,
            delivery=alert.delivery,
        )
        records.append(rec)
        self._write_alerts(records)
        return AlertInsertResult(record=rec, inserted=True)

    def find_alert(
        self, alert_kind: str, event_ref: str
    ) -> AlertRecord | None:
        matches = [
            r
            for r in self._load_alerts()
            if r.alert_kind == alert_kind and r.event_ref == event_ref
        ]
        if not matches:
            return None
        return sorted(matches, key=lambda a: a.sent_at, reverse=True)[0]

    def recent_alerts(
        self, alert_kind: str, within: timedelta
    ) -> list[AlertRecord]:
        cutoff = datetime.now(tz=timezone.utc) - within
        matches = [
            r
            for r in self._load_alerts()
            if r.alert_kind == alert_kind and r.sent_at >= cutoff
        ]
        return sorted(matches, key=lambda a: a.sent_at, reverse=True)

    # ── detection results ───────────────────────────────────────────

    def _load_detections(self) -> list[DetectionResult]:
        path = self._detections_path()
        if not path.exists():
            return []
        df = pd.read_parquet(path)
        records: list[DetectionResult] = []
        for r in df.to_dict(orient="records"):
            payload = r.get("payload") or {}
            if isinstance(payload, str):
                try:
                    payload = json.loads(payload)
                except json.JSONDecodeError:
                    payload = {}
            anchor = r["anchor_timestamp"]
            if isinstance(anchor, pd.Timestamp):
                anchor = anchor.to_pydatetime()
            created = r["created_at"]
            if isinstance(created, pd.Timestamp):
                created = created.to_pydatetime()
            records.append(
                DetectionResult(
                    kind=r["kind"],
                    anchor_timestamp=anchor,
                    payload=dict(payload) if isinstance(payload, dict) else {},
                    created_at=created,
                )
            )
        return records

    def _write_detections(self, records: list[DetectionResult]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        if not records:
            empty = pd.DataFrame(columns=list(_DETECTION_COLS))
            _write_parquet(empty, self._detections_path())
            return
        rows = [
            {
                "kind": r.kind,
                "anchor_timestamp": r.anchor_timestamp,
                "payload": json.dumps(r.payload),
                "created_at": r.created_at,
            }
            for r in records
        ]
        _write_parquet(pd.DataFrame(rows), self._detections_path())

    def record_detection_result(self, result: DetectionResult) -> None:
        records = self._load_detections()
        records.append(result)
        self._write_detections(records)

    def list_detection_results(
        self,
        *,
        kind: str | None = None,
        since: datetime | None = None,
        limit: int = 100,
    ) -> list[DetectionResult]:
        out = self._load_detections()
        if kind is not None:
            out = [r for r in out if r.kind == kind]
        if since is not None:
            out = [r for r in out if r.created_at >= since]
        out.sort(key=lambda r: r.created_at, reverse=True)
        return out[:limit]

    # ── housekeeping ────────────────────────────────────────────────

    def clean_all(self) -> None:
        for filename in PARQUET_FILES.values():
            path = self.root / filename
            if path.exists():
                path.unlink()
                logger.info("Deleted %s", path)

        for path in (
            self._state_path(),
            self._version_path(),
            self._alerts_path(),
            self._detections_path(),
        ):
            if path.exists():
                path.unlink()
                logger.info("Deleted %s", path)
