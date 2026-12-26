"""Read data stored under the v4 names as v5.

Values are not changed, only their names. Columns v4 never stored come back
empty. A v5 frame passes through untouched, so readers can always call this.
"""

from __future__ import annotations

import pandas as pd

from core import alarm_registry
from core.bolus_labels import add_bolus_labels
from core.field_labels import FIELDS

__all__ = ["RENAMED", "relabel"]

RENAMED: dict[str, dict[str, str]] = {
    "cgm": {"sensor_timestamp": "received_timestamp"},
    "suspension": {
        "insulin_at_suspend": "cartridge_units_at_suspend",
        "alarm_id": "cause_id",
        "alarm_name": "cause_name",
    },
    "events": {"previous_mode": "previous_state"},
}

_EMPTY = {
    "float": "float64", "int": "Int64", "bool": "boolean", "text": "object",
    "json": "object", "wall": "datetime64[ns]", "ts": "datetime64[ns, UTC]",
}


def _suspension_cause(out: pd.DataFrame) -> pd.DataFrame:
    # v4 only ever looked for alarms, and stored the vendor's name.
    known = out["cause_id"].notna()
    out["cause_category"] = pd.Series("alarm", index=out.index, dtype="object").where(known, None)
    out["cause_name"] = pd.Series(
        [
            alarm_registry.canonical_name("alarm", int(i)) if ok else None
            for i, ok in zip(out["cause_id"], known)
        ],
        index=out.index, dtype="object",
    )
    if "pairing_status" not in out.columns:
        status = pd.Series("paired", index=out.index, dtype="object")
        status[out["resume_timestamp"].isna()] = "open"
        # v4 also set the flag on pairs over a day long.
        long = out["duration_minutes"] > 24 * 60
        status[out["pairing_suspect"].fillna(False).astype(bool) & ~long] = "replaced"
        out["pairing_status"] = status
    return out


def _alarm_names(out: pd.DataFrame) -> pd.DataFrame:
    pairs = out[["category", "alarm_id"]].drop_duplicates()
    specs = {
        (c, int(i)): alarm_registry.lookup(c, int(i))
        for c, i in pairs.itertuples(index=False, name=None)
    }
    keys = list(zip(out["category"], out["alarm_id"].astype(int)))
    out["alarm_name"] = [specs[k].name for k in keys]
    out["vendor_name"] = [specs[k].vendor_name for k in keys]
    return out


def relabel(name: str, df: pd.DataFrame) -> pd.DataFrame:
    """Return ``df`` with v5 names and every v5 column of table ``name``."""
    fields = FIELDS[name]
    if df.empty and not len(df.columns):
        return df
    old = {k: v for k, v in RENAMED.get(name, {}).items() if v not in df.columns}
    out = df.rename(columns=old).copy()
    if name == "suspension" and "cause_category" not in out.columns and "cause_id" in out.columns:
        out = _suspension_cause(out)
    if name == "alarms" and "vendor_name" not in out.columns and "alarm_id" in out.columns:
        out = _alarm_names(out)
    if name == "requests" and "has_meal" not in out.columns and "bolus_source" in out.columns:
        out = add_bolus_labels(out)
    if name == "cgm_gaps" and "kind" not in out.columns:
        # v4 rows are the pump's signal-loss alerts, not missing readings.
        out["kind"] = "signal_loss_alert"
    missing = {
        f.name: pd.Series(pd.NA if _EMPTY[f.kind] in ("Int64", "boolean") else None,
                          index=out.index, dtype=_EMPTY[f.kind])
        for f in fields if f.name not in out.columns
    }
    if missing:
        out = pd.concat([out, pd.DataFrame(missing, index=out.index)], axis=1)
    order = [f.name for f in fields]
    return out[[*order, *(c for c in out.columns if c not in order)]]
