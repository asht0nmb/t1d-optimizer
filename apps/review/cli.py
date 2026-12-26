"""``main.py review``: export a review bundle and open the web dashboard.

Personal reviews are written under ``data/``, which git ignores, and the
dashboard is bound to 127.0.0.1. Nothing leaves this computer.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any

from apps.review.bundle import build_bundle
from apps.review.synthetic import build_tables
from detection.config import load_config
from ingestion.pipeline_version import PIPELINE_VERSION

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "apps" / "web"
DEMO_FILE = WEB / "demo" / "review.synthetic.json"
PERSONAL_FILE = ROOT / "data" / "review" / "review.json"
# A fixed stamp, so rebuilding the demo changes the file only when data changes.
DEMO_STAMP = dt.datetime(2026, 2, 2, 14, 0, tzinfo=dt.timezone.utc)


def _findings(source: Any, config: Any, end_date: dt.date, days: int, origin: str) -> dict | None:
    """Findings from the insights package, or None when it isn't installed."""
    try:
        from insights.review import build_review
    except ModuleNotFoundError as error:
        if (error.name or "").split(".")[0] != "insights":
            raise
        return None
    return build_review(source, config=config, end_date=end_date, days=days, origin=origin).to_dict()


def export(source: Any, *, origin: str, end_date: dt.date | None, days: int,
           generated_at: dt.datetime | None = None) -> dict:
    config = load_config()
    bundle = build_bundle(source, config=config, end_date=end_date, days=days,
                          origin=origin, generated_at=generated_at)
    last = dt.date.fromisoformat(bundle["period"]["end"])
    bundle["findings"] = _findings(source, config, last, days, origin)
    return bundle


def write(bundle: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(bundle, separators=(",", ":"), allow_nan=False) + "\n", encoding="utf-8")


def _stale_build() -> bool:
    """True when the web app has changed since it was last built."""
    marker = WEB / ".next" / "BUILD_ID"
    if not marker.exists():
        return True
    built = marker.stat().st_mtime
    sources = [p for name in ("app", "components", "lib") for p in (WEB / name).rglob("*") if p.is_file()]
    sources += [p for p in WEB.iterdir() if p.is_file()]
    return any(p.stat().st_mtime > built for p in sources)


def _open_when_ready(port: int) -> None:
    for _ in range(60):
        with socket.socket() as probe:
            probe.settimeout(0.5)
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                webbrowser.open(f"http://127.0.0.1:{port}")
                return
        time.sleep(0.5)


def _serve(env: dict[str, str], port: int) -> int:
    npm = shutil.which("npm")
    if npm is None:
        print("Node.js is needed to open the dashboard. Install it from https://nodejs.org", file=sys.stderr)
        return 1
    if not (WEB / "node_modules").exists():
        print("Installing the web packages (first run only)...")
        if subprocess.run([npm, "ci"], cwd=WEB).returncode:
            return 1
    # The hosted pages read these when they load. Review mode never uses them.
    settings = {
        "NEXT_PUBLIC_SUPABASE_URL": "http://localhost",
        "NEXT_PUBLIC_SUPABASE_ANON_KEY": "unused",
        "NEXT_TELEMETRY_DISABLED": "1",
        **os.environ,
        **env,
        # A .env.local pulled from Vercel would otherwise look like a deployment.
        "VERCEL": "",
        "VERCEL_ENV": "",
    }
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", port)) == 0:
            print(f"Port {port} is in use. Pick another, for example --port {port + 1}", file=sys.stderr)
            return 1
    try:
        if _stale_build():
            print("Building the dashboard (about a minute, only after a change)...")
            if subprocess.run([npm, "run", "build"], cwd=WEB, env=settings).returncode:
                return 1
        print(f"Opening http://127.0.0.1:{port} (press Ctrl+C to stop)")
        threading.Thread(target=_open_when_ready, args=(port,), daemon=True).start()
        return subprocess.run([npm, "run", "start", "--", "-H", "127.0.0.1", "-p", str(port)], cwd=WEB, env=settings).returncode
    except KeyboardInterrupt:
        return 0


def run(args: argparse.Namespace) -> int:
    if args.write_demo:
        write(export(build_tables(), origin="synthetic", end_date=None, days=28, generated_at=DEMO_STAMP), DEMO_FILE)
        print(f"Wrote {DEMO_FILE.relative_to(ROOT)}")
        return 0
    if args.demo:
        # An exported personal review must not take precedence over the demo.
        return _serve({"T1D_DEMO": "1", "T1D_REVIEW_FILE": ""}, args.port)

    from apps.local.data import load_view_frames
    from core.storage.parquet import ParquetStorage
    from ingestion.storage import PROCESSED_DIR, UPGRADED_DIR

    storage = ParquetStorage(ROOT / PROCESSED_DIR)
    frames = load_view_frames(storage, view="enriched")
    saved = storage.get_pipeline_version()
    if frames["cgm"].empty:
        print(f"No pump data found in {PROCESSED_DIR}. Try the demo: uv run python main.py review --demo", file=sys.stderr)
        return 1
    end = dt.date.fromisoformat(args.end) if args.end else None
    bundle = export(frames, origin="personal", end_date=end, days=args.days)
    bundle["data_version"] = dict(saved=saved, current=PIPELINE_VERSION,
                                  relabelled=PROCESSED_DIR == UPGRADED_DIR)
    write(bundle, PERSONAL_FILE)
    if saved != PIPELINE_VERSION:
        print(f"Note: {PROCESSED_DIR} was saved in format {saved or 'unknown'} and the current format is "
              f"{PIPELINE_VERSION}. Newer fields such as carb ratio are blank until a new download"
              + (", but the labels are corrected." if PROCESSED_DIR == UPGRADED_DIR
                 else ". Correct the labels now with: uv run python main.py upgrade"))
    print(f"Wrote {PERSONAL_FILE.relative_to(ROOT)}")
    if args.open:
        return _serve({"T1D_REVIEW_FILE": str(PERSONAL_FILE)}, args.port)
    print("Open it with: uv run python main.py review --open")
    return 0
