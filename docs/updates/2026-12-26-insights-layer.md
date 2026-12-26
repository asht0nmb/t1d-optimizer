# Insights layer

2026-12-26. New package `insights/` finds recurring patterns in a few weeks of data and answers questions about them, with every number traced to its source. How it works, how to run it and full results: `docs/operating_docs/INSIGHTS.md`. Rules: records 0400 and 0401, both proposed.

## Added

- `main.py insights` and `main.py insights-eval`, and an `insights` block in `config/user_config.yaml`.
- Findings for time above range by time of day, repeated lows, rises before breakfast, meal spacing, rises by meal, late boluses, and weekends.
- A connection to any OpenAI-compatible model server, used only to match questions to findings. Personal data is refused to any model that isn't on the same machine.
- Made-up patients with planted patterns, and an evaluation that counts what is found and what is wrongly reported.

## Found and fixed along the way

- The first check on model-written sentences was a list of forbidden words. It let through 20 of 125 bad sentences written by someone who hadn't seen it. It is now a list of allowed words.
- A separate review by another agent found 15 problems. The serious ones: some lows went missing (across midnight, before sensor gaps, or below the reporting bar), the shown numbers could contradict the test behind them, and most questions asking for a dose were not declined.
- When bad days came in runs, 39 of 200 patients with no pattern got a finding. It is now 8 of 200.
- The metrics thread reviewed how the metrics are used and found 8 points, including time of day being read from corrected time and not the pump's clock. It rechecked the four it had reproduced and they are gone.
- Meals on days when the pump's clock was set back are no longer compared, because their order can't be known.

## Checks

- `uv run pytest -q`, run in two parts: 1,670 passed, 51 skipped.
- `uv run python main.py insights-eval --seeds 20`: every pattern planted at its largest size was found in 20 of 20 patients. With nothing planted, 4 of 100 runs reported something.
- Best of four small local models at matching questions: Qwen2.5 3B, 71 of 83 right against 67 for keywords.

The findings were not checked against real events, and no real data was sent to any model.

## Limits

Modest patterns are often missed in 28 days. The checker is too weak for model rewording, so that is off.
