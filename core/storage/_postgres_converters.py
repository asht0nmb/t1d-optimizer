"""Pandas-row → Postgres-tuple converters, driven by ``core.field_labels``.

This module is *Postgres-implementation-only* within ``core/storage/``.
Outside callers go through :class:`core.storage.supabase.SupabaseStorage`;
``scripts/bootstrap_supabase.py`` shares the same row shape and imports it too.

``COLUMN_SPECS`` gives the column order for each INSERT and ``CONVERTERS`` a
function per table that returns values in that order. Pandas leaks ``NaN`` and
``NaT`` into object columns, so every scalar goes through a null-safe helper.
"""

from __future__ import annotations

import json
from typing import Any, Callable, Mapping

import pandas as pd

try:  # psycopg2 is a runtime dep but importing it here keeps --dry-run paths working.
    from psycopg2.extras import Json  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - exercised only when psycopg2 is genuinely missing
    Json = None  # type: ignore[assignment]

from core.field_labels import FIELDS, Field

COLUMN_SPECS: dict[str, list[str]] = {
    table: [f.name for f in fields] for table, fields in FIELDS.items()
}


# ── small null-safe scalar helpers ───────────────────────────────────────────
#
# Pandas leaks NaN/NaT into object columns once a column ever held a null,
# so the converters cannot trust dtype alone. Each helper accepts a single
# scalar (None, NaN, NaT, pd.Timestamp, str, int, float, bool) and returns
# the Postgres-friendly equivalent (None or the cast value).

def _is_null(value: Any) -> bool:
    if value is None:
        return True
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def _ts_or_none(value: Any) -> Any:
    """Return a tz-aware ``datetime`` (preserving offset) or ``None``."""
    if _is_null(value):
        return None
    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime()
    return value


def _int_or_none(value: Any) -> int | None:
    if _is_null(value):
        return None
    return int(value)


def _float_or_none(value: Any) -> float | None:
    if _is_null(value):
        return None
    return float(value)


def _bool_or_none(value: Any) -> bool | None:
    if _is_null(value):
        return None
    return bool(value)


def _str_or_none(value: Any) -> str | None:
    if _is_null(value):
        return None
    return str(value)


def _details_to_json(value: Any) -> Any:
    """events.details: JSON-encoded text → ``Json(parsed_dict)``.

    Empty / NaN / null defaults to ``Json({})`` because the column is
    NOT NULL and the parquet sometimes carries an empty payload.
    """
    if Json is None:
        # Only reachable from a real insert path; --dry-run skips converters.
        raise RuntimeError("psycopg2 is required to convert events.details")
    if _is_null(value):
        return Json({})
    text = str(value).strip()
    if not text:
        return Json({})
    return Json(json.loads(text))


# ── row converters ───────────────────────────────────────────────────────────

def _wall_or_none(value: Any) -> Any:
    """A pump wall-clock time: no zone, because the pump does not know one."""
    out = _ts_or_none(value)
    return None if out is None else out.replace(tzinfo=None)


_BY_KIND: dict[str, Callable[[Any], Any]] = {
    "text": _str_or_none,
    "int": _int_or_none,
    "float": _float_or_none,
    "bool": _bool_or_none,
    "ts": _ts_or_none,
    "wall": _wall_or_none,
    "json": _details_to_json,
}


def _converter(fields: tuple[Field, ...]) -> Callable[[Mapping[str, Any]], tuple]:
    plan = [(f.name, _BY_KIND[f.kind], f.required) for f in fields]

    def convert(row: Mapping[str, Any]) -> tuple:
        # A missing required column is a bug and raises. A missing optional one
        # is a row built before that field was captured.
        return tuple(
            fn(row[name] if required else row.get(name))
            for name, fn, required in plan
        )

    return convert


CONVERTERS: dict[str, Callable[[Mapping[str, Any]], tuple]] = {
    table: _converter(fields) for table, fields in FIELDS.items()
}
