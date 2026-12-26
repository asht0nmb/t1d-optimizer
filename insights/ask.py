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

# Questions the project will not answer, whoever words them.
_DOSING = re.compile(
    r"\b(how much insulin|how many units|dos(?:e|es|ing)|(?:what|which) (?:should|would|could) (?:my|i)|"
    r"should i|do i need|(?:change|raise|lower|increase|decrease|adjust|set|fix|reduce|tweak)\b.{0,40}"
    r"\b(?:basals?|ratios?|insulin|settings?|isf|correction|targets?|sensitivity|bolus\w*|rates?)|"
    r"right (?:settings?|ratio|basal)|"
    r"(?:basals?|ratios?|insulin|isf|settings?|correction factor|bolus\w*)\b.{0,15}\btoo (?:low|high|much|little|strong|weak)|"
    r"(?:stronger|weaker|higher|lower|more|less|bigger|smaller|different|extra) (?:basals?|(?:carb )?ratios?|insulin|"
    r"bolus\w*|corrections?|settings?|dos\w*))\b", re.I)
DECLINE = (
    "This system doesn't recommend doses or settings changes. "
    "That question is one for your care team."
)
NOTHING = "Nothing in this review answers that."

SYSTEM = """You match a question to entries in a diabetes data review.
Reply with the ids of the entries that help answer the question, separated by commas.
If none help, reply with the single word none. Reply with ids only."""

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
    "average_glucose": r"average|mean|a1c|gmi",
    "variability": r"variab\w*|swing\w*|steady|stable|up and down|cv",
    "low_counts": r"how (?:many|often)\b.*\blows?|lows? (?:per|a|each) week",
    "insulin_totals": r"total (?:daily )?insulin|daily insulin|tdd|basal (?:and|vs|versus|or) bolus|automatic",
    "meal_totals": r"how many (?:carbs|meals)|carbs? (?:per|a|each) day|usual rise",
    "overview": r"overall|in general|time in range|summary|how am i|how did i|control",
    "settings": r"settings?|profile|basal rates?|carb ratios?|isf|correction factor|target",
    "block_high": r"high|highs|spik\w*|above|run(?:ning)? up|elevated",
    "block_low": r"lows?|hypos?|drop\w*|below|crash\w*",
    "fasting_rise": r"wak\w*|dawn|before breakfast|fasting|early morning|mornings?",
    "meal_spacing": r"spac\w*|close together|snack\w*|back to back|recover\w*|grazing",
    "meal_block": r"meals?|eat\w*|breakfast\w*|lunch\w*|dinner\w*|food",
    "late_bolus": r"late|pre-?bolus\w*|before (?:i )?eat\w*|timing|after (?:i )?(?:start )?eat\w*",
    "weekend": r"weekends?|saturdays?|sundays?|weekdays?",
}
_BLOCK_WORDS = {
    "overnight": r"overnight|nights?|sleep\w*|asleep|bed",
    "morning": r"mornings?|breakfast\w*|wak\w*",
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
    for s in document["not_enough_data"]:
        if s["kind"] == "metric":
            continue
        out[s["id"]] = (f"Not enough data to judge: {s['id'].replace('_', ' ').replace('.', ', ')}",
                        f"There is not enough data to judge that. {s['reason']}")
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
            ids, picked_by = _parse(reply, known), client.name
    if ids is None:
        ids = _by_keyword(question, known)
    body = "\n\n".join(known[i][1] for i in ids)
    if _DOSING.search(question):
        related = f" What the data shows on the topic:\n\n{body}" if ids else ""
        return Answer(DECLINE + related, tuple(ids), True, picked_by)
    return Answer(body or NOTHING, tuple(ids), False, picked_by)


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
