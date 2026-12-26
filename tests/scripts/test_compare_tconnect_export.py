"""Synthetic t:connect export against synthetic stored tables."""

import pandas as pd
import pytest

from scripts.compare_tconnect_export import compare_bolus, compare_cgm, parse_export

EXPORT = """\ufeffReport header
Name,Someone

DeviceType,SerialNumber,Description,EventDateTime,Readings (mg/dL)
Pump,1,EGV,2026-04-13T00:03:00,120
Pump,1,EGV,2026-04-13T00:08:00,130
Pump,1,EGV,2026-04-13T00:13:00,140
Pump,1,EGV,2026-04-13T00:18:00,150

DeviceType,SerialNumber,Description,EventDateTime,BG (mg/dL),Note

Type,BolusType,BolusDeliveryMethod,SerialNumber,CompletionDateTime,InsulinDelivered,CompletionStatusDesc,CarbSize
Bolus,Food,Standard,1,2026-04-13T08:00:00,11.8,Completed,50
Bolus,Auto,Auto,1,2026-04-13T10:00:00,1.25,Completed,0
Bolus,Food,Standard,1,2026-04-13T12:00:00,3.00,Completed,20
"""
TZ = "America/Los_Angeles"


def local(*clock):
    return [pd.Timestamp(f"2026-04-13 {c}", tz=TZ).tz_convert("UTC") for c in clock]


@pytest.fixture
def export(tmp_path):
    p = tmp_path / "x.csv"
    p.write_text(EXPORT, encoding="utf-8")
    return parse_export(p)


def test_parse_keeps_only_times_and_values(export):
    cgm, bolus = export
    assert list(cgm.columns) == ["t", "bg"] and len(cgm) == 4
    assert list(bolus.columns) == ["t", "units", "carbs", "auto"] and len(bolus) == 3
    assert bolus["auto"].tolist() == [False, True, False]


def test_cgm_counts(export):
    stored = pd.DataFrame(
        {"timestamp": local("00:03:10", "00:08:10", "00:13:10", "00:40"), "bg_mgdl": [120, 132, 160, 99]}
    )
    r = compare_cgm(export[0], stored, tz=TZ)
    # 00:18 is missing; the stored 00:40 reading is outside the export's span
    assert r == {
        "official": 4, "stored": 3, "official_matched": 3, "stored_unmatched": 0,
        "equal": 1, "within_5": 2,
    }


def test_bolus_matches_rounded_units_and_completion_delay(export):
    bolus = pd.DataFrame(
        {
            # 11.90 is exported as 11.8; pump completes minutes after the listed time
            "timestamp": local("08:04", "10:01", "11:00", "12:01"),
            "insulin_units": [11.90, 1.254, 0.0, 3.0],
            "pump_serial": "P", "bolus_id": [1, 2, 3, 4],
        }
    )
    requests = pd.DataFrame(
        {
            "pump_serial": "P", "bolus_id": [1, 2, 3, 4], "carbs_g": [50, 0, 0, 25],
            "bolus_source": ["user", "auto", "user", "user"],
        }
    )
    r = compare_bolus(export[1], bolus, requests, tz=TZ)
    assert r == {
        "official": 3, "stored": 4, "matched": 3, "stored_unmatched": 1,
        "stored_unmatched_zero_units": 1, "carbs_equal": 2, "auto_label_equal": 3,
    }


def test_two_equal_boluses_are_not_matched_to_one_row(export):
    official = pd.concat([export[1].iloc[[1]]] * 2, ignore_index=True)
    bolus = pd.DataFrame(
        {"timestamp": local("10:01"), "insulin_units": [1.25], "pump_serial": "P", "bolus_id": [2]}
    )
    r = compare_bolus(official, bolus, None, tz=TZ)
    assert r["matched"] == 1
    assert "carbs_equal" not in r
