"""Word the findings, with a model if there is one and with code if not."""

from __future__ import annotations

from dataclasses import dataclass

from insights import verify
from insights.facts import Fact
from insights.models import ModelClient, ModelError

SYSTEM = """You reword one observation from a diabetes data review in plain, neutral English.

Rules:
- Write one or two short sentences.
- Never write a number, in digits or in words. Where a value belongs, copy its placeholder exactly, such as {{example_name}}. Use each listed placeholder once.
- Keep each placeholder next to the words that say what it measures.
- Say only what the observation says. Add no cause, no opinion, no advice, and no other topic.
- Reply with the sentences only."""


@dataclass(frozen=True)
class Item:
    """One worded finding. ``rejections`` holds the reasons for each failed try."""

    text: str
    author: str  # "template" or the model's name
    rejections: tuple[tuple[str, ...], ...] = ()


def prompt(observation: str, facts: list[Fact], problems: list[str] | None = None) -> str:
    lines = ["Observation: " + observation, "", "Placeholders:"]
    lines += [f"- {{{{{f.id}}}}} = {f.label}" for f in facts]
    if problems:
        lines += ["", "Your last answer was rejected:", *(f"- {p}" for p in problems),
                  "Write it again."]
    return "\n".join(lines)


def word(
    template: str, facts: list[Fact], *, title: str, direction: str | None,
    client: ModelClient | None, attempts: int = 2,
) -> Item:
    """Word one observation. Always returns correct text.

    The model sees fact names and not their values: it doesn't need them to
    write the sentence, and what it never receives it can't leak or misquote.
    """
    rejections: list[tuple[str, ...]] = []
    if client is not None:
        problems: list[str] | None = None
        for _ in range(attempts):
            try:
                text = client.complete(SYSTEM, prompt(template, facts, problems)).strip()
            except ModelError as exc:
                rejections.append((str(exc),))
                break
            problems = verify.check(
                text, facts=facts, direction=direction, context=f"{title} {template}"
            )
            if not problems:
                return Item(verify.fill(text, facts), client.name, tuple(rejections))
            rejections.append(tuple(problems))
    return Item(verify.fill(template, facts), "template", tuple(rejections))
