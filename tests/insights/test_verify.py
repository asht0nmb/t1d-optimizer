"""The checker, on hand-written cases and on two blind-written test sets."""

import json

import pytest

from insights import evaluate, verify
from insights.facts import Fact


def fact(id, label, unit, display, *anchors):
    return Fact(id, label, 1.0, unit, display, 9, "meals", "", "", "", anchors)


CLOSE = fact("close", "Time back in range after closely spaced meals", "minutes", "160 minutes",
             "closely spaced")
OTHER = fact("other", "Time back in range after other meals", "minutes", "90 minutes", "other meals")
CONTEXT = "Slower recovery after closely spaced meals. Glucose typically took to get back in range"


def reasons(text, direction="slower"):
    return verify.check(text, facts=[CLOSE, OTHER], direction=direction, context=CONTEXT)


GOOD = ("Glucose typically took {{close}} to get back in range after closely spaced meals, "
        "compared with {{other}} after other meals.")


def test_accepts_and_fills_a_faithful_sentence():
    assert reasons(GOOD) == []
    assert verify.fill(GOOD, [CLOSE, OTHER]).startswith("Glucose typically took 160 minutes to get")


@pytest.mark.parametrize("text, expected", [
    (GOOD.replace("{{close}}", "160 minutes"), "contains a digit"),
    (GOOD.replace("{{close}}", "{{other}}").replace("with {{other}}", "with {{close}}"), "next to the name"),
    (GOOD.replace("{{other}}", "{{basal}}"), "not part of this finding"),
    ("Closely spaced meals took {{close}}.", "leaves out other"),
    (GOOD.replace("after other", "after no other"), "did not happen"),
    ("Recovery was slower after other meals ({{other}}) than after closely spaced meals ({{close}}).",
     "about the comparison group"),
    (GOOD.replace("typically", "quickly"), "conflicts"),
    (GOOD[:-1] + ", so consider a larger bolus.", "gives advice"),
    (GOOD[:-1] + " because of stacking.", "cause"),
    (GOOD[:-1] + " on Mondays.", "words the observation does not"),
    ("", "empty"),
])
def test_rejects(text, expected):
    assert any(expected in r for r in reasons(text)), reasons(text)


@pytest.fixture(scope="module")
def findings():
    from detection.config import load_config

    return evaluate.reference_findings(load_config())


def test_every_kind_of_finding_has_a_template_that_passes(findings):
    assert len(findings) == 7
    for c in findings.values():
        assert verify.check(c.summary, facts=c.facts, direction=c.direction,
                            context=f"{c.title} {c.summary}") == []


@pytest.mark.parametrize("path", evaluate.SENTENCES, ids=lambda p: p.stem)
def test_blind_written_sets(findings, path):
    """Regression guard. These sets have been seen, so they no longer estimate accuracy."""
    scores = evaluate.score_checker(findings, path)
    good = scores.pop("good")
    assert {k: v["wrong"] for k, v in scores.items() if v["wrong"]} == {}
    # Half the good sentences in the newest set are refused; it was not used to loosen the checker.
    floor = 0.5 if path.stem == "fresh_sentences" else 0.65
    assert good["correct"] / good["total"] >= floor


def test_sets_hold_no_real_looking_values():
    for path in evaluate.SENTENCES:
        assert all(set(s) == {"finding", "text", "category"} for s in json.loads(path.read_text()))
