"""Checks that stored pump data is complete, consistent and labelled.

Each check answers one question with a count, so a run can be compared with
the last one. A check looks at relationships that must hold whatever the
values are. It never judges glucose control.

Frames use v5 names; pass older ones through ``core.relabel`` first.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import pandas as pd

from core.field_labels import FIELDS
from core.insulin_delivery import basal_segments, basal_summary
from core.schema import DERIVED_TABLES, TABLES

__all__ = ["Finding", "audit", "render"]

_STACK = 3
_COUNTER_TOLERANCE = 0.05


@dataclass(frozen=True)
class Finding:
    """``status``: ok, look (worth explaining), problem, or skipped."""

    check: str
    status: str
    count: int
    out_of: int
    meaning: str

    def to_dict(self) -> dict:
        return asdict(self)


def _result(check: str, bad: int, total: int, meaning: str, *, serious: bool) -> Finding:
    status = "ok" if bad == 0 else ("problem" if serious else "look")
    return Finding(check, status, int(bad), int(total), meaning)


def _skipped(check: str, why: str) -> Finding:
    return Finding(check, "skipped", 0, 0, why)


def _has(df: pd.DataFrame | None, *cols: str) -> bool:
    return df is not None and not df.empty and set(cols) <= set(df.columns)


def _keys(frames: dict[str, pd.DataFrame]) -> list[Finding]:
    out = []
    for name, spec in TABLES.items():
        df = frames.get(name)
        if not _has(df, *spec.primary_key):
            continue
        keyed = df.dropna(subset=list(spec.primary_key))
        if keyed.empty:
            out.append(_skipped(f"{name}: one row per key", "This table has no log positions."))
            continue
        out.append(_result(
            f"{name}: one row per key", keyed.duplicated(list(spec.primary_key)).sum(), len(keyed),
            f"Rows that share {', '.join(spec.primary_key)} with another row.", serious=True,
        ))
    return out


def _required(frames: dict[str, pd.DataFrame]) -> list[Finding]:
    out = []
    for name in TABLES:
        df = frames.get(name)
        if df is None or df.empty:
            continue
        for f in FIELDS[name]:
            # Older data has no log positions; the key check reports that.
            if not f.required or f.name not in df.columns or f.name.endswith("seqnum"):
                continue
            missing = int(df[f.name].isna().sum())
            if missing:
                out.append(_result(
                    f"{name}.{f.name} is filled", missing, len(df),
                    "Rows without a value this column must always have.", serious=True,
                ))
    return out


def _true_time(frames: dict[str, pd.DataFrame]) -> list[Finding]:
    rows = missing = 0
    for df in frames.values():
        if _has(df, "timestamp_utc"):
            rows += len(df)
            missing += int(df["timestamp_utc"].isna().sum())
    return [_result(
        "rows have a true time", missing, rows,
        "Rows known only by the pump's own clock. Filled in by a new fetch.", serious=False,
    )] if rows else []


def _cgm(cgm: pd.DataFrame | None) -> list[Finding]:
    if not _has(cgm, "bg_mgdl", "timestamp", "pump_serial"):
        return []
    zero = pd.to_numeric(cgm["bg_mgdl"], errors="coerce").fillna(0) <= 0
    explained = cgm["glucose_status"].notna() if "glucose_status" in cgm else pd.Series(False, index=cgm.index)
    at = pd.to_datetime(cgm["timestamp"], utc=True)
    per_second = cgm.groupby([cgm["pump_serial"], at.dt.floor("s")]).size()
    days = pd.DatetimeIndex(at.dropna().dt.floor("D").unique())
    span = (days.max() - days.min()).days + 1 if len(days) else 0
    slots = pd.DataFrame({"slot": at.dt.floor("5min"), "pump": cgm["pump_serial"]}).drop_duplicates()
    return [
        _result("cgm: every day has readings", span - len(days), span,
                "Days between the first and last reading without any. The sensor was off, or a part "
                "of the history was not downloaded.", serious=False),
        _result("cgm: zeros have a reason", (zero & ~explained).sum(), len(cgm),
                "Readings of 0 with no status. They mean high or low and the row does not say which, "
                "so they are left out of every metric.", serious=False),
        _result("cgm: readings are spread out", (per_second >= _STACK).sum(), len(per_second),
                "Seconds holding three or more readings, a sign that backfilled readings "
                "lost their own times.", serious=True),
        _result("cgm: one pump at a time", slots.duplicated("slot").sum(), slots["slot"].nunique(),
                "Five-minute slots with readings from two pumps. Cleaning keeps one.", serious=False),
    ]


def _basal(basal: pd.DataFrame | None, hour_limit: int) -> list[Finding]:
    if not _has(basal, "timestamp", "pump_serial"):
        return []
    # About 12 rows an hour are normal. Whole days hide a clock set back an hour or two.
    hours = basal.groupby([basal["pump_serial"], pd.to_datetime(basal["timestamp"], utc=True).dt.floor("h")]).size()
    return [_result(
        "basal: no hour runs twice", (hours > hour_limit).sum(), len(hours),
        "Pump hours with far more basal rows than the pump writes. Either the pump's clock was "
        "set back, which repeats hours, or the same hour was stored under two time zones.",
        serious=False,
    )]


def _boluses(bolus: pd.DataFrame | None, requests: pd.DataFrame | None) -> list[Finding]:
    if not (_has(bolus, "bolus_id", "pump_serial") and _has(requests, "bolus_id", "pump_serial")):
        return []
    done = pd.MultiIndex.from_frame(bolus[["pump_serial", "bolus_id"]].astype({"bolus_id": "int64"}))
    asked = pd.MultiIndex.from_frame(requests[["pump_serial", "bolus_id"]].astype({"bolus_id": "int64"}))
    return [
        _result("bolus: every delivery has a request", (~done.isin(asked)).sum(), len(done),
                "Delivered boluses whose request is missing.", serious=False),
        _result("bolus: every request has a delivery", (~asked.isin(done)).sum(), len(asked),
                "Requests without a delivery: cancelled before any insulin, or not stored.", serious=False),
    ]


def _suspensions(df: pd.DataFrame | None) -> list[Finding]:
    if not _has(df, "suspend_timestamp", "pairing_status", "suspend_reason"):
        return []
    df = df.sort_values(["pump_serial", "suspend_timestamp"])
    is_open = df["pairing_status"] == "open"
    is_last = ~df.duplicated("pump_serial", keep="last")
    known = df[df["pairing_status"].isin(["paired", "replaced"])]
    after = known.groupby("pump_serial")["suspend_timestamp"].shift(-1)
    by_fault = df["suspend_reason"].isin(["alarm", "malfunction"])
    no_cause = by_fault & df["cause_id"].isna()
    return [
        _result("suspension: open ones are the latest", (is_open & ~is_last).sum(), len(df),
                "Suspensions with no resume although the pump stopped again later.", serious=True),
        _result("suspension: starts are known", (df["pairing_status"] == "resume_only").sum(), len(df),
                "Resumes whose suspend is not in the data, so the length is unknown.", serious=False),
        _result("suspension: none overlap", (after < known["resume_timestamp"]).sum(), len(known),
                "Suspensions that run past the start of the next one.", serious=True),
        _result("suspension: faults have a cause", no_cause.sum(), int(by_fault.sum()),
                "Stops the pump blamed on an alarm, with no alarm found beside them.", serious=False),
    ]


def _alarms(alarms: pd.DataFrame | None) -> list[Finding]:
    if not _has(alarms, "alarm_name"):
        return []
    nameless = alarms["alarm_name"].astype("string").str.startswith("unknown").fillna(True)
    return [_result("alarms: every code has a name", nameless.sum(), len(alarms),
                    "Alarm rows whose code neither Tandem's list nor core/alarm_registry.py names.", serious=False)]


def _basal_counter(frames: dict[str, pd.DataFrame], max_hold_minutes: float) -> list[Finding]:
    """Compare our basal with the running total the pump keeps for itself."""
    name = "basal: agrees with the pump's counter"
    status = frames.get("pump_status")
    if not _has(status, "basal_units_today", "timestamp") or not _has(frames.get("basal"), "timestamp"):
        return [_skipped(name, "The pump's counter is stored from pipeline v5 on, after a new fetch.")]
    off = days = 0
    suspension = frames.get("suspension")
    for serial, rows in status.dropna(subset=["basal_units_today"]).groupby("pump_serial"):
        basal = frames["basal"][frames["basal"]["pump_serial"] == serial]
        stops = suspension[suspension["pump_serial"] == serial] if _has(suspension, "pump_serial") else None
        for _, day in rows.groupby(pd.to_datetime(rows["timestamp"]).dt.date):
            total = day["basal_units_today"]
            if len(day) > 1 and total.iloc[0] > total.iloc[1]:
                day = day.iloc[1:]  # the first row of a day can still hold yesterday's total
            first, last = day.iloc[0], day.iloc[-1]
            grown = float(last["basal_units_today"]) - float(first["basal_units_today"])
            # A day the clock was changed, or the counter reset, is not comparable.
            if grown <= 0 or not day["basal_units_today"].is_monotonic_increasing:
                continue
            days += 1
            when = "timestamp_utc" if pd.notna(first.get("timestamp_utc")) and pd.notna(last.get("timestamp_utc")) else "timestamp"
            ours = basal_summary(basal_segments(
                basal, stops, first[when], last[when], max_hold_minutes=max_hold_minutes
            ))["units"]
            off += abs(ours - grown) > _COUNTER_TOLERANCE * grown
    if not days:
        return [_skipped(name, "No day had a counter that could be compared.")]
    return [_result(name, off, days, "Days where our basal differs from the pump's by over 5%.", serious=True)]


def audit(frames: dict[str, pd.DataFrame], *, max_hold_minutes: float = 15.0,
          repeated_hour_commands: int = 18) -> list[Finding]:
    """Run every check the given tables allow."""
    stored = {n: df for n, df in frames.items() if df is not None}
    return [
        *_keys(stored),
        *_required({n: df for n, df in stored.items() if n not in DERIVED_TABLES}),
        *_true_time(stored),
        *_cgm(stored.get("cgm")),
        *_basal(stored.get("basal"), repeated_hour_commands),
        *_basal_counter(stored, max_hold_minutes),
        *_boluses(stored.get("bolus"), stored.get("requests")),
        *_suspensions(stored.get("suspension")),
        *_alarms(stored.get("alarms")),
    ]


_HISTORY_TABLES = ("cgm", "basal", "bolus", "events")


def compare_history(frames: dict[str, pd.DataFrame], older: dict[str, pd.DataFrame]) -> list[Finding]:
    """Hours of each pump that an older copy has rows for and this one has not.

    Tandem may no longer return everything it once did, so a new download can
    hold less than the files it replaces.
    """
    out = []
    for name in _HISTORY_TABLES:
        old, new = older.get(name), frames.get(name)
        if not _has(old, "timestamp", "pump_serial"):
            continue
        before = _pump_hours(old)
        now = _pump_hours(new) if _has(new, "timestamp", "pump_serial") else before[:0]
        out.append(_result(
            f"{name}: nothing the older copy had is gone", len(before.difference(now)), len(before),
            "Pump hours with rows in the older copy and none here. Keep the older copy.", serious=True,
        ))
    return out


def _pump_hours(df: pd.DataFrame) -> pd.MultiIndex:
    hour = pd.to_datetime(df["timestamp"], utc=True).dt.floor("h")
    return pd.MultiIndex.from_arrays([df["pump_serial"].astype(str), hour]).unique()


def render(findings: list[Finding]) -> str:
    """Counts only: safe to paste, since no reading or date is printed."""
    order = {"problem": 0, "look": 1, "skipped": 2, "ok": 3}
    lines = []
    for f in sorted(findings, key=lambda f: order[f.status]):
        share = f"  {f.count} of {f.out_of}" if f.out_of else ""
        lines.append(f"{f.status:<8} {f.check}{share}")
        if f.status != "ok":
            lines.append(f"         {f.meaning}")
    tally = {s: sum(f.status == s for f in findings) for s in order}
    lines.append("")
    lines.append(", ".join(f"{n} {s}" for s, n in tally.items() if n))
    return "\n".join(lines)
