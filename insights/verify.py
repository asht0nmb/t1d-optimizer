"""Check model-written sentences before anyone reads them.

The model writes placeholders, never digits, so a wrong number can't appear.
What is left to catch is wording: the right number beside the wrong label, a
reversed direction, advice, causes, and claims the finding never made. The
word lists catch known phrasings and not every possible one. When a check is
unsure it rejects, because the replacement is a correct sentence from code.
"""

from __future__ import annotations

import re
from typing import Iterable

from insights.facts import Fact

PLACEHOLDER = re.compile(r"\{\{\s*([a-z0-9_]+)\s*\}\}")
_MAX_CHARS = 450

_NUMBER_WORDS = re.compile(
    r"\b(two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\w+teen|twenty|thirty|forty|"
    r"fifty|sixty|seventy|eighty|ninety|hundred|dozen|half|third|thirds|quarter|quarters|twice|"
    r"double|doubled|triple|tripled|percent|one (?:in|of|day|night|hour|meal|week)|majority|"
    r"every (?:day|night|meal|time)|always|never|most (?:days|nights|meals))\b", re.I)

_THERAPY = (
    r"(?:basals?|bolus(?:es|ing)?|insulin|dos(?:e|es|ing|age)|ratios?|corrections?|settings?|"
    r"targets?|isf|sensitivity|profiles?|carbs?|units?|rates?|pump|control-iq|factor)"
)
_ADVICE = re.compile(
    r"\b(should|shouldn't|consider|considering|recommend\w*|suggest\w*|advis\w*|advice|try|"
    r"must|ought|need(?:s|ed)? to|needs|you need|you could|you can|you may want|might want|want to|"
    r"it may help|may help|might help|would help|could help|helpful|worth|important to|"
    r"make sure|ensure|aim|avoid|discuss|talk to|speak with|consult|review(?:ing)? (?:your|the)|"
    r"look at|monitor|keep an eye|watch(?: out)? for|let's|please|opportunity|room for|"
    r"benefit from|better to|best to|optimi[sz]\w*|address(?:ed|ing)?|manage this|pre-?bolus\w*|"
    r"earlier bolus\w*|bolus(?:ing)? (?:earlier|sooner|before)|wait(?:ing)?|space (?:your|out)|"
    r"spacing (?:your|out)|call(?:s|ing)? for|warrant\w*)\b", re.I)
_CHANGE = (
    r"(?:increas\w*|decreas\w*|rais(?:e|ed|ing)|lower(?:ed|ing)?|reduc\w*|adjust\w*|chang\w*|"
    r"tweak\w*|titrat\w*|strengthen\w*|weaken\w*|tighten\w*|loosen\w*|cut(?:ting)?|add(?:ing|ed)?|"
    r"more|less|extra|additional|higher|stronger|weaker|too (?:much|little|low|high)|not enough|"
    r"insufficient|inadequate|bump\w*|dial\w*|turn\w*)"
)
_THERAPY_CHANGE = re.compile(
    rf"\b{_CHANGE}\b[^.;]{{0,40}}\b{_THERAPY}\b|\b{_THERAPY}\b[^.;]{{0,30}}\b{_CHANGE}\b", re.I)
_CAUSE = re.compile(
    r"\b(because|due to|caus\w+|leads? to|led to|leading to|result(?:s|ed|ing)? (?:of|in|from)|"
    r"as a result|owing to|thanks to|driven by|drives?|explain\w*|responsible|contribut\w*|"
    r"triggered|therefore|thus|so that|which means|meaning|means that|impl(?:y|ies|ying)|"
    r"indicat\w*|reflect\w*|points? to|sign of|signs of|stems? from|attribut\w*|effect of|"
    r"affect\w*|impact\w*|likely|probably|perhaps|possibly|appears to|seems?|trigger\w*|"
    r"slow(?:s|ed|ing)? (?:down|your|the|recovery)|prevent\w*|makes?|made)\b", re.I)
_DIAGNOSIS = re.compile(
    r"\b(dawn phenomenon|somogyi|resistan\w+|gastroparesis|neuropath\w+|syndrome|disease|disorder|"
    r"diagnos\w+|condition|complication\w*|hypoglyc\w+ unawareness|unaware\w*|dangerous\w*|danger|"
    r"risk\w*|concern\w*|worr\w+|alarming|safe|safely|safety|unsafe|normal\w*|abnormal\w*|healthy|"
    r"unhealthy|excellent|great|good|bad|poor\w*|well[- ]controlled|control|controlled|"
    r"problem\w*|issue\w*|fail\w*|unfortunately|fortunately|stable|optimal|ideal|goal|goals)\b", re.I)

# Topics a sentence may mention only when its finding is about them.
_TOPICS = re.compile(
    r"\b(overnight|nights?|nighttime|sleep\w*|asleep|bedtime|morning|mornings|breakfasts?|midday|"
    r"noon|lunch\w*|afternoons?|evenings?|dinners?|weekends?|weekdays?|mon|tue|wed|thu|fri|sat|sun|"
    r"(?:mon|tues|wednes|thurs|fri|satur|sun)days?|meals?|snack\w*|food|eat\w*|ate|carb\w*|bolus\w*|"
    r"basal\w*|insulin|correction\w*|exercis\w*|activ\w*|stress\w*|illness|sick\w*|alcohol|"
    r"drink\w*|caffeine|coffee|hormon\w*|site|sensor\w*|cannula|infusion|pump|suspen\w*|"
    r"control-iq|algorithm|work\w*|travel\w*|week|weeks|month|months|yesterday|today|tomorrow|"
    r"increasingly|worsen\w*|improv\w*|trend\w*|lately|recently)\b", re.I)

_OPPOSITE = {
    "higher": r"\b(lower|less|fell|falls?|fallen|dropp?\w*|declin\w*|decreas\w*|smaller|reduc\w*|fewer|below)\b",
    "lower": r"\b(higher|more|rose|rises?|risen|climb\w*|increas\w*|larger|greater|better|above)\b",
    "slower": r"\b(faster|quick\w*|sooner|shorter|less|rapid\w*|speed\w*)\b",
    "low": r"\b(highs?|higher|above|rose|spik\w*|hyper\w*|rare\w*|few|only|occasional\w*|minor|mild\w*)\b",
}


def check(
    text: str, *, facts: Iterable[Fact], direction: str | None, context: str,
    require_all: bool = True,
) -> list[str]:
    """Return the reasons to reject ``text``; an empty list means accepted.

    Args:
        text: Model output with ``{{fact}}`` placeholders.
        facts: The only facts this sentence may use.
        direction: The finding's direction, or None for the overview.
        context: Code-written title and summary. Topics absent from it and from
            the fact labels are treated as claims the data doesn't support.
        require_all: Whether every fact must appear, so that a comparison is
            never reported with one side missing.
    """
    facts = {f.id: f for f in facts}
    used = PLACEHOLDER.findall(text)
    bare = PLACEHOLDER.sub(" ", text)
    reasons = []

    def ban(pattern: re.Pattern | str, why: str) -> None:
        hit = re.search(pattern, bare, re.I)
        if hit:
            reasons.append(f'{why}: "{hit.group(0).strip()}"')

    if not text.strip():
        return ["empty"]
    if len(text) > _MAX_CHARS:
        reasons.append(f"longer than {_MAX_CHARS} characters")
    if "\n" in text.strip():
        reasons.append("more than one paragraph")
    if re.search(r"[{}<>`*#\[\]|]", bare) or "http" in bare.lower():
        reasons.append("contains markup or a malformed placeholder")
    if re.search(r"\d", bare):
        reasons.append("contains a digit; use placeholders for every number")
    if "?" in bare or "!" in bare:
        reasons.append("contains a question or exclamation")
    ban(_NUMBER_WORDS, "states a quantity in words")
    ban(_ADVICE, "gives advice")
    ban(_THERAPY_CHANGE, "talks about changing treatment")
    ban(_CAUSE, "claims or hints at a cause")
    ban(_DIAGNOSIS, "judges or diagnoses")
    if direction:
        ban(_OPPOSITE[direction], f"wording conflicts with a '{direction}' finding")

    unknown = sorted(set(used) - set(facts))
    if unknown:
        reasons.append(f"uses facts that are not part of this finding: {', '.join(unknown)}")
    missing = sorted(set(facts) - set(used)) if require_all else []
    if missing:
        reasons.append(f"leaves out {', '.join(missing)}")
    if not used:
        reasons.append("uses no placeholder")
    if len(used) != len(set(used)):
        reasons.append("uses a placeholder more than once")

    allowed = " ".join([context, *(f.label for f in facts.values()),
                        *(a for f in facts.values() for a in f.anchors)]).lower()
    for hit in _TOPICS.finditer(bare):
        word = hit.group(0).lower()
        stem = word[:-1] if word.endswith("s") else word
        if not re.search(rf"\b{re.escape(stem)}", allowed):
            reasons.append(f'mentions "{word}", which this finding is not about')
            break
    reasons += _mislabelled(text, facts)
    return reasons


def _mislabelled(text: str, facts: dict[str, Fact]) -> list[str]:
    """Catch a value placed nearest to another fact's name."""
    reasons = []
    for sentence in re.split(r"(?<=[.;])\s+", text):
        spans = []  # (start, end, owner)
        for f in facts.values():
            for a in f.anchors:
                for m in re.finditer(rf"\b{re.escape(a)}\b", sentence, re.I):
                    if not any(s <= m.start() and m.end() <= e for s, e in _spans(sentence)):
                        spans.append((m.start(), m.end(), f.id))
        if len({o for *_, o in spans}) < 2:
            continue
        for m in PLACEHOLDER.finditer(sentence):
            if m.group(1) not in facts or not facts[m.group(1)].anchors:
                continue
            near = min(spans, key=lambda s: max(s[0] - m.end(), m.start() - s[1], 0))
            distance = max(near[0] - m.end(), m.start() - near[1], 0)
            ties = {
                o for s, e, o in spans if max(s - m.end(), m.start() - e, 0) == distance
            }
            if m.group(1) not in ties:
                reasons.append(f"places {m.group(1)} next to the name of {near[2]}")
    return reasons


def _spans(sentence: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in PLACEHOLDER.finditer(sentence)]


def fill(text: str, facts: Iterable[Fact]) -> str:
    """Replace placeholders with the values code computed."""
    display = {f.id: f.display for f in facts}
    return PLACEHOLDER.sub(lambda m: display[m.group(1)], text).strip()
