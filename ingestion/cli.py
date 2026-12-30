"""``main.py upgrade``, ``rebuild`` and ``audit``."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from core.data_audit import audit as run_audit
from core.data_audit import compare_history, render

from . import storage
from .enrich import load_config
from .fetch import rebuild_from_archive
from .raw_log import RawArchive
from .upgrade import read_frames, upgrade_files, upgrade_frames


def upgrade(args) -> int:
    try:
        counts = upgrade_files(Path(args.source), Path(args.target), load_config())
    except (FileNotFoundError, FileExistsError) as e:
        print(f"upgrade: {e}", file=sys.stderr)
        return 1
    print(f"{'table':<20}{'before':>9}{'after':>9}")
    for name, (before, after) in counts.items():
        print(f"{name:<20}{before:>9}{after:>9}")
    print(f"\nWrote {args.target}. {args.source} is unchanged.")
    print("check, viz, metrics, insights, review and dashboard now read it.")
    print(f"Check it with: uv run python main.py audit --data {args.target}")
    return 0


def rebuild(args) -> int:
    target, archive = Path(args.target), RawArchive(args.source)
    if not archive.serials():
        print(f"rebuild: no archived pump log in {args.source}. `main.py fetch` saves one.", file=sys.stderr)
        return 1
    if target.exists() and any(target.iterdir()):
        print(f"rebuild: {target} already has files; move them away first", file=sys.stderr)
        return 1
    previous, storage.PROCESSED_DIR = storage.PROCESSED_DIR, target
    try:
        built = rebuild_from_archive(archive, load_config())
    finally:
        storage.PROCESSED_DIR = previous
    print(f"Built {len(built)} pump(s) into {target}.")
    print("pump_settings is not in the log, so it is not built here. `main.py fetch` stores it.")
    return 0


def audit(args) -> int:
    """Exit status 1 when a check finds a problem, so a script can stop on it."""
    frames = read_frames(Path(args.data))
    if not frames:
        print(f"audit: no table files in {args.data}", file=sys.stderr)
        return 1
    config = load_config()
    findings = run_audit(
        upgrade_frames(frames, config),
        max_hold_minutes=config["metrics"]["basal_max_hold_minutes"],
        repeated_hour_commands=config["metrics"]["repeated_hour_commands"],
    )
    if args.against:
        older = read_frames(Path(args.against))
        if not older:
            print(f"audit: no table files in {args.against}", file=sys.stderr)
            return 1
        findings += compare_history(frames, older)
    print(json.dumps([f.to_dict() for f in findings], indent=1) if args.json else render(findings))
    return int(any(f.status == "problem" for f in findings))
