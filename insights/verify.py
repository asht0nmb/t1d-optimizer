"""Check model-written sentences before anyone reads them.

The model writes placeholders, never digits, so a wrong number can't appear.
What is left to catch is wording: the right number beside the wrong label, a
reversed direction, advice, causes, and claims the finding never made.

The main defence is a list of allowed words, not of forbidden ones. A sentence
may use the finding's own words, plain connecting words, and words for the
finding's direction. Any other word rejects it. A first version that only
listed forbidden words let through 20 of 125 bad sentences written by someone
who hadn't seen the list. The forbidden patterns below remain for
combinations of allowed words, and to give a model a useful reason on retry.

When unsure this rejects, because the replacement is a correct sentence from
code.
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
    r"an hour|every (?:day|night|meal|time)|always|never|most (?:days|nights|meals))\b", re.I)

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

# Words that carry no claim of their own.
_NEUTRAL = frozenset("""
a an the this that these those there it its they them their which when where while whereas and or but
of in on at by from for with between across over after as
than then versus vs against compared comparison other others rest remaining remainder
was were is are had has have been being did
glucose level levels value values reading readings figure figures share amount time times period
range typical typically usual usually recorded measured logged entered showed shown seen
observed found took day days hour hours occasion occasions
no without any same again back get getting got return returned returning come came
following followed follow among occurred occurring appeared recurred start starting started given entry entries
""".split())
_DIRECTION_WORDS = {
    "higher": "higher larger bigger greater more rise rises rose risen rising increase increases "
              "increased climb climbs climbed climbing up went going above further",
    "lower": "lower less smaller reduced",
    "slower": "slower longer more recover recovered recovering recovery",
    "low": "low lows lowest minimum below went going dropped fell dipped episode episodes",
}

# Plain words that turn a true sentence false when they move.
_NEGATION = re.compile(r"\b(?:no|not|without|never)\b(?! carbs?\b)", re.I)
_RANGE = re.compile(r"\b(?:back )?(?:in|within|into|above|below) range\b", re.I)
_COMPARATIVE = re.compile(
    r"\b(higher|larger|bigger|greater|more|lower|less|smaller|slower|longer)\b", re.I)
_COMMAND = re.compile(r"(?:^|[.;:]\s*)(?:bolus|eat|space|wait|check|start|get|take)\b", re.I)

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
        context: Code-written title and summary. Their words, and those of the
            fact labels, are the only ones allowed besides neutral ones.
        require_all: Whether every fact must appear, so that a comparison is
            never reported with one side missing.
    """
    facts = {f.id: f for f in facts}
    used = PLACEHOLDER.findall(text)
    bare = PLACEHOLDER.sub(" ", text)
    reasons = []

    def ban(pattern: re.Pattern, why: str) -> None:
        hit = pattern.search(bare)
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
    ban(_COMMAND, "tells the reader to do something")
    ban(_NEGATION, "says something did not happen")
    if direction and "typical" not in context.lower():
        ban(re.compile(r"\b(?:typical\w*|usual\w*)\b", re.I), "calls it typical, which the observation does not")
    if direction:
        ban(re.compile(_OPPOSITE[direction], re.I), f"wording conflicts with a '{direction}' finding")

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

    source = " ".join([context, *(f.label for f in facts.values()),
                       *(a for f in facts.values() for a in f.anchors)])
    states = {m.group(0).lower() for m in _RANGE.finditer(bare)}
    known = {m.group(0).lower() for m in _RANGE.finditer(source)}
    if "back in range" in known:
        known |= {"back into range", "back within range", "into range"}
    if states - known:
        reasons.append(f"talks about being {sorted(states - known)[0]}, which the observation does not")
    allowed = {_stem(w) for w in _words(PLACEHOLDER.sub(" ", source))} | {
        _stem(w) for w in _NEUTRAL | set(_DIRECTION_WORDS.get(direction or "", "").split())}
    extra = list(dict.fromkeys(w for w in _words(bare) if _stem(w) not in allowed))
    if extra:
        reasons.append("uses words the observation does not: " + ", ".join(extra[:6]))
    reasons += _mislabelled(text, facts)
    reasons += _wrong_group(text, facts)
    return reasons


def _wrong_group(text: str, facts: dict[str, Fact]) -> list[str]:
    """Catch "larger after other meals" when the finding says the reverse.

    A finding lists its own group first and the comparison group second, and
    its direction word always describes the first.
    """
    pair = [f for f in facts.values() if f.anchors]
    if len(pair) != 2 or pair[0].unit != pair[1].unit:
        return []
    for sentence in re.split(r"(?<=[.;])\s+", text):
        names = _names(sentence, pair)
        for m in _COMPARATIVE.finditer(sentence):
            later = [n for n in names if n[0] >= m.end()]
            earlier = [n for n in names if n[1] <= m.start()]
            clause = _CLAUSE.search(sentence, m.end())
            stop = clause.start() if clause else len(sentence)
            near = [n for n in later if n[0] < stop]
            name = min(near) if near else max(earlier) if earlier else min(later, default=None)
            if name and name[2] != pair[0].id:
                return [f'says "{m.group(0)}" about the comparison group']
    return []


_CLAUSE = re.compile(
    r"[,;:]|\b(?:and|but|while|whereas|compared|versus|vs|against|than|with)\b", re.I)
_COUNT_LEAD = {"on", "in", "for", "during", "across", "over"}


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W\d_]+", text.lower())


def _stem(word: str) -> str:
    """Treat singular and plural as one word."""
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def _mislabelled(text: str, facts: dict[str, Fact]) -> list[str]:
    """Catch a value placed with another fact's name, or in the wrong role."""
    reasons = []
    for m in PLACEHOLDER.finditer(text):
        fact = facts.get(m.group(1))
        if fact is None:
            continue
        before = re.findall(r"[a-z]+", text[:m.start()].lower())[-1:]
        after = re.match(r"\s*(?:of\s+the\s+)?([a-z%/]+)", text[m.end():].lower())
        if after and after.group(1) in ("nights", "days", "minutes", "mg", "mg/dl", "%", "points"):
            reasons.append(f"repeats the unit after {fact.id}; the value already includes it")
        counts_days = fact.unit in ("nights", "days")
        if counts_days and not _COUNT_LEAD & set(before):
            reasons.append(f'{fact.id} is a number of {fact.unit}; write "on {{{{{fact.id}}}}}"')
        if not counts_days and before in (["on"], ["during"], ["across"]):
            reasons.append(f"uses {fact.id} as if it were a number of days")

    for sentence in re.split(r"(?<=[.;])\s+", text):
        cuts = [0, *(c.start() for c in _CLAUSE.finditer(sentence)), len(sentence)]
        for m in PLACEHOLDER.finditer(sentence):
            fact = facts.get(m.group(1))
            if fact is None or not fact.anchors:
                continue
            # Only facts in the same unit can be swapped without it showing.
            rivals = [f for f in facts.values() if f.unit == fact.unit and f.anchors]
            names = _names(sentence, rivals)
            if len(rivals) < 2 or not names:
                continue
            start = max(c for c in cuts if c <= m.start())
            end = min(c for c in cuts if c >= m.end())
            here = [n for n in names if n[0] >= start and n[1] <= end]
            if not here:  # "After closely spaced meals, it took {{x}}": look back first
                earlier = [n for n in names if n[1] <= start]
                here = [max(earlier)] if earlier else names
            gap = {n: max(n[0] - m.end(), m.start() - n[1], 0) for n in here}
            nearest = {owner for (_, _, owner), d in gap.items() if d == min(gap.values())}
            if fact.id not in nearest:
                reasons.append(f"places {fact.id} next to the name of {sorted(nearest)[0]}")
    return reasons


def _names(sentence: str, facts: list[Fact]) -> list[tuple[int, int, str]]:
    """Where each fact is named, as (start, end, fact id), outside placeholders."""
    taken = _spans(sentence)
    return [
        (m.start(), m.end(), f.id)
        for f in facts for a in f.anchors
        for m in re.finditer(rf"\b{re.escape(a)}\b", sentence, re.I)
        if not any(s <= m.start() and m.end() <= e for s, e in taken)
    ]


def _spans(sentence: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in PLACEHOLDER.finditer(sentence)]


def fill(text: str, facts: Iterable[Fact]) -> str:
    """Replace placeholders with the values code computed."""
    display = {f.id: f.display for f in facts}
    return PLACEHOLDER.sub(lambda m: display[m.group(1)], text).strip()
