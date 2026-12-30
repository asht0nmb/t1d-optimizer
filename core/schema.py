"""Schema registry: single source of truth for table identity.

Owns the canonical (logical) table name, primary key columns, and time
column for every storage table. Columns and their meanings live in
`core/field_labels.py`.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TableSpec:
    """Logical identity of a storage table.

    Attributes:
        name: Canonical (logical) name. Same on disk (e.g.
            ``cgm.parquet``) and in Postgres.
        primary_key: Columns whose combination uniquely identifies a
            row. Used by every backend for dedup-on-upsert and as the
            ``ON CONFLICT`` target in Postgres.
        time_column: Column used by ``Storage.read_table`` for the
            ``since`` / ``until`` window filter. Most tables use
            ``timestamp``; a few have a domain-specific time column
            (e.g. ``suspend_timestamp`` on the suspension table).
    """

    name: str
    primary_key: tuple[str, ...]
    time_column: str


def _t(name: str, key: tuple[str, ...], time_column: str = "timestamp") -> TableSpec:
    return TableSpec(name, ("pump_serial", *key), time_column)


# Keys use the pump's log position wherever one exists. Keying on a time let a
# re-fetch under another time-zone label insert every row a second time.
TABLES: dict[str, TableSpec] = {
    t.name: t
    for t in (
        # Read straight from the pump log.
        _t("cgm", ("seqnum",)),
        _t("bolus", ("bolus_id",)),
        _t("requests", ("bolus_id",)),
        _t("basal", ("seqnum",)),
        _t("pumping_events", ("seqnum",)),
        _t("events", ("seqnum",)),
        _t("alarms", ("seqnum",)),
        _t("alarm_annunciations", ("seqnum",)),
        _t("cgm_connection", ("seqnum",)),
        _t("pump_status", ("seqnum",)),
        _t("bg_readings", ("seqnum",)),
        _t("pump_clock_changes", ("seqnum",)),
        _t("pump_settings", ("captured_at", "profile_id", "start_minute"), "captured_at"),
        # Rebuilt from the tables above.
        _t("suspension", ("start_seqnum",), "suspend_timestamp"),
        _t("site_issues", ("first_occlusion_ts",), "first_occlusion_ts"),
        _t("site_changes", ("start_seqnum",), "started_at"),
        _t("cgm_sessions", ("start_seqnum",), "started_at"),
        _t("cgm_gaps", ("start_ts", "kind"), "start_ts"),
    )
}

# Replaced as a whole, per pump, whenever new events arrive. Pairing events
# inside one fetch window left intervals open and dropped resumes.
DERIVED_TABLES: tuple[str, ...] = (
    "suspension", "site_issues", "site_changes", "cgm_sessions", "cgm_gaps",
)


def get_spec(name: str) -> TableSpec:
    """Return the :class:`TableSpec` for ``name``.

    Raises:
        ValueError: ``name`` is not a known table; the message lists
            every known table to help callers fix typos.
    """
    if name not in TABLES:
        raise ValueError(f"unknown table {name!r}; known: {sorted(TABLES)}")
    return TABLES[name]
