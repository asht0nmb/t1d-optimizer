"""Build the review bundle: one JSON document for one review period.

The web dashboard renders this file and computes no metric of its own. Every
number comes from ``core.metrics`` or from the small display rules in this
module, which are described in ``docs/decisions/0500-review-bundle-display-rules.md``.

The input is any ``Storage`` or a dict of table frames, so the same code serves
the owner's parquet files and the synthetic demo.
"""

from __future__ import annotations

import datetime as dt
import math
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from core.field_labels import FIELDS
from core.metrics.compare import compare_suites
from core.metrics.preprocess import clean_cgm
from core.metrics.registry import METRICS
from core.metrics.report import ReportWindow
from core.metrics.settings import MetricSettings
from core.metrics.suite import compute_metric_suite
from core.schema import TABLES

SCHEMA_VERSION = 2
WINDOWS = (7, 14, 28)
READING_MIN = 5
# A silence longer than this is drawn as a gap instead of being joined up.
GAP_MIN = 15
MIN_COVERAGE_PCT = 70
LABELS_PATH = Path(__file__).with_name("labels.yaml")

_BANDS = {"tbr2": "time_very_low", "tbr1": "time_low", "tir": "time_in_range",
          "tar1": "time_high", "tar2": "time_very_high"}
_WHOLE = {"mg/dL", "minutes", "minutes per day", "g per day"}


def _frames(source: Any) -> dict[str, pd.DataFrame]:
    if isinstance(source, dict):
        return {name: source.get(name, pd.DataFrame()) for name in TABLES}
    return {name: source.read_all_table(name) for name in TABLES}


def _num(value: Any, digits: int = 2) -> float | None:
    if value is None:
        return None
    number = float(value)
    return round(number, digits) if math.isfinite(number) else None


def _first(row: pd.Series, *columns: str) -> Any:
    """First present, non-null value. Lists the v5 name first, then v4."""
    for column in columns:
        value = row.get(column)
        if value is not None and not pd.isna(value):
            return value
    return None


def _opt(row: pd.Series, *columns: str, digits: int = 2) -> float | None:
    return _num(_first(row, *columns), digits)


def _near(name: str, df: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    """Rows of a table within a day of the period, to keep long histories quick."""
    column = TABLES[name].time_column
    if df.empty or column not in df.columns:
        return df
    t, day = _utc(df[column]), pd.Timedelta(days=1)
    keep = (t >= start - day) & (t < end + day)
    if name == "suspension" and "resume_timestamp" in df.columns:
        # A long or open suspension can begin well before the period.
        resume = _utc(df["resume_timestamp"])
        keep |= (t < end) & (resume.isna() | (resume > start))
    return df[keep]


def _utc(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series, utc=True)


class _Clock:
    """Turns instants into (local date, minute of local day)."""

    def __init__(self, tz: str) -> None:
        self.tz = tz

    def local(self, value: Any) -> pd.Timestamp:
        stamp = pd.Timestamp(value)
        if stamp.tzinfo is None:
            stamp = stamp.tz_localize("UTC")
        return stamp.tz_convert(self.tz)

    def split(self, value: Any) -> tuple[str, float]:
        t = self.local(value)
        return t.date().isoformat(), round(t.hour * 60 + t.minute + t.second / 60, 1)

    def until(self, value: Any) -> float:
        """Minute of day for the end of an interval: midnight reads 1440, not 0."""
        return round(self.split(self.local(value) - pd.Timedelta(minutes=1))[1] + 1, 1)

    def midnight(self, day: dt.date) -> pd.Timestamp:
        return pd.Timestamp(day).tz_localize(self.tz)


def _pieces(clock: _Clock, day: dt.date) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """The stretches of a day over which the wall clock runs evenly.

    One piece on most days. Two on a day when the clocks change, so that no
    interval is measured across the change.
    """
    a, b = clock.midnight(day), clock.midnight(day + dt.timedelta(days=1))
    if a.utcoffset() == b.utcoffset():
        return [(a, b)]
    hours = pd.date_range(a, b, freq="h")
    change = next(t for t in hours if t.utcoffset() != a.utcoffset())
    return [(a, change), (change, b)]


def _spans_by_day(
    spans: list[tuple[pd.Timestamp, pd.Timestamp, dict]], clock: _Clock, days: list[dt.date]
) -> dict[str, list[dict]]:
    """Cut intervals at local midnight so each day holds its own part."""
    out: dict[str, list[dict]] = {d.isoformat(): [] for d in days}
    pieces = [(d, *piece) for d in days for piece in _pieces(clock, d)]
    for start, end, extra in spans:
        for day, a, b in pieces:
            s, e = max(start, a), min(end, b)
            if e > s:
                out[day.isoformat()].append({"from": clock.split(s)[1], "to": clock.until(e), **extra})
    return out


def find_gaps(
    timestamps: pd.Series, start: pd.Timestamp, end: pd.Timestamp
) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """Stretches of the period with no reading for more than ``GAP_MIN`` minutes."""
    ts = _utc(timestamps).sort_values()
    ts = ts[(ts >= start) & (ts < end)]
    limit = pd.Timedelta(minutes=GAP_MIN)
    edges = [start, *ts.tolist(), end]
    return [(a, b) for a, b in zip(edges, edges[1:]) if b - a > limit]


def basal_steps(
    basal: pd.DataFrame, clock: _Clock, start: pd.Timestamp, end: pd.Timestamp, hold: pd.Timedelta
) -> list[list[float | None]]:
    """``[minute, delivered, programmed]`` at each change of rate in one day.

    A rate with no newer record stands for ``hold``. After that the delivered
    value is None, which the chart draws as unknown and not as zero.
    """
    steps: list[list[float | None]] = []
    first = clock.split(start)[1]

    def put(t: pd.Timestamp, rate: float | None, programmed: float | None) -> None:
        if t >= end:
            return
        row = [first if t <= start else clock.split(t)[1], rate, programmed]
        if steps and steps[-1][1:] == row[1:]:
            return
        steps.append(row)

    rows = basal[(basal["_ts"] > start - hold) & (basal["_ts"] < end)]
    ts = rows["_ts"].tolist()
    for i, (_, r) in enumerate(rows.iterrows()):
        following = ts[i + 1] if i + 1 < len(ts) else end
        if following <= start:
            continue
        put(ts[i], _num(r["commanded_rate"]), _opt(r, "profile_basal_rate"))
        if following - ts[i] > hold:
            put(ts[i] + hold, None, None)
    return steps


def _day_basal(basal: pd.DataFrame, clock: _Clock, day: dt.date, hold: pd.Timedelta) -> list[list[float | None]]:
    out: list[list[float | None]] = []
    for a, b in _pieces(clock, day):
        if out:
            out.append([clock.until(a), None, None])
        out += basal_steps(basal, clock, a, b, hold)
    return out


def _suspension_end(
    row: pd.Series, basal: pd.DataFrame, cgm: pd.DataFrame, data_end: pd.Timestamp
) -> pd.Timestamp | None:
    """When a suspension with no recorded resume must have been over.

    That is the next record of insulin flowing on the same pump, or the last
    record that pump made. None when the pump has no records to judge by.
    """
    start = _utc(pd.Series([row["suspend_timestamp"]]))[0]
    serial = row.get("pump_serial")

    def own(df: pd.DataFrame) -> pd.DataFrame:
        if df.empty or serial is None or "pump_serial" not in df.columns:
            return df
        return df[df["pump_serial"] == serial]

    rates, readings = own(basal), own(cgm)
    if not rates.empty:
        flowing = rates[(rates["_ts"] > start) & (pd.to_numeric(rates["commanded_rate"], errors="coerce") > 0)]
        if not flowing.empty:
            return flowing["_ts"].iloc[0]
    last = [_utc(df["timestamp"]).max() for df in (rates, readings) if not df.empty]
    if not last:
        return None
    return min(data_end, max(last) + pd.Timedelta(minutes=READING_MIN))


def _metric_rows(suite: Any) -> list[dict]:
    rows = []
    for key, v in suite.values.items():
        spec = METRICS[key]
        rows.append(
            dict(id=key, group=spec.group, name=spec.title, unit=spec.unit,
                 digits=0 if spec.unit in _WHOLE else 1,
                 definition=spec.definition, source=spec.source, decision=spec.decision,
                 unverified=list(spec.unverified_labels),
                 value=_num(v.value, 3), n=v.n, reason=v.reason)
        )
    return rows


def _bands(values: Any) -> dict[str, float | None] | None:
    out = {band: _num(values[key]) for band, key in _BANDS.items()}
    return None if out["tir"] is None else out


def _window(suite: Any) -> dict:
    w, q = suite.window, suite.quality
    return dict(
        days=w.days,
        start=(w.end_date - dt.timedelta(days=w.days - 1)).isoformat(),
        end=w.end_date.isoformat(),
        n=int(q["readings"]),
        coverage_pct=_num(min(100.0, q["coverage_pct"]), 1),
        days_covered=int(q["days_covered"]),
        sufficient=bool(q["meets_sufficiency"]),
        bands=_bands({k: v.value for k, v in suite.values.items()}),
        metrics=_metric_rows(suite),
        agp=[
            dict(minute=int(r.start_minute), p05=_num(r.p05, 1), p25=_num(r.p25, 1),
                 p50=_num(r.p50, 1), p75=_num(r.p75, 1), p95=_num(r.p95, 1),
                 n=int(r.n), sparse=bool(r.sparse))
            for r in suite.agp.itertuples()
        ],
    )


def _purpose(row: pd.Series) -> str:
    """Why the bolus was given, independent of whether it was overridden."""
    category = _first(row, "bolus_category")
    if (_opt(row, "carbs_g") or 0) > 0:
        return "meal"
    if _first(row, "is_auto") or _first(row, "bolus_source") == "auto" or category == "auto_correction":
        return "automatic"
    if _first(row, "has_correction") or category == "user_correction_only" or (_opt(row, "correction_insulin") or 0) > 0:
        return "correction"
    return "unknown"


def _gap_cause(
    a: pd.Timestamp, b: pd.Timestamp, shutdowns: list[tuple[pd.Timestamp, pd.Timestamp]],
    sensor_stops: pd.Series, signal_alarms: pd.Series,
) -> str:
    """What the pump recorded around the gap. Nothing recorded means unexplained."""
    off = sum(max(0.0, (min(b, e) - max(a, s)).total_seconds()) for s, e in shutdowns)
    near = pd.Timedelta(minutes=GAP_MIN)
    if off > 0.5 * (b - a).total_seconds():
        return "pump_off"
    if ((sensor_stops >= a - near) & (sensor_stops <= b)).any():
        return "sensor_change"
    # The pump raises this alert about 20 minutes after the signal goes.
    if ((signal_alarms >= a) & (signal_alarms <= b + near)).any():
        return "no_signal"
    return "unexplained"


def _columns() -> list[dict]:
    """Every stored column with its meaning and how far that has been checked."""
    return [dict(table=table, name=f.name, label=f.label, unit=f.unit, status=f.status, note=f.note)
            for table, fields in FIELDS.items() for f in fields]


def load_labels() -> list[dict]:
    return yaml.safe_load(LABELS_PATH.read_text(encoding="utf-8"))


def build_bundle(
    source: Any,
    *,
    config: Any,
    end_date: dt.date | None = None,
    days: int = 28,
    origin: str,
    findings: dict | None = None,
    generated_at: dt.datetime | None = None,
) -> dict:
    """Return the review bundle for the ``days`` local days ending ``end_date``.

    ``origin`` is ``"synthetic"`` or ``"personal"`` and is always shown in the
    interface. ``end_date`` defaults to the last local day with a reading.
    """
    if origin not in ("synthetic", "personal"):
        raise ValueError("origin must be 'synthetic' or 'personal'")
    if days < 1:
        raise ValueError("days must be at least 1")
    tz = config.timezone
    clock = _Clock(tz)
    frames = _frames(source)

    settings = MetricSettings.from_config(config)
    late = pd.Series(dtype="datetime64[ns, UTC]")
    raw = frames["cgm"]
    if not raw.empty and "backfilled" in raw.columns:
        late = _utc(raw.loc[raw["backfilled"].eq(True), "timestamp"])
    if end_date is None and not raw.empty:
        real = pd.to_numeric(raw["bg_mgdl"], errors="coerce") > 0
        if real.any():
            end_date = clock.local(_utc(raw.loc[real, "timestamp"]).max()).date()
    if end_date is None:
        raise ValueError("no CGM readings found, so there is no period to review")
    day_list = [end_date - dt.timedelta(days=i) for i in range(days - 1, -1, -1)]
    start, end = clock.midnight(day_list[0]), clock.midnight(end_date + dt.timedelta(days=1))
    # The metrics also need the period before this one, for the comparison.
    history = {name: _near(name, df, clock.midnight(day_list[0] - dt.timedelta(days=days)), end)
               for name, df in frames.items()}
    # Keep a day on each side: the rate running at midnight, and the last meal.
    frames = {name: _near(name, df, start, end) for name, df in frames.items()}

    # The same cleaning the metrics use, so the chart and the numbers agree.
    clean, _ = clean_cgm(frames["cgm"], settings)
    period = clean[(clean["ts"] >= start) & (clean["ts"] < end)]
    if period.empty:
        raise ValueError(f"no CGM readings between {day_list[0]} and {end_date}")
    period = period.assign(late=period["ts"].isin(set(late)))
    data_end = min(end, period["ts"].iloc[-1] + pd.Timedelta(minutes=READING_MIN))
    local = period["ts"].dt.tz_convert(tz)
    by_day: dict[str, pd.DataFrame] = {
        str(k): g for k, g in period.assign(
            _minute=(local.dt.hour * 60 + local.dt.minute + local.dt.second / 60).round(1)
        ).groupby(local.dt.date)
    }

    basal = frames["basal"]
    basal = basal if basal.empty else basal.assign(_ts=_utc(basal["timestamp"])).sort_values("_ts")
    hold = pd.Timedelta(minutes=settings.basal_max_hold_minutes)
    al = frames["alarms"]
    al = al if al.empty else al.assign(_ts=_utc(al["timestamp"])).sort_values("_ts")
    ev = frames["events"]

    susp_spans: list[tuple[pd.Timestamp, pd.Timestamp, dict]] = []
    for _, r in frames["suspension"].iterrows():
        if pd.isna(r["suspend_timestamp"]):
            continue  # a resume whose suspend was never captured
        is_open = pd.isna(r.get("resume_timestamp"))
        e = _suspension_end(r, basal, frames["cgm"], data_end) if is_open else r["resume_timestamp"]
        if e is None:
            continue
        name = _first(r, "cause_name", "alarm_name")
        susp_spans.append((clock.local(r["suspend_timestamp"]), clock.local(e), dict(
            reason=str(_first(r, "suspend_reason", "reason") or "unknown"),
            alarm=None if name is None else str(name),
            open=bool(is_open))))

    none = pd.Series(dtype="datetime64[ns, UTC]")
    shutdowns = [(s, e) for s, e, x in susp_spans if "shutdown" in (x["alarm"] or "").lower()]
    signal = none if al.empty else al.loc[
        (al["action"] == "activated") & (al["category"] == "cgm_alert")
        & al["alarm_name"].astype(str).str.replace("_", "").str.lower().str.contains("outofrange"), "_ts"]
    stops = none if ev.empty else _utc(ev.loc[
        (ev["event_type"] == "cgm_session") & ev["event_subtype"].astype(str).str.contains("stop"), "timestamp"])
    gap_spans = [(a, b, dict(cause=_gap_cause(a, b, shutdowns, stops, signal)))
                 for a, b in find_gaps(period["ts"], start, data_end)]
    if end - data_end > pd.Timedelta(minutes=GAP_MIN):
        gap_spans.append((data_end, end, dict(cause="after_data")))

    susp_day = _spans_by_day(susp_spans, clock, day_list)
    gap_day = _spans_by_day(gap_spans, clock, day_list)

    boluses: dict[str, list[dict]] = {}
    req = frames["requests"]
    req_by_id = {} if req.empty else {
        (r["pump_serial"], int(r["bolus_id"])): r for _, r in req.dropna(subset=["bolus_id"]).iterrows()
    }
    if not frames["bolus"].empty:
        delivered = frames["bolus"].assign(_ts=_utc(frames["bolus"]["timestamp"])).sort_values("_ts")
        for _, b in delivered[(delivered["_ts"] >= start) & (delivered["_ts"] < end)].iterrows():
            if _opt(b, "insulin_units") is None:
                continue  # no amount, so nothing to draw or add up
            r = None if pd.isna(b["bolus_id"]) else req_by_id.get((b["pump_serial"], int(b["bolus_id"])))
            day, minute = clock.split(b["_ts"])
            row = dict(minute=minute, units=_num(b["insulin_units"]), purpose="unknown", carbs=0,
                       food=None, correction=None, override=None, iob=None, carb_ratio=None, isf=None)
            if r is not None:
                row.update(purpose=_purpose(r), carbs=int(_opt(r, "carbs_g") or 0),
                           food=_opt(r, "food_insulin"), correction=_opt(r, "correction_insulin"),
                           override=_opt(r, "override_delta"), iob=_opt(r, "iob"),
                           carb_ratio=_opt(r, "carb_ratio_g_per_u", digits=1),
                           isf=_opt(r, "isf_mgdl_per_u", digits=0))
            boluses.setdefault(day, []).append(row)

    def suite(last: dt.date, length: int) -> Any:
        return compute_metric_suite(history, config=config, window=ReportWindow(end_date=last, days=length, tz=tz))

    whole = suite(end_date, days)
    daily = {r["date"].isoformat(): r for r in whole.daily.to_dict("records")}

    alarms: dict[str, list[dict]] = {}
    if not al.empty:
        for _, a in al[(al["action"] == "activated") & (al["_ts"] >= start) & (al["_ts"] < end)].iterrows():
            day, minute = clock.split(a["_ts"])
            alarms.setdefault(day, []).append(
                dict(minute=minute, name=str(a["alarm_name"]), category=str(a["category"])))

    changes: dict[str, list[dict]] = {}
    if not ev.empty:
        evs = ev.assign(_ts=_utc(ev["timestamp"])).sort_values("_ts")
        previous: pd.Timestamp | None = None
        for _, e in evs[evs["event_type"] == "site_change"].iterrows():
            # The pump logs cartridge, tubing and cannula separately; show one change.
            if previous is not None and e["_ts"] - previous < pd.Timedelta(minutes=30):
                continue
            previous = e["_ts"]
            if start <= e["_ts"] < end:
                day, minute = clock.split(e["_ts"])
                changes.setdefault(day, []).append(dict(minute=minute, kind="site"))

    # Days on which the pump itself recorded anything about insulin.
    pump_days: set[str] = set()
    for name in ("basal", "bolus", "requests"):
        if not frames[name].empty:
            pump_days |= {str(d) for d in _utc(frames[name]["timestamp"]).dropna().dt.tz_convert(tz).dt.date}

    out_days = []
    for day in day_list:
        key = day.isoformat()
        rows = by_day.get(key)
        m = daily[key]
        day_bolus = boluses.get(key, [])
        by_purpose = {"meal": 0.0, "correction": 0.0, "automatic": 0.0, "unknown": 0.0}
        for x in day_bolus:
            by_purpose[x["purpose"]] += x["units"] or 0.0
        out_days.append(
            dict(
                date=key,
                weekday=day.strftime("%A"),
                coverage_pct=_num(m["coverage_pct"], 1),
                n=int(m["n_readings"]),
                mean=_num(m["mean_glucose"], 0),
                low=None if rows is None else int(rows["bg"].min()),
                high=None if rows is None else int(rows["bg"].max()),
                bands=_bands(m),
                cgm=[] if rows is None else [
                    [float(minute), int(v), 1 if f else 0]
                    for minute, v, f in zip(rows["_minute"], rows["bg"], rows["late"])
                ],
                gaps=gap_day[key],
                suspensions=susp_day[key],
                boluses=day_bolus,
                basal=[] if basal.empty else _day_basal(basal, clock, day, hold),
                insulin=dict(basal=_num(m["basal_units"]) if m["insulin_complete"] else None, **{k: _num(v) if key in pump_days else None for k, v in by_purpose.items()}),
                carbs=int(m["carbs_g"]) if key in pump_days and pd.notna(m["carbs_g"]) else None,
                pumps=0 if rows is None else int(rows["pump_serial"].nunique()) if "pump_serial" in rows else 1,
                alarms=alarms.get(key, []),
                changes=changes.get(key, []),
            )
        )

    targets = config.bg_targets
    # The tables usually reach further back than the days on show, so a
    # comparison is limited by the first reading, not by the review.
    first_reading = clock.local(_utc(history["cgm"]["timestamp"]).min()).date()
    windows = []
    for w in sorted({w for w in WINDOWS if w < days} | {days}):
        now = whole if w == days else suite(end_date, w)
        current = _window(now)
        prior_end = end_date - dt.timedelta(days=w)
        current["previous"], current["previous_reason"] = None, None
        if prior_end - dt.timedelta(days=w - 1) < first_reading:
            current["previous_reason"] = "The data does not go back far enough to compare."
        else:
            then = suite(prior_end, w)
            prior = _window(then)
            # A comparison against a mostly empty period would mislead.
            if min(prior["coverage_pct"] or 0, current["coverage_pct"] or 0) < MIN_COVERAGE_PCT:
                current["previous_reason"] = (
                    f"Not compared with the {w} days before, because one of the two periods has readings "
                    f"for less than {MIN_COVERAGE_PCT}% of the time.")
            else:
                difference = compare_suites(then, now, settings=settings)
                current["previous"] = {
                    k: prior[k] for k in ("start", "end", "bands", "coverage_pct")
                } | {
                    "metrics": {m["id"]: m["value"] for m in prior["metrics"]},
                    "changes": {
                        k: dict(change=_num(c.change, 3), low=_num(c.low, 3), high=_num(c.high, 3),
                                verdict=c.verdict, reason=c.reason)
                        for k, c in difference.changes.items()},
                    "cautions": difference.cautions,
                }
        # Average day of insulin, over days where basal is known.
        complete = [d["insulin"] for d in out_days[-w:] if d["insulin"]["basal"] is not None]
        current["insulin"] = None if not complete else {
            "n_days": len(complete),
            **{k: _num(sum(d[k] for d in complete) / len(complete))
               for k in ("basal", "meal", "correction", "automatic", "unknown")},
        }
        windows.append(current)

    reach = pd.Timedelta(minutes=settings.meal_window_minutes)
    meals = []
    for r in whole.meals.to_dict("records"):
        if not r["coverage_ok"]:
            continue
        day, minute = clock.split(r["meal_start"])
        after = clean[(clean["ts"] >= r["meal_start"]) & (clean["ts"] <= r["meal_start"] + reach)]
        since = (after["ts"] - r["meal_start"]).dt.total_seconds() / 60
        meals.append(dict(trace=[[round(float(t), 1), int(v), 0] for t, v in zip(since, after["bg"])],
                          date=day, minute=minute, carbs=int(r["carbs_g"]), units=_num(r["bolus_units"]),
                          start=_num(r["bg_start"], 0), rise=_num(r["peak_rise"], 0),
                          to_peak=_num(r["minutes_to_peak"], 0), to_range=_num(r["minutes_to_range"], 0),
                          next_meal=bool(r["next_meal_in_window"])))

    return dict(
        schema_version=SCHEMA_VERSION,
        origin=origin,
        generated_at=(generated_at or dt.datetime.now(dt.timezone.utc)).isoformat(),
        timezone=tz,
        period=dict(start=day_list[0].isoformat(), end=end_date.isoformat(), days=days),
        targets=dict(very_low=54, low=int(targets.low), high=int(targets.high), very_high=250),
        windows=windows,
        days=out_days,
        meals=meals,
        meal_window=int(settings.meal_window_minutes),
        findings=findings,
        labels=load_labels(),
        columns=_columns(),
    )
