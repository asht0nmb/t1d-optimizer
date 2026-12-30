"""The alarm registry against tconnectsync, and its parameter decoding."""

import pytest
from tconnectsync.eventparser import events as ev

from core.alarm_registry import ALARMS, DELIVERY_STOPPED_ID, decode_params, lookup

VENDOR = {
    "alarm": ev.LidAlarmActivated.AlarmidEnum,
    "alert": ev.LidAlertActivated.AlertidEnum,
    "cgm_alert": ev.LidCgmAlertActivatedDex.DalertidEnum,
}


def test_names_are_unique():
    names = [s.name for s in ALARMS.values()]
    assert len(names) == len(set(names))


@pytest.mark.parametrize("category", sorted(VENDOR))
def test_every_vendor_code_is_registered_under_its_vendor_name(category):
    for member in VENDOR[category]:
        if member.name.startswith("Default"):
            continue  # placeholder for a code the vendor library does not know
        assert lookup(category, member.value).vendor_name == member.name


def test_same_id_means_different_things_per_category():
    assert len({lookup(c, 2).name for c in ("alarm", "alert", "cgm_alert")}) == 3


def test_unknown_code_is_named_not_dropped():
    assert lookup("alarm", 9999).name == "unknown_alarm_9999"


def test_fall_rate_is_read_as_a_signed_number():
    decoded = decode_params("cgm_alert", 8, 4294967266.0, 0.0)  # -30 as unsigned 32-bit, in tenths
    assert -3.0 in decoded.values()


def test_delivery_stopped_names_its_cause():
    decoded = decode_params("alarm", DELIVERY_STOPPED_ID, 2.0, 0.0)
    assert "occlusion_alarm" in decoded.values()


def test_low_insulin_alerts_count_tenths_of_a_unit():
    assert decode_params("alert", 0, 1.0, 199.0)["cartridge_units"] == 19.9
    assert decode_params("alert", 17, 1.0, 49.0)["cartridge_units"] == 4.9
    assert decode_params("alarm", 8, 1.0, 9.0)["cartridge_units"] == 0.9
