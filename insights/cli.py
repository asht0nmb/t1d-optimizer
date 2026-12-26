"""Command-line entry points, called from ``main.py``."""

from __future__ import annotations

import datetime as dt
import json
import sys

from detection.config import load_config
from insights import ask, evaluate as evaluation, synthetic
from insights.config import InsightsConfig
from insights.models import ChatClient, PrivacyError
from insights.review import build_review, to_markdown


def _client(cfg: InsightsConfig, skip: bool = False) -> ChatClient | None:
    return None if skip or not cfg.model.base_url else ChatClient(cfg.model)


def review(args) -> int:
    config = load_config()
    cfg = InsightsConfig.from_app(config)
    end = dt.date.fromisoformat(args.end_date)
    if args.synthetic:
        if args.synthetic not in (*synthetic.PLANTED, *synthetic.NULLS):
            print(f"Unknown scenario. Choose from: {', '.join((*synthetic.PLANTED, *synthetic.NULLS))}",
                  file=sys.stderr)
            return 2
        size = synthetic.PLANTED.get(args.synthetic, ("", (0.0,)))[1][-1]
        source, origin = synthetic.patient(
            args.synthetic, size, seed=1, days=args.days, end_date=end), "synthetic"
    else:
        from pathlib import Path

        from core.storage import ParquetStorage

        source, origin = ParquetStorage(Path("data/processed")), "personal"
    client = _client(cfg, args.no_model)
    try:
        document = build_review(
            source, config=config, end_date=end, days=args.days, origin=origin,
            client=client if cfg.model.reword_findings else None,
        ).to_dict()
        if args.ask:
            answer = ask.ask(document, args.ask, client=client, model_config=cfg.model)
            print(answer.text)
            return 0
    except PrivacyError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(json.dumps(document, indent=2) if args.json else to_markdown(document))
    return 0


def evaluate(args) -> int:
    config = load_config()
    client = _client(InsightsConfig.from_app(config))
    result = evaluation.run(config, seeds=args.seeds, clients=[client] if client else [])
    print(json.dumps(result, indent=2) if args.json else evaluation.to_markdown(result))
    return 0
