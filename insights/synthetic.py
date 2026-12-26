"""Made-up patients with a known pattern planted, for evaluation only.

The curves are drawn, not simulated: nothing here models how insulin or food
works, so results show whether the code finds a pattern of a given size and
say nothing about physiology. The generator shares no code with the checks it
is used to test.
"""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd

TZ = "America/Los_Angeles"
SERIAL = "SYNTHETIC"

# Scenario name -> (finding it should produce, planted sizes from small to large)
PLANTED: dict[str, tuple[str, tuple[float, ...]]] = {
    "evening_highs": ("block_high.evening", (30, 45, 60)),      # mg/dL added all evening
    "overnight_lows": ("block_low.overnight", (0.15, 0.3, 0.5)),  # share of nights
    "fasting_rise": ("fasting_rise", (15, 25, 40)),             # mg/dL
    "meal_spacing": ("meal_spacing", (30, 60, 90)),             # extra minutes to recover
    "breakfast_rises": ("meal_block.morning", (25, 40, 60)),    # extra mg/dL at the peak
    "late_bolus": ("late_bolus", (25, 40, 60)),                 # extra mg/dL at the peak
    "weekend_highs": ("weekend", (20, 35, 50)),                 # mg/dL added all weekend
}
NULLS = ("steady", "noisy", "noisy_spaced", "noisy_high", "streaky")


def patient(
    scenario: str, size: float = 0.0, *, seed: int, days: int = 28,
    end_date: dt.date = dt.date(2026, 6, 28),
) -> dict[str, pd.DataFrame]:
    """Return normalized tables for one made-up patient."""
    if scenario not in PLANTED and scenario not in NULLS:
        raise ValueError(f"unknown scenario {scenario!r}")
    rng = np.random.default_rng(seed)
    noisy = scenario.startswith("noisy")
    spaced = scenario in ("meal_spacing", "noisy_spaced")
    start = pd.Timestamp(end_date - dt.timedelta(days=days - 1), tz=TZ)
    end = pd.Timestamp(end_date + dt.timedelta(days=1), tz=TZ)
    time = pd.date_range(start, end, freq="5min", inclusive="left")
    dates = time.date
    minute = time.hour.to_numpy() * 60 + time.minute.to_numpy()

    # "noisy_high" is above range about half the time at every hour, so size
    # thresholds pass everywhere and only the chance test can hold a finding back.
    flat = scenario in ("noisy_high", "streaky")
    noise_sd, day_sd = (14, 22) if noisy else (7, 8)
    bg = np.full(len(time), 180.0 if flat else 140.0 if noisy else 125.0)
    bg += _ar1(rng, len(time), noise_sd)
    if scenario == "streaky":
        # Each part of the day runs high or low for days at a time, by chance.
        day = np.arange(len(time)) // 288
        for hours in ((0, 6), (6, 11), (11, 17), (17, 24)):
            inside = (minute >= hours[0] * 60) & (minute < hours[1] * 60)
            bg += _ar1(rng, days + 1, 45, keep=0.5)[day] * inside
    meals = []
    for d in pd.unique(dates):
        today = dates == d
        bg[today] += rng.normal(0, day_sd)
        plan = [(450, "breakfast"), (750, "lunch"), (1140, "dinner")]
        if spaced and rng.random() < 0.7:
            plan.append((895, "second"))
        for base, name in plan:
            at = int(base + rng.normal(0, 12))
            rise, tail = rng.normal(35 if noisy else 60, 12) * (not flat), 0.0
            if scenario == "meal_spacing":
                rise = rng.normal(85, 12)
                tail = size if name == "second" else 0.0
            if scenario == "breakfast_rises" and name == "breakfast":
                rise += size
            bolus_at = at
            if scenario == "late_bolus" and rng.random() < 0.4:
                # Eaten first, bolused 25 minutes later.
                rise += size + 20
                bolus_at = at + 25
            bg[today] += max(rise, 0) * _meal_curve(minute[today] - at, tail)
            meals.append((pd.Timestamp(d, tz=TZ) + pd.Timedelta(minutes=bolus_at),
                          int(np.clip(rng.normal(50, 12), 15, 100))))
        weekend = d.weekday() >= 5
        if scenario == "weekend_highs" and weekend:
            bg[today] += size
        if scenario == "fasting_rise":
            m = minute[today]
            bg[today] += size * np.clip((m - 210) / 90, 0, 1) * np.clip((600 - m) / 150, 0, 1)
        if scenario == "evening_highs":
            bg[today] += size * (minute[today] >= 1020)
        if scenario == "overnight_lows" and rng.random() < size:
            m, at = minute[today], rng.integers(60, 270)
            depth = np.clip(1 - np.abs(m - at - 30) / 60, 0, 1) ** 0.5
            bg[today] = bg[today] * (1 - depth) + 56 * depth

    keep = rng.random(len(time)) > 0.03  # scattered missing readings
    for _ in range(days // 7):  # and a few longer gaps
        i = rng.integers(0, len(time) - 40)
        keep[i:i + rng.integers(12, 40)] = False
    cgm = pd.DataFrame({
        "pump_serial": SERIAL, "seqnum": np.arange(len(time)), "timestamp": time,
        "bg_mgdl": np.clip(np.round(bg), 40, 400).astype(int), "backfilled": False,
    })[keep].reset_index(drop=True)
    requests = _requests(meals, cgm)
    bolus = requests[["pump_serial", "bolus_id", "timestamp"]].assign(
        insulin_units=requests["total_requested"])
    basal = pd.DataFrame({"pump_serial": SERIAL, "timestamp": time, "commanded_rate": 0.9,
                          "rate_source": "algorithm"})
    return {"cgm": cgm, "requests": requests, "bolus": bolus, "basal": basal,
            "pump_settings": _settings(start)}


def _ar1(rng, n: int, sd: float, keep: float = 0.95) -> np.ndarray:
    steps = rng.normal(0, sd * np.sqrt(1 - keep**2), n)
    out = np.empty(n)
    level = rng.normal(0, sd)
    for i, step in enumerate(steps):
        level = keep * level + step
        out[i] = level
    return out


def _meal_curve(minutes: np.ndarray, tail: float) -> np.ndarray:
    """Rise to 1 at an hour, then fall. ``tail`` holds the peak that much longer."""
    t = np.where(minutes > 60, np.maximum(minutes - tail, 60), minutes)
    x = np.clip(t / 60, 0, None)
    return (x * np.exp(1 - x)) ** 4


def _requests(meals, cgm: pd.DataFrame) -> pd.DataFrame:
    df = pd.DataFrame(sorted(meals), columns=["timestamp", "carbs_g"])
    near = cgm["timestamp"].searchsorted(df["timestamp"]).clip(0, len(cgm) - 1)
    food = (df["carbs_g"] / 10).round(2)
    return df.assign(
        pump_serial=SERIAL, bolus_id=range(1, len(df) + 1),
        bg_mgdl=cgm["bg_mgdl"].to_numpy()[near], iob=0.0, bolus_source="user",
        food_insulin=food, correction_insulin=0.0, total_requested=food,
        bolus_category="user_meal", override_delta=np.nan,
    )


def _settings(start: pd.Timestamp) -> pd.DataFrame:
    """Round made-up values, not taken from anyone's pump."""
    rows = [(0, 0.8, 50, 10, 110), (360, 1.0, 45, 9, 110), (720, 0.9, 50, 10, 110)]
    return pd.DataFrame(
        rows, columns=["start_minute", "basal_u_hr", "isf_mgdl_per_u",
                       "carb_ratio_g_per_u", "target_bg_mgdl"],
    ).assign(captured_at=start, pump_serial=SERIAL, profile_name="Example", is_active=True)
