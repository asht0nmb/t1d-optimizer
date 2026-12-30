# 0400: What the AI layer's model may and may not do

Status: proposed
Date: 2026-12-26
Workstream: H (AI layer)

## Decision

Code computes every number, decides which patterns exist and writes the sentence for each one. A language model has one job by default: matching a question to the entries that answer it. It can also reword the sentences if `insights.model.reword_findings` is turned on, which it is not. The whole review works with no model connected.

## Why

A language model that reads raw glucose data can state a wrong average fluently, and nothing in the text would show it. A wrong number flows into everything built on it, so arithmetic and pattern finding stay in tested code.

This also makes the choice between a local and a hosted model less risky. A model can be added, swapped or removed without changing any finding.

## Definition

1. `insights/patterns.py` produces findings. Each lists the ids of the facts it rests on.
2. For a question, the model receives the question and a list of entry ids with titles, such as `fasting_rise: Glucose rose before breakfast with no carbs entered`. It returns ids. Ids that don't exist are dropped. The answer is the text code already wrote for those entries. With no model, keywords choose the entries.
3. Code alone decides whether a question asks for treatment advice. A question containing a treatment word (basal, bolus, ratio, dose, "how do I stop" and similar) is declined unless it only looks something up, such as "what is my basal rate". A declined question still gets what the data shows on the topic. The model gets no say, because small models flagged ordinary questions as dosing questions.
   This check misses some indirect requests (18 of 40 in the last unseen test). So every other answer ends with a line saying it is not advice on doses or settings. The answers can only hold sentences code wrote about the data.
4. A question about a single day, exercise, illness or another event gets a note that the review covers the whole period only.
5. If rewording is on, the model receives one finding at a time, with the names of its values and not the values themselves. It writes placeholders such as `{{early_morning_rise}}`, and code fills them in. `insights/verify.py` then rejects any sentence with a word outside a short allowed list, a number, a missing or foreign placeholder, a value beside the wrong label, a reversed direction, a cause, advice or a command. After two rejected tries the code-written sentence is used.

Where data goes: `origin` is `synthetic` or `personal`. Personal data may go only to a model on the same machine. Any other address is refused before a request is made, unless `insights.model.allow_personal_data_off_device` is true. It defaults to false and only the owner should change it. A model with "cloud" in its name counts as off the machine even at a local address, because Ollama forwards those. Local requests ignore proxies and refuse redirects.

A titles list can itself reveal health information, for example that lows repeat overnight. That is why questions follow the same rule.

## Known-answer tests

| Input | Expected output | Why |
| --- | --- | --- |
| "What basal would stop my morning highs?" | declined, morning highs still shown | asks for a setting |
| "What is my basal rate?" | answered from settings | looks something up |
| "Time in range was {{tir}}." citing `tir` | accepted | the number comes from code |
| "Time in range was 71%." | rejected | could be wrong |
| "Raise your overnight basal; lows were {{n}} nights." | rejected | health output boundary |
| a `higher` finding worded as "ran lower" | rejected | contradicts the data |
| personal data, model at another address | refused before any request | privacy |

## Alternatives considered

Letting the model write numbers and checking them afterwards. A checker has to guess which fact a number refers to, and a right number in the wrong place passes.

Letting the model query the data itself. It is more flexible, but each answer would need its own validation. It can be added later on top of the same facts.

A checker built on forbidden words. The first version was, and it let through 20 of 125 bad sentences written by someone who hadn't seen the list.

## Downstream effects

New package `insights/`. No table or `PIPELINE_VERSION` change.

## Validation

`uv run python main.py insights-eval` scores the checker and the question matching, and any connected model. Results are in `docs/operating_docs/INSIGHTS.md`.

The checker is not strong enough to trust with rewording. It rejects every bad sentence in the two test sets, but those sets were used to improve it. A separate reviewer then wrote 100 new false or misleading sentences, and about 60 were accepted. That is why rewording is off.
