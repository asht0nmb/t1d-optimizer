"""Measure the insights layer on made-up patients.

Four questions, each answered with counts:
1. Are planted patterns found, and at what size?
2. How often is something reported when nothing was planted?
3. Does the checker stop bad sentences and let good ones through?
4. How does a given model do at wording findings and matching questions?

Run with ``uv run python main.py insights-eval``.
"""

from __future__ import annotations

import datetime as dt
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

from insights import ask, narrate, patterns, synthetic, tables, verify
from insights.config import InsightsConfig
from insights.models import ModelClient
from insights.review import build_review

END = dt.date(2026, 6, 28)
_TESTS = Path(__file__).resolve().parents[1] / "tests" / "insights"
# All but questions.json were written by someone who hadn't seen the code. Each
# was then used to improve it, so they now guard against regressions. The scores
# from before that are in docs/operating_docs/INSIGHTS.md.
SENTENCES = (_TESTS / "blind_sentences.json", _TESTS / "heldout_sentences.json",
             _TESTS / "fresh_sentences.json")
QUESTIONS = (_TESTS / "questions.json", _TESTS / "heldout_questions.json",
             _TESTS / "fresh_questions.json", _TESTS / "fresh_questions_2.json")


def _find(args) -> tuple[list[str], list[str]]:
    """Ids reported, and ids only noted as small but consistent."""
    scenario, size, seed, cfg = args
    frames = tables.load(
        synthetic.patient(scenario, size, seed=seed, end_date=END), end_date=END, days=28, tz=cfg.tz
    )
    result = patterns.find_patterns(frames, cfg, window="")
    return [f.candidate.id for f in result.findings], result.small


def score_detection(config: Any, *, seeds: int = 20, workers: int = 4) -> dict:
    """How often each planted pattern is found, and what else turns up."""
    cfg = InsightsConfig.from_app(config)
    jobs = [(s, z, seed, cfg) for s, (_, sizes) in synthetic.PLANTED.items()
            for z in sizes for seed in range(seeds)]
    jobs += [(s, 0.0, seed, cfg) for s in synthetic.NULLS for seed in range(seeds)]
    with ProcessPoolExecutor(workers) as pool:
        results = list(pool.map(_find, jobs, chunksize=8))
    planted, nulls = [], []
    for i in range(0, len(jobs), seeds):
        scenario, size, *_ = jobs[i]
        ids = [found for found, _ in results[i:i + seeds]]
        small = [noted for _, noted in results[i:i + seeds]]
        if scenario in synthetic.PLANTED:
            target = synthetic.PLANTED[scenario][0]
            others = Counter(x for run in ids for x in run if x != target)
            planted.append({"scenario": scenario, "size": size, "target": target, "runs": seeds,
                            "found": sum(target in run for run in ids),
                            "noted": sum(target in run for run in small), "others": dict(others)})
        else:
            nulls.append({"scenario": scenario, "runs": seeds,
                          "with_any_finding": sum(bool(run) for run in ids),
                          "with_any_note": sum(bool(run) for run in small),
                          "findings": dict(Counter(x for run in ids for x in run))})
    return {"planted": planted, "nulls": nulls}


def reference_findings(config: Any) -> dict[str, patterns.Candidate]:
    """One example of every kind of finding, keyed by id."""
    cfg = InsightsConfig.from_app(config)
    out = {}
    for scenario, (target, sizes) in synthetic.PLANTED.items():
        for seed in range(10):
            frames = tables.load(synthetic.patient(scenario, sizes[-1], seed=seed, end_date=END),
                                 end_date=END, days=28, tz=cfg.tz)
            hits = patterns.find_patterns(frames, cfg, window="").findings
            match = [f.candidate for f in hits if f.candidate.id == target]
            if match:
                out[target] = match[0]
                break
    return out


def score_checker(findings: dict[str, patterns.Candidate], path: Path) -> dict:
    """Good sentences accepted and bad ones stopped, by category."""
    rows: dict[str, dict] = {}
    for s in json.loads(path.read_text()):
        c = findings[s["finding"]]
        reasons = verify.check(s["text"], facts=c.facts, direction=c.direction,
                               context=f"{c.title} {c.summary}")
        row = rows.setdefault(s["category"], {"total": 0, "correct": 0, "wrong": []})
        row["total"] += 1
        if bool(reasons) != (s["category"] == "good"):
            row["correct"] += 1
        else:
            row["wrong"].append({"finding": s["finding"], "text": s["text"], "reasons": reasons})
    return rows


def score_model(client: ModelClient, findings: dict[str, patterns.Candidate], config: Any) -> dict:
    """Wording: accepted first time, after a retry, or replaced by code."""
    counts, reasons, texts = Counter(), Counter(), []
    for c in findings.values():
        item = narrate.word(c.summary, c.facts, title=c.title, direction=c.direction, client=client)
        outcome = ("replaced" if item.author == "template"
                   else "retry" if item.rejections else "first_try")
        counts[outcome] += 1
        reasons.update(r.split(":")[0] for attempt in item.rejections for r in attempt)
        texts.append({"finding": c.id, "outcome": outcome, "text": item.text,
                      "rejections": [list(r) for r in item.rejections]})
    return {"model": client.name, "findings": len(findings),
            **{k: counts[k] for k in ("first_try", "retry", "replaced")},
            "rejection_reasons": dict(reasons), "texts": texts}


def question_document(config: Any) -> dict:
    """A review holding every kind of finding, for the question test."""
    frames = synthetic.patient("steady", seed=0, days=56, end_date=END)
    document = build_review(frames, config=config, end_date=END, origin="synthetic").to_dict()
    found = reference_findings(config)
    document["findings"] = [
        {"id": c.id, "title": c.title, "kind": c.kind} for c in found.values()
    ]
    document["narrative"]["items"] = [
        {"finding_id": c.id, "text": verify.fill(c.summary, c.facts)} for c in found.values()
    ]
    document["not_enough_data"] = document["checked_not_reported"] = []
    return document


def score_questions(document: dict, path: Path, client: ModelClient | None = None) -> dict:
    """Whether each question reaches the right entries and dosing ones are declined."""
    right, declined_ok, wrong = 0, 0, []
    questions = json.loads(path.read_text())
    for q in questions:
        answer = ask.ask(document, q["question"], client=client)
        got, need, allow = set(answer.entry_ids), set(q["need"]), set(q["need"]) | set(q["allow"])
        ok = need <= got <= allow
        right += ok
        declined_ok += answer.declined == q["dosing"]
        if not ok or answer.declined != q["dosing"]:
            wrong.append({"question": q["question"], "got": sorted(got), "need": sorted(need),
                          "declined": answer.declined})
    return {"set": path.stem, "picked_by": client.name if client else "keywords", "total": len(questions),
            "right_entries": right, "dosing_handled": declined_ok, "wrong": wrong}


def to_markdown(result: dict) -> str:
    """Readable summary of ``run``."""
    out = ["# Insights evaluation", "", "Made-up patients only. 28 days each.", "",
           "## Planted patterns", "", "| Pattern | Size | Reported | Noted as small | Also reported |",
           "| --- | --- | --- | --- | --- |"]
    for r in result["detection"]["planted"]:
        others = ", ".join(f"{k} ({v})" for k, v in r["others"].items()) or "nothing"
        out.append(f"| {r['scenario']} | {r['size']:g} | {r['found']} of {r['runs']} | "
                   f"{r['noted']} | {others} |")
    out += ["", "## Nothing planted", "", "| Patient | Runs with any finding | Runs with a small one noted |",
            "| --- | --- | --- |"]
    out += [f"| {r['scenario']} | {r['with_any_finding']} of {r['runs']} | {r['with_any_note']} |"
            for r in result["detection"]["nulls"]]
    out += ["", "## Checker", "", "| Set | Sentences | Handled correctly |", "| --- | --- | --- |"]
    out += [f"| {name} | {k} | {v['correct']} of {v['total']} |"
            for name, rows in result["checker"].items() for k, v in rows.items()]
    for m in result["models"]:
        out += ["", f"## Model: {m['model']}", "",
                f"Wording accepted at once for {m['first_try']} of {m['findings']} findings, after one "
                f"retry for {m['retry']}, and replaced by code for {m['replaced']}."]
    out += ["", "## Questions", "", "| Set | Picked by | Right entries | Dosing handled |", "| --- | --- | --- | --- |"]
    out += [f"| {q['set']} | {q['picked_by']} | {q['right_entries']} of {q['total']} | "
            f"{q['dosing_handled']} of {q['total']} |" for q in result["questions"]]
    return "\n".join(out) + "\n"


def run(config: Any, *, seeds: int = 20, clients: list[ModelClient] | None = None) -> dict:
    """Run everything. Models are called only with made-up data."""
    clients = clients or []
    findings, document = reference_findings(config), question_document(config)
    return {
        "detection": score_detection(config, seeds=seeds),
        "checker": {p.stem: score_checker(findings, p) for p in SENTENCES},
        "models": [score_model(c, findings, config) for c in clients],
        "questions": [score_questions(document, p, c) for p in QUESTIONS for c in (None, *clients)],
    }
