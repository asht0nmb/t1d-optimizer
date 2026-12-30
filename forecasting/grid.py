"""Put CGM, insulin and carbs on one causal 5-minute grid.

Causal means step ``k`` (ending at ``index[k]``) holds only records with a
timestamp in ``(index[k] - 5 min, index[k]]``. Nothing is interpolated from a
later reading, because that would leak the future into forecast features.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from core.cgm_quality import clean_cgm

from forecasting.config import ForecastConfig

STEP = pd.Timedelta(minutes=5)
STEP_S = 300
STEPS_PER_DAY = 288


def _epoch(ts: pd.Series) -> np.ndarray:
    t = pd.to_datetime(ts, utc=True)
    return ((t - pd.Timestamp("1970-01-01", tz="UTC")) / pd.Timedelta(seconds=1)).to_numpy(float)


def active_pump_by_day(cgm: pd.DataFrame) -> pd.Series:
    """Pump with the most CGM rows on each UTC day.

    Spare pumps log a few stray basal rows while another pump is worn; those
    rows are not delivered insulin and must not be added in.
    """
    day = pd.to_datetime(cgm["timestamp"], utc=True).dt.floor("D")
    counts = cgm.groupby([day, "pump_serial"]).size()
    return counts.reset_index(name="n").sort_values("n").groupby("timestamp")["pump_serial"].last()


def _on_active_pump(df: pd.DataFrame, active: pd.Series) -> pd.DataFrame:
    day = pd.to_datetime(df["timestamp"], utc=True).dt.floor("D")
    return df[df["pump_serial"].to_numpy() == day.map(active).to_numpy()]


def _suspect_mask(frames: dict, active: pd.Series, index: pd.DatetimeIndex, cfg: ForecastConfig) -> np.ndarray:
    """Steps where duplicated or clock-shifted rows are known or likely."""
    bad = np.zeros(len(index), bool)
    order = active.groupby(active).apply(lambda s: s.index.max()).sort_values()
    for last_day in order.iloc[:-1]:
        end = last_day + pd.Timedelta(days=1)
        bad |= (index > end - pd.Timedelta(days=cfg.retired_pump_tail_days)) & (index <= end)
    b = frames["basal"].sort_values(["pump_serial", "timestamp"])
    gap = b.groupby("pump_serial")["timestamp"].diff().dt.total_seconds()
    dense = pd.to_datetime(b.loc[gap < 200, "timestamp"], utc=True).dt.floor("D").value_counts()
    days = dense[dense > cfg.dense_basal_rows_per_day].index
    # A pump clock set backwards writes the same hours twice; live readings then sit closer than the sensor allows.
    c = frames["cgm"]
    c = c[~c["backfilled"].astype(bool)].sort_values(["pump_serial", "timestamp"])
    gap = c.groupby("pump_serial")["timestamp"].diff().dt.total_seconds()
    twice = pd.to_datetime(c.loc[gap < 200, "timestamp"], utc=True).dt.floor("D").value_counts()
    days = days.union(twice[twice > cfg.dense_cgm_rows_per_day].index)
    return bad | np.asarray(index.floor("D").isin(days))


def build_grid(frames: dict[str, pd.DataFrame], cfg: ForecastConfig, start=None, end=None) -> pd.DataFrame:
    """Return the 5-minute frame every model and pattern in this package reads.

    Columns: ``bg`` (last valid reading in the step, else NaN), ``bolus``,
    ``basal_u`` (units delivered in the step), ``basal_rate``, ``net_basal_u``
    (delivered minus the trailing-median rate), ``carbs``, ``override_u``
    (zero-carb override boluses), ``basal_known``, ``suspect``, ``mode``.
    """
    cgm = frames["cgm"]
    active = active_pump_by_day(cgm)
    t0 = pd.Timestamp(start) if start is not None else pd.to_datetime(cgm["timestamp"], utc=True).min()
    t1 = pd.Timestamp(end) if end is not None else pd.to_datetime(cgm["timestamp"], utc=True).max()
    index = pd.date_range(t0.tz_convert("UTC").ceil("5min"), t1.tz_convert("UTC").floor("5min"), freq=STEP)
    n, e0 = len(index), index[0].timestamp()
    out = pd.DataFrame(index=index)

    def step(ts: pd.Series) -> np.ndarray:
        return np.ceil((_epoch(ts) - e0) / STEP_S).astype(np.int64)

    def total(df: pd.DataFrame, values: pd.Series) -> np.ndarray:
        k, v, acc = step(df["timestamp"]), values.to_numpy(float), np.zeros(n)
        ok = (k >= 0) & (k < n) & np.isfinite(v)
        np.add.at(acc, k[ok], v[ok])
        return acc

    c = _on_active_pump(cgm, active).sort_values("timestamp")
    # The shared CGM rule (record 0200): high and low statuses count as the
    # sensor limits, values beyond them are held there, bare zeros dropped.
    c = clean_cgm(c, sensor_low=cfg.valid_bg_min, sensor_high=cfg.valid_bg_max)
    k = step(c["timestamp"])
    ok = (k >= 0) & (k < n)
    bg = np.full(n, np.nan)
    bg[k[ok]] = c["bg_mgdl"].to_numpy(float)[ok]  # sorted, so the last reading in a step wins
    out["bg"] = bg

    bolus = _on_active_pump(frames["bolus"], active)
    out["bolus"] = total(bolus, bolus["insulin_units"])
    req = _on_active_pump(frames["requests"], active)
    out["carbs"] = total(req, req["carbs_g"].clip(lower=0))
    no_carb_override = (req["bolus_source"] == "override") & (req["carbs_g"] <= 0)
    out["override_u"] = total(req, req["total_requested"].where(no_carb_override, 0.0))

    b = _on_active_pump(frames["basal"], active).sort_values("timestamp")
    k = step(b["timestamp"])
    ok = (k >= 0) & (k < n)
    rate = pd.Series(np.nan, index=index)
    rate.iloc[k[ok]] = b["commanded_rate"].to_numpy(float)[ok]
    rate = rate.ffill(limit=cfg.basal_hold_minutes // 5)
    baseline = rate.rolling(cfg.basal_baseline_days * STEPS_PER_DAY, min_periods=STEPS_PER_DAY).median()
    out["basal_rate"] = rate
    out["basal_known"] = rate.notna()
    out["basal_u"] = (rate / 12).fillna(0.0)
    out["net_basal_u"] = ((rate - baseline) / 12).fillna(0.0)

    out["suspect"] = _suspect_mask(frames, active, index, cfg)
    out["mode"] = _mode(frames.get("events"), active, index)
    return out


def _mode(events: pd.DataFrame | None, active: pd.Series, index: pd.DatetimeIndex) -> np.ndarray:
    """Control-IQ activity mode (normal, sleeping, exercising), carried forward."""
    out = pd.Series(None, index=index, dtype=object)
    if events is not None and not events.empty:
        m = _on_active_pump(events[events["event_type"] == "mode_change"], active).sort_values("timestamp")
        if not m.empty:
            left = pd.DataFrame({"t": index.as_unit("ns")})
            right = pd.DataFrame({"t": pd.DatetimeIndex(pd.to_datetime(m["timestamp"], utc=True)).as_unit("ns"),
                                  "mode": m["event_subtype"].to_numpy()})
            out = pd.Series(pd.merge_asof(left, right, on="t")["mode"].to_numpy(), index=index)
    return out.fillna("normal").to_numpy()


def trailing_all(flag: np.ndarray, steps: int) -> np.ndarray:
    """True where ``flag`` holds for this step and the ``steps - 1`` before it."""
    s = pd.Series(np.asarray(flag, float)).rolling(steps, min_periods=steps).min()
    return (s == 1.0).to_numpy()


def trailing_any(flag: np.ndarray, steps: int) -> np.ndarray:
    s = pd.Series(np.asarray(flag, float)).rolling(steps, min_periods=1).max()
    return (s == 1.0).to_numpy()
