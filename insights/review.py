"""Build the review document: the entry point of the insights layer.

    from insights.review import build_review
    doc = build_review(storage, config=load_config(), end_date=day, days=28,
                       origin="personal").to_dict()
"""

from __future__ import annotations

import datetime as dt
from dataclasses import asdict, dataclass
from typing import Any

from core.metrics.report import ReportWindow
from core.metrics.settings import MetricSettings
from core.metrics.suite import compute_metric_suite
from insights import context, narrate, patterns, tables
from insights.config import InsightsConfig
from insights.facts import Fact
from insights.models import ModelClient, require_allowed

SCHEMA_VERSION = 1
BOUNDARY = (
    "These are observations about the data. They are not medical advice and do not "
    "recommend a dose or a settings change."
)
_OVERVIEW = ("time_in_range", "time_above_range", "time_below_range")


@dataclass(frozen=True)
class Review:
    document: dict
    rejections: dict[str, list[list[str]]]  # why model wording was refused, by item

    def to_dict(self) -> dict:
        """JSON-safe document. Its shape is described in docs/operating_docs/INSIGHTS.md."""
        return self.document


def build_review(
    source: Any,
    *,
    config: Any,
    end_date: dt.date,
    days: int = 28,
    origin: str,
    client: ModelClient | None = None,
) -> Review:
    """Review ``days`` local days ending on ``end_date``.

    Args:
        source: A ``Storage``, or a dict of table name to DataFrame.
        config: An ``AppConfig``.
        origin: ``"personal"`` or ``"synthetic"``. Decides where data may be sent.
        client: Optional model for wording. Findings are the same without it.

    Raises:
        PrivacyError: ``origin`` is personal and the model is not on this machine.
    """
    if origin not in ("personal", "synthetic"):
        raise ValueError("origin must be 'personal' or 'synthetic'")
    cfg = InsightsConfig.from_app(config)
    if client is not None:
        require_allowed(client, origin=origin, cfg=cfg.model)

    start = end_date - dt.timedelta(days=days - 1)
    window = f"{start.isoformat()} to {end_date.isoformat()}"
    metric_settings = MetricSettings.from_config(config)
    frames = tables.load(
        source, end_date=end_date, days=days, tz=cfg.tz, metric_settings=metric_settings
    )
    suite = compute_metric_suite(
        frames.raw, config=config, window=ReportWindow(end_date, days, cfg.tz)
    )
    facts = context.metric_facts(suite, window)
    previous_end = start - dt.timedelta(days=1)
    previous = compute_metric_suite(
        tables.load(source, end_date=previous_end, days=days, tz=cfg.tz,
                    metric_settings=metric_settings).raw,
        config=config, window=ReportWindow(previous_end, days, cfg.tz),
    )
    data_quality = context.quality(frames, suite, days, cfg)
    active = context.settings(frames)
    result = (
        patterns.find_patterns(
            frames, cfg, window=window, metric_settings=metric_settings,
            no_meal_days=frozenset(suite.daily.loc[suite.daily["repeated_minutes"] > 0, "date"]),
        )
        if data_quality["usable"]
        else patterns.PatternResult([], [], [], 0)
    )

    by_id: dict[str, Fact] = {f.id: f for f in facts}
    overview_facts = [by_id[i] for i in _OVERVIEW if i in by_id]
    overview = _overview(overview_facts, client)
    items, findings, rejections = [], [], {"overview": [list(r) for r in overview.rejections]}
    for f in result.findings:
        c = f.candidate
        ids = {x.id: f"{c.id}:{x.id}" for x in c.facts}  # unique across findings
        by_id.update({ids[x.id]: x for x in c.facts})
        worded = narrate.word(
            c.summary, c.facts, title=c.title, direction=c.direction, client=client
        )
        plain = narrate.word(c.summary, c.facts, title=c.title, direction=c.direction, client=None)
        rejections[c.id] = [list(r) for r in worded.rejections]
        hours = cfg.blocks.get(c.block) if c.block else None
        findings.append({
            "id": c.id, "kind": c.kind, "title": c.title, "direction": c.direction,
            "strength": f.strength, "adjusted_p": f.adjusted_p, "summary": plain.text,
            "fact_ids": list(ids.values()), "examples": [asdict(e) for e in c.examples],
            "caveats": c.caveats,
            "settings_in_effect": context.settings_during(active, *hours) if hours else None,
        })
        items.append({
            "finding_id": c.id, "text": worded.text, "author": worded.author,
            "fact_ids": list(ids.values()),
        })

    authors = [overview.author, *(i["author"] for i in items)]
    document = {
        "schema_version": SCHEMA_VERSION,
        "origin": origin,
        "period": {"start": start.isoformat(), "end": end_date.isoformat(), "days": days, "tz": cfg.tz},
        "data_quality": data_quality,
        "settings": active,
        "changes": context.changes(previous, suite, cfg, metric_settings),
        "facts": {k: {**v.to_dict(), "id": k} for k, v in by_id.items()},
        "findings": findings,
        "patterns_checked": result.checked,
        "not_enough_data": [
            *(asdict(s) for s in result.skipped), *context.missing_metrics(suite)],
        "checked_not_reported": [asdict(s) for s in result.not_reported],
        "narrative": {
            "author": client.name if client else "template",
            "overview": overview.text,
            "overview_fact_ids": [f.id for f in overview_facts],
            "items": items,
            # Sentences where the model's wording was refused and code's was used.
            "withheld_count": authors.count("template") if client else 0,
        },
        "boundary": BOUNDARY,
    }
    return Review(document, rejections)


def _overview(facts: list[Fact], client: ModelClient | None) -> narrate.Item:
    if not facts:
        return narrate.Item("There are no CGM readings in this period.", "template")
    template = (
        "Over this period, time in range was {{time_in_range}}, time above range was "
        "{{time_above_range}} and time below range was {{time_below_range}}."
    )
    return narrate.word(template, facts, title="Overview", direction=None, client=client)


def to_markdown(document: dict) -> str:
    """Readable version of a review document."""
    d, p = document, document["period"]
    out = [f"# Review of {p['start']} to {p['end']}", ""]
    if d["origin"] == "synthetic":
        out += ["Made-up data, for testing.", ""]
    out += [d["narrative"]["overview"], ""]
    out += [f"Note: {n}" for n in d["data_quality"]["notes"]]
    if not d["data_quality"]["usable"]:
        out += ["", "There is not enough data in this period to look for patterns."]
    elif not d["findings"]:
        out += ["", "No recurring pattern stood out."]
    if d["changes"]:
        out += ["", f"## Since the previous {d['changes']['days']} days", ""]
        out += [f"- {c['text']}" for c in d["changes"]["items"]]
        out += [f"- Keep in mind: {c}" for c in d["changes"]["cautions"]]
    text = {i["finding_id"]: i["text"] for i in d["narrative"]["items"]}
    for f in d["findings"]:
        out += ["", f"## {f['title']} ({f['strength']})", "", text[f["id"]], ""]
        if f["settings_in_effect"]:
            out += [f["settings_in_effect"], ""]
        out += [f"- {d['facts'][i]['label']}: {d['facts'][i]['display']}, from "
                f"{d['facts'][i]['n']} {d['facts'][i]['n_unit']}" for i in f["fact_ids"]]
        out += [f"- Example: {e['start']} to {e['end']}, {e['note']}" for e in f["examples"]]
        out += [f"- Keep in mind: {c}" for c in f["caveats"]]
    if d["not_enough_data"]:
        out += ["", "## Could not be judged", ""]
        out += [f"- {s['title']}: {s['reason']}" for s in d["not_enough_data"]]
    if d["checked_not_reported"]:
        out += ["", "## Checked and not reported", ""]
        out += [f"- {s['title']}: {s['reason']}" for s in d["checked_not_reported"]]
    return "\n".join([*out, "", d["boundary"], ""])
