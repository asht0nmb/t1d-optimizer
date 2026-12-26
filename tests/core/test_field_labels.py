import json

from core.field_labels import FIELDS, STATUSES, to_json_dict
from core.schema import DERIVED_TABLES, TABLES
from core.storage._postgres_converters import COLUMN_SPECS


def test_every_table_is_labelled_and_its_key_exists():
    assert set(FIELDS) == set(TABLES) == set(COLUMN_SPECS)
    for name, spec in TABLES.items():
        columns = [f.name for f in FIELDS[name]]
        assert len(columns) == len(set(columns))
        assert {*spec.primary_key, spec.time_column} <= set(columns)
    assert set(DERIVED_TABLES) <= set(TABLES)


def test_statuses_are_known_and_wrong_labels_say_why():
    for fields in FIELDS.values():
        for f in fields:
            assert f.status in STATUSES
            assert f.label
            if f.status == "known_wrong":
                assert f.note


def test_export_is_plain_json():
    assert json.loads(json.dumps(to_json_dict()))["schema_version"] == 5
