"""Contract tests for the Storage Protocol.

Every behavior described in `core/storage/protocol.py`'s docstrings has
at least one test here. The suite is parameterized over each concrete
implementation; new implementations get their behavior validated
"for free" by adding a fixture branch.

The ``"supabase"`` parameterization runs only when ``SUPABASE_TEST_URL``
is set in the environment, and refuses to run against the production
project (host-pattern denylist) as a defensive belt-and-suspenders.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd
import pytest

from core.schema import DERIVED_TABLES
from core.storage.memory import InMemoryStorage
from core.storage.records import (
    AlertInsertResult,
    AlertRecord,
    DetectionResult,
    FetchState,
)

UTC = timezone.utc


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

# Implementations parameterized into every contract test.
_STORAGE_IMPLS: list[str] = ["memory", "parquet", "supabase"]

def _refuse_if_prod(url: str) -> None:
    """Raise unless ``url`` is a database these tests may wipe.

    Every test clears all tables. A local database is fine. A hosted one must
    be named in ``SUPABASE_TEST_HOST`` as well, so that pasting the production
    URL into ``SUPABASE_TEST_URL`` is never enough.
    """
    host = (urlparse(url).hostname or "").lower()
    if host in ("localhost", "127.0.0.1", "::1"):
        return
    if host and host == os.environ.get("SUPABASE_TEST_HOST", "").lower():
        return
    raise RuntimeError(
        f"refusing to run destructive tests against {host!r}: it is not local "
        "and SUPABASE_TEST_HOST does not name it"
    )


@pytest.fixture(params=_STORAGE_IMPLS)
def storage(request, tmp_path: Path):
    """Parameterized Storage instance.

    Each contract test runs against every parameter value so behavior
    stays consistent across implementations.
    """
    match request.param:
        case "memory":
            yield InMemoryStorage()
        case "parquet":
            from core.storage.parquet import ParquetStorage
            yield ParquetStorage(root=tmp_path)
        case "supabase":
            url = os.environ.get("SUPABASE_TEST_URL")
            if not url:
                pytest.skip("SUPABASE_TEST_URL not set")
            _refuse_if_prod(url)
            from core.storage.supabase import SupabaseStorage
            s = SupabaseStorage.from_pooler_url(url)
            s.clean_all()
            try:
                yield s
            finally:
                s.clean_all()
                s.close()
        case other:
            raise AssertionError(f"unhandled storage fixture param: {other!r}")


def _cgm_df(rows: list[tuple[str, int, datetime, int, bool]]) -> pd.DataFrame:
    """Build a CGM DataFrame from row tuples.

    Columns mirror the ``cgm.parquet`` schema (and the Postgres
    ``cgm`` table); the test_data is hand-crafted so tests can assert
    on it without depending on real ingestion output.
    """
    return pd.DataFrame(
        [
            {
                "pump_serial": s,
                "seqnum": n,
                "timestamp": t,
                "bg_mgdl": bg,
                "backfilled": b,
                "received_timestamp": None,
            }
            for (s, n, t, bg, b) in rows
        ]
    )


# ---------------------------------------------------------------------------
# upsert / read_table / read_all_table
# ---------------------------------------------------------------------------


class TestUpsertAndRead:
    def test_upsert_then_read_window_round_trip(self, storage):
        rows = [
            ("PUMP-A", 1, datetime(2026, 5, 13, 0, 0, tzinfo=UTC), 120, False),
            ("PUMP-A", 2, datetime(2026, 5, 13, 0, 5, tzinfo=UTC), 122, False),
            ("PUMP-A", 3, datetime(2026, 5, 13, 23, 55, tzinfo=UTC), 130, False),
        ]
        result = storage.upsert_table("cgm", _cgm_df(rows))
        assert result.rows_received == 3
        assert result.rows_inserted == 3
        assert result.rows_skipped == 0

        out = storage.read_table(
            "cgm",
            since=datetime(2026, 5, 13, 0, 0, tzinfo=UTC),
            until=datetime(2026, 5, 14, 0, 0, tzinfo=UTC),
        )
        assert len(out) == 3
        assert set(out["seqnum"].tolist()) == {1, 2, 3}

    def test_read_table_window_excludes_until_bound(self, storage):
        rows = [
            ("PUMP-A", 1, datetime(2026, 5, 13, 23, 55, tzinfo=UTC), 130, False),
            ("PUMP-A", 2, datetime(2026, 5, 14, 0, 0, tzinfo=UTC), 131, False),
            ("PUMP-A", 3, datetime(2026, 5, 14, 0, 5, tzinfo=UTC), 132, False),
        ]
        storage.upsert_table("cgm", _cgm_df(rows))
        out = storage.read_table(
            "cgm",
            since=datetime(2026, 5, 13, 0, 0, tzinfo=UTC),
            until=datetime(2026, 5, 14, 0, 0, tzinfo=UTC),
        )
        assert len(out) == 1
        assert int(out.iloc[0]["seqnum"]) == 1

    def test_read_table_pump_serial_filter(self, storage):
        rows = [
            ("PUMP-A", 1, datetime(2026, 5, 13, 0, 0, tzinfo=UTC), 120, False),
            ("PUMP-B", 1, datetime(2026, 5, 13, 0, 5, tzinfo=UTC), 200, False),
        ]
        storage.upsert_table("cgm", _cgm_df(rows))
        out = storage.read_table(
            "cgm",
            since=datetime(2026, 5, 13, 0, 0, tzinfo=UTC),
            until=datetime(2026, 5, 14, 0, 0, tzinfo=UTC),
            pump_serial="PUMP-A",
        )
        assert len(out) == 1
        assert out.iloc[0]["pump_serial"] == "PUMP-A"

    def test_upsert_idempotent_on_pk_conflict(self, storage):
        rows = [
            ("PUMP-A", 1, datetime(2026, 5, 13, 0, 0, tzinfo=UTC), 120, False),
            ("PUMP-A", 2, datetime(2026, 5, 13, 0, 5, tzinfo=UTC), 122, False),
        ]
        storage.upsert_table("cgm", _cgm_df(rows))
        result = storage.upsert_table("cgm", _cgm_df(rows))
        assert result.rows_received == 2
        assert result.rows_inserted == 0
        assert result.rows_skipped == 2

        out = storage.read_table(
            "cgm",
            since=datetime(2026, 5, 13, 0, 0, tzinfo=UTC),
            until=datetime(2026, 5, 14, 0, 0, tzinfo=UTC),
        )
        assert len(out) == 2

    def test_upsert_empty_is_noop(self, storage):
        result = storage.upsert_table("cgm", _cgm_df([]))
        assert result.rows_received == 0
        assert result.rows_inserted == 0
        assert result.rows_skipped == 0

    def test_read_table_requires_since(self, storage):
        with pytest.raises(TypeError):
            storage.read_table(  # type: ignore[call-arg]
                "cgm",
                until=datetime(2026, 5, 13, 0, 0, tzinfo=UTC),
            )

    def test_read_table_requires_until(self, storage):
        with pytest.raises(TypeError):
            storage.read_table(  # type: ignore[call-arg]
                "cgm",
                since=datetime(2026, 5, 13, 0, 0, tzinfo=UTC),
            )

    def test_read_all_table_returns_every_row(self, storage):
        rows = [
            ("PUMP-A", 1, datetime(2020, 1, 1, tzinfo=UTC), 100, False),
            ("PUMP-A", 2, datetime(2026, 5, 13, tzinfo=UTC), 120, False),
            ("PUMP-B", 1, datetime(2030, 12, 31, tzinfo=UTC), 200, False),
        ]
        storage.upsert_table("cgm", _cgm_df(rows))
        out = storage.read_all_table("cgm")
        assert len(out) == 3

    def test_read_all_table_empty_when_no_rows(self, storage):
        out = storage.read_all_table("cgm")
        assert isinstance(out, pd.DataFrame)
        assert len(out) == 0


# ---------------------------------------------------------------------------
# delete_range
# ---------------------------------------------------------------------------


class TestDeleteRange:
    def test_delete_range_without_any_bound_raises(self, storage):
        with pytest.raises(ValueError):
            storage.delete_range("cgm")

    def test_delete_range_with_since_until_removes_window(self, storage):
        rows = [
            ("PUMP-A", 1, datetime(2026, 5, 12, 23, 0, tzinfo=UTC), 110, False),
            ("PUMP-A", 2, datetime(2026, 5, 13, 6, 0, tzinfo=UTC), 120, False),
            ("PUMP-A", 3, datetime(2026, 5, 13, 12, 0, tzinfo=UTC), 130, False),
            ("PUMP-A", 4, datetime(2026, 5, 14, 1, 0, tzinfo=UTC), 140, False),
        ]
        storage.upsert_table("cgm", _cgm_df(rows))
        deleted = storage.delete_range(
            "cgm",
            since=datetime(2026, 5, 13, 0, 0, tzinfo=UTC),
            until=datetime(2026, 5, 14, 0, 0, tzinfo=UTC),
        )
        assert deleted == 2
        out = storage.read_all_table("cgm")
        assert set(out["seqnum"].tolist()) == {1, 4}

    def test_delete_range_scoped_by_pump_serial(self, storage):
        rows = [
            ("PUMP-A", 1, datetime(2026, 5, 13, 0, 0, tzinfo=UTC), 120, False),
            ("PUMP-A", 2, datetime(2026, 5, 13, 0, 5, tzinfo=UTC), 122, False),
            ("PUMP-B", 1, datetime(2026, 5, 13, 0, 0, tzinfo=UTC), 200, False),
            ("PUMP-B", 2, datetime(2026, 5, 13, 0, 5, tzinfo=UTC), 202, False),
        ]
        storage.upsert_table("cgm", _cgm_df(rows))
        deleted = storage.delete_range("cgm", pump_serial="PUMP-A")
        assert deleted == 2
        out = storage.read_all_table("cgm")
        assert len(out) == 2
        assert set(out["pump_serial"].tolist()) == {"PUMP-B"}

    def test_delete_range_only_since(self, storage):
        rows = [
            ("PUMP-A", 1, datetime(2026, 5, 12, 23, 0, tzinfo=UTC), 110, False),
            ("PUMP-A", 2, datetime(2026, 5, 13, 6, 0, tzinfo=UTC), 120, False),
            ("PUMP-A", 3, datetime(2026, 5, 14, 1, 0, tzinfo=UTC), 140, False),
        ]
        storage.upsert_table("cgm", _cgm_df(rows))
        deleted = storage.delete_range(
            "cgm",
            since=datetime(2026, 5, 13, 0, 0, tzinfo=UTC),
        )
        assert deleted == 2
        out = storage.read_all_table("cgm")
        assert set(out["seqnum"].tolist()) == {1}


# ---------------------------------------------------------------------------
# fetch state
# ---------------------------------------------------------------------------


class TestFetchStateProtocol:
    def test_get_missing_returns_none(self, storage):
        assert storage.get_fetch_state("tandem") is None

    def test_round_trip_with_payload(self, storage):
        ts = datetime(2026, 5, 13, 12, 0, tzinfo=UTC)
        state = FetchState(
            source_id="tandem",
            last_cursor="abc",
            last_fetched_at=ts,
            payload={"cgm": {"last_end": "2026-05-13"}},
        )
        storage.set_fetch_state("tandem", state)
        got = storage.get_fetch_state("tandem")
        assert got == state

    def test_set_overwrites_prior(self, storage):
        ts1 = datetime(2026, 5, 13, tzinfo=UTC)
        ts2 = datetime(2026, 5, 14, tzinfo=UTC)
        storage.set_fetch_state(
            "tandem",
            FetchState("tandem", None, ts1, {"a": 1}),
        )
        storage.set_fetch_state(
            "tandem",
            FetchState("tandem", None, ts2, {"a": 2}),
        )
        got = storage.get_fetch_state("tandem")
        assert got is not None
        assert got.last_fetched_at == ts2
        assert got.payload == {"a": 2}

    def test_list_returns_every_source(self, storage):
        ts = datetime(2026, 5, 13, tzinfo=UTC)
        storage.set_fetch_state(
            "tandem", FetchState("tandem", None, ts, {})
        )
        storage.set_fetch_state(
            "pydexcom", FetchState("pydexcom", None, ts, {})
        )
        sources = {s.source_id for s in storage.list_fetch_state()}
        assert sources == {"tandem", "pydexcom"}


# ---------------------------------------------------------------------------
# pipeline version
# ---------------------------------------------------------------------------


class TestPipelineVersionProtocol:
    def test_get_missing_returns_none(self, storage):
        assert storage.get_pipeline_version() is None

    def test_round_trip(self, storage):
        storage.set_pipeline_version(7)
        assert storage.get_pipeline_version() == 7

    def test_set_overwrites_prior(self, storage):
        storage.set_pipeline_version(3)
        storage.set_pipeline_version(4)
        assert storage.get_pipeline_version() == 4


# ---------------------------------------------------------------------------
# alerts (dedup contract)
# ---------------------------------------------------------------------------


class TestAlertsProtocol:
    def _alert(
        self,
        *,
        kind: str = "anomaly_spike",
        event_ref: str | None = "cgm:1234",
        sent_at: datetime | None = None,
        payload: dict | None = None,
    ) -> AlertRecord:
        return AlertRecord(
            id=None,
            alert_kind=kind,
            event_ref=event_ref,
            sent_at=sent_at or datetime(2026, 5, 13, 12, 0, tzinfo=UTC),
            payload=payload or {},
        )

    def test_record_new_event_ref_inserts(self, storage):
        result = storage.record_alert(self._alert(event_ref="cgm:1"))
        assert isinstance(result, AlertInsertResult)
        assert result.inserted is True
        assert result.record.id is not None
        assert result.record.alert_kind == "anomaly_spike"
        assert result.record.event_ref == "cgm:1"

    def test_record_alert_returns_inserted_false_on_duplicate_event_ref(self, storage):
        first = storage.record_alert(self._alert(event_ref="cgm:dup-insert"))
        second = storage.record_alert(
            self._alert(event_ref="cgm:dup-insert", payload={"new": "payload"})
        )
        assert first.inserted is True
        assert second.inserted is False
        assert second.record.id == first.record.id

    def test_record_duplicate_event_ref_returns_existing(self, storage):
        first = storage.record_alert(self._alert(event_ref="cgm:dup"))
        second = storage.record_alert(
            self._alert(event_ref="cgm:dup", payload={"new": "payload"})
        )
        assert second.record.id == first.record.id
        all_alerts = storage.recent_alerts(
            "anomaly_spike", within=timedelta(days=365)
        )
        # Exactly one row across the two record_alert calls.
        matches = [a for a in all_alerts if a.event_ref == "cgm:dup"]
        assert len(matches) == 1

    def test_null_event_ref_does_not_dedup(self, storage):
        # Per the migration COMMENT: rows with NULL event_ref are not
        # deduped (each insert produces a new row).
        storage.record_alert(self._alert(kind="manual", event_ref=None))
        storage.record_alert(self._alert(kind="manual", event_ref=None))
        alerts = storage.recent_alerts(
            "manual", within=timedelta(days=365)
        )
        assert len(alerts) == 2

    def test_find_alert_returns_record(self, storage):
        ref = "cgm:find-me"
        storage.record_alert(self._alert(event_ref=ref))
        got = storage.find_alert("anomaly_spike", ref)
        assert got is not None
        assert got.event_ref == ref

    def test_find_alert_missing_returns_none(self, storage):
        assert storage.find_alert("anomaly_spike", "no:such:ref") is None

    def test_recent_alerts_chronological_order(self, storage):
        base = datetime(2026, 5, 13, 12, 0, tzinfo=UTC)
        for i in range(3):
            storage.record_alert(
                self._alert(
                    kind="anomaly_spike",
                    event_ref=f"cgm:{i}",
                    sent_at=base + timedelta(minutes=i),
                )
            )
        out = storage.recent_alerts(
            "anomaly_spike", within=timedelta(days=365)
        )
        assert len(out) == 3
        ts = [a.sent_at for a in out]
        assert ts == sorted(ts, reverse=True)

    def test_recent_alerts_filters_by_kind(self, storage):
        storage.record_alert(self._alert(kind="anomaly_spike", event_ref="a"))
        storage.record_alert(self._alert(kind="missed_meal", event_ref="b"))
        spikes = storage.recent_alerts(
            "anomaly_spike", within=timedelta(days=365)
        )
        assert {a.event_ref for a in spikes} == {"a"}

    def test_record_alert_rejects_tz_naive_sent_at(self, storage):
        """`sent_at` must be tz-aware — `recent_alerts` compares
        against tz-aware "now" and would crash on naive values."""
        naive = datetime(2026, 5, 13, 12, 0)  # no tzinfo
        rec = AlertRecord(
            id=None,
            alert_kind="anomaly_spike",
            event_ref="cgm:naive",
            sent_at=naive,
            payload={},
        )
        with pytest.raises(ValueError, match="tz-aware"):
            storage.record_alert(rec)


# ---------------------------------------------------------------------------
# detection results
# ---------------------------------------------------------------------------


class TestDetectionResultsProtocol:
    def _det(
        self,
        *,
        kind: str = "missed_meal",
        anchor: datetime | None = None,
        created: datetime | None = None,
        payload: dict | None = None,
    ) -> DetectionResult:
        anchor = anchor or datetime(2026, 5, 13, 10, 0, tzinfo=UTC)
        created = created or datetime(2026, 5, 13, 10, 1, tzinfo=UTC)
        return DetectionResult(
            kind=kind,
            anchor_timestamp=anchor,
            payload=payload or {},
            created_at=created,
        )

    def test_record_and_list_round_trip(self, storage):
        storage.record_detection_result(self._det(payload={"rise": 42}))
        results = storage.list_detection_results()
        assert len(results) == 1
        assert results[0].payload == {"rise": 42}

    def test_list_filters_by_kind(self, storage):
        storage.record_detection_result(self._det(kind="missed_meal"))
        storage.record_detection_result(self._det(kind="anomaly_spike"))
        meals = storage.list_detection_results(kind="missed_meal")
        assert {r.kind for r in meals} == {"missed_meal"}

    def test_list_filters_by_since(self, storage):
        base = datetime(2026, 5, 13, 10, 0, tzinfo=UTC)
        storage.record_detection_result(
            self._det(created=base - timedelta(hours=2))
        )
        storage.record_detection_result(
            self._det(created=base + timedelta(hours=2))
        )
        recent = storage.list_detection_results(since=base)
        assert len(recent) == 1
        assert recent[0].created_at > base

    def test_list_respects_limit(self, storage):
        base = datetime(2026, 5, 13, 10, 0, tzinfo=UTC)
        for i in range(5):
            storage.record_detection_result(
                self._det(created=base + timedelta(minutes=i))
            )
        out = storage.list_detection_results(limit=2)
        assert len(out) == 2


# ---------------------------------------------------------------------------
# clean_all
# ---------------------------------------------------------------------------


class TestCleanAll:
    def test_empties_everything(self, storage):
        ts = datetime(2026, 5, 13, tzinfo=UTC)
        storage.upsert_table(
            "cgm",
            _cgm_df([("PUMP-A", 1, ts, 120, False)]),
        )
        storage.set_fetch_state("tandem", FetchState("tandem", None, ts, {}))
        storage.set_pipeline_version(3)
        storage.record_alert(
            AlertRecord(None, "anomaly_spike", "cgm:1", ts, {})
        )
        storage.record_detection_result(
            DetectionResult("missed_meal", ts, {}, ts)
        )

        storage.clean_all()

        assert len(storage.read_all_table("cgm")) == 0
        assert storage.get_fetch_state("tandem") is None
        assert storage.list_fetch_state() == []
        assert storage.get_pipeline_version() is None
        assert storage.recent_alerts(
            "anomaly_spike", within=timedelta(days=365)
        ) == []
        assert storage.list_detection_results() == []


# ---------------------------------------------------------------------------
# replace_pump_rows
# ---------------------------------------------------------------------------

_T = datetime(2031, 1, 1, 8, tzinfo=UTC)


def _issues(serial: str, *counts: int) -> pd.DataFrame:
    return pd.DataFrame([
        {
            "pump_serial": serial,
            "first_occlusion_ts": _T + timedelta(hours=i),
            "last_occlusion_ts": _T + timedelta(hours=i, minutes=5),
            "occlusion_count": n,
            "resolved_by_site_change_ts": pd.NaT,
            "resolution_delay_minutes": float("nan"),
        }
        for i, n in enumerate(counts)
    ])


class TestReplacePumpRows:
    def _counts(self, storage) -> dict[str, list[int]]:
        df = storage.read_all_table("site_issues")
        if df.empty:
            return {}
        return {s: g["occlusion_count"].tolist() for s, g in df.groupby("pump_serial")}

    def test_replaces_one_pump_only(self, storage):
        storage.upsert_table("site_issues", _issues("P1", 2, 3))
        storage.upsert_table("site_issues", _issues("P2", 4))
        assert storage.replace_pump_rows("site_issues", "P1", _issues("P1", 9)) == 1
        assert self._counts(storage) == {"P1": [9], "P2": [4]}

    def test_empty_frame_clears_the_pump(self, storage):
        storage.upsert_table("site_issues", _issues("P1", 2))
        storage.upsert_table("site_issues", _issues("P2", 4))
        assert storage.replace_pump_rows("site_issues", "P1", pd.DataFrame()) == 0
        assert self._counts(storage) == {"P2": [4]}

    def test_works_on_a_table_with_no_rows(self, storage):
        storage.replace_pump_rows("site_issues", "P1", _issues("P1", 2))
        assert self._counts(storage) == {"P1": [2]}

    def test_rejects_other_pumps_and_repeated_keys(self, storage):
        storage.upsert_table("site_issues", _issues("P1", 2))
        with pytest.raises(ValueError):
            storage.replace_pump_rows("site_issues", "P1", _issues("P2", 3))
        twice = pd.concat([_issues("P1", 3), _issues("P1", 4)])
        with pytest.raises(ValueError):
            storage.replace_pump_rows("site_issues", "P1", twice)
        assert self._counts(storage) == {"P1": [2]}

    def test_failed_write_keeps_the_old_rows(self, storage):
        storage.upsert_table("site_issues", _issues("P1", 2))
        broken = _issues("P1", 3).drop(columns=["last_occlusion_ts"])
        broken["last_occlusion_ts"] = None  # required, so Postgres refuses it
        try:
            storage.replace_pump_rows("site_issues", "P1", broken)
        except Exception:  # noqa: BLE001 - each backend has its own error
            assert self._counts(storage) == {"P1": [2]}


def test_a_full_day_survives_every_backend(storage):
    """Every table built from raw events can be written and read back."""
    from ingestion.builders import build_all
    from ingestion.derive import rebuild_derived
    from ingestion.raw_log import clock_changes, parse_events
    from tests.raw_events import CONFIG, day_of_raw_events

    raw, changes = day_of_raw_events()
    frames = build_all(parse_events(raw), "P1", CONFIG, clock_changes(changes))
    for name, df in frames.items():
        if name not in DERIVED_TABLES and not df.empty:
            assert storage.upsert_table(name, df).rows_inserted == len(df), name
            again = storage.upsert_table(name, df)
            assert again.rows_inserted == 0, name
    counts = rebuild_derived(storage, "P1", CONFIG)
    assert counts == rebuild_derived(storage, "P1", CONFIG)
    for name, count in counts.items():
        assert len(storage.read_all_table(name)) == count, name
        assert count == len(frames[name]), name
