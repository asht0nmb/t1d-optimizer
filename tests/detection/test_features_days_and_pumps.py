"""Known answers for daily features on pump-swap and clock-change days.

All data is synthetic. Pump A runs at 1.0 U/h, pump B at 1.5 U/h, with a basal
command every 10 minutes (the hold is 15 minutes, so coverage is unbroken).
"""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from detection.features import daily_features

TZ = "America/Los_Angeles"
DAY = date(2031, 1, 15)


def at(day: date, hhmm: str) -> pd.Timestamp:
    return pd.Timestamp(f"{day.isoformat()} {hhmm}", tz=TZ)


def basal_rows(pump: str, rate: float, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    times = pd.date_range(start, end, freq="10min", inclusive="left")
    return pd.DataFrame({
        "timestamp": times,
        "commanded_rate": rate,
        "rate_source": "profile",
        "pump_serial": pump,
    })


def suspension(rows) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=["suspend_timestamp", "resume_timestamp", "pump_serial"])
    df["resume_timestamp"] = pd.to_datetime(df["resume_timestamp"], utc=True).dt.tz_convert(TZ)
    return df


def test_swap_day_counts_both_pumps_basal(default_config):
    # A delivers 00:00-08:00 and is then suspended for good; B delivers
    # 08:00-24:00. Basal = 8 h x 1.0 + 16 h x 1.5 = 32 U. A's open suspension
    # ends at B's first command after it (08:10), so 10 minutes are suspended.
    basal = pd.concat([
        basal_rows("A", 1.0, at(DAY, "00:00"), at(DAY, "08:00")),
        basal_rows("B", 1.5, at(DAY, "08:00"), at(DAY, "00:00") + pd.Timedelta(days=1)),
    ], ignore_index=True)
    sus = suspension([(at(DAY, "08:00"), pd.NaT, "A")])
    # The day before and after keep the rate running across midnight.
    edge = pd.concat([
        basal_rows("A", 1.0, at(DAY, "00:00") - pd.Timedelta(hours=1), at(DAY, "00:00")),
        basal_rows("B", 1.5, at(DAY, "00:00") + pd.Timedelta(days=1),
                   at(DAY, "01:00") + pd.Timedelta(days=1)),
    ])
    f = daily_features({"basal": pd.concat([basal, edge]), "suspension": sus}, DAY, default_config)
    assert f["total_daily_insulin"] == pytest.approx(32.0, abs=0.3)
    assert f["suspension_minutes"] == pytest.approx(10.0)


def test_retired_pump_suspension_stops_when_the_new_pump_delivers(default_config):
    # A is suspended 08:00-20:00 (closed later, when it was retired) while B
    # delivers from 08:00. B's basal still counts in full: 32 U. A's
    # suspension ends at B's first command after it, 08:10.
    basal = pd.concat([
        basal_rows("A", 1.0, at(DAY, "00:00") - pd.Timedelta(hours=1), at(DAY, "08:00")),
        basal_rows("B", 1.5, at(DAY, "08:00"), at(DAY, "01:00") + pd.Timedelta(days=1)),
    ], ignore_index=True)
    sus = suspension([(at(DAY, "08:00"), at(DAY, "20:00"), "A")])
    f = daily_features({"basal": basal, "suspension": sus}, DAY, default_config)
    assert f["total_daily_insulin"] == pytest.approx(32.0, abs=0.3)
    assert f["suspension_minutes"] == pytest.approx(10.0)


def test_a_suspension_never_closed_does_not_fill_later_days(default_config):
    # Suspended at 23:00 with no resume and no later delivery: known only for
    # the 15-minute hold, so 15 minutes that day and none the next.
    sus = suspension([(at(DAY, "23:00"), pd.NaT, "A")])
    day = daily_features({"suspension": sus}, DAY, default_config)
    next_day = daily_features({"suspension": sus}, date(2031, 1, 16), default_config)
    assert day["suspension_minutes"] == pytest.approx(15.0)
    assert next_day["suspension_minutes"] == 0.0


def test_overlapping_suspensions_count_once(default_config):
    sus = suspension([
        (at(DAY, "10:00"), at(DAY, "11:00"), "A"),
        (at(DAY, "10:30"), at(DAY, "11:30"), "B"),
    ])
    assert daily_features({"suspension": sus}, DAY, default_config)["suspension_minutes"] == 90.0


@pytest.mark.parametrize(("day", "minutes"), [
    (date(2031, 3, 9), 23 * 60),   # spring forward
    (date(2031, 11, 2), 25 * 60),  # fall back
    (date(2031, 1, 15), 24 * 60),
])
def test_day_length_follows_local_midnights(default_config, day, minutes):
    # A suspension spanning the whole day covers exactly the local day.
    sus = suspension([(at(day, "00:00") - pd.Timedelta(hours=1),
                       at(day, "00:00") + pd.Timedelta(days=2), "A")])
    assert daily_features({"suspension": sus}, day, default_config)["suspension_minutes"] == minutes


def test_a_day_of_zeros_from_an_unworn_pump_is_not_complete(default_config):
    zeros = basal_rows("A", 0.0, at(DAY, "00:00") - pd.Timedelta(days=1), at(DAY, "00:00") + pd.Timedelta(days=2))
    zeros["rate_source"] = "suspended"
    assert not daily_features({"basal": zeros}, DAY, default_config)["insulin_complete"]


def test_a_bolus_on_a_day_of_zeros_shows_the_pump_was_worn(default_config):
    zeros = basal_rows("A", 0.0, at(DAY, "00:00") - pd.Timedelta(hours=1), at(DAY, "01:00") + pd.Timedelta(days=1))
    zeros["rate_source"] = "suspended"
    bolus = pd.DataFrame({"timestamp": [at(DAY, "12:00")], "insulin_units": [2.0], "pump_serial": "A", "bolus_id": [1]})
    f = daily_features({"basal": zeros, "bolus": bolus}, DAY, default_config)
    assert f["insulin_complete"] and f["total_daily_insulin"] == pytest.approx(2.0)
