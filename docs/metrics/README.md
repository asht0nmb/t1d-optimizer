# Metrics: how to run them and read them

```bash
uv run python main.py metrics                              # last 14 full days stored
uv run python main.py metrics --days 30 --compare          # and the 30 days before
uv run python main.py metrics --explain                    # with a definition under each metric
```

The output is personal health data and is printed only in your terminal.

## Reading the output

A metric shows a value or the reason it is withheld. A star marks a metric that rests on a data label that has not been verified yet, mostly basal and automatic corrections.

With `--compare`, each line gives the value before and after, the change, and a range in brackets. The range is built so that it holds the true change 95% of the time. "Can't tell from this much data" does not mean nothing changed. If the range runs from -9 to +6 points, a drop of 9 is still possible. A longer period narrows it.

"Clear" means the numbers differ by more than day-to-day variation explains, even after allowing for how many metrics are being compared. It does not say what caused the change.

## What to look at first

1. Coverage. Below 70% the rest is unreliable.
2. Time in range, time below range and time above range. These are the main clinical figures.
3. Coefficient of variation. The consensus calls 36% or less stable.
4. Low episodes, which count events. The same time below range can be one long low or many short ones.

The other variability and risk metrics mostly repeat these with a different emphasis. They are there because papers and the later algorithms use them.

## How the code fits together

| File in `core/metrics/` | What it does |
| --- | --- |
| `preprocess.py` | Cleans readings and puts them on an even 5-minute grid. Everything else starts here. |
| `cgm_metrics.py`, `variability.py`, `risk_indices.py` | The formulas. Each takes numbers and returns a number. |
| `episodes.py` | Finds lows and highs that last 15 minutes or more. |
| `insulin.py`, `meals.py` | Daily insulin totals, and the glucose response after each meal. |
| `agp.py` | The typical day: percentiles by time of day. |
| `registry.py` | Name, unit, plain definition, source and decision record of every metric. |
| `suite.py` | `compute_metric_suite` runs all of it for one period. The dashboard and the AI layer both read its result. |
| `compare.py` | `compare_suites` takes two results and says what changed. |
| `settings.py` | Reads the `metrics:` block in `config/user_config.yaml`. |

`scripts/metrics_report.py` is the terminal printout. `scripts/validate_metrics_against_iglu.py` checks the formulas against an outside package, and `scripts/compare_tconnect_export.py` checks stored data against a t:connect export.

The exact definitions, with worked examples, are in `docs/decisions/0200` to `0208`.
