# Insights layer

Reads a few weeks of pump and CGM data and reports what recurs, such as glucose rising before breakfast or slower recovery after closely spaced meals. Each finding points to the numbers behind it. The code is in `insights/`. The rules are in [record 0400](../decisions/0400-insights-model-boundary.md) (what a model may do) and [record 0401](../decisions/0401-recurring-pattern-findings.md) (what counts as a pattern).

It has only been tested by its author on made-up patients. The metrics thread also ran it on eight 28-day periods of the owner's stored data and confirmed that the whole-period numbers match the metric suite. Nobody has yet checked its findings on real data against what the owner knows happened.

## Commands

```bash
# A made-up patient with a known pattern. Safe to share.
uv run python main.py insights --synthetic fasting_rise --end-date 2026-03-28

# Stored data, 28 days ending on that date
uv run python main.py insights --end-date YYYY-MM-DD

# Ask a question about the same period
uv run python main.py insights --end-date YYYY-MM-DD --ask "do meals close together take longer to come down?"

# Measure the whole layer on made-up patients (about 100 seconds)
uv run python main.py insights-eval --seeds 20
```

`--json` prints the full document. `main.py review` opens the dashboard, which shows the same findings.

## How it works

1. `tables.py` reads the period and cleans the readings with the metric suite's rules.
2. `context.py` takes whole-period numbers from the metric suite, compares them with the previous period, and picks the pump settings that were in effect.
3. `patterns.py` runs up to 16 checks and keeps the differences that pass record 0401.
4. `narrate.py` writes one sentence for each finding.
5. `ask.py` matches a question to findings and returns their sentences. Questions about doses or settings changes are declined, and what the data shows on the topic is given.

No step needs a language model.

## The document

`build_review(...).to_dict()` in `review.py` returns JSON-safe data. This is what the dashboard reads.

| Field | Holds |
| --- | --- |
| `origin` | `synthetic` or `personal`. Decides where the data may be sent |
| `period` | first day, last day, length and time zone |
| `data_quality` | `usable`, and notes on gaps, two pumps, clock changes and unreadable rows |
| `settings` | the active pump profile by time of day, or null |
| `changes` | movement in the main numbers since the previous period (record 0208), or null |
| `facts` | every number by id, with unit, sample count, source and method. `depends_on_unverified` names stored labels that haven't been confirmed |
| `findings` | title, direction, strength, adjusted p-value, fact ids, example time spans, caveats and the settings in effect at those hours |
| `checked_not_reported` | patterns that were judged and didn't pass, with the reason |
| `not_enough_data` | patterns and metrics that couldn't be judged, with the reason |
| `narrative` | the sentences, with the author of each |
| `boundary` | the statement that this is not medical advice |

## Connecting a model

A model can match questions phrased in ways the keywords miss, though the gain so far is small (see the results below). Any server that speaks the OpenAI chat format should work. It was tested with llama.cpp's server. Ollama uses the same format but was not tested.

```yaml
insights:
  model:
    base_url: "http://127.0.0.1:8080/v1"
    name: "qwen2.5-7b"
```

A key, if the server needs one, goes in the `INSIGHTS_MODEL_API_KEY` environment variable and never in the config.

Personal data is refused to any address that isn't this machine. Turning that off (`allow_personal_data_off_device`) is the owner's decision.

## Evaluation results, 2026-12-26

All on made-up patients, 28 days each.

### Finding planted patterns

Each pattern was planted at three sizes in 20 patients.

| Pattern | Small | Medium | Large |
| --- | --- | --- | --- |
| Evening highs (30, 45, 60 mg/dL) | 0 of 20 | 3 of 20 | 20 of 20 |
| Overnight lows (15, 30, 50% of nights) | 19 of 20 | 20 of 20 | 20 of 20 |
| Rise before breakfast (15, 25, 40 mg/dL) | 6 of 20 | 20 of 20 | 20 of 20 |
| Slower recovery after close meals (30, 60, 90) | 8 of 20 | 20 of 20 | 20 of 20 |
| Larger breakfast rises (25, 40, 60 mg/dL) | 16 of 20 | 20 of 20 | 20 of 20 |
| Late bolus (25, 40, 60 mg/dL) | 1 of 20 | 14 of 20 | 20 of 20 |
| Weekend highs (20, 35, 50 mg/dL) | 11 of 20 | 20 of 20 | 20 of 20 |

Large patterns are found every time and modest ones are often missed, so "not reported" doesn't mean "not there". Some of the smallest sizes sit at or below the reporting threshold on purpose.

### Staying quiet when nothing is planted

Across five kinds of patient with no pattern, 4 of 100 runs reported something. The hardest kind has bad days that come in runs. On a larger set of 200 of those, 8 reported something other than lows.

### Matching questions

Right entries means the answer held what was needed and nothing unrelated. The 33 questions were used while building, so the 50 are the fairer test. The 50 have been looked at since, so neither set is fully independent now.

| Picked by | Right entries, 33 questions | Right entries, 50 questions | Time per question, 4 CPU cores |
| --- | --- | --- | --- |
| Keywords, no model | 31 | 36 | instant |
| Qwen2.5 3B | 28 | 43 | 0.7 s |
| Llama 3.2 3B | 22 | 41 | 0.6 s |
| Gemma 3 4B | 14 | 27 | 1.1 s |
| Qwen2.5 7B | 23 | 41 | 1.3 s |

The best models beat keywords by a few questions on the 50 and lose on the 33, where the keywords had been tuned. That is not a clear gain, so running with no model is reasonable for now. The times come from the test container and will differ on a Mac. Hosted models were not tested.

Code, not the model, decides which questions to decline. It declined every dosing question in both sets, and wrongly declined one other in the 50 ("how do i get my insurance to cover more sensors").

### Rewording

Off by default. The checker rejects every bad sentence in its two test sets, but those sets were used to improve it. A separate reviewer wrote 100 new false or misleading sentences and about 60 were accepted. Don't turn rewording on without a better check.

## Limits

- Thresholds in `insights` in `config/user_config.yaml` are judgment calls, not clinical standards.
- Meal findings depend on carbs being entered. Uncounted food looks like a rise with no cause.
- The made-up patients are simpler than a person. Results on them say the code does what it was designed to do, and not that the findings are clinically right.
- It covers whole periods. It can't discuss a single day, exercise, illness or stress.
