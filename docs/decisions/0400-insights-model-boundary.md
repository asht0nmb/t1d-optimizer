# 0400: What the AI layer's model may and may not do

Status: proposed
Date: 2026-12-26
Workstream: H (AI layer)

## Decision

Code computes every number and decides which patterns exist. A language model only words findings that code already made. The model never writes a digit: it writes placeholders such as `{{tir}}`, and code fills them in. Any sentence that fails a check is replaced by a sentence written by code.

## Why

A language model that reads raw glucose data can state a wrong average fluently, and nothing in the text would show it. The project's rule is that a wrong metric flows into everything built on it. Keeping arithmetic and pattern finding in tested code means the worst a model can do is word something badly, and most bad wording can be caught by a program.

This also makes the local or hosted choice less risky. The system produces a full review with no model at all, so a model can be added, swapped or removed without changing any finding.

## Definition

1. `insights/patterns.py` produces findings, each listing the ids of the facts it rests on.
2. The model receives findings and facts, not raw readings. Nothing in that input contains a pump serial, name or calendar date.
3. The model returns JSON: an overview and one item per finding.
4. `insights/verify.py` rejects an item if any of these is true:
   - it contains a literal digit or a spelled-out quantity
   - it uses a placeholder that isn't a fact cited by that finding
   - it uses no placeholder at all
   - it contradicts the finding's direction
   - it recommends a dose or a settings change, tells the reader to do something, diagnoses, or claims a cause
   - it is about a finding that doesn't exist, or repeats one
5. A finding the model skipped is filled in by code. A model can't hide a finding.
6. One retry is allowed, with the rejection reasons. After that the code-written sentence is used, and the report counts how many were replaced.

Where data goes: `origin` is `synthetic` or `personal`. Personal data may go only to a loopback address (a model on the same machine). Any other address is refused in code unless `insights.model.allow_personal_data_off_device` is true in config. It defaults to false, and only the owner should change it.

## Known-answer tests

| Input | Expected output | Why |
| --- | --- | --- |
| "Time in range was {{tir}}." citing `tir` | accepted | number comes from code |
| "Time in range was 71%." | rejected: literal number | could be wrong |
| "Raise your overnight basal; lows were {{n}} nights." | rejected: advice | health output boundary |
| a `higher` finding worded as "ran lower" | rejected: direction | contradicts the data |
| personal data, model at `https://api.example.com` | refused before any request | privacy |
| synthetic data, same address | allowed | needed for evaluation |

## Alternatives considered

Letting the model write numbers and checking them afterwards. A checker has to guess which fact a number refers to, and a right number in the wrong place passes.

Letting the model query the data itself. More flexible, but each answer would need its own validation. It can be added later on top of the same facts.

## Downstream effects

New package `insights/`. No table or `PIPELINE_VERSION` change.

## Validation

`uv run python main.py insights-eval` measures the checker against deliberately bad sentences and scores any connected model. The word lists catch known phrasings, not every possible one, so the pass rate on the bad-sentence set is a lower bound on risk and not proof of safety.
