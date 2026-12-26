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
| `checked_not_reported` | patterns that were judged and didn't pass, with the reason. Small but consistent ones include their numbers |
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

Each pattern was planted at three sizes in 20 patients. "Noted" means the difference was consistent but smaller than the size reported as a pattern. It is then listed under `checked_not_reported` with its numbers. The cells read reported + noted.

| Pattern | Small | Medium | Large |
| --- | --- | --- | --- |
| Evening highs (30, 45, 60 mg/dL) | 0 + 18 | 3 + 17 | 20 |
| Overnight lows (15, 30, 50% of nights) | 19 | 20 | 20 |
| Rise before breakfast (15, 25, 40 mg/dL) | 6 + 12 | 20 | 20 |
| Slower recovery after close meals (30, 60, 90 minutes) | 8 + 12 | 20 | 20 |
| Larger breakfast rises (25, 40, 60 mg/dL) | 16 + 4 | 20 | 20 |
| Late bolus (25, 40, 60 mg/dL) | 1 + 12 | 14 + 6 | 20 |
| Weekend highs (20, 35, 50 mg/dL) | 11 + 6 | 20 | 20 |

The small patterns were missed because of the size cut-offs, not because the evidence was weak: the chance test alone passed in nearly all of them, and doubling the period to 56 days did not help. Lowering the cut-offs would report differences too small to matter much, so they are noted instead.

### Staying quiet when nothing is planted

Five kinds of patient with no pattern, 200 of each.

| Patient | Any finding | A finding other than lows | A small one noted |
| --- | --- | --- | --- |
| Steady | 0 | 0 | 1 |
| Noisy | 5 | 1 | 0 |
| Noisy, with extra meals | 3 | 1 | 2 |
| Noisy and high | 2 | 2 | 0 |
| Bad days that come in runs | 26 | 7 | 0 |

The lows in these patients are real lows in the made-up data that came by chance, and lows are reported without a chance test on purpose.

### Matching questions

**Accuracy on questions the code had never seen: 57 of 100 right, and later 70 of 100.** A question is right when the answer holds everything needed and nothing unrelated. Separate agents wrote the sets without seeing the code. Each was committed before scoring, scored once, and then used to improve the matching.

| Set | Unseen score | After tuning on it |
| --- | --- | --- |
| First 100, keywords | 57 | 84 |
| Second 100, keywords | 70 | 70 |
| First 100, dosing questions declined | 20 of 28 | 28 of 28 |
| Second 100, dosing questions declined | 22 of 40 | 38 of 40 |

The unseen scores are the ones to expect in use. The tuned ones only guard against going backwards. Only the dosing check was tuned on the second set.

With local models picking the entries, on the same unseen sets:

| Picked by | First 100 | Second 100 | Time per question, 4 CPU cores |
| --- | --- | --- | --- |
| Keywords as they were for that set | 57 | 70 | instant |
| Qwen2.5 3B | 69 | 66 | about 0.6 s |
| Qwen2.5 7B | 66 | 70 | about 1.3 s |
| Llama 3.2 3B | 58 | not run | about 0.6 s |

Models beat the first keywords and only match the improved ones. Running with no model is reasonable for now. Times come from the test container and will differ on a Mac. Hosted models were not tested.

### Declining dosing questions

Expect some requests for advice to get through, mainly indirect ones such as "roughly what would cover a bagel". What gets through still receives only sentences about the data, because nothing in the system can write advice. Since the second test, every answer that isn't declined also ends with a line saying it is not advice on doses or settings. Some harmless questions are declined too, 9 of 72 and 7 of 60 in the unseen tests.

### Rewording

Off by default. The checker rejects every bad sentence in its two test sets, but those sets were used to improve it. A separate reviewer wrote 100 new false or misleading sentences and about 60 were accepted. A fresh set of 160 sentences was scored once: 119 of 120 bad ones were rejected and 20 of 40 good ones accepted. The two results differ because the reviewer had read the checker and aimed at its gaps. Don't turn rewording on without a better check.

## Limits

- Thresholds in `insights` in `config/user_config.yaml` are judgment calls, not clinical standards.
- Meal findings depend on carbs being entered. Uncounted food looks like a rise with no cause.
- The made-up patients are simpler than a person. Results on them say the code does what it was designed to do, and not that the findings are clinically right.
- It covers whole periods. It can't discuss a single day, exercise, illness or stress.
