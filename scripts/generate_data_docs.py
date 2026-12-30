"""Write the pump code list and the column catalog from the code.

    uv run python scripts/generate_data_docs.py           # rewrite both files
    uv run python scripts/generate_data_docs.py --check   # fail if they are out of date
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.alarm_registry import ALARMS, CATEGORIES  # noqa: E402
from core.event_codes import EVENT_CODES  # noqa: E402
from core.field_labels import DETAIL_FIELDS, FIELDS, Field  # noqa: E402
from core.schema import DERIVED_TABLES, TABLES  # noqa: E402

DOCS = Path(__file__).resolve().parents[1] / "docs" / "operating_docs"
_CATEGORY_TITLES = {
    "alarm": "Pump alarms", "alert": "Pump alerts", "cgm_alert": "Sensor alerts",
}


def _cell(text: object) -> str:
    return str(text or "").replace("|", "\\|").replace("\n", " ")


def _table(head: list[str], rows: list[list[object]]) -> list[str]:
    return [
        "| " + " | ".join(head) + " |",
        "| " + " | ".join("---" for _ in head) + " |",
        *("| " + " | ".join(_cell(c) for c in row) + " |" for row in rows),
        "",
    ]


def pump_codes() -> str:
    out = [
        "# Pump codes",
        "",
        "Generated from `core/alarm_registry.py` and `core/event_codes.py` by "
        "`scripts/generate_data_docs.py`. Edit those files, not this one.",
        "",
        "An id is only unique inside its category: id 2 is an occlusion as an alarm, low power "
        "as an alert and high glucose as a sensor alert. Always read `category` and `alarm_id` "
        "together, or use `alarm_name`, which is unique.",
        "",
        "`verified` means the meaning was checked against stored data. `vendor` means the name "
        "comes from tconnectsync and is untested. `inferred` means it was worked out from the "
        "data because the vendor gives no name.",
        "",
    ]
    for category in CATEGORIES:
        rows = [
            [s.id, f"`{s.name}`", s.vendor_name, s.status, s.meaning, s.param1, s.param2]
            for (c, _), s in sorted(ALARMS.items(), key=lambda kv: kv[0]) if c == category
        ]
        if rows:
            out += [f"## {_CATEGORY_TITLES[category]} (`{category}`)", ""]
            out += _table(["id", "name", "vendor name", "status", "meaning", "param1", "param2"], rows)
    out += [
        "## Malfunctions (`malfunction`)", "",
        "Log code 6. The vendor publishes no list, so they are named `malfunction_<id>`.", "",
        "## Every log code", "",
        "\"no class\" means tconnectsync cannot decode the code, so its contents were thrown away "
        "before v5. Codes with no table are kept only in the local raw archive.", "",
    ]
    out += _table(
        ["code", "what it is", "table", "notes"],
        [[e.code, e.name, f"`{e.table}`" if e.table else "", e.note]
         for e in sorted(EVENT_CODES.values(), key=lambda e: e.code)],
    )
    return "\n".join(out)


def _row(f: Field) -> list[object]:
    return [f"`{f.name}`", f.kind, f.label, f.unit, f.status, f.checked, "" if f.in_v4 else "yes", f.note]


def data_catalog() -> str:
    out = [
        "# Data catalog, pipeline v5",
        "",
        "Generated from `core/field_labels.py` by `scripts/generate_data_docs.py`. Edit that "
        "file, not this one.",
        "",
        "`status` says how far the label can be trusted: `verified` was checked against stored "
        "data or the raw pump log, `under_review` rests on the vendor's field name or on a rule "
        "waiting for approval, and `known_wrong` does not mean what its name says. "
        "In the check column, LOG is one full day of raw pump log, HISTORY is several years of "
        "stored rows, and VENDOR is tconnectsync's field list, which names a field but does not "
        "prove what it holds. "
        "\"New\" columns were dropped by v4 and stay empty until the data is fetched again.",
        "",
    ]
    for name, spec in TABLES.items():
        derived = " Rebuilt from the pump's full history after each fetch." if name in DERIVED_TABLES else ""
        out += [f"## `{name}`", "", f"One row per {', '.join(f'`{k}`' for k in spec.primary_key)}.{derived}", ""]
        out += _table(
            ["column", "type", "meaning", "unit", "status", "how it was checked", "new", "notes"],
            [_row(f) for f in FIELDS[name]],
        )
    out += ["## Inside `events.details`", "", "One JSON object per row. The keys depend on `event_type`.", ""]
    for kind, fields in DETAIL_FIELDS.items():
        out += [f"### `{kind}`", ""]
        out += _table(
            ["key", "type", "meaning", "unit", "status", "how it was checked", "new", "notes"],
            [_row(f) for f in fields],
        )
    return "\n".join(out)


FILES = {"PUMP_CODES.md": pump_codes, "DATA_CATALOG_V5.md": data_catalog}


def stale() -> list[str]:
    return [
        name for name, make in FILES.items()
        if not (DOCS / name).exists() or (DOCS / name).read_text(encoding="utf-8") != make()
    ]


def main() -> int:
    if "--check" in sys.argv[1:]:
        found = stale()
        if found:
            print(f"out of date: {', '.join(found)}. Run scripts/generate_data_docs.py", file=sys.stderr)
        return int(bool(found))
    for name, make in FILES.items():
        (DOCS / name).write_text(make(), encoding="utf-8")
        print(f"wrote docs/operating_docs/{name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
