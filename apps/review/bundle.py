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
from core.metrics.insulin import not_worn
from core.metrics.preprocess import clean_cgm, has_true_time
from core.metrics.registry import METRICS
from core.metrics.report import ReportWindow
from core.metrics.settings import MetricSettings
from core.metrics.suite import compute_metric_suite
from core.schema import TABLES
from detection.config import CONFIG_PATH
from ingestion.derive import derive_site_changes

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
        # Autumn days on which the pump ran straight through the repeated hour.
        self.skipped: set[dt.date] = set()

    def local(self, value: Any) -> pd.Timestamp:
        stamp = pd.Timestamp(value)
        if stamp.tzinfo is None:
            stamp = stamp.tz_localize("UTC")
        return stamp.tz_convert(self.tz)

    def split(self, value: Any) -> tuple[str, float]:
        t = self.local(value)
        return t.date().isoformat(), round(t.hour * 60 + t.minute + t.second / 60, 1)

    def until(self, value: Any) -> float:
        """Minute of day at the end of a stretch: midnight reads 1440, not 0.

        Only for the edge of a day or of a clock change. ``split`` is for any
        other moment, since half a minute past midnight belongs to the new day.
        """
        return round(self.split(self.local(value) - pd.Timedelta(minutes=1))[1] + 1, 1)

    def midnight(self, day: dt.date) -> pd.Timestamp:
        return pd.Timestamp(day).tz_localize(self.tz)


def _pieces(clock: _Clock, day: dt.date) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """The stretches of a day over which the wall clock runs evenly.

    One piece on most days. Two on a day when the clocks change, so that no
    interval is measured across the change. A pump that did not repeat the hour
    in autumn has no records there, so the second piece starts after it.
    """
    a, b = clock.midnight(day), clock.midnight(day + dt.timedelta(days=1))
    if a.utcoffset() == b.utcoffset():
        return [(a, b)]
    hours = pd.date_range(a, b, freq="h")
    change = next(t for t in hours if t.utcoffset() != a.utcoffset())
    skip = a.utcoffset() - b.utcoffset() if day in clock.skipped else pd.Timedelta(0)
    return [(a, change), (change + skip, b)]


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
                out[day.isoformat()].append({
                    "from": clock.split(s)[1], "to": clock.until(e) if e == b else clock.split(e)[1], **extra})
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


def _clock_jumps(period: pd.DataFrame) -> set[pd.Timestamp]:
    """Readings after which the pump's clock moved ahead while no time was lost."""
    limit = pd.Timedelta(minutes=GAP_MIN)
    order = period.sort_values("wall")
    jumped = (order["wall"].diff() > limit) & (order["ts"].diff().abs() <= limit)
    return set(order["wall"].shift()[jumped])


def _skipped_hours(period: pd.DataFrame, clock: _Clock, true_times: bool) -> dict[pd.Timestamp, dt.date]:
    """Readings after which the time zone repeated an hour and the pump did not.

    Pumps don't follow daylight saving. When the clocks go back, a pump showing
    01:58 next shows 02:03, and the time zone puts an hour between the two. True
    time settles it where it is stored. Without it, the pump's own clock does.
    """
    limit = pd.Timedelta(minutes=GAP_MIN)
    order = period.sort_values("wall")
    out: dict[pd.Timestamp, dt.date] = {}
    wall, true = order["wall"].tolist(), order["ts"].tolist()
    for a, b, ta, tb in zip(wall, wall[1:], true, true[1:]):
        if b - a <= limit:
            continue
        x, y = clock.local(a), clock.local(b)
        if x.utcoffset() <= y.utcoffset() or y.tz_localize(None) - x.tz_localize(None) > limit:
            continue
        if true_times and tb - ta > limit:
            continue  # the readings really were lost
        out[a] = y.date()
    return out


def _with_ends(part: pd.DataFrame, whole: pd.DataFrame) -> pd.DataFrame:
    """``part`` of a log plus the log's first and last rows."""
    if whole.empty:
        return part
    at = _utc(whole["timestamp"]).reset_index(drop=True).dropna()
    if at.empty:
        return part
    ends = whole.iloc[[at.idxmin(), at.idxmax()]]
    outside = ends[~ends.index.isin(part.index)]
    return part if outside.empty else pd.concat([part, outside[~outside.index.duplicated()]])


def _outside(
    spans: list[tuple[pd.Timestamp, pd.Timestamp, dict]], holes: list[tuple[pd.Timestamp, pd.Timestamp]]
) -> list[tuple[pd.Timestamp, pd.Timestamp, dict]]:
    """The parts of ``spans`` that lie in none of ``holes``."""
    for lo, hi in holes:
        spans = [(a, b, x) for s, e, x in spans for a, b in ((s, min(e, lo)), (max(s, hi), e)) if b > a]
    return spans


def _blank(steps: list[list[float | None]], holes: list[dict]) -> list[list[float | None]]:
    """Basal steps with nothing drawn inside ``holes``."""
    for hole in holes:
        running = [s for s in steps if s[0] <= hole["to"]]
        steps = ([s for s in steps if s[0] < hole["from"]] + [[hole["from"], None, None]]
                 + ([[hole["to"], *running[-1][1:]]] if running and hole["to"] < 1440 else [])
                 + [s for s in steps if s[0] > hole["to"]])
    return steps


def _pumps_by_day(tables: list[pd.DataFrame], tz: str) -> dict[str, int]:
    """How many pumps logged readings or basal on each local day."""
    seen = [
        pd.DataFrame({"day": _utc(df["timestamp"]).dt.tz_convert(tz).dt.date.astype(str), "pump": df["pump_serial"]})
        for df in tables if not df.empty and "pump_serial" in df.columns
    ]
    return pd.concat(seen).groupby("day")["pump"].nunique().to_dict() if seen else {}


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
        if out and day not in clock.skipped:
            out.append([clock.until(a), None, None])
        out += basal_steps(basal, clock, a, b, hold)
    return out


def _suspension_end(
    row: pd.Series, basal: pd.DataFrame, cgm: pd.DataFrame, data_end: pd.Timestamp
) -> pd.Timestamp | None:
    """When a suspension with no recorded resume must have been over.

    That is the next record of insulin flowing on any pump, or the last record
    this pump made if that came first. None when it has no records to judge by.
    """
    start = _utc(pd.Series([row["suspend_timestamp"]]))[0]
    serial = row.get("pump_serial")

    def own(df: pd.DataFrame) -> pd.DataFrame:
        if df.empty or serial is None or "pump_serial" not in df.columns:
            return df
        return df[df["pump_serial"] == serial]

    rates, readings = own(basal), own(cgm)
    if rates.empty and readings.empty:
        return None
    flows = pd.Series(dtype="datetime64[ns, UTC]")
    if not basal.empty:
        flows = basal.loc[(basal["_ts"] > start) & (pd.to_numeric(basal["commanded_rate"], errors="coerce") > 0), "_ts"]
    last = [_utc(df["timestamp"]).max() for df in (rates, readings) if not df.empty]
    return min([data_end, max(last) + pd.Timedelta(minutes=READING_MIN), *flows.iloc[:1]])


def _taken_over(row: pd.Series, end: Any, basal: pd.DataFrame) -> Any:
    """End a suspension early if another pump starts delivering during it.

    A stopped pump says nothing about the insulin once its replacement is
    running. The daily totals follow the same rule.
    """
    if basal.empty or "pump_serial" not in basal.columns or _first(row, "pump_serial") is None:
        return end
    others = basal[(basal["pump_serial"] != row["pump_serial"]) & (basal["_ts"] > row["suspend_timestamp"])
                   & (basal["_ts"] < end) & (pd.to_numeric(basal["commanded_rate"], errors="coerce") > 0)]
    return end if others.empty else others["_ts"].iloc[0]


def _site_changes(frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """The ``site_changes`` table (record 0009), sorted by time.

    Stores written before that table existed have only the single steps, so
    those are combined here by the same rule.
    """
    table, events = frames["site_changes"], frames["events"]
    if table.empty and not events.empty:
        steps = events[(events["event_type"] == "site_change")
                       & events["event_subtype"].isin(["cartridge", "tubing", "cannula"])]
        if steps.empty:
            return table
        rule = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8")).get("site_changes", {})
        parts = [derive_site_changes(own.assign(details=own["details"] if "details" in own else None), rule)
                 for _, own in steps.groupby("pump_serial")]
        table = pd.concat(parts, ignore_index=True)
    if table.empty:
        return table
    return table.assign(started_at=_utc(table["started_at"])).sort_values("started_at")


def _change_kind(row: pd.Series) -> str:
    """``site`` with a new cannula, ``refill`` without one or after a shutdown."""
    if _first(row, "forced_by_alarm"):
        return "refill_after_shutdown"
    return "site" if "cannula" in str(row["steps"]) else "refill"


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
    out = {band: _num(values[key], 3) for band, key in _BANDS.items()}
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


def _override(row: pd.Series) -> float | None:
    """Units the user added or took away: 0 for no change, None when not known."""
    delta = _opt(row, "override_delta")
    if delta is not None:
        return delta
    flag = _first(row, "is_override")
    if flag is None:
        category = _first(row, "bolus_category")
        flag = None if category in (None, "unknown") else str(category).startswith("override")
    return 0.0 if flag is not None and not flag else None


def _gap_cause(
    a: pd.Timestamp, b: pd.Timestamp, shutdowns: list[tuple[pd.Timestamp, pd.Timestamp]],
    sensor_stops: pd.Series, signal_alarms: pd.Series, idle: list[tuple[pd.Timestamp, pd.Timestamp]],
) -> str:
    """What the pump recorded around the gap. Nothing recorded means unexplained."""
    def share(spans: list) -> float:
        inside = sum(max(0.0, (min(b, e) - max(a, s)).total_seconds()) for s, e in spans)
        return inside / (b - a).total_seconds()

    near = pd.Timedelta(minutes=GAP_MIN)
    if share(shutdowns) > 0.5:
        return "pump_off"
    if share(idle) > 0.5:
        return "not_worn"
    if ((sensor_stops >= a - near) & (sensor_stops <= b)).any():
        return "sensor_change"
    # The pump raises this alert about 20 minutes after the signal goes.
    if ((signal_alarms >= a) & (signal_alarms <= b + near)).any():
        return "no_signal"
    return "unexplained"


def _columns() -> list[dict]:
    """Every stored column with its meaning and how far that has been checked."""
    return [dict(table=table, name=f.name, label=f.label, unit=f.unit, status=f.status, note=f.note,
                 checked=f.checked)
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
    # Their first and last rows tell the metrics which days the logs reach.
    for name in ("bolus", "requests"):
        history[name] = _with_ends(history[name], frames[name])
    # Keep a day on each side: the rate running at midnight, and the last meal.
    frames = {name: _near(name, df, start, end) for name, df in frames.items()}

    # The same cleaning the metrics use, so the chart and the numbers agree.
    clean, _ = clean_cgm(frames["cgm"], settings)
    # Days and times of day follow the pump's own clock, like every other table
    # and the daily figures. ``ts`` is true time and only measures elapsed time.
    period = clean[(clean["wall"] >= start) & (clean["wall"] < end)].sort_values("wall")
    if period.empty:
        raise ValueError(f"no CGM readings between {day_list[0]} and {end_date}")
    period = period.assign(late=period["wall"].isin(set(late)))
    data_end = min(end, period["wall"].iloc[-1] + pd.Timedelta(minutes=READING_MIN))
    local = period["wall"].dt.tz_convert(tz)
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
    site_changes = _site_changes(frames)

    susp_spans: list[tuple[pd.Timestamp, pd.Timestamp, dict]] = []
    for _, r in frames["suspension"].iterrows():
        if pd.isna(r["suspend_timestamp"]):
            continue  # a resume whose suspend was never captured
        is_open = pd.isna(r.get("resume_timestamp"))
        e = _suspension_end(r, basal, frames["cgm"], data_end) if is_open else r["resume_timestamp"]
        if e is None:
            continue
        e = _taken_over(r, e, basal)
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
    idle = [(clock.local(a), clock.local(b))
            for a, b in not_worn(history, days=day_list, tz=tz, settings=settings)]
    skipped = _skipped_hours(period, clock, has_true_time(frames["cgm"]))
    clock.skipped = set(skipped.values())
    jumps = _clock_jumps(period)
    gap_spans = [(a, b, dict(cause="clock_change" if a in jumps else _gap_cause(a, b, shutdowns, stops, signal, idle)))
                 for a, b in find_gaps(period["wall"], start, data_end) if a not in skipped]
    if end - data_end > pd.Timedelta(minutes=GAP_MIN):
        gap_spans.append((data_end, end, dict(cause="after_data")))

    # A pump nobody wears is not a suspension: nothing says what insulin was taken.
    susp_day = _spans_by_day(_outside(susp_spans, idle), clock, day_list)
    idle_day = _spans_by_day([(a, b, {}) for a, b in idle], clock, day_list)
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
            row = dict(minute=minute, units=_num(b["insulin_units"]), purpose="unknown", carbs=None,
                       food=None, correction=None, override=None, iob=None, carb_ratio=None, isf=None)
            if r is not None:
                row.update(purpose=_purpose(r), carbs=int(_opt(r, "carbs_g") or 0),
                           food=_opt(r, "food_insulin"), correction=_opt(r, "correction_insulin"),
                           override=_override(r), iob=_opt(r, "iob"),
                           carb_ratio=_opt(r, "carb_ratio_g_per_u", digits=1),
                           isf=_opt(r, "isf_mgdl_per_u", digits=0))
            boluses.setdefault(day, []).append(row)

    # Carbs count on the day they were entered, and a bolus on the day it was
    # delivered. These are the grams that fall on different sides of midnight.
    carbs_apart = {d.isoformat(): dict(earlier=0, later=0, undelivered=0) for d in day_list}
    if not req.empty and "carbs_g" in req.columns:
        given = {} if frames["bolus"].empty else {
            (b["pump_serial"], int(b["bolus_id"])): clock.split(b["_ts"])[0]
            for _, b in delivered.dropna(subset=["bolus_id", "insulin_units"]).iterrows()}
        for _, r in req[pd.to_numeric(req["carbs_g"], errors="coerce") > 0].iterrows():
            grams, entered = int(r["carbs_g"]), clock.split(r["timestamp"])[0]
            on = None if pd.isna(r["bolus_id"]) else given.get((r["pump_serial"], int(r["bolus_id"])))
            if on == entered:
                continue
            if entered in carbs_apart:
                carbs_apart[entered]["undelivered" if on is None else "later"] += grams
            if on in carbs_apart:
                carbs_apart[on]["earlier"] += grams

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
    for _, c in site_changes.iterrows():
        if start <= c["started_at"] < end:
            day, minute = clock.split(c["started_at"])
            changes.setdefault(day, []).append(dict(minute=minute, kind=_change_kind(c)))

    # Days on which a bolus was asked for or given.
    dosed: set[str] = set()
    for name in ("bolus", "requests"):
        if not frames[name].empty:
            dosed |= {str(d) for d in _utc(frames[name]["timestamp"]).dropna().dt.tz_convert(tz).dt.date}

    pumps = _pumps_by_day([frames["cgm"], basal], tz)
    out_days = []
    for day in day_list:
        key = day.isoformat()
        rows = by_day.get(key)
        m = daily[key]
        day_bolus = boluses.get(key, [])
        # Two pumps logging the same hours give two answers for basal.
        overlap = m["two_pump_minutes"] > settings.basal_max_hold_minutes
        length = (clock.midnight(day + dt.timedelta(days=1)) - clock.midnight(day)).total_seconds() / 60
        # The metrics leave a figure empty on days its log does not reach. With no
        # known basal and no bolus either, nothing shows a pump was in use.
        in_use = key in dosed or length - m["basal_unknown_minutes"] > 1
        has_bolus, has_carbs = in_use and pd.notna(m["bolus_units"]), in_use and pd.notna(m["carbs_g"])
        in_records = sum((b - a).total_seconds() / 60 for a, b in _pieces(clock, day))
        drawn = sum(g["to"] - g["from"] for g in gap_day[key] if g["cause"] != "clock_change")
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
                short_gaps=max(0, round(length * (1 - min(100.0, m["coverage_pct"]) / 100)
                                         - (length - in_records) - drawn)),
                skipped_hour=day in clock.skipped,
                suspensions=susp_day[key],
                boluses=day_bolus,
                basal=[] if basal.empty or overlap else _blank(_day_basal(basal, clock, day, hold), idle_day[key]),
                not_worn=idle_day[key],
                insulin=dict(basal=_num(m["basal_units"]) if m["insulin_complete"] else None,
                             **{k: _num(v) if has_bolus else None for k, v in by_purpose.items()}),
                carbs=int(m["carbs_g"]) if has_carbs else None,
                carbs_apart=carbs_apart[key],
                pumps=pumps.get(key, 0),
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
        # Average day of insulin, over days where all of it is known.
        complete = [d["insulin"] for d in out_days[-w:] if None not in d["insulin"].values()]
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
        # The meal's time is on the pump's clock. Move it to true time first.
        before = clean[clean["wall"] <= r["meal_start"]].tail(1)
        ahead = (before if len(before) else clean.head(1)).eval("ts - wall").iloc[0]
        began = r["meal_start"] + ahead
        after = clean[(clean["ts"] >= began) & (clean["ts"] <= began + reach)]
        since = (after["ts"] - began).dt.total_seconds() / 60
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
        idle_hours=int(settings.pump_idle_hours),
        findings=findings,
        labels=load_labels(),
        columns=_columns(),
    )
