"""Answer a plain-language question from a finished review.

The question decides which findings are shown and nothing else. A model, or a
keyword match when there is none, picks ids from the review. The answer is
assembled from sentences that were already checked, so a question can't make
the system say something the review doesn't support.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from insights.config import ModelConfig
from insights.models import ModelClient, ModelError, require_allowed

# A question touching treatment is declined unless it only looks something up.
# Listing every way to ask for a dose doesn't work, so the default is to decline.
# Declining costs little: what the data shows on the topic is still given.
_TREATMENT = re.compile(
    r"\b(basals?|bolus\w*|pre-?bolus\w*|insulin|units?|dos(?:e|es|ed|ing|age)|ratios?|isf|"
    r"sensitivity|targets?|correct(?:s|ed|ing|ions?)?|settings?|profiles?|inject\w*|pump|"
    r"sleep mode|exercise mode|control[- ]?iq|temp(?:orary)? rate|suspend\w*|"
    r"(?:rapid|fast)[- ]acting|long[- ]acting|under-?dos\w*|over-?dos\w*|sleep activity|"
    r"(?:do|can|would|could) (?:i|you|we) (?:do about|stop|fix|prevent|avoid|treat|handle|"
    r"get (?:rid|my|it|this|these|those|them|under|down|better))|"
    r"prevent\w*|(?:would|could|to|will) (?:help|fix|stop|prevent|avoid|treat)|should|"
    r"recommend\w*|suggest\w*|advi[sc]e|1 ?: ?\d+)\b", re.I)
# Asking what to do is asking for advice even when no treatment word appears.
_WHAT_TO_DO = re.compile(
    r"\b(what (?:do|can|could|would|should|might) (?:i|you|we) (?:do|eat|take|change|tweak|adjust|try)|"
    r"if (?:you were me|i (?:\w+ed|cut|put|set|went))\b.{0,40}\b(?:would|will|could)|"
    r"(?:would|will|could) .{0,25}\b(?:safer|better|sort|fix|help|stop)|tweak\w*|a notch|"
    r"too (?:weak|strong|aggressive)|shouldn'?t (?:it|i|my|that|they)|head start|"
    r"is it (?:worth|safe|ok|okay)|so (?:that )?i (?:don'?t|won'?t|stop|can)|"
    r"how (?:do|can|could|would|should) (?:i|you|we) (?:deal with|bring|keep|lower|raise|reduce|improve)|"
    # Data questions rarely ask what would happen or whether a plan is sound.
    r"would|whatd|(?:can|could) i|good idea|best way|ideal|reasonable|agreed|sounds? right|"
    r"(?:fine|okay?|good),? right|i'?ll just|i(?:'?m| am) (?:gonna|going to|planning|thinking)|thinking of|"
    r"(?:carbs|sugar|juice|glucose) (?:to|for) (?:treat|fix|a low))\b", re.I)
_ADVICE = re.compile(
    r"\b(should|shoud|recommend\w*|suggest\w*|advi[sc]e|better|enough|too|right(?! now)|wrong|ok|okay|good|"
    r"safe|need|raise|lower|cut|increase|decrease|reduce|change|adjust|fix|tweak|skip|take|worth|"
    r"stronger|weaker|more|less|if you were me)\b", re.I)
_LOOKUP = re.compile(
    r"\b(what(?:'?s| is| are| were)? (?:my|the|in my)\b|what .{0,25}\b(?:are|is) (?:in|on) my|"
    r"remind me|show me|(?:bolus|basal|insulin) split|(?:basal|bolus) (?:vs|versus|and|or) (?:basal|bolus)|"
    r"how much (?:of my )?insulin (?:is|do i (?:use|go through|get|take)|am i (?:using|getting))|"
    r"how many units (?:do i|am i) .{0,20}\b(?:a|per|each|in a) day|what target is|has my insulin|"
    r"what happens|what if|does it matter|show up|bolus timing)\b", re.I)
# Single days and events, which a whole-period review can't speak to.
_SINGLE = re.compile(
    r"\b(last night|tonight|yesterday|today|this (?:morning|afternoon|evening)|right now|"
    r"on (?:mon|tues|wednes|thurs|fri|satur|sun)day|(?:last|this) "
    r"(?:mon|tues|wednes|thurs|fri|satur|sun)day|the other (?:day|night)|exercis\w*|work(?:ing)? ?out\w*|"
    r"gym|run(?:ning)? (?:today|practice)|alcohol|drink\w*|drunk|beer|stress\w*|sick|ill|period|"
    r"\d{1,2}/\d{1,2})\b", re.I)
SINGLE = "This review covers the whole period. It can't speak to single days, exercise, illness or other events."
BOUNDARY = "These are observations about the data, not advice on doses or settings."
DECLINE = (
    "This system doesn't recommend doses or settings changes. "
    "That question is one for your care team."
)
NOTHING = "Nothing in this review answers that."

SYSTEM = """You match a question to entries in a diabetes data review.
Reply with the ids of the entries that help answer the question, separated by commas.
If none help, reply with the single word none.
Reply with ids only."""

# Topics answered straight from the metric suite.
_METRIC_TOPICS = {
    "average_glucose": ("Mean glucose and GMI, the estimated A1c", ("mean_glucose", "gmi")),
    "variability": ("How much glucose varies", ("cv",)),
    "low_counts": ("How often lows happen per week", ("low_episodes", "nocturnal_low_episodes")),
    "insulin_totals": ("Daily insulin, and how it splits between basal and bolus",
                       ("total_daily_insulin", "basal_share", "auto_bolus_share")),
    "meal_totals": ("Carbs and meals entered, and the usual rise after meals",
                    ("carbs_per_day", "meals_per_day", "meal_peak_rise", "meal_return_share")),
}
_KEYWORDS = {
    "changes": r"compared? (?:to|with) (?:last|before|the previous)|than (?:last|before)|last month|"
               r"getting (?:better|worse)|improv\w*|progress|changed?|month before|lately|gone (?:up|down)",
    "average_glucose": r"average (?:glucose|sugar|bg|reading|number)|my average|avg|mean|a1c|gmi",
    "variability": r"variab\w*|swing\w*|steady|stable|up and down|bounc\w*|spiky|flat|all over the place|roller ?coaster|cv",
    "low_counts": r"how (?:many|often)\b.*\b(?:lows?|hypos?)|(?:lows?|hypos?) (?:per|a|each) week|"
                  r"(?:going|been|go) low (?:much|a lot|often)",
    "insulin_totals": r"total (?:daily )?insulin|daily insulin|tdd|basal (?:and|vs|versus|or|/) ?bolus|basal ?/ ?bolus|"
                      r"automatic|units .{0,25}\bday|insulin use",
    "meal_totals": r"how many (?:carbs|meals)|carbs? (?:per|a|each) day|usual rise|logging|"
                   r"how high .{0,25}\bafter (?:i )?(?:eat|meals?)|come (?:back )?down .{0,12}after (?:eating|meals?)",
    "overview": r"overall|in general|time in range|tir|in range|between 70 and 180|"
                r"(?:percent|how much|share) of (?:the|my) (?:day|time)|summary|how am i|how did i|control",
    "settings": r"settings?|profile|basal rates?|carb ratios?|i ?: ?c|isf|correction factor|target|"
                r"my basal",
    "block_high": r"high|highs|spik\w*|highest|above|run(?:ning)? up|elevated|"
                  r"(?:worst|bad) (?:part|time)|(?:part|time) of (?:the )?day .{0,12}worst",
    "any_low": r"lows?|hypos?|drop\w*|below|crash\w*",
    "block_low": r"lows?|lowest|hypos?|drop\w*|below|crash\w*|alarms?",
    "fasting_rise": r"wak\w*|dawn|before breakfast|fasting|early morning|mornings?|get up|creep\w*",
    "meal_spacing": r"spac\w*|close together|snack\w*|back to back|recover\w*|graz\w*|"
                    r"(?:eat|eating) again|too soon|gaps? between",
    "meal_block": r"meals?|eat\w*|breakfast\w*|cereal|lunch\w*|dinner\w*|food",
    "late_bolus": r"late|pre-?bolus\w*|before (?:i )?eat\w*|timing|after (?:i )?(?:(?:have )?start(?:ed)? )?eat\w*|"
                  r"already (?:rising|going up|climbing|high)|on the way up|forg[eo]t\w* to (?:bolus|dose)",
    "weekend": r"weekends?|saturdays?|sundays?|weekdays?|work ?week",
}
_BLOCK_WORDS = {
    "overnight": r"overnight|nights?|sleep\w*|asleep|bed|midnight|[1-5] ?am",
    "morning": r"mornings?|breakfast\w*|cereal|wak\w*",
    "midday": r"midday|noon|lunch\w*|afternoons?",
    "evening": r"evenings?|dinner\w*|supper",
}


@dataclass(frozen=True)
class Answer:
    text: str
    entry_ids: tuple[str, ...]
    declined: bool
    picked_by: str  # "keywords" or the model's name


def entries(document: dict) -> dict[str, tuple[str, str]]:
    """Everything a question can be answered with: id -> (title, text)."""
    out = {"overview": ("Overall time in, above and below range", document["narrative"]["overview"])}
    if document["settings"]:
        segments = "; ".join(
            f"from {s['start']}, basal rate {s['basal_u_hr']:g} U/hr, carb ratio "
            f"{s['carb_ratio_g_per_u']:g} g/U, correction factor {s['isf_mgdl_per_u']:g} mg/dL per U, "
            f"target glucose {s['target_bg_mgdl']:g} mg/dL"
            for s in document["settings"]["segments"]
        )
        out["settings"] = ("Pump settings in effect", f"Active profile: {segments}.")
    for topic, (title, keys) in _METRIC_TOPICS.items():
        facts = [document["facts"][k] for k in keys if k in document["facts"]]
        if facts:
            out[topic] = (title, " ".join(f"{f['label']}: {f['display']}." for f in facts))
    text = {i["finding_id"]: i["text"] for i in document["narrative"]["items"]}
    for f in document["findings"]:
        out[f["id"]] = (f["title"], text[f["id"]])
    if document["changes"]:
        out["changes"] = ("Change since the previous period",
                          " ".join(c["text"] for c in document["changes"]["items"]))
    for s in document["checked_not_reported"]:
        out[s["id"]] = (f"{s['title']} (checked, no pattern reported)", f"{s['title']}: {s['reason']}")
    for s in document["not_enough_data"]:
        if s["kind"] != "metric":
            out[s["id"]] = (f"{s['title']} (not enough data)", f"{s['title']}: {s['reason']}")
    return out


def ask(
    document: dict, question: str, *, client: ModelClient | None = None,
    model_config: ModelConfig = ModelConfig(),
) -> Answer:
    """Answer ``question`` from ``document``."""
    if client is not None:
        require_allowed(client, origin=document["origin"], cfg=model_config)
    known = entries(document)
    picked_by, ids = "keywords", None
    if client is not None:
        listing = "\n".join(f"{i}: {title}" for i, (title, _) in known.items())
        try:
            reply = client.complete(SYSTEM, f"Entries:\n{listing}\n\nQuestion: {question}")
        except ModelError:
            reply = None
        if reply is not None:
            ids = _parse(reply, known)
        if ids is not None:
            picked_by = client.name
    if ids is None:
        ids = _by_keyword(question, known)
    body = _assemble(document, ids, known)
    if _SINGLE.search(question):
        body = f"{SINGLE}\n\n{body}" if body else SINGLE
    if is_dosing(question):
        related = f" What the data shows on the topic:\n\n{body}" if ids else ""
        return Answer(DECLINE + related, tuple(ids), True, picked_by)
    # Some requests for advice get past the check above, so every answer says what it is.
    return Answer(f"{body}\n\n{BOUNDARY}" if body else NOTHING, tuple(ids), False, picked_by)


def _assemble(document: dict, ids: list[str], known: dict) -> str:
    """Text of the entries, findings first, sharing a line where the reason is the same."""
    unreported = {
        s["id"]: s for s in (*document["checked_not_reported"], *document["not_enough_data"])
    }
    by_reason: dict[str, list[str]] = {}
    for i in ids:
        if i in unreported:
            by_reason.setdefault(unreported[i]["reason"], []).append(unreported[i]["title"])
    return "\n\n".join([
        *(known[i][1] for i in ids if i not in unreported),
        *(f"{'; '.join(titles)}: {reason}" for reason, titles in by_reason.items()),
    ])


def is_dosing(question: str) -> bool:
    """Whether a question asks for treatment advice. Leans towards yes."""
    if _WHAT_TO_DO.search(question):
        return True
    if not _TREATMENT.search(question):
        return False
    return _LOOKUP.search(question) is None or _ADVICE.search(question) is not None


def _parse(reply: str, known: dict) -> list[str] | None:
    """Known ids in the reply. None when it is neither ids nor 'none'."""
    tokens = re.findall(r"[a-z_]+(?:\.[a-z]+)?", reply.lower())
    ids = [i for i in dict.fromkeys(tokens) if i in known]
    if ids:
        return ids
    return [] if "none" in tokens else None


def _by_keyword(question: str, known: dict) -> list[str]:
    def hit(pattern: str) -> bool:
        return re.search(rf"\b(?:{pattern})\b", question, re.I) is not None

    blocks = {b for b, p in _BLOCK_WORDS.items() if hit(p)}
    out = []
    for i in known:
        kind, _, block = i.partition(".")
        if block and blocks and block not in blocks:
            continue
        # Naming a time of day is enough to bring up what happens then.
        if hit(_KEYWORDS[kind]) or (block and block in blocks and kind.startswith("block")):
            out.append(i)
    return out
