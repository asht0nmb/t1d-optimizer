"""Tables that combine many pump events into one row.

A suspension needs its suspend and its resume, and a gap needs the reading
before it and after it. Building them inside one fetch window left intervals
open or dropped their second half. Everything here therefore takes the full
history of one pump, and the stored table is replaced as a whole.

Decision records: ``docs/decisions/0007-suspensions.md``,
``0008-cgm-gaps.md`` and ``0009-site-changes-and-sessions.md``.
"""

from __future__ import annotations

import json
from typing import Any

import pandas as pd

from core.alarm_registry import DELIVERY_STOPPED_ID, canonical_name
from core.field_labels import FIELDS
from core.pump_clock import ClockChange, PumpClock, build_segments, changes_from_frame, true_times
from core.relabel import relabel
from core.schema import DERIVED_TABLES, TABLES
from core.storage.protocol import Storage

from .enrich import BATTERY_SHUTDOWN, build_site_issues_df, enrich_events_df

__all__ = [
    "SOURCE_TABLES",
    "derive_cgm_gaps",
    "derive_cgm_sessions",
    "derive_site_changes",
    "derive_suspensions",
    "derive_tables",
    "known_clock_changes",
    "pump_clock",
    "rebuild_derived",
    "refresh_stored_rows",
    "upgrade_v4_frames",
]

# What the derived tables are computed from.
SOURCE_TABLES = ("cgm", "pumping_events", "events", "alarms", "basal")

# An alarm and the suspend it causes are logged together, seconds apart at most.
_CAUSE_WINDOW = pd.Timedelta(seconds=5)
_SUSPECT_MINUTES = 24 * 60


def _frame(table: str, rows: list[dict]) -> pd.DataFrame:
    fields = FIELDS[table]
    df = pd.DataFrame(rows, columns=[f.name for f in fields])
    for f in fields:
        if f.kind == "ts" and df[f.name].isna().all():
            df[f.name] = pd.to_datetime(df[f.name], utc=True)
    return df


def _usable(df: pd.DataFrame | None) -> bool:
    return df is not None and not df.empty


def _in_log_order(df: pd.DataFrame) -> pd.DataFrame:
    """The pump's log position, or its clock when positions are missing."""
    if "seqnum" in df.columns and df["seqnum"].notna().all():
        return df.sort_values("seqnum", kind="stable")
    return df.sort_values("timestamp", kind="stable")


def _instants(df: pd.DataFrame) -> pd.Series:
    """True instants when every row has one, otherwise the pump's clock."""
    if "timestamp_utc" in df.columns and df["timestamp_utc"].notna().all():
        return pd.to_datetime(df["timestamp_utc"], utc=True)
    return pd.to_datetime(df["timestamp"], utc=True)


def _minutes(start: Any, end: Any) -> float:
    if pd.isna(start) or pd.isna(end):
        return float("nan")
    return (end - start).total_seconds() / 60.0


# ---------------------------------------------------------------------------
# Suspensions
# ---------------------------------------------------------------------------

class _Causes:
    """Finds the alarm or malfunction behind a stop."""

    def __init__(self, alarms: pd.DataFrame | None) -> None:
        self.rows = pd.DataFrame()
        if _usable(alarms):
            active = alarms[
                (alarms["action"] == "activated")
                & alarms["category"].isin(["alarm", "malfunction"])
            ]
            self.rows = _in_log_order(active).sort_values("timestamp", kind="stable")
        self._at = (
            pd.DatetimeIndex(pd.to_datetime(self.rows["timestamp"], utc=True))
            if len(self.rows) else pd.DatetimeIndex([], tz="UTC")
        )

    def find(self, when: Any, reason: str) -> tuple[str | None, int | None, str | None]:
        none = (None, None, None)
        if reason not in ("alarm", "malfunction") or not len(self.rows):
            return none
        at = pd.Timestamp(when).tz_convert("UTC")
        lo = self._at.searchsorted(at - _CAUSE_WINDOW, side="left")
        hi = self._at.searchsorted(at + _CAUSE_WINDOW, side="right")
        near = self.rows.iloc[lo:hi]
        near = near[near["category"] == reason]
        if near.empty:
            return none
        # Alarm 23 means "delivery stopped"; its first parameter is the id of
        # the alarm that stopped it.
        stopped = near[near["alarm_id"] == DELIVERY_STOPPED_ID] if reason == "alarm" else near.iloc[:0]
        if len(stopped) and pd.notna(stopped.iloc[0]["param1"]):
            cause = int(stopped.iloc[0]["param1"])
        else:
            others = near[near["alarm_id"] != DELIVERY_STOPPED_ID] if reason == "alarm" else near
            if others.empty:
                return none
            cause = int(others.iloc[0]["alarm_id"])
        return reason, cause, canonical_name(reason, cause)


def derive_suspensions(
    pumping: pd.DataFrame | None, alarms: pd.DataFrame | None
) -> pd.DataFrame:
    """Pair each suspend with the resume that follows it in the pump's log.

    ``pairing_status``:

    * ``paired``: suspend, then resume
    * ``open``: no resume yet
    * ``replaced``: another suspend came first, so the row ends there and the
      next row carries on; the pump was stopped throughout
    * ``resume_only``: the suspend is not in the data, so the length is unknown
    """
    if not _usable(pumping):
        return _frame("suspension", [])
    causes = _Causes(alarms)
    rows: list[dict] = []
    current: dict | None = None

    def close(row: dict, end: dict | None, status: str) -> None:
        if end is not None:
            row["resume_timestamp"] = end["timestamp"]
            row["resume_timestamp_utc"] = end.get("timestamp_utc", pd.NaT)
        true_time = _minutes(row["suspend_timestamp_utc"], row["resume_timestamp_utc"])
        minutes = (
            _minutes(row["suspend_timestamp"], row["resume_timestamp"])
            if pd.isna(true_time) else true_time
        )
        row["duration_minutes"] = minutes
        row["pairing_status"] = status
        row["pairing_suspect"] = status == "replaced" or minutes > _SUSPECT_MINUTES
        rows.append(row)

    for event in _in_log_order(pumping).to_dict("records"):
        base = {
            "pump_serial": event["pump_serial"],
            "start_seqnum": event.get("seqnum"),
            "suspend_timestamp": event["timestamp"],
            "suspend_timestamp_utc": event.get("timestamp_utc", pd.NaT),
            "resume_timestamp": pd.NaT,
            "resume_timestamp_utc": pd.NaT,
            "suspend_reason": event.get("reason"),
            "cartridge_units_at_suspend": event.get("cartridge_units"),
        }
        if event["action"] == "suspended":
            if current is not None:
                close(current, event, "replaced")
            category, cause_id, name = causes.find(event["timestamp"], event["reason"])
            current = {
                **base, "cause_category": category, "cause_id": cause_id, "cause_name": name,
            }
        elif current is not None:
            close(current, event, "paired")
            current = None
        else:
            # The start is unknown, so both ends hold the resume and the
            # length stays empty.
            row = {**base, "suspend_reason": "unknown", "cartridge_units_at_suspend": None}
            close(row, None, "resume_only")
            row["resume_timestamp"] = event["timestamp"]
            row["resume_timestamp_utc"] = event.get("timestamp_utc", pd.NaT)
    if current is not None:
        close(current, None, "open")
    return _frame("suspension", rows)


# ---------------------------------------------------------------------------
# CGM gaps
# ---------------------------------------------------------------------------

# Most specific first. The first one found around a gap is its cause.
_GAP_ALERTS = (
    "cgm_sensor_failed", "cgm_transmitter_error", "cgm_failed_connection",
    "cgm_sensor_expired", "cgm_transmitter_expired", "cgm_replace_sensor",
    "cgm_temperature", "cgm_unavailable", "cgm_unavailable_alert",
    "cgm_error_alert_40", "cgm_error_alert_41", "cgm_error_alert_42",
    BATTERY_SHUTDOWN, "pump_reset_alarm",
)
_SIGNAL_LOSS = "cgm_out_of_range"


class _GapCauses:
    def __init__(self, alarms: pd.DataFrame | None, events: pd.DataFrame | None) -> None:
        parts = []
        if _usable(alarms):
            a = alarms[(alarms["action"] == "activated")
                       & alarms["alarm_name"].isin([*_GAP_ALERTS, _SIGNAL_LOSS])]
            parts.append(pd.DataFrame({"at": _instants(a), "name": a["alarm_name"]}))
        if _usable(events):
            s = events[(events["event_type"] == "cgm_session")]
            parts.append(pd.DataFrame({"at": _instants(s), "name": "sensor_session_change"}))
        found = pd.concat(parts) if parts else pd.DataFrame({"at": [], "name": []})
        found = found.sort_values("at", kind="stable")
        self._at = pd.DatetimeIndex(pd.to_datetime(found["at"], utc=True))
        self._names = found["name"].tolist()
        order = [*_GAP_ALERTS, "sensor_session_change", _SIGNAL_LOSS]
        self._rank = {name: i for i, name in enumerate(order)}

    def find(self, start: pd.Timestamp, end: pd.Timestamp) -> str:
        lo = self._at.searchsorted(start - pd.Timedelta(minutes=5), side="left")
        hi = self._at.searchsorted(end, side="right")
        names = self._names[lo:hi]
        return min(names, key=self._rank.__getitem__) if names else "unknown"


def derive_cgm_gaps(
    cgm: pd.DataFrame | None,
    alarms: pd.DataFrame | None,
    events: pd.DataFrame | None,
    config: dict,
    *,
    last_seen: pd.Timestamp | None = None,
    basal: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Stretches without readings, taken from the readings themselves.

    ``missing``: no reading was ever recorded. ``late``: the pump saw nothing
    at the time and the readings arrived by backfill, so Control-IQ could not
    act on them. A stretch that was partly filled in gets a row of each kind.
    ``last_seen`` is the pump's latest event; a gap still open then is ongoing.
    With ``basal``, a long gap in which the pump hardly logged any basal gets the
    cause ``pump_not_in_use``: the pump was in a drawer, not missing a sensor.
    """
    if not _usable(cgm):
        return _frame("cgm_gaps", [])
    limit = pd.Timedelta(minutes=config.get("min_minutes", 15))
    # A pump in use writes a basal row every five minutes.
    idle_length = pd.Timedelta(hours=config.get("idle_min_hours", 24))
    idle_share = config.get("idle_basal_share", 0.5)
    causes = _GapCauses(alarms, events)
    df = cgm.assign(_at=_instants(cgm)).sort_values("_at", kind="stable")
    late = df["backfilled"].fillna(False).astype(bool)
    serial = df["pump_serial"].iloc[0]
    late_at = pd.DatetimeIndex(df.loc[late, "_at"])
    rows: list[dict] = []

    basal_at = (
        pd.DatetimeIndex(_instants(basal).sort_values()) if _usable(basal) else None
    )

    def cause_of(lo: pd.Timestamp, hi: pd.Timestamp) -> str:
        if basal_at is not None and hi - lo >= idle_length:
            logged = basal_at.searchsorted(hi, "left") - basal_at.searchsorted(lo, "right")
            if logged < idle_share * ((hi - lo) / pd.Timedelta(minutes=5)):
                return "pump_not_in_use"
        return causes.find(lo, hi)

    def scan(readings: pd.DataFrame, kind: str) -> None:
        step = readings["_at"].diff()
        for i in (step >= limit).to_numpy().nonzero()[0]:
            before, after = readings.iloc[i - 1], readings.iloc[i]
            lo, hi = before["_at"], after["_at"]
            minutes = _minutes(lo, hi)
            if kind == "late":
                count = int(late_at.searchsorted(hi, "left") - late_at.searchsorted(lo, "right"))
                if count == 0:
                    continue
            else:
                count = max(round(minutes / 5) - 1, 0)
            rows.append({
                "pump_serial": serial, "start_ts": before["timestamp"],
                "end_ts": after["timestamp"], "kind": kind,
                "duration_minutes": minutes, "missing_readings": count,
                "cause": cause_of(lo, hi), "ongoing": False,
            })

    scan(df, "missing")
    scan(df[~late], "late")
    final = df.iloc[-1]
    if last_seen is not None and last_seen - final["_at"] >= limit:
        rows.append({
            "pump_serial": serial, "start_ts": final["timestamp"], "end_ts": pd.NaT,
            "kind": "missing", "duration_minutes": float("nan"),
            "missing_readings": None, "cause": cause_of(final["_at"], last_seen),
            "ongoing": True,
        })
    out = _frame("cgm_gaps", rows)
    # Two copies of one reading can leave two gaps with the same start.
    out = out.drop_duplicates(["pump_serial", "start_ts", "kind"], keep="last")
    return out.sort_values("start_ts", kind="stable").reset_index(drop=True)


# ---------------------------------------------------------------------------
# Sensor sessions and site changes
# ---------------------------------------------------------------------------

def _details(value: Any) -> dict:
    if isinstance(value, dict):
        return value
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


_SESSION_END_ALERTS = (
    "cgm_sensor_failed", "cgm_sensor_expired", "cgm_transmitter_expired",
    "cgm_transmitter_error", "cgm_replace_sensor", "cgm_grace_period_ending",
)


def derive_cgm_sessions(
    events: pd.DataFrame | None, alarms: pd.DataFrame | None
) -> pd.DataFrame:
    """One row per sensor session, with how long it ran and how it ended.

    A session with no logged stop keeps an empty end: the next sensor's start
    is not when this one stopped.
    """
    if not _usable(events):
        return _frame("cgm_sessions", [])
    log = _in_log_order(events[events["event_type"] == "cgm_session"])
    if log.empty:
        return _frame("cgm_sessions", [])
    ends = pd.DataFrame()
    if _usable(alarms):
        ends = alarms[(alarms["action"] == "activated")
                      & alarms["alarm_name"].isin(_SESSION_END_ALERTS)]
        ends = ends.assign(_at=_instants(ends))

    rows: list[dict] = []
    current: dict | None = None
    for event, at in zip(log.to_dict("records"), _instants(log)):
        info = _details(event["details"])
        if event["event_subtype"] in ("start", "join"):
            session = info.get("session_start_s", info.get("session_signature"))
            same = current is not None and (
                current["_action"] == "start" and event["event_subtype"] == "join"
                or session is not None and session == current["_session"]
            )
            if same:
                current["_action"] = event["event_subtype"]
                continue
            if current is not None:
                rows.append(current)
            current = {
                "pump_serial": event["pump_serial"], "start_seqnum": event.get("seqnum"),
                "started_at": event["timestamp"], "ended_at": pd.NaT,
                "sensor_type": info.get("sensor_type"),
                "_at": at, "_action": event["event_subtype"], "_session": session,
            }
        elif current is not None:
            current["ended_at"] = event["timestamp"]
            current["duration_days"] = _minutes(current["_at"], at) / 1440.0
            current["stop_reason_code"] = info.get("stop_reason_code")
            if len(ends):
                near = ends[(ends["_at"] >= at - pd.Timedelta(minutes=30))
                            & (ends["_at"] <= at + pd.Timedelta(minutes=5))]
                if len(near):
                    current["end_cause"] = near.iloc[-1]["alarm_name"]
            rows.append(current)
            current = None
    if current is not None:
        rows.append(current)
    return _frame("cgm_sessions", rows)


_SITE_KINDS = {
    frozenset({"cartridge", "tubing", "cannula"}): "full",
    frozenset({"cartridge", "tubing"}): "cartridge_and_tubing",
    frozenset({"cartridge", "cannula"}): "cartridge_and_cannula",
    frozenset({"tubing", "cannula"}): "tubing_and_cannula",
    frozenset({"cartridge"}): "cartridge_only",
    frozenset({"tubing"}): "tubing_only",
    frozenset({"cannula"}): "cannula_only",
}
_STEP_ORDER = {"cartridge": 0, "tubing": 1, "cannula": 2}


def derive_site_changes(events: pd.DataFrame | None, config: dict) -> pd.DataFrame:
    """Combine cartridge, tubing and cannula steps into one site change.

    Steps belong together while they follow in that order (a step may repeat)
    and no more than ``step_window_minutes`` apart.
    """
    if not _usable(events):
        return _frame("site_changes", [])
    log = _in_log_order(events[events["event_type"] == "site_change"])
    if log.empty:
        return _frame("site_changes", [])
    window = pd.Timedelta(minutes=config.get("step_window_minutes", 60))
    groups: list[list[tuple[dict, pd.Timestamp]]] = []
    for event, at in zip(log.to_dict("records"), _instants(log)):
        if groups:
            last, last_at = groups[-1][-1]
            in_order = _STEP_ORDER[event["event_subtype"]] >= _STEP_ORDER[last["event_subtype"]]
            if in_order and pd.Timedelta(0) <= at - last_at <= window:
                groups[-1].append((event, at))
                continue
        groups.append([(event, at)])

    rows = []
    for group in groups:
        steps = [e for e, _ in group]
        names = [e["event_subtype"] for e in steps]

        def total(step: str) -> float:
            sizes = [_details(e["details"]).get("prime_size") for e in steps
                     if e["event_subtype"] == step]
            sizes = [s for s in sizes if s is not None]
            return float(sum(sizes)) if sizes else float("nan")

        fills = [_details(e["details"]).get("insulin_volume") for e in steps
                 if e["event_subtype"] == "cartridge"]
        rows.append({
            "pump_serial": steps[0]["pump_serial"], "start_seqnum": steps[0].get("seqnum"),
            "started_at": steps[0]["timestamp"], "completed_at": steps[-1]["timestamp"],
            "steps": ",".join(dict.fromkeys(names)),
            "kind": _SITE_KINDS[frozenset(names)],
            "cartridge_units": fills[-1] if fills else None,
            "tubing_units": total("tubing"), "cannula_units": total("cannula"),
            "forced_by_alarm": all(e.get("forced_by_alarm") is True for e in steps),
        })
    return _frame("site_changes", rows)


# ---------------------------------------------------------------------------
# All of them
# ---------------------------------------------------------------------------

def _last_seen(frames: dict[str, pd.DataFrame]) -> pd.Timestamp | None:
    """Latest sign that the pump was running."""
    basal = frames.get("basal")
    return _instants(basal).max() if _usable(basal) else None


def _derive_one_pump(frames: dict[str, pd.DataFrame], config: dict) -> dict[str, pd.DataFrame]:
    events, alarms = frames.get("events"), frames.get("alarms")
    out: dict[str, pd.DataFrame] = {}
    if frames.get("pumping_events") is not None:
        out["suspension"] = derive_suspensions(frames["pumping_events"], alarms)
    if frames.get("cgm") is not None:
        out["cgm_gaps"] = derive_cgm_gaps(
            frames["cgm"], alarms, events, config.get("cgm_gaps", {}),
            last_seen=_last_seen(frames), basal=frames.get("basal"),
        )
    if events is not None:
        out["cgm_sessions"] = derive_cgm_sessions(events, alarms)
        out["site_changes"] = derive_site_changes(events, config.get("site_changes", {}))
    if alarms is not None:
        out["site_issues"] = build_site_issues_df(
            alarms,
            events if events is not None else pd.DataFrame(),
            config.get("site_change_detection", {}),
        )
    return out


def derive_tables(frames: dict[str, pd.DataFrame], config: dict) -> dict[str, pd.DataFrame]:
    """Derive every combined table the given frames allow, pump by pump."""
    given = {n: frames[n] for n in SOURCE_TABLES if frames.get(n) is not None}
    serials = sorted({
        s for df in given.values() if "pump_serial" in df.columns
        for s in df["pump_serial"].dropna().unique()
    })
    if len(serials) <= 1:
        return _derive_one_pump(given, config)
    parts = [
        _derive_one_pump(
            {n: df[df["pump_serial"] == s] if "pump_serial" in df.columns else df
             for n, df in given.items()},
            config,
        )
        for s in serials
    ]
    return {
        name: pd.concat([p[name] for p in parts if len(p[name])], ignore_index=True)
        if any(len(p[name]) for p in parts) else parts[0][name]
        for name in parts[0]
    }


def upgrade_v4_frames(frames: dict[str, pd.DataFrame], config: dict) -> dict[str, pd.DataFrame]:
    """Bring frames stored before v5 as close to v5 as they can get.

    Renames everything, finds the real cause of each suspension, and rebuilds
    gaps, sessions and site changes. Fields v4 never stored stay empty. Frames
    that are already v5 come back unchanged.
    """
    out = {n: relabel(n, df) if n in FIELDS else df for n, df in frames.items()}
    suspension, alarms = out.get("suspension"), out.get("alarms")
    if _usable(suspension) and suspension["start_seqnum"].isna().all() and _usable(alarms):
        by_pump = {s: _Causes(a) for s, a in alarms.groupby("pump_serial")}
        found = [
            by_pump[s].find(t, r) if s in by_pump else (None, None, None)
            for s, t, r in zip(
                suspension["pump_serial"], suspension["suspend_timestamp"],
                suspension["suspend_reason"],
            )
        ]
        names = ["cause_category", "cause_id", "cause_name"]
        out["suspension"] = suspension.assign(
            **{n: [f[i] for f in found] for i, n in enumerate(names)}
        )
    gaps = out.get("cgm_gaps")
    if not _usable(gaps) or (gaps["kind"] == "signal_loss_alert").all():
        sources = {n: out[n] for n in ("cgm", "events", "alarms", "basal") if _usable(out.get(n))}
        out.update(derive_tables(sources, config))
    return out


def known_clock_changes(
    storage: Storage, pump_serial: str, fetched: list[ClockChange]
) -> list[ClockChange]:
    """Stored clock changes plus the ones just fetched.

    Tandem currently sends the pump's whole clock history with every window.
    Reading the stored ones as well keeps true times right if that changes.
    """
    stored = storage.read_all_table("pump_clock_changes")
    if not stored.empty:
        stored = stored[stored["pump_serial"] == pump_serial]
    merged = {c.seqnum: c for c in [*changes_from_frame(stored), *fetched]}
    return [merged[k] for k in sorted(merged)]


def pump_clock(changes: list[ClockChange], config: dict | None) -> PumpClock:
    """The clock for one pump, with the home time zone and tolerances in config."""
    cfg = (config or {}).get("ingestion", {})
    home = cfg.get("timezone")
    return PumpClock(build_segments(
        changes, home or "UTC",
        snap_minutes=cfg.get("clock_snap_minutes", 15),
        snap_tolerance_minutes=cfg.get("clock_snap_tolerance_minutes", 10),
    ), home)


def _complete_boluses(stored: pd.DataFrame, new: pd.DataFrame) -> pd.DataFrame | None:
    """Stored boluses with later extended parts added, or None if none changed.

    An extended bolus ends twice. When the first part was stored before the
    second was logged, the stored row is short by the second part.
    """
    later = new[new["extended_units"].notna()].set_index("bolus_id")
    short = stored["extended_units"].isna() & stored["bolus_id"].isin(later.index)
    if not short.any():
        return None
    out = stored.copy()
    for i in out.index[short]:
        row = later.loc[out.at[i, "bolus_id"]]
        both = row["insulin_units"] > row["extended_units"]
        for col in ("insulin_units", "insulin_requested"):
            # A window that starts between the parts holds only the second.
            out.at[i, col] = row[col] if both else out.at[i, col] + row[col]
        for col in ("extended_units", "iob_at_completion", "completion_status"):
            out.at[i, col] = row[col]
    return out


def refresh_stored_rows(
    storage: Storage,
    pump_serial: str,
    new: dict[str, pd.DataFrame],
    changes: list[ClockChange],
    config: dict | None,
) -> list[str]:
    """Correct rows stored earlier that new events say more about.

    Rows are otherwise only ever added. Two things need more than that: a clock
    change can move the true time of older rows, and an extended bolus can end
    after its first part was stored. Call this before storing ``new``. Returns
    the tables that were rewritten.
    """
    def read(name: str) -> pd.DataFrame:
        return storage.read_table(name, since=_BEGINNING, until=_END, pump_serial=pump_serial)

    rewritten = []
    bolus = new.get("bolus")
    if _usable(bolus) and bolus["extended_units"].notna().any():
        stored = read("bolus")
        fixed = _complete_boluses(stored, bolus) if not stored.empty else None
        if fixed is not None:
            storage.replace_pump_rows("bolus", pump_serial, fixed)
            rewritten.append("bolus")

    known = read("pump_clock_changes")
    before = pump_clock(changes_from_frame(known), config)
    after = pump_clock(changes, config)
    if before.segments == after.segments:
        return rewritten
    for name in TABLES:
        fields = {f.name for f in FIELDS[name]}
        if name in DERIVED_TABLES or not {"seqnum", "timestamp_utc"} <= fields:
            continue
        stored = read(name)
        if stored.empty:
            continue
        stored["timestamp_utc"] = true_times(stored, before, after)
        storage.replace_pump_rows(name, pump_serial, stored)
        rewritten.append(name)
    # Last, so that a stopped run starts over instead of leaving a mixture.
    if not known.empty:
        storage.replace_pump_rows("pump_clock_changes", pump_serial, new["pump_clock_changes"])
        rewritten.append("pump_clock_changes")
    return rewritten


_BEGINNING = pd.Timestamp("2000-01-01", tz="UTC")
_END = pd.Timestamp("2100-01-01", tz="UTC")


def rebuild_derived(storage: Storage, pump_serial: str, config: dict) -> dict[str, int]:
    """Recompute one pump's derived tables from everything stored for it."""
    frames = {
        name: storage.read_table(
            name, since=_BEGINNING, until=_END, pump_serial=pump_serial
        )
        for name in SOURCE_TABLES
    }
    frames = {n: df for n, df in frames.items() if not df.empty}
    if "events" in frames:
        frames["events"] = enrich_events_df(
            frames["events"], frames.get("alarms"), config.get("site_change_detection", {})
        )
    derived = _derive_one_pump(frames, config)
    counts = {}
    for name in DERIVED_TABLES:
        assert name in TABLES
        # A table whose source is empty is left alone rather than wiped.
        if name in derived:
            storage.replace_pump_rows(name, pump_serial, derived[name])
            counts[name] = len(derived[name])
    return counts
