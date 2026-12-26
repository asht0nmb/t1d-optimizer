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
        text = json.dumps(build_bundle(dict(cgm=readings("2026-01-05 00:00", 12)), config=CONFIG, days=1, origin="personal"))
        assert "SECRET-SERIAL" not in text
        assert "serial" not in text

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
