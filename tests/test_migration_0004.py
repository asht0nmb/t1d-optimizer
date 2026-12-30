"""Migration 0004: always checked against the labels, and run up and down when
``MIGRATION_TEST_URL`` names a throwaway local Postgres."""

from __future__ import annotations

import os
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlparse

import pytest

from core.schema import TABLES
from scripts import generate_schema_sql as gen

MIGRATIONS = Path(__file__).resolve().parents[1] / "db" / "migrations"


def test_files_match_the_labels():
    assert gen.main(["--check"]) == 0


def test_every_table_has_row_level_security():
    sql = gen.up_sql()
    for name in TABLES:
        assert f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY" in sql
        assert f"CREATE POLICY auth_required_all ON {name}\n" in sql


@pytest.fixture
def db():
    url = os.environ.get("MIGRATION_TEST_URL")
    if not url:
        pytest.skip("MIGRATION_TEST_URL not set")
    if urlparse(url).hostname not in ("localhost", "127.0.0.1"):
        pytest.fail("MIGRATION_TEST_URL must be a local database; this test drops its schemas")
    import psycopg2

    conn = psycopg2.connect(url)
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute("DROP SCHEMA IF EXISTS archive_v4 CASCADE; DROP SCHEMA public CASCADE; CREATE SCHEMA public")
        for role in ("anon", "authenticated", "service_role"):
            cur.execute(f"DO $$ BEGIN CREATE ROLE {role}; EXCEPTION WHEN duplicate_object THEN NULL; END $$")
        for path in sorted(MIGRATIONS.glob("000[123]_*.sql")):
            cur.execute(path.read_text())
        cur.execute("""
            INSERT INTO cgm VALUES ('P1', 1, '2031-01-01T08:00Z', 100, false, NULL);
            INSERT INTO basal VALUES ('P1', '2031-01-01T08:00Z', 0.5, 'profile');
            INSERT INTO fetch_state (source_id, source_kind, meta) VALUES
                ('P1', 'tconnectsync', '{"last_successful_chunk_end": "2031-01-01"}'),
                ('pydexcom', 'pydexcom', '{}');
            INSERT INTO detection_config (key, value) VALUES ('pipeline_version', '4');
        """)
    yield conn
    conn.close()


def _one(conn, sql):
    with conn.cursor() as cur:
        cur.execute(sql)
        return cur.fetchone()[0]


def test_up_down_up(db):
    def run(sql):
        with db.cursor() as cur:
            cur.execute(sql)

    run(gen.up_sql())
    assert _one(db, "SELECT count(*) FROM archive_v4.cgm") == 1
    assert _one(db, "SELECT count(*) FROM cgm") == 0
    assert _one(db, "SELECT value FROM detection_config WHERE key='pipeline_version'") == 5
    assert _one(db, "SELECT array_agg(source_id) FROM fetch_state") == ["pydexcom"]
    assert _one(
        db,
        "SELECT count(*) FROM pg_tables WHERE schemaname IN ('public', 'archive_v4') "
        "AND NOT rowsecurity",
    ) == 0
    assert not _one(db, "SELECT has_schema_privilege('anon', 'archive_v4', 'USAGE')")

    run(gen.down_sql())
    assert _one(db, "SELECT bg_mgdl FROM cgm") == 100
    assert _one(db, "SELECT commanded_rate FROM basal") == Decimal("0.5")
    assert _one(db, "SELECT value FROM detection_config WHERE key='pipeline_version'") == 4
    assert _one(db, "SELECT count(*) FROM fetch_state") == 2
    assert _one(db, "SELECT count(*) FROM information_schema.schemata WHERE schema_name='archive_v4'") == 0

    run(gen.up_sql())
    assert _one(db, "SELECT count(*) FROM archive_v4.basal") == 1
