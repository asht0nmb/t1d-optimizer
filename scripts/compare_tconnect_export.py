"""Check stored CGM and bolus rows against an official t:connect CSV export.

    uv run python scripts/compare_tconnect_export.py path/to/CSV_export.csv [--data data/processed]

Prints counts only: no readings, doses, dates or serials. The export itself
holds personal data and must never be committed.

Two habits of the export are allowed for. Amounts of 10 units or more are cut
to one decimal, and a bolus is listed at the time it was requested while the
stored row carries the time delivery finished.
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

CGM_TOLERANCE = pd.Timedelta(seconds=150)
MAX_DELIVERY = pd.Timedelta(minutes=10)


def parse_export(path: Path | str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return ``(cgm, bolus)`` with naive local times, dropping every other column."""
    tables: list[list[dict]] = []
    header: list[str] | None = None
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.reader(f):
            if not any(row):
                header = None
            elif "EventDateTime" in row or "CompletionDateTime" in row:
                header = row
                tables.append([])
            elif header is not None:
                tables[-1].append(dict(zip(header, row)))
    cgm = [r for t in tables for r in t if r.get("Readings (mg/dL)")]
    bolus = [r for t in tables for r in t if r.get("CompletionDateTime")]
    return (
        pd.DataFrame(
            {
                "t": pd.to_datetime([r["EventDateTime"] for r in cgm]),
                "bg": [float(r["Readings (mg/dL)"]) for r in cgm],
            }
        ).sort_values("t", ignore_index=True),
        pd.DataFrame(
            {
                "t": pd.to_datetime([r["CompletionDateTime"] for r in bolus]),
                "units": [float(r["InsulinDelivered"]) for r in bolus],
                "carbs": [float(r["CarbSize"] or 0) for r in bolus],
                "auto": [r["BolusType"] == "Auto" for r in bolus],
            }
        ).sort_values("t", ignore_index=True),
    )


def _local(ts: pd.Series, tz: str) -> pd.Series:
    return pd.to_datetime(ts, utc=True).dt.tz_convert(tz).dt.tz_localize(None)


def compare_cgm(official: pd.DataFrame, stored: pd.DataFrame, *, tz: str) -> dict[str, int]:
    s = pd.DataFrame({"t": _local(stored["timestamp"], tz), "bg_stored": stored["bg_mgdl"]})
    lo, hi = official["t"].min() - CGM_TOLERANCE, official["t"].max() + CGM_TOLERANCE
    s = s[s["t"].between(lo, hi)].astype({"bg_stored": float}).sort_values("t")
    unit = {"t": "datetime64[ns]"}
    official, s = official.astype(unit), s.astype(unit)
    how = {"on": "t", "tolerance": CGM_TOLERANCE, "direction": "nearest"}
    m = pd.merge_asof(official, s, **how).dropna(subset="bg_stored")
    back = pd.merge_asof(s, official, **how)
    diff = (m["bg"] - m["bg_stored"]).abs()
    return {
        "official": len(official),
        "stored": len(s),
        "official_matched": len(m),
        "stored_unmatched": int(back["bg"].isna().sum()),
        "equal": int((diff == 0).sum()),
        "within_5": int((diff <= 5).sum()),
    }


def compare_bolus(
    official: pd.DataFrame, bolus: pd.DataFrame, requests: pd.DataFrame | None, *, tz: str
) -> dict[str, int]:
    """One-to-one matches on time and delivered units, in time order."""
    s = bolus.assign(t=_local(bolus["timestamp"], tz))
    s = s[s["t"].between(official["t"].min(), official["t"].max() + MAX_DELIVERY)]
    labelled = requests is not None and not requests.empty
    if labelled:
        keys = ["pump_serial", "bolus_id"]
        extra = requests[[*keys, "carbs_g", "bolus_source"]].drop_duplicates(keys)
        s = s.merge(extra, on=keys, how="left")
    s = s.sort_values("t", ignore_index=True)
    units = s["insulin_units"].astype(float)

    free = pd.Series(True, index=s.index)
    pairs = []
    for row in official.itertuples():
        tolerance = 0.11 if row.units >= 10 else 0.011
        delay = s["t"] - row.t
        hit = s.index[
            free
            & (delay >= pd.Timedelta(0))
            & (delay <= MAX_DELIVERY)
            & ((units - row.units).abs() <= tolerance)
        ]
        if len(hit):
            free[hit[0]] = False
            pairs.append((row, s.loc[hit[0]]))
    out = {
        "official": len(official),
        "stored": len(s),
        "matched": len(pairs),
        "stored_unmatched": int(free.sum()),
        "stored_unmatched_zero_units": int((free & (units < 0.01)).sum()),
    }
    if labelled:
        carbs = [abs(o.carbs - (0.0 if pd.isna(r["carbs_g"]) else r["carbs_g"])) < 0.5 for o, r in pairs]
        out["carbs_equal"] = int(sum(carbs))
        out["auto_label_equal"] = sum(o.auto == (r["bolus_source"] == "auto") for o, r in pairs)
    return out


def main() -> int:
    from core.storage import ParquetStorage
    from detection.config import load_config

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("export", type=Path)
    parser.add_argument("--data", type=Path, default=Path("data/processed"))
    args = parser.parse_args()

    tz = load_config().timezone
    storage = ParquetStorage(root=args.data)
    cgm, bolus = parse_export(args.export)
    print("CGM  ", compare_cgm(cgm, storage.read_all_table("cgm"), tz=tz))
    print("Bolus", compare_bolus(
        bolus, storage.read_all_table("bolus"), storage.read_all_table("requests"), tz=tz))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
