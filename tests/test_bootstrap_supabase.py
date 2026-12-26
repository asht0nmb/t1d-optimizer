"""Unit tests for the parquet → tuple converters in ``core.storage._postgres_converters``.

Pure unit tests: no DB connection, no psycopg2.connect mocking. Each test
exercises either one of the small null-safe scalar helpers, one of the
per-table row converters, or an internal-consistency invariant
(CONVERTERS dispatch, COLUMN_SPECS / converter tuple-length, or
TABLE_SPECS PK columns vs. db/migrations/0004_schema_v5.sql).
"""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

# scripts/ is not a package; mirror the repo's runtime path-shim so the
# test can ``import bootstrap_supabase`` for the TABLE_SPECS list and
# ``_df_to_rows`` helper without installing it.
_SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import bootstrap_supabase as boot  # noqa: E402
from core.field_labels import FIELDS  # noqa: E402
from core.schema import TABLES  # noqa: E402
from core.storage import _postgres_converters as conv  # noqa: E402

# psycopg2 is now a runtime dependency (Task 3 added psycopg2-binary). If it
# is somehow missing in the test env that's a real environment issue worth
# surfacing — skip the affected tests cleanly rather than failing collection.
psycopg2_extras = pytest.importorskip("psycopg2.extras")
Json = psycopg2_extras.Json

PST = timezone(timedelta(hours=-8))


# ─────────────────────────────────────────────────────────────────────────────
# _is_null
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    "value,expected",
    [
        (None, True),
        (pd.NaT, True),
        (np.nan, True),
        (float("nan"), True),
        (pd.NA, True),
        ("", False),  # empty string is a real value, not null
        ("foo", False),
        (0, False),
        (5, False),
        (False, False),
        (True, False),
        (pd.Timestamp("2026-03-19", tz="UTC"), False),
    ],
)
def test_is_null(value, expected) -> None:
    assert conv._is_null(value) is expected


# ─────────────────────────────────────────────────────────────────────────────
# _ts_or_none
# ─────────────────────────────────────────────────────────────────────────────

def test_ts_or_none_preserves_tz_offset() -> None:
    """tz-aware Timestamp must round-trip the offset, NOT normalize to UTC."""
    ts = pd.Timestamp("2026-03-19 14:30:00", tz="America/Los_Angeles")
    out = conv._ts_or_none(ts)
    assert isinstance(out, datetime)
    # Same wall clock, same offset (PDT = -07:00 on 2026-03-19).
    assert out.year == 2026 and out.month == 3 and out.day == 19
    assert out.hour == 14 and out.minute == 30
    assert out.tzinfo is not None
    assert out.utcoffset() == timedelta(hours=-7)


def test_ts_or_none_passthrough_naive_timestamp() -> None:
    """Naive Timestamp → naive datetime; helper does not fabricate a tz."""
    ts = pd.Timestamp("2026-03-19 14:30:00")
    out = conv._ts_or_none(ts)
    assert isinstance(out, datetime)
    assert out.tzinfo is None


def test_ts_or_none_nat_returns_none() -> None:
    assert conv._ts_or_none(pd.NaT) is None


def test_ts_or_none_none_returns_none() -> None:
    assert conv._ts_or_none(None) is None


# ─────────────────────────────────────────────────────────────────────────────
# _int_or_none
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    "value,expected",
    [
        (5, 5),
        (0, 0),
        (-3, -3),
        (5.0, 5),  # float-promoted int (e.g. suspension.alarm_id) → int
        (np.nan, None),
        (pd.NA, None),
        (None, None),
        (pd.NaT, None),
    ],
)
def test_int_or_none(value, expected) -> None:
    assert conv._int_or_none(value) == expected


# ─────────────────────────────────────────────────────────────────────────────
# _float_or_none
# ─────────────────────────────────────────────────────────────────────────────

def test_float_or_none_basic() -> None:
    assert conv._float_or_none(2.5) == 2.5
    assert conv._float_or_none(0) == 0.0
    assert conv._float_or_none(-1.25) == -1.25


def test_float_or_none_nulls() -> None:
    assert conv._float_or_none(np.nan) is None
    assert conv._float_or_none(pd.NA) is None
    assert conv._float_or_none(None) is None


def test_float_or_none_does_not_round_bolus_artifact() -> None:
    """The bolus float-promotion artifact 25.000001907348633 must pass
    through verbatim — the helper does NOT round; the column type does."""
    artifact = 25.000001907348633
    assert conv._float_or_none(artifact) == artifact


# ─────────────────────────────────────────────────────────────────────────────
# _bool_or_none
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    "value,expected",
    [
        (True, True),
        (False, False),
        (None, None),
        (np.nan, None),
        (pd.NA, None),
    ],
)
def test_bool_or_none(value, expected) -> None:
    """Crucial for events.forced_by_alarm, whose object dtype carries
    True/False/None — never 1/0/NaN."""
    assert conv._bool_or_none(value) is expected


# ─────────────────────────────────────────────────────────────────────────────
# _str_or_none
# ─────────────────────────────────────────────────────────────────────────────

def test_str_or_none_strings_passthrough() -> None:
    assert conv._str_or_none("foo") == "foo"
    # Empty string is a real value (NOT null per _is_null contract).
    assert conv._str_or_none("") == ""


def test_str_or_none_nulls() -> None:
    assert conv._str_or_none(None) is None
    assert conv._str_or_none(np.nan) is None
    assert conv._str_or_none(pd.NA) is None


def test_str_or_none_coerces_numeric_via_str() -> None:
    """Document the implementation: the helper calls ``str(value)`` for any
    non-null input, so a numeric leaks through as its decimal repr. If this
    ever changes, the assertion will fail loudly and force a deliberate
    decision (since converters do rely on the coercion for stringy fields)."""
    assert conv._str_or_none(123) == "123"


# ─────────────────────────────────────────────────────────────────────────────
# _details_to_json
# ─────────────────────────────────────────────────────────────────────────────

def test_details_to_json_valid_payload() -> None:
    out = conv._details_to_json('{"insulin_volume": 240}')
    assert isinstance(out, Json)
    assert out.adapted == {"insulin_volume": 240}


def test_details_to_json_empty_object_string() -> None:
    out = conv._details_to_json("{}")
    assert isinstance(out, Json)
    assert out.adapted == {}


def test_details_to_json_none_defaults_to_empty() -> None:
    out = conv._details_to_json(None)
    assert isinstance(out, Json)
    assert out.adapted == {}


def test_details_to_json_empty_string_defaults_to_empty() -> None:
    out = conv._details_to_json("")
    assert isinstance(out, Json)
    assert out.adapted == {}


def test_details_to_json_nan_defaults_to_empty() -> None:
    out = conv._details_to_json(np.nan)
    assert isinstance(out, Json)
    assert out.adapted == {}


def test_details_to_json_malformed_raises() -> None:
    """Malformed JSON surfaces the json.JSONDecodeError instead of
    silently inserting garbage. The bootstrap relies on a try/except in
    its caller, not on the helper, to decide what to do."""
    with pytest.raises(json.JSONDecodeError):
        conv._details_to_json('{"bad')


# ─────────────────────────────────────────────────────────────────────────────
# Per-table converters
# ─────────────────────────────────────────────────────────────────────────────

_FILLER = {
    "text": "x", "int": 1, "float": 1.5, "bool": False, "json": "{}",
    "ts": pd.Timestamp("2026-03-19 12:00:00", tz=PST),
    "wall": pd.Timestamp("2026-03-19 12:00:00"),
}


def _convert(table: str, **values) -> dict:
    """Convert a row holding only required columns plus ``values``."""
    row = {f.name: _FILLER[f.kind] for f in FIELDS[table] if f.required}
    out = conv.CONVERTERS[table]({**row, **values})
    assert isinstance(out, tuple)
    assert len(out) == len(conv.COLUMN_SPECS[table])
    return dict(zip(conv.COLUMN_SPECS[table], out))


@pytest.mark.parametrize("table", sorted(TABLES))
def test_optional_columns_may_be_absent(table) -> None:
    out = _convert(table)
    for f in FIELDS[table]:
        assert (out[f.name] is not None) == f.required


@pytest.mark.parametrize("table", sorted(TABLES))
def test_a_missing_required_column_raises(table) -> None:
    row = {f.name: _FILLER[f.kind] for f in FIELDS[table] if f.required}
    row.pop("pump_serial")
    with pytest.raises(KeyError):
        conv.CONVERTERS[table](row)


def test_v4_frames_are_refused() -> None:
    """v4 suspensions have no log position, so they cannot be loaded as v5."""
    with pytest.raises(KeyError):
        conv.CONVERTERS["suspension"]({
            "pump_serial": "PUMP1", "suspend_timestamp": _FILLER["ts"],
            "insulin_at_suspend": 12, "suspend_reason": "user",
        })


def test_timestamps_keep_their_offset() -> None:
    out = _convert("cgm", received_timestamp=pd.Timestamp("2026-03-19 11:55", tz=PST))
    assert out["received_timestamp"].utcoffset() == timedelta(hours=-8)


def test_wall_clock_times_carry_no_zone() -> None:
    out = _convert("pump_clock_changes", wall_before=pd.Timestamp("2026-03-19 11:55"))
    assert out["wall_before"] == datetime(2026, 3, 19, 11, 55)
    assert out["wall_before"].tzinfo is None


def test_bolus_float_artifact_is_not_rounded() -> None:
    assert _convert("bolus", insulin_units=25.000001907348633)["insulin_units"] == 25.000001907348633


def test_missing_numbers_become_null() -> None:
    assert _convert("requests", override_delta=np.nan)["override_delta"] is None
    out = _convert("suspension", resume_timestamp=pd.NaT, duration_minutes=np.nan, cause_id=np.nan)
    assert out["resume_timestamp"] is None
    assert out["duration_minutes"] is None
    assert out["cause_id"] is None


def test_float_promoted_id_becomes_an_integer() -> None:
    cause = _convert("suspension", cause_id=23.0)["cause_id"]
    assert cause == 23 and isinstance(cause, int)


@pytest.mark.parametrize("flag", [True, False, None])
def test_forced_flag_keeps_all_three_states(flag) -> None:
    assert _convert("events", forced_by_alarm=flag)["forced_by_alarm"] is flag


def test_event_details_are_wrapped_as_json() -> None:
    out = _convert("events", details=json.dumps({"insulin_volume": 240}))
    assert isinstance(out["details"], Json)
    assert out["details"].adapted == {"insulin_volume": 240}


def test_uint32_alarm_parameter_is_not_truncated() -> None:
    assert _convert("alarms", param1=4_294_967_266)["param1"] == 4_294_967_266


def test_every_data_table_has_a_converter_and_no_other() -> None:
    assert set(conv.CONVERTERS) == set(conv.COLUMN_SPECS) == set(TABLES)


# ─────────────────────────────────────────────────────────────────────────────
# TABLE_SPECS PK match against the migration SQL
# ─────────────────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def migration_sql() -> str:
    path = Path(__file__).resolve().parents[1] / "db" / "migrations" / "0004_schema_v5.sql"
    return path.read_text()


@pytest.mark.parametrize("name,pk_cols", boot.TABLE_SPECS)
def test_table_specs_pk_matches_migration(name, pk_cols, migration_sql) -> None:
    """For each (table, pk_cols) entry in TABLE_SPECS, the migration's
    CREATE TABLE block for that table must declare the same PK columns
    (order-sensitive). Catches drift between the bootstrap and the
    schema without needing a real DB."""
    # Match the table's CREATE TABLE block up through the closing `);`.
    block_re = re.compile(
        rf"CREATE TABLE {re.escape(name)}\s*\((?P<body>.*?)\)\s*;",
        re.DOTALL,
    )
    block = block_re.search(migration_sql)
    assert block is not None, f"no CREATE TABLE block for {name}"
    pk_match = re.search(r"PRIMARY KEY\s*\(([^)]+)\)", block.group("body"))
    assert pk_match is not None, f"no PRIMARY KEY clause for {name}"
    sql_cols = [c.strip() for c in pk_match.group(1).split(",")]
    assert sql_cols == pk_cols, (
        f"PK drift for {name}: bootstrap={pk_cols}, migration={sql_cols}"
    )


# ─────────────────────────────────────────────────────────────────────────────
# _df_to_rows end-to-end smoke
# ─────────────────────────────────────────────────────────────────────────────

def test_df_to_rows_cgm_three_rows() -> None:
    base_ts = pd.Timestamp("2026-03-19 12:00:00", tz=PST)
    df = pd.DataFrame({
        "pump_serial": ["PUMP1"] * 3,
        "seqnum": [1, 2, 3],
        "timestamp": [base_ts, base_ts + pd.Timedelta(minutes=5), base_ts + pd.Timedelta(minutes=10)],
        "bg_mgdl": [120, 130, 140],
        "backfilled": [False, False, True],
        "received_timestamp": [None, None, base_ts + pd.Timedelta(minutes=2)],
    })
    rows = boot._df_to_rows("cgm", df)
    assert isinstance(rows, list)
    assert len(rows) == 3
    for row in rows:
        assert isinstance(row, tuple)
        assert len(row) == len(conv.COLUMN_SPECS["cgm"])
    # Spot-check values to ensure ordering survived to_dict + tuple round-trip.
    named = [dict(zip(conv.COLUMN_SPECS["cgm"], r)) for r in rows]
    assert [r["seqnum"] for r in named] == [1, 2, 3]
    assert named[2]["backfilled"] is True
    assert isinstance(named[2]["received_timestamp"], datetime)
    assert named[0]["received_timestamp"] is None
