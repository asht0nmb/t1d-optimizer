"""Upgrading old files relabels them, and leaves the originals alone."""

from __future__ import annotations

import json

import pandas as pd
import pytest

from ingestion.derive import derive_cgm_gaps
from ingestion.upgrade import upgrade_files

T0 = pd.Timestamp("2026-01-10 08:00", tz="America/Los_Angeles")
CONFIG = {"site_change_detection": {"forced_window_minutes": 120}}


def _at(*minutes):
    return [T0 + pd.Timedelta(minutes=m) for m in minutes]


@pytest.fixture
def old_files(tmp_path):
    folder = tmp_path / "old"
    folder.mkdir()
    tables = {
        "cgm": {
            "timestamp": _at(0, 5, 45, 50), "bg_mgdl": [100, 105, 130, 135],
            "backfilled": False, "sensor_timestamp": pd.NaT, "seqnum": [1, 2, 20, 21],
        },
        "alarms": {
            # Alarm 23 says delivery stopped; its parameter names alarm 2.
            "timestamp": _at(10), "category": "alarm", "action": "activated",
            "alarm_id": 23, "alarm_name": "ResumePumpAlarm", "param1": 2.0,
            "param2": 0.0, "seqnum": 5,
        },
        "suspension": {
            "suspend_timestamp": _at(10), "resume_timestamp": _at(40),
            "duration_minutes": 30.0, "suspend_reason": "alarm",
            "insulin_at_suspend": 88, "pairing_suspect": False,
            "alarm_id": 23, "alarm_name": "ResumePumpAlarm",
        },
        "events": {
            "timestamp": _at(30, 32, 35), "event_type": "site_change",
            "event_subtype": ["cartridge", "tubing", "cannula"], "previous_mode": None,
            "details": json.dumps({"insulin_volume": 200}), "seqnum": [10, 11, 12],
        },
    }
    for name, cols in tables.items():
        pd.DataFrame(cols).assign(pump_serial="P1").to_parquet(folder / f"{name}.parquet")
    return folder


def test_upgrade(old_files, tmp_path):
    before = {p.name: p.read_bytes() for p in old_files.iterdir()}
    upgrade_files(old_files, tmp_path / "new", CONFIG)
    assert {p.name: p.read_bytes() for p in old_files.iterdir()} == before

    def read(name):
        return pd.read_parquet(tmp_path / "new" / f"{name}.parquet")

    stop = read("suspension").iloc[0]
    assert (stop["cause_id"], stop["cause_name"]) == (2, "occlusion_alarm")
    assert stop["cartridge_units_at_suspend"] == 88
    gap = read("cgm_gaps").iloc[0]
    assert (gap["kind"], gap["duration_minutes"], gap["missing_readings"]) == ("missing", 40, 7)
    site = read("site_changes")
    assert site["kind"].tolist() == ["full"]


def test_upgrade_will_not_write_over_files(old_files, tmp_path):
    upgrade_files(old_files, tmp_path / "new", CONFIG)
    with pytest.raises(FileExistsError):
        upgrade_files(old_files, tmp_path / "new", CONFIG)


def test_a_stopped_upgrade_leaves_no_folder_to_read(old_files, tmp_path, monkeypatch):
    def stop(self, version):
        raise KeyboardInterrupt

    with monkeypatch.context() as m:
        m.setattr("core.storage.parquet.ParquetStorage.set_pipeline_version", stop)
        (old_files / ".pipeline_version.json").write_text('{"version": 3}')
        with pytest.raises(KeyboardInterrupt):
            upgrade_files(old_files, tmp_path / "new", CONFIG)
    assert not (tmp_path / "new").exists()
    upgrade_files(old_files, tmp_path / "new", CONFIG)
    assert (tmp_path / "new" / "cgm.parquet").exists()


def test_a_long_gap_without_basal_is_a_pump_not_in_use():
    cgm = pd.DataFrame({
        "timestamp": _at(0, 5, 5 + 2 * 1440), "bg_mgdl": 100, "backfilled": False,
        "seqnum": [1, 2, 3], "pump_serial": "P1",
    })
    running = pd.DataFrame({"timestamp": _at(*range(0, 2 * 1440, 5)), "pump_serial": "P1"})
    idle = running.iloc[:3]
    assert derive_cgm_gaps(cgm, None, None, {}, basal=idle)["cause"].tolist() == ["pump_not_in_use"]
    assert derive_cgm_gaps(cgm, None, None, {}, basal=running)["cause"].tolist() == ["unknown"]
