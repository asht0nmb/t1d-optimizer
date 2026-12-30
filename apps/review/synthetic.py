"""Seeded synthetic pump and CGM data, shaped like the normalized tables.

Column names follow schema v5 (docs/operating_docs/SCHEMA_V5.md).

Nothing here comes from a real person. A small physiological model runs in
five-minute steps: insulin and carbohydrate act over time, an automatic
controller adjusts basal and gives corrections, and the glucose trace is what
results. Bolus, basal, suspension and glucose rows therefore agree with each
other the way real exports do.

Patterns and faults are planted on purpose so the dashboard, the metrics and
the AI layer have something known to find. ``PLANTED`` lists them.

This is a drawing and testing aid. It is not a validated simulator, and no
physiological conclusion should be drawn from it.
"""

from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

START = dt.date(2026, 1, 5)  # a Monday
DAYS = 28
TZ = "America/Los_Angeles"
SERIAL = "SYNTHETIC"
STEP = 5

ISF = 45.0  # mg/dL per unit
CARB_RATIO = 9.0  # grams per unit
TARGET = 110

# Day numbers count from 0 at START. Sizes are what went into the model, so a
# finding can be compared with them. They are not what the metrics will read.
PLANTED: dict[str, str] = {
    "dawn": "Every day from 04:30 to 09:00 the body uses up to 1.0 units an hour more than its usual 0.86, "
            "peaking at 06:45. The programmed basal rises by only 0.15 at 04:00.",
    "late_dinner": "On days 4, 11, 18 and 25 (Fridays) dinner is near 21:20 instead of 18:35, about 88 g instead of "
                   "60 g, absorbed over 330 minutes instead of 180.",
    "missed_lunch": "Lunch on days 8 and 22, about 55 g, has no bolus and no carbs entered. One snack in four is "
                    "also not entered.",
    "weekend": "On Saturday and Sunday breakfast is 2 hours later and 58 g instead of 40 g, lunch 1.2 hours later "
               "and 68 g instead of 55 g, dinner 0.5 hours later and 70 g instead of 60 g.",
    "failing_site": "From day 15 14:00 to day 16 09:20 insulin has 22% of its normal effect. Three occlusion alarms, "
                    "then a site change.",
    "battery": "On day 12 the pump is off from 02:10 to 05:35: no insulin, and no readings until 05:45.",
    "sensor_change": "Sensor changes on day 9 at 16:00 and day 19 at 11:30, each with 35 minutes without readings.",
    "signal_loss": "Six signal losses, on days 1, 5, 13, 20, 23 and 26, of 25 to 330 minutes. Those on days 1, 13 "
                   "and 26 were backfilled.",
    "carb_counting": "Carbs are entered at 97% of the true amount on average, with an 11% spread.",
}

LATE_DINNER_DAYS = (4, 11, 18, 25)
MISSED_LUNCH_DAYS = (8, 22)
SITE_FAIL = (15 * 1440 + 14 * 60, 16 * 1440 + 9 * 60 + 20)
PUMP_OFF = (12 * 1440 + 2 * 60 + 10, 12 * 1440 + 5 * 60 + 35)
SENSOR_CHANGES = ((9 * 1440 + 16 * 60, 35), (19 * 1440 + 11 * 60 + 30, 35))
# (day, start minute, length, backfilled when the signal returns)
SIGNAL_LOSSES = (
    (1, 13 * 60 + 20, 40, True),
    (5, 23 * 60, 95, False),
    (13, 17 * 60 + 5, 55, True),
    (20, 1 * 60 + 15, 330, False),
    (23, 9 * 60 + 40, 45, False),
    (26, 15 * 60, 25, True),
)
USER_SUSPENDS = ((3, 17 * 60 + 30, 42), (17, 8 * 60 + 5, 28), (24, 17 * 60 + 40, 55))


def _insulin_curve() -> np.ndarray:
    """Share of a dose acting in each step: five hours, peak near 75 minutes."""
    t = np.arange(0, 300, STEP) + STEP / 2
    y = t * np.exp(-t / 75.0) * (1 - t / 300.0)
    return y / y.sum()


def _carb_curve(minutes: int) -> np.ndarray:
    t = np.arange(0, minutes, STEP) + STEP / 2
    peak = minutes * 0.3
    y = np.where(t < peak, t / peak, (minutes - t) / (minutes - peak))
    return y / y.sum()


def profile_rate(minute_of_day: int) -> float:
    """Programmed basal, units per hour."""
    if minute_of_day < 4 * 60:
        return 0.80
    if minute_of_day < 11 * 60:
        return 0.95
    if minute_of_day < 22 * 60:
        return 0.90
    return 0.80


def _need(minute_of_day: float) -> float:
    base = 0.86
    if 4.5 * 60 <= minute_of_day <= 9 * 60:
        x = (minute_of_day - 4.5 * 60) / (4.5 * 60)
        base += 1.0 * np.sin(np.pi * x)
    return float(base)


def _meals(rng: np.random.Generator) -> list[dict]:
    out: list[dict] = []
    for d in range(DAYS):
        weekend = (START + dt.timedelta(days=d)).weekday() >= 5
        late = d in LATE_DINNER_DAYS

        def add(name: str, minute: float, carbs: float, absorb: int, bolus: bool = True) -> None:
            true = max(8.0, rng.normal(carbs, carbs * 0.16))
            counted = max(5, int(round(true * rng.normal(0.97, 0.11) / 5.0) * 5))
            out.append(
                dict(
                    name=name,
                    at=int(d * 1440 + minute),
                    carbs=true,
                    counted=counted,
                    absorb=absorb,
                    bolus_at=int(d * 1440 + minute + rng.integers(-6, 14)) if bolus else None,
                )
            )

        add("breakfast", (9.6 if weekend else 7.6) * 60 + rng.normal(0, 14), 58 if weekend else 40, 130)
        if rng.random() > 0.08:
            add(
                "lunch",
                (13.6 if weekend else 12.4) * 60 + rng.normal(0, 18),
                68 if weekend else 55,
                150,
                bolus=d not in MISSED_LUNCH_DAYS,
            )
        if rng.random() < 0.45:
            add("snack", 16 * 60 + rng.normal(0, 25), 20, 90, bolus=rng.random() > 0.25)
        if late:
            add("dinner", 21.3 * 60 + rng.normal(0, 8), 88, 330)
        else:
            add("dinner", (19.1 if weekend else 18.6) * 60 + rng.normal(0, 18), 70 if weekend else 60, 180)
    return out


def _in(m: float, span: tuple[int, int]) -> bool:
    return span[0] <= m < span[1]


def build_tables(seed: int = 7) -> dict[str, pd.DataFrame]:
    """Return every normalized table as a DataFrame with UTC timestamps."""
    rng = np.random.default_rng(seed)
    tz = ZoneInfo(TZ)
    origin = dt.datetime.combine(START, dt.time(), tzinfo=tz).astimezone(dt.timezone.utc)

    def ts(minute: float, second: int = 0) -> pd.Timestamp:
        return pd.Timestamp(origin + dt.timedelta(minutes=float(minute), seconds=second))

    n = DAYS * 1440 // STEP
    curve = _insulin_curve()
    reach = len(curve) + 1
    action = np.zeros(n + reach + 90)
    remaining = np.zeros(n + reach + 90)
    tail = 1 - np.cumsum(curve)
    appear = np.zeros(n + 90)

    meals = _meals(rng)
    bolus_due: dict[int, list[dict]] = {}
    for meal in meals:
        i = meal["at"] // STEP
        shape = _carb_curve(meal["absorb"]) * meal["carbs"]
        end = min(len(appear), i + len(shape))
        appear[i:end] += shape[: end - i]
        if meal["bolus_at"] is not None:
            bolus_due.setdefault(meal["bolus_at"] // STEP, []).append(meal)

    suspends = [(d * 1440 + m, d * 1440 + m + length) for d, m, length in USER_SUSPENDS]

    bg = np.zeros(n)
    level = 128.0
    drift = 0.0
    bolus_rows: list[dict] = []
    request_rows: list[dict] = []
    basal_rows: list[dict] = []
    bolus_id = 1000
    last_auto = -999

    def dose(i: int, units: float) -> None:
        m = i * STEP
        effect = 1.0
        if _in(m, SITE_FAIL):
            effect = 0.22
        action[i : i + len(curve)] += curve * units * effect
        remaining[i : i + len(tail)] += tail * units

    def record(i: int, *, source: str, category: str, carbs: int, food: float,
               corr: float, total: float, override: float | None, sensed: float, iob: float) -> None:
        nonlocal bolus_id
        bolus_id += 1
        at = ts(i * STEP, int(rng.integers(0, 50)))
        request_rows.append(
            dict(pump_serial=SERIAL, bolus_id=bolus_id, timestamp=at, carbs_g=carbs,
                 bg_mgdl=int(round(sensed)), iob=round(iob, 2), bolus_source=source,
                 food_insulin=round(food, 2), correction_insulin=round(corr, 2),
                 total_requested=round(total, 2), bolus_category=category,
                 override_delta=None if override is None else round(override, 2),
                 carb_ratio_g_per_u=CARB_RATIO, isf_mgdl_per_u=ISF, target_bg_mgdl=TARGET,
                 is_auto=source == "auto", has_meal=carbs > 0, has_correction=corr > 0,
                 is_override=override is not None,
                 override_direction=None if override is None else ("up" if override > 0 else "down"))
        )
        bolus_rows.append(
            dict(pump_serial=SERIAL, bolus_id=bolus_id,
                 timestamp=at + pd.Timedelta(seconds=int(20 + total * 12)),
                 insulin_units=round(total, 2))
        )
        dose(i, total)

    for i in range(n):
        m = i * STEP
        mod = m % 1440
        off = _in(m, PUMP_OFF)
        suspended = off or any(_in(m, s) for s in suspends)

        drift = 0.93 * drift + rng.normal(0, 0.55)
        level += (
            ISF * _need(mod) * STEP / 60.0
            - ISF * action[i]
            + (ISF / CARB_RATIO) * appear[i]
            + drift
            - 0.0035 * (level - 120)
        )
        # The body defends hard against falling very low.
        if level < 72:
            level += (72 - level) * 0.16
        level = float(np.clip(level, 41, 395))
        bg[i] = level

        slope = (bg[i] - bg[i - 3]) / 3 if i >= 3 else 0.0
        ahead = level + slope * 6
        iob = float(max(0.0, remaining[i]))
        base = profile_rate(mod)

        if suspended:
            rate, source = 0.0, "suspended"
        elif ahead < 78:
            rate, source = 0.0, "algorithm"
        elif ahead < 112:
            rate, source = base * max(0.15, (ahead - 70) / 42.0), "algorithm"
        elif ahead > 160:
            rate, source = base * min(2.2, 1 + (ahead - 160) / 60.0), "algorithm"
        else:
            rate, source = base, "profile"
        rate = round(rate, 2)
        # The pump logs its rate every five minutes, and nothing while it is off.
        if not off:
            basal_rows.append(
                dict(pump_serial=SERIAL, timestamp=ts(m, 3), commanded_rate=rate,
                     rate_source=source, profile_basal_rate=base)
            )
        dose(i, rate * STEP / 60.0)

        if not suspended:
            for meal in bolus_due.get(i, []):
                food = meal["counted"] / CARB_RATIO
                raw = (level - TARGET) / ISF
                corr = max(0.0, raw - iob * 0.5) if level > 140 else min(0.0, raw) if level < 80 else 0.0
                total = max(0.5, food + corr)
                category, source, override = "user_meal", "user", None
                if corr > 0:
                    category = "user_meal_and_correction"
                roll = rng.random()
                if roll < 0.09:
                    override, category, source = round(total * 0.18, 2), "override_up", "override"
                elif roll < 0.18:
                    override, category, source = -round(total * 0.2, 2), "override_down", "override"
                record(i, source=source, category=category, carbs=meal["counted"], food=food,
                       corr=corr, total=total + (override or 0.0), override=override,
                       sensed=level, iob=iob)
            if ahead > 185 and m - last_auto >= 60 and slope > -1.5:
                units = 0.6 * max(0.0, (ahead - TARGET) / ISF - iob * 0.75)
                if units >= 0.3:
                    record(i, source="auto", category="auto_correction", carbs=0, food=0.0,
                           corr=units, total=units, override=None, sensed=level, iob=iob)
                    last_auto = m

    # -- glucose readings ----------------------------------------------------
    lost: list[tuple[int, int, bool]] = [(PUMP_OFF[0], PUMP_OFF[1] + 10, False)]
    lost += [(at, at + length, False) for at, length in SENSOR_CHANGES]
    lost += [(d * 1440 + m, d * 1440 + m + length, back) for d, m, length, back in SIGNAL_LOSSES]
    noise = 0.0
    cgm_rows: list[dict] = []
    for i in range(n):
        m = i * STEP
        noise = 0.75 * noise + rng.normal(0, 1.7)
        span = next((s for s in lost if s[0] <= m < s[1]), None)
        if span and not span[2]:
            continue
        cgm_rows.append(
            dict(pump_serial=SERIAL, seqnum=100_000 + i, timestamp=ts(m, 41),
                 bg_mgdl=int(np.clip(round(bg[i] + noise), 40, 400)),
                 backfilled=bool(span), received_timestamp=ts(span[1], 12) if span else pd.NaT)
        )

    # -- suspensions, alarms, events -----------------------------------------
    suspension_rows = [
        dict(pump_serial=SERIAL, suspend_timestamp=ts(a), resume_timestamp=ts(b),
             duration_minutes=float(b - a), suspend_reason="user",
             cartridge_units_at_suspend=int(rng.integers(60, 190)), pairing_suspect=False,
             cause_category=None, cause_id=None, cause_name=None)
        for a, b in suspends
    ]
    suspension_rows.append(
        dict(pump_serial=SERIAL, suspend_timestamp=ts(PUMP_OFF[0]), resume_timestamp=ts(PUMP_OFF[1]),
             duration_minutes=float(PUMP_OFF[1] - PUMP_OFF[0]), suspend_reason="alarm",
             cartridge_units_at_suspend=96, pairing_suspect=False, cause_category="alarm", cause_id=12, cause_name="battery_shutdown")
    )

    seq = 500_000
    alarm_rows: list[dict] = []
    event_rows: list[dict] = []

    def alarm(m: float, category: str, action_: str, code: int, name: str) -> None:
        nonlocal seq
        seq += 1
        alarm_rows.append(
            dict(pump_serial=SERIAL, seqnum=seq, timestamp=ts(m), category=category,
                 action=action_, alarm_id=code, alarm_name=name, param1=None, param2=None)
        )

    def event(m: float, kind: str, subtype: str, forced: bool | None = None) -> None:
        nonlocal seq
        seq += 1
        event_rows.append(
            dict(pump_serial=SERIAL, seqnum=seq, timestamp=ts(m), event_type=kind,
                 event_subtype=subtype, previous_state=None, details="{}", forced_by_alarm=forced)
        )

    alarm(PUMP_OFF[0] - 34, "alert", "activated", 0, "low_power")
    alarm(PUMP_OFF[0], "alarm", "activated", 12, "battery_shutdown")
    occlusions = (SITE_FAIL[0] + 190, SITE_FAIL[0] + 265, SITE_FAIL[1] - 75)
    for m in occlusions:
        alarm(m, "alarm", "activated", 2, "occlusion")
        alarm(m + 4, "alarm", "cleared", 2, "occlusion")
    for d, m, length, _ in SIGNAL_LOSSES:
        alarm(d * 1440 + m + 20, "cgm_alert", "activated", 14, "cgm_out_of_range")
        alarm(d * 1440 + m + length, "cgm_alert", "cleared", 14, "cgm_out_of_range")

    high = False
    low = False
    for i in range(n):
        m = i * STEP
        if any(s[0] <= m < s[1] for s in lost):
            continue
        if not high and bg[i] > 250:
            alarm(m, "cgm_alert", "activated", 2, "cgm_high")
            high = True
        elif high and bg[i] < 220:
            high = False
        if not low and bg[i] < 70:
            alarm(m, "cgm_alert", "activated", 3, "cgm_low")
            low = True
        elif low and bg[i] > 80:
            low = False

    sites = [d * 1440 + 18 * 60 + int(rng.integers(-60, 60)) for d in (1, 4, 7, 10, 13, 19, 22, 25)]
    # In time order, because log positions are handed out in this order.
    for m in sorted([*sites, SITE_FAIL[1]]):
        event(m, "site_change", "cannula", False)
    for at, length in SENSOR_CHANGES:
        event(at, "cgm_session", "stop")
        event(at + length, "cgm_session", "start")
    for d in range(DAYS):
        event(d * 1440 + 23 * 60, "mode_change", "sleep")
        event(d * 1440 + 6 * 60 + 45, "mode_change", "normal")

    issues = [
        dict(pump_serial=SERIAL, first_occlusion_ts=ts(occlusions[0]), last_occlusion_ts=ts(occlusions[-1]),
             occlusion_count=len(occlusions), resolved_by_site_change_ts=ts(SITE_FAIL[1]),
             resolution_delay_minutes=float(SITE_FAIL[1] - occlusions[-1]))
    ]
    gaps = [
        dict(pump_serial=SERIAL, start_ts=ts(d * 1440 + m + 20), end_ts=ts(d * 1440 + m + length),
             duration_minutes=float(length - 20), ongoing=False)
        for d, m, length, _ in SIGNAL_LOSSES
    ]

    tables = {
        "cgm": pd.DataFrame(cgm_rows),
        "bolus": pd.DataFrame(bolus_rows),
        "requests": pd.DataFrame(request_rows),
        "basal": pd.DataFrame(basal_rows),
        "suspension": pd.DataFrame(suspension_rows).sort_values("suspend_timestamp"),
        "events": pd.DataFrame(event_rows).sort_values("timestamp"),
        "alarms": pd.DataFrame(alarm_rows).sort_values("timestamp"),
        "site_issues": pd.DataFrame(issues),
        "cgm_gaps": pd.DataFrame(gaps),
    }
    return {name: frame.reset_index(drop=True) for name, frame in tables.items()}
