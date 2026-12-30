"""T1D Engine entry point."""

import argparse
import datetime
import logging
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def _fetching(step):
    """Run a fetch; a refusal or a gap is a message and a failed exit."""
    from ingestion.fetch import IncompleteFetchError, StaleDataError

    try:
        return step()
    except (IncompleteFetchError, StaleDataError) as e:
        sys.exit(str(e))


def main():
    parser = argparse.ArgumentParser(description="T1D Engine — diabetes data intelligence")
    sub = parser.add_subparsers(dest="command")

    fetch_parser = sub.add_parser("fetch", help="Full fetch from all pumps (additive)")
    fetch_parser.add_argument("--clean", action="store_true", help="Start data/processed/ again; the old files are kept in a dated folder beside it")

    sub.add_parser("update", help="Incremental update (new data since last fetch)")

    day_parser = sub.add_parser("fetch-day", help="Fetch a single day from the active pump")
    day_parser.add_argument("--date", required=True, help="Date to fetch (YYYY-MM-DD)")

    check_parser = sub.add_parser("check", help="Sanity check a specific date")
    check_parser.add_argument("--date", required=True, help="Date to check (YYYY-MM-DD)")
    check_parser.add_argument(
        "--view",
        choices=["original", "enriched"],
        default="original",
        help=(
            "Data projection: 'original' (default) hides enrichment-only "
            "columns/sections for stable pre-enrichment output; 'enriched' "
            "adds bolus_category, override_delta, forced_by_alarm, site_issues, "
            "and cgm_gaps sections (backfilled in memory if missing on disk)."
        ),
    )

    viz_parser = sub.add_parser("viz", help="Visualize a day's data")
    viz_parser.add_argument("--date", required=True, help="Date to visualize (YYYY-MM-DD)")
    viz_parser.add_argument(
        "--view",
        choices=["original", "enriched"],
        default="original",
        help=(
            "Data projection: 'original' (default) draws the historical panels "
            "with alarm-derived CGM OOR shading; 'enriched' uses cgm_gaps spans "
            "(no double-draw), marks forced site changes, annotates bolus "
            "categories, and shades site_issues windows."
        ),
    )

    sub.add_parser(
        "doctor",
        help="Diagnose pipeline health (version, parquet presence, stacking)",
    )

    metrics_parser = sub.add_parser("metrics", help="Print the metric suite for a period")
    metrics_parser.add_argument("--days", type=int, default=14, help="Length of the period (default 14)")
    metrics_parser.add_argument(
        "--end", type=datetime.date.fromisoformat, help="Last day (default: last full day stored)"
    )
    metrics_parser.add_argument(
        "--compare", action="store_true", help="Also compare with the period just before"
    )
    metrics_parser.add_argument(
        "--explain", action="store_true", help="Say what each metric means"
    )

    upgrade_parser = sub.add_parser(
        "upgrade",
        help="Relabel stored files to the current layout, in a new folder, without a download",
    )
    upgrade_parser.add_argument("--from", dest="source", default="data/processed")
    upgrade_parser.add_argument("--to", dest="target", default="data/upgraded")

    rebuild_parser = sub.add_parser(
        "rebuild",
        help="Build every table again from the archived raw pump log (data/raw), in a new folder",
    )
    rebuild_parser.add_argument("--from", dest="source", default="data/raw")
    rebuild_parser.add_argument("--to", dest="target", default="data/rebuilt")

    audit_parser = sub.add_parser(
        "audit", help="Check stored data for missing, doubled or unlabelled rows (prints counts only)",
    )
    audit_parser.add_argument("--data", default="data/processed", help="Folder to check")
    audit_parser.add_argument("--against", help="Older folder: also count hours it has that --data lacks")
    audit_parser.add_argument("--json", action="store_true", help="Print the results as JSON")

    dashboard_parser = sub.add_parser(
        "dashboard",
        help="Launch the local Streamlit dashboard (apps/local)",
    )

    review_parser = sub.add_parser(
        "review",
        help="Export a review of recent weeks and open it in the web dashboard",
    )
    review_parser.add_argument("--demo", action="store_true", help="Open the synthetic demo instead of your own data")
    review_parser.add_argument("--end", help="Last day of the review (YYYY-MM-DD). Default: the last day with readings")
    review_parser.add_argument("--days", type=int, default=28, help="Length of the review in days (default 28)")
    review_parser.add_argument("--open", action="store_true", help="Start the dashboard on this computer after exporting")
    review_parser.add_argument("--port", type=int, default=3000, help="Port for the dashboard (default 3000)")
    review_parser.add_argument("--write-demo", action="store_true", help="Rebuild the committed synthetic review file")

    insights_parser = sub.add_parser(
        "insights", help="Recurring patterns over a period, each traced to its numbers"
    )
    insights_parser.add_argument("--end-date", required=True, help="Last day to include (YYYY-MM-DD)")
    insights_parser.add_argument("--days", type=int, default=28, help="Days to include (default 28)")
    insights_parser.add_argument("--synthetic", metavar="SCENARIO", help="Use a made-up patient instead of stored data")
    insights_parser.add_argument("--ask", metavar="QUESTION", help="Answer a question from the review")
    insights_parser.add_argument("--json", action="store_true", help="Print the document as JSON")
    insights_parser.add_argument("--no-model", action="store_true", help="Ignore insights.model in the config")

    eval_parser = sub.add_parser(
        "insights-eval", help="Score the insights layer on made-up patients"
    )
    eval_parser.add_argument("--seeds", type=int, default=20, help="Patients per scenario (default 20)")
    eval_parser.add_argument("--json", action="store_true", help="Print full results as JSON")

    reading = {
        "check": check_parser, "viz": viz_parser, "metrics": metrics_parser,
        "dashboard": dashboard_parser, "review": review_parser, "insights": insights_parser,
    }
    for reader in reading.values():
        reader.add_argument(
            "--data",
            help="Folder to read (default: data/upgraded when it is newer than data/processed, which is in an older format)",
        )

    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(name)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )

    if args.command in reading:
        from ingestion import storage

        # Every reader below goes through this one setting.
        chosen = Path(args.data) if args.data else storage.reading_dir()
        if chosen != storage.PROCESSED_DIR:
            print(f"Reading {chosen}", file=sys.stderr)
        storage.PROCESSED_DIR = chosen

    if args.command == "fetch":
        from ingestion import run_full_fetch
        kept = _fetching(lambda: run_full_fetch(clean=args.clean))
        if kept:
            print(f"Kept the previous files in {kept}. To see whether anything they had is missing now:")
            print(f"  uv run python main.py audit --against {kept}")

    elif args.command == "update":
        from ingestion import run_incremental_fetch
        _fetching(run_incremental_fetch)

    elif args.command == "fetch-day":
        from ingestion import run_day_fetch
        _fetching(lambda: run_day_fetch(args.date))

    elif args.command == "check":
        from scripts.sanity_check import sanity_check
        sanity_check(args.date, view=args.view)

    elif args.command == "viz":
        from scripts.daily_viz import daily_viz
        daily_viz(args.date, view=args.view)

    elif args.command in ("upgrade", "rebuild", "audit"):
        from ingestion import cli
        sys.exit(getattr(cli, args.command)(args))

    elif args.command == "doctor":
        from scripts.doctor import doctor
        doctor()

    elif args.command in ("insights", "insights-eval"):
        from insights import cli
        sys.exit(cli.review(args) if args.command == "insights" else cli.evaluate(args))

    elif args.command == "metrics":
        from core.storage import ParquetStorage
        from detection.config import load_config
        from scripts.metrics_report import build, render

        try:
            suite, comparison = build(
                ParquetStorage(root=storage.PROCESSED_DIR), load_config(),
                end=args.end, days=args.days, compare=args.compare,
            )
        except ValueError as e:
            sys.exit(f"metrics: {e}")
        print(render(suite, comparison, explain=args.explain))

    elif args.command == "dashboard":
        import os
        import subprocess

        try:
            import streamlit  # noqa: F401
        except ImportError:
            print(
                "Streamlit is not installed. Run: uv sync --group local",
                file=sys.stderr,
            )
            sys.exit(1)

        app = Path(__file__).resolve().parent / "apps" / "local" / "app.py"
        subprocess.run(
            [sys.executable, "-m", "streamlit", "run", str(app)],
            check=True,
            env={**os.environ, "T1D_DATA_DIR": str(storage.PROCESSED_DIR.resolve())},
        )

    elif args.command == "review":
        from apps.review.cli import run
        sys.exit(run(args))

    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
