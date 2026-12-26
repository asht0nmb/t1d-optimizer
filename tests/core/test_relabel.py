"""v4 frames read under v5 names. Values never change."""

import pandas as pd

from core.field_labels import FIELDS
from core.relabel import relabel

T = pd.Timestamp("2031-01-01 08:00", tz="UTC")


def test_suspension_names_and_cause():
    v4 = pd.DataFrame({
        "suspend_timestamp": [T, T], "resume_timestamp": [T + pd.Timedelta(minutes=5), pd.NaT],
        "duration_minutes": [5.0, None], "suspend_reason": ["alarm", "user"],
        "insulin_at_suspend": [150, 90], "pairing_suspect": [False, False],
        "pump_serial": ["P1", "P1"], "alarm_id": [2.0, None], "alarm_name": ["OcclusionAlarm", None],
    })
    out = relabel("suspension", v4)
    assert out["cartridge_units_at_suspend"].tolist() == [150, 90]
    assert out["cause_name"].tolist() == ["occlusion_alarm", None]
    assert out["pairing_status"].tolist() == ["paired", "open"]
    assert "insulin_at_suspend" in v4.columns  # input untouched


def test_missing_columns_come_back_empty_and_twice_is_the_same():
    v4 = pd.DataFrame({
        "timestamp": [T], "bg_mgdl": [100], "backfilled": [False],
        "sensor_timestamp": [pd.NaT], "pump_serial": ["P1"], "seqnum": [1],
    })
    out = relabel("cgm", v4)
    assert list(out.columns) == [f.name for f in FIELDS["cgm"]]
    assert out["glucose_status"].isna().all()
    pd.testing.assert_frame_equal(relabel("cgm", out), out)


def test_v4_gaps_are_marked_as_alerts():
    v4 = pd.DataFrame({"start_ts": [T], "end_ts": [T], "duration_minutes": [0.0],
                       "pump_serial": ["P1"], "ongoing": [False]})
    assert relabel("cgm_gaps", v4)["kind"].tolist() == ["signal_loss_alert"]
