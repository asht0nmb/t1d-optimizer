"""Known-answer tests for docs/decisions/0500-review-bundle-display-rules.md."""

from __future__ import annotations

import datetime as dt
import json
from types import SimpleNamespace

import pandas as pd
import pytest

from apps.review.bundle import _Clock, basal_steps, build_bundle, find_gaps, load_labels
from apps.review.cli import DEMO_FILE, DEMO_STAMP, export
from apps.review.synthetic import DAYS, build_tables

TZ = "America/Los_Angeles"
CONFIG = SimpleNamespace(timezone=TZ, bg_targets=SimpleNamespace(low=70, high=180, target=110))


def at(text: str) -> pd.Timestamp:
    return pd.Timestamp(text, tz=TZ)


def readings(start: str, count: int, value: int = 120, every: int = 5) -> pd.DataFrame:
    ts = [at(start) + pd.Timedelta(minutes=every * i) for i in range(count)]
    return pd.DataFrame(dict(pump_serial="SECRET-SERIAL", seqnum=range(count), timestamp=ts,
                             bg_mgdl=value, backfilled=False))


def rates(*rows: tuple[str, float]) -> pd.DataFrame:
    return pd.DataFrame([dict(pump_serial="S", timestamp=at(t), commanded_rate=r) for t, r in rows])


class TestGaps:
    def test_fifteen_minutes_is_joined_and_sixteen_is_a_gap(self):
        ts = pd.Series([at("2026-01-05 10:00"), at("2026-01-05 10:15"), at("2026-01-05 10:31")])
        gaps = find_gaps(ts, at("2026-01-05 10:00"), at("2026-01-05 10:35"))
        assert gaps == [(at("2026-01-05 10:15"), at("2026-01-05 10:31"))]

    def test_silence_at_the_edges_counts(self):
        ts = pd.Series([at("2026-01-05 11:00")])
        gaps = find_gaps(ts, at("2026-01-05 10:00"), at("2026-01-05 12:00"))
        assert [(b - a).total_seconds() / 60 for a, b in gaps] == [60, 60]


class TestComparisonReach:
    """The earlier period may start before the review does, but not before the data."""

    def bundle(self, first_day: str, count: int):
        frames = build_tables()
        frames = {k: v.iloc[0:0] for k, v in frames.items()} | {"cgm": readings(f"{first_day} 00:00", count * 288)}
        return build_bundle(frames, config=CONFIG, end_date=dt.date(2026, 1, 28), days=14, origin="synthetic")

    def test_data_before_the_review_is_used(self):
        # 28 days of readings, 14 on show: the comparison is Jan 1 to Jan 14.
        window = self.bundle("2026-01-01", 28)["windows"][-1]
        assert (window["previous"]["start"], window["previous"]["end"]) == ("2026-01-01", "2026-01-14")

    def test_one_day_short_is_not_compared(self):
        window = self.bundle("2026-01-02", 27)["windows"][-1]
        assert window["previous"] is None
        assert window["previous_reason"] == "The data does not go back far enough to compare."


class TestBasalSteps:
    HOLD = pd.Timedelta(minutes=15)

    def steps(self, *rows):
        df = rates(*rows)
        return basal_steps(df.assign(_ts=df["timestamp"]), _Clock(TZ), at("2026-01-05 00:00"),
                           at("2026-01-05 01:00"), self.HOLD)

    def test_only_changes_are_kept_and_the_midnight_rate_carries_in(self):
        got = self.steps(("2026-01-04 23:58", 1.0), ("2026-01-05 00:03", 1.0), ("2026-01-05 00:08", 2.0),
                         ("2026-01-05 00:23", 2.0), ("2026-01-05 00:38", 2.0), ("2026-01-05 00:50", 0.0))
        assert [s[:2] for s in got] == [[0.0, 1.0], [8.0, 2.0], [50.0, 0.0]]

    def test_a_silent_log_becomes_unknown_not_zero(self):
        got = self.steps(("2026-01-05 00:00", 1.0), ("2026-01-05 00:40", 1.5))
        assert [s[:2] for s in got] == [[0.0, 1.0], [15.0, None], [40.0, 1.5], [55.0, None]]


class TestBundle:
    def test_suspension_is_split_at_local_midnight(self):
        frames = dict(
            cgm=readings("2026-01-05 00:00", 576),
            suspension=pd.DataFrame([dict(suspend_timestamp=at("2026-01-05 23:30"),
                                          resume_timestamp=at("2026-01-06 00:45"), suspend_reason="user")]),
        )
        days = build_bundle(frames, config=CONFIG, days=2, origin="synthetic")["days"]
        assert [(s["from"], s["to"]) for s in days[0]["suspensions"]] == [(1410.0, 1440.0)]
        assert [(s["from"], s["to"]) for s in days[1]["suspensions"]] == [(0.0, 45.0)]

    def test_open_suspension_is_marked_and_ends_with_the_data(self):
        frames = dict(
            cgm=readings("2026-01-05 00:00", 24),
            suspension=pd.DataFrame([dict(suspend_timestamp=at("2026-01-05 01:00"),
                                          resume_timestamp=pd.NaT, suspend_reason="alarm")]),
        )
        [span] = build_bundle(frames, config=CONFIG, days=1, origin="synthetic")["days"][0]["suspensions"]
        assert (span["from"], span["to"], span["open"]) == (60.0, 120.0, True)

    def day(self, date="2026-01-05", count=288, **tables):
        tables.setdefault("cgm", readings(f"{date} 00:00", count))
        return build_bundle(tables, config=CONFIG, days=1, origin="synthetic")["days"][0]

    @staticmethod
    def suspension(start, end=None, **more):
        resume = pd.NaT if end is None else at(end)
        return pd.DataFrame([dict(suspend_timestamp=at(start), resume_timestamp=resume, **more)])

    def test_open_suspension_ends_when_insulin_flows_again(self):
        basal = rates(("2026-01-05 01:00", 0.0), ("2026-01-05 01:40", 0.8))
        day = self.day(basal=basal, suspension=self.suspension("2026-01-05 01:00", pump_serial="S"))
        assert [(s["from"], s["to"], s["open"]) for s in day["suspensions"]] == [(60.0, 100.0, True)]

    def test_open_suspension_on_a_retired_pump_does_not_reach_this_one(self):
        basal = rates(("2026-01-05 01:00", 1.0))
        day = self.day(basal=basal, suspension=self.suspension("2025-12-20 09:00", pump_serial="OLD"))
        assert day["suspensions"] == []

    def test_time_after_the_last_reading_is_not_shown_as_recorded(self):
        day = self.day(count=14 * 12, basal=rates(*[(f"2026-01-05 {h:02d}:{m:02d}", 1.0) for h in range(14) for m in range(0, 60, 10)]))
        assert [(g["from"], g["to"], g["cause"]) for g in day["gaps"]] == [(840.0, 1440.0, "after_data")]
        assert day["basal"][-1][:2] == [845.0, None]

    @pytest.mark.parametrize("fields,purpose", [
        (dict(bolus_category="unknown"), "unknown"),
        (dict(bolus_category=None, bolus_source="auto"), "automatic"),
        (dict(bolus_category="override_up"), "unknown"),
        (dict(bolus_category="override_up", correction_insulin=0.8), "correction"),
        (dict(bolus_category="user_correction_only"), "correction"),
        (dict(carbs_g=float("nan"), bolus_category="auto_correction"), "automatic"),
        (dict(carbs_g=pd.NA, is_auto=True), "automatic"),
    ])
    def test_purpose_is_never_guessed(self, fields, purpose):
        stamp = at("2026-01-05 00:30")
        key = dict(pump_serial="S", bolus_id=1, timestamp=stamp)
        day = self.day(bolus=pd.DataFrame([key | dict(insulin_units=1.0)]),
                       requests=pd.DataFrame([dict(carbs_g=0) | key | fields]))
        assert [b["purpose"] for b in day["boluses"]] == [purpose]

    def test_rows_with_missing_keys_or_amounts_do_not_stop_the_export(self):
        stamp = at("2026-01-05 00:30")
        bolus = pd.DataFrame([dict(pump_serial="S", bolus_id=float("nan"), timestamp=stamp, insulin_units=1.0),
                              dict(pump_serial="S", bolus_id=2, timestamp=stamp, insulin_units=float("nan"))])
        requests = pd.DataFrame([dict(pump_serial="S", bolus_id=float("nan"), timestamp=stamp, carbs_g=10)])
        day = self.day(bolus=bolus, requests=requests)
        assert [(b["units"], b["purpose"]) for b in day["boluses"]] == [(1.0, "unknown")]

    def test_a_day_without_pump_records_is_unknown_not_zero(self):
        day = self.day()
        assert set(day["insulin"].values()) == {None}
        assert day["carbs"] is None

    @pytest.mark.parametrize("tables,cause", [
        ({}, "unexplained"),
        (dict(suspension=dict(reason="user")), "unexplained"),
        (dict(suspension=dict(suspend_reason="alarm", cause_name="battery_shutdown_alarm")), "pump_off"),
        (dict(alarms="CgmOutOfRange"), "no_signal"),
        (dict(events="stopped"), "sensor_change"),
    ])
    def test_gap_cause_needs_a_record(self, tables, cause):
        cgm = pd.concat([readings("2026-01-05 00:00", 12), readings("2026-01-05 02:00", 12)], ignore_index=True)
        frames = {}
        if "suspension" in tables:
            frames["suspension"] = self.suspension("2026-01-05 00:50", "2026-01-05 02:10", **tables["suspension"])
        if "alarms" in tables:
            frames["alarms"] = pd.DataFrame([dict(timestamp=at("2026-01-05 01:20"), action="activated",
                                                  category="cgm_alert", alarm_name=tables["alarms"])])
        if "events" in tables:
            frames["events"] = pd.DataFrame([dict(timestamp=at("2026-01-05 01:00"), event_type="cgm_session",
                                                  event_subtype=tables["events"])])
        assert self.day(cgm=cgm, **frames)["gaps"][0]["cause"] == cause

    def test_intervals_are_not_measured_across_a_clock_change(self):
        # 01:45 PDT to 01:15 PST is 30 minutes, though the clock reads earlier.
        start = pd.Timestamp("2026-11-01 08:45", tz="UTC")
        fall = self.day("2026-11-01", 300, suspension=pd.DataFrame([dict(
            suspend_timestamp=start, resume_timestamp=start + pd.Timedelta(minutes=30))]))
        assert [(s["from"], s["to"]) for s in fall["suspensions"]] == [(105.0, 120.0), (60.0, 75.0)]
        # 01:30 to 03:30 is one hour in spring.
        spring = self.day("2026-03-08", 276, suspension=self.suspension("2026-03-08 01:30", "2026-03-08 03:30"))
        assert [(s["from"], s["to"]) for s in spring["suspensions"]] == [(90.0, 120.0), (180.0, 210.0)]

    def test_comparison_is_withheld_when_this_period_is_mostly_empty(self):
        cgm = pd.concat([readings("2026-01-01 00:00", 7 * 288), readings("2026-01-14 20:00", 40)], ignore_index=True)
        w = build_bundle(dict(cgm=cgm), config=CONFIG, days=14, origin="synthetic")["windows"][0]
        assert w["previous"] is None
        assert "less than 70%" in w["previous_reason"]

    def test_zero_is_not_a_glucose_value(self):
        cgm = readings("2026-01-05 00:00", 12)
        cgm.loc[3, "bg_mgdl"] = 0
        day = build_bundle(dict(cgm=cgm), config=CONFIG, days=1, origin="synthetic")["days"][0]
        assert day["n"] == 11
        assert (day["low"], day["mean"]) == (120, 120)

    def test_overridden_meal_stays_a_meal(self):
        stamp = at("2026-01-05 00:30")
        frames = dict(
            cgm=readings("2026-01-05 00:00", 12),
            bolus=pd.DataFrame([dict(pump_serial="S", bolus_id=1, timestamp=stamp, insulin_units=5.0)]),
            requests=pd.DataFrame([dict(pump_serial="S", bolus_id=1, timestamp=stamp, carbs_g=40,
                                        bolus_category="override_up", override_delta=0.6)]),
        )
        [bolus] = build_bundle(frames, config=CONFIG, days=1, origin="synthetic")["days"][0]["boluses"]
        assert (bolus["purpose"], bolus["override"]) == ("meal", 0.6)

    def test_bolus_without_a_request_is_unknown(self):
        frames = dict(
            cgm=readings("2026-01-05 00:00", 12),
            bolus=pd.DataFrame([dict(pump_serial="S", bolus_id=9, timestamp=at("2026-01-05 00:30"), insulin_units=1.0)]),
        )
        day = build_bundle(frames, config=CONFIG, days=1, origin="synthetic")["days"][0]
        assert day["boluses"][0]["purpose"] == "unknown"
        assert day["insulin"]["unknown"] == 1.0

    def test_no_identifier_reaches_the_file(self):
        tables = {k: v.assign(pump_serial="SECRET-SERIAL") for k, v in build_tables().items()}
        text = json.dumps(build_bundle(tables, config=CONFIG, origin="personal"))
        # The column list names these fields. Nothing may carry a value for one.
        for word in ("SECRET-SERIAL", '"pump_serial":', '"seqnum":', '"bolus_id":'):
            assert word not in text

    def test_withheld_metric_says_why(self):
        bundle = build_bundle(dict(cgm=readings("2026-01-05 00:00", 288)), config=CONFIG, days=1, origin="synthetic")
        gmi = next(m for m in bundle["windows"][0]["metrics"] if m["id"] == "gmi")
        assert gmi["value"] is None
        assert "14 days" in gmi["reason"]

    def test_day_without_a_basal_record_is_unknown_not_zero(self):
        day = build_bundle(dict(cgm=readings("2026-01-05 00:00", 288)), config=CONFIG, days=1, origin="synthetic")["days"][0]
        assert day["insulin"]["basal"] is None

    @pytest.mark.parametrize("day,minutes", [("2026-03-08", 23 * 60), ("2026-11-01", 25 * 60)])
    def test_clock_change_days_have_full_coverage(self, day, minutes):
        cgm = readings(f"{day} 00:00", minutes // 5)
        got = build_bundle(dict(cgm=cgm), config=CONFIG, days=1, origin="synthetic")["days"][0]
        assert got["coverage_pct"] == 100
        assert got["gaps"] == []

    def test_empty_input_and_bad_origin_are_refused(self):
        with pytest.raises(ValueError, match="no CGM readings"):
            build_bundle(dict(cgm=pd.DataFrame()), config=CONFIG, origin="synthetic")
        with pytest.raises(ValueError, match="origin"):
            build_bundle(dict(cgm=readings("2026-01-05 00:00", 3)), config=CONFIG, origin="real")


def test_synthetic_data_is_repeatable_and_complete():
    a, b = build_tables(), build_tables()
    for name in a:
        pd.testing.assert_frame_equal(a[name], b[name])
    assert a["cgm"]["bg_mgdl"].between(40, 400).all()
    assert set(a["cgm"]["pump_serial"]) == {"SYNTHETIC"}
    assert not a["bolus"].duplicated(["pump_serial", "bolus_id"]).any()


def test_committed_demo_matches_the_code():
    """If this fails, run: uv run python main.py review --write-demo"""
    fresh = export(build_tables(), origin="synthetic", end_date=None, days=DAYS, generated_at=DEMO_STAMP)
    stored = json.loads(DEMO_FILE.read_text())
    assert stored["origin"] == "synthetic"
    assert stored == json.loads(json.dumps(fresh))


def test_label_list_is_well_formed():
    labels = load_labels()
    assert len({x["id"] for x in labels}) == len(labels)
    assert {x["status"] for x in labels} <= {"wrong", "missing", "unchecked", "fixed"}
    assert DEMO_STAMP.tzinfo is dt.timezone.utc
