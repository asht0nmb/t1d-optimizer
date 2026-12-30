import json

from core.field_checks import CHECKS
from core.field_labels import DETAIL_FIELDS, FIELDS, STATUSES, to_json_dict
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


def test_verified_labels_say_how_they_were_checked():
    for fields in (*FIELDS.values(), *DETAIL_FIELDS.values()):
        for f in fields:
            if f.status == "known_wrong":
                continue
            assert f.checked, f.name
            if f.status == "verified":
                assert not f.checked.startswith("Not checked"), f.name


def test_no_check_is_left_over_from_a_removed_column():
    for table, checks in CHECKS.items():
        assert set(checks) <= {f.name for f in FIELDS[table]}
