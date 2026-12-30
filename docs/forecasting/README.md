# Offline glucose forecasting and pattern detection

Status: research, on a branch, awaiting the owner's review. Nothing here runs live, writes to the pump, or suggests a dose. Results rest on the bolus and carb labels that the 2026-12-26 data review found mislabeled in places, so every number below is provisional until those labels are verified.

This file keeps to methods and aggregate model errors, because the repo is public. Readings, dates and therapy settings stay out of it.

## What was asked

Find out which glucose prediction and retrospective pattern methods suit this data (a Tandem Control-IQ pump with a Dexcom sensor, about four years), prototype them, and backtest them against simple baselines with honest splits by time.

## What was read

| Source | What it contributed |
| --- | --- |
| GLYFE benchmark (De Bois et al., arXiv 2006.15946) | Nine models on OhioT1DM: persistence about 28 mg/dL RMSE at 30 minutes and 41 at 60, the best models about 20 and 32. Gaps between good models are small. |
| Prendin et al., Scientific Reports 13 (2023), PMC10558434 | A black-box LSTM learned insulin as raising glucose, because insulin is given when glucose is already rising. Accuracy did not reveal it. A physiology-informed input layer fixed the direction at no cost in accuracy. |
| PMB-NN (arXiv 2610.15456) and PhysioSeq2Seq (arXiv 2605.16860) | Recent hybrid models: physiology for insulin and carbs, a learned part for the rest. Both forecast without future doses, as here. |
| oref0 `lib/iob/calculate.js`, `lib/autotune-prep/categorize.js`, `lib/determine-basal/*` (MIT) | Insulin curve, BGI and deviation, the one-hour fade of the current deviation used in its projection. The curve was already ported in `detection/iob.py`. |
| Loop prediction documentation | Retrospective correction and insulin counteraction effect, Loop's name for deviation. |
| Meal detection papers (PMC5876595, PMC10709931) | Published detectors on simulated or small datasets reach 1 to 2.5 false detections a day at useful sensitivity, which sets expectations for unlogged-rise detection. |

## Data handling

- One 5-minute grid. A step holds only records stamped inside it, so no feature sees a later reading. Readings go through the shared CGM cleaning (record 0200), so values past 40 or 400 mg/dL and high or low statuses count as those limits (`forecasting/grid.py`, record 0300). The held-out table was rerun on 2026-12-26 after that change. The development-period and direction tables further down predate it.
- Each day uses the pump with the most CGM rows. Spare pumps log stray basal rows; adding them would double-count insulin.
- Steps are marked suspect, and never scored, on the last three days of each retired pump (the duplicated, clock-shifted rows found in the data review) and on days where the basal or live CGM stream is denser than the pump writes, which is what a clock set backwards produces. About 1.6% of steps are marked.
- Correction factor and carb ratio come from solving the pump's own bolus calculation backwards for each user bolus (`core/pump_settings.py`, record 0302). Insulin-on-board computed from the doses, with a 5-hour duration and 65-minute peak, tracks the pump's own reported IOB with a mean absolute difference of 0.54 units and correlation 0.96 across about 7,400 boluses. That is the check that the insulin model is fit for purpose.

## Forecasting backtest

Rolling origin: each test half-year is scored by models trained only on data ending a day and one horizon before it starts. Choices were made on three half-years from 2024-07 to 2025-12 (111,000 forecasts per horizon). The final 2026 half-years (about 64,000 forecasts per horizon) were run once at the end. Intervals come from resampling whole days, since forecasts five minutes apart are not independent.

Held-out 2026 results, RMSE in mg/dL, and the change at 60 minutes against trees on glucose alone (95% interval from resampling days, where computed):

| Model | 30 min | 60 min | 90 min | 120 min | 60 min vs glucose-only trees |
| --- | --- | --- | --- | --- | --- |
| Persistence (glucose stays put) | 31.3 | 50.6 | 63.2 | 72.0 | +9.3 [+8.7, +9.9] |
| Damped trend (15-minute slope, one fitted factor) | 28.6 | 49.2 | 62.7 | 71.8 | +7.9 |
| oref-style physiology, nothing fitted | 30.1 | 49.6 | 62.0 | 70.3 | +8.3 |
| Linear, glucose history only | 26.7 | 44.0 | 53.6 | 58.9 | +2.7 |
| Linear, all features | 26.0 | 42.7 | 52.3 | 57.8 | +1.4 |
| Trees, glucose history only | 25.1 | 41.3 | 50.9 | 56.6 | reference |
| Trees, + raw insulin and carb totals | 24.4 | 39.8 | 49.2 | 55.1 | −1.5 [−1.8, −1.2] |
| Trees, + physiology features | 24.3 | 39.8 | 49.2 | 55.2 | −1.5 |
| Trees, + physiology, insulin direction enforced | 24.8 | 40.7 | 50.4 | 56.3 | −0.6 [−0.8, −0.4] |

The development half-years gave the same picture; the two best tree models trade places there by under 0.2 mg/dL.

What it says:

1. Glucose history carries most of what can be forecast. Gradient-boosted trees on it alone beat persistence by 6 mg/dL at 30 minutes and 9 at 60.
2. Insulin and carbs add about 1.5 mg/dL at 60 to 120 minutes. Small, but the interval excludes zero in every horizon and period.
3. Physiology features (IOB, COB, insulin and carb effect still to come, deviation) do not beat raw dose totals for accuracy. Their value is in direction, below.
4. The oref-style projection, which fits nothing, is no better than persistence and runs about 9 mg/dL low at two hours. A likely cause, not verified: it treats insulin already given as acting in full, while Control-IQ then cuts basal, which it cannot see.
5. Errors are in line with published results on other data (GLYFE above), allowing for free-living closed-loop data with readings capped at 400.

### Does the model get insulin's direction right?

On the 2025H2 development period at 60 minutes, two units of insulin, or 40 g of carbs, were added to every test row, and the change in forecast was measured:

| Model | Median change, +2 U | Rows where insulin raised the forecast | Rows where carbs lowered it |
| --- | --- | --- | --- |
| Trees, + raw insulin and carbs | −1.5 mg/dL | 23% | 38% |
| Trees, + physiology | −3.2 mg/dL | 9% | 39% |
| Trees, + physiology, direction enforced | −3.7 mg/dL | 0% | 0% |
| Linear, all features | −14.0 mg/dL | 0% | 0% |

The unconstrained trees reproduce the published problem: the most accurate model says more insulin raises glucose a quarter of the time. Enforcing direction (monotone constraints on the insulin and carb effect, and dropping the raw dose features that let the model route around them) fixes it for about 1 mg/dL of accuracy at 60 minutes. Even then the response to insulin is far smaller than the pump's correction factor implies, so none of these models should be read as "what a dose would do". For anything that explains a situation rather than only forecasting it, the constrained model or the linear model is the one to use.

### Lows

Average-error models do worst exactly where it matters: when glucose ends up below 70, the tree and linear models miss by more than persistence does. Asked directly, "will any reading in the next 30 or 60 minutes be under 70", the picture changes. Average precision on the 2025 development half-years:

| Ranking by | 30 min | 60 min |
| --- | --- | --- |
| Current glucose only | 0.70 to 0.72 | 0.53 to 0.56 |
| Trees point forecast | 0.57 to 0.61 | 0.30 to 0.34 |
| Trees 10th-percentile forecast | 0.73 to 0.74 | 0.48 to 0.49 |
| Trees classifier for a low | 0.78 to 0.80 | 0.64 |

A point forecast ranks lows worse than current glucose alone. A classifier trained for lows ranks them clearly better. The held-out 2026 half-years agree: classifier 0.79 to 0.81 at 30 minutes and 0.67 to 0.69 at 60, against 0.72 to 0.75 and 0.57 to 0.61 for current glucose. This is retrospective scoring, not an alert.

## Retrospective patterns

`forecasting/episodes.py` (record 0304): the unexplained change per step (observed change minus the modelled effect of insulin and of logged carbs) is compared with its trailing 24-hour median, summed over 45 minutes, and a sum of 45 mg/dL or more opens an episode. Episodes with logged carbs within three hours before or one hour after are kept apart from those without. Episode rates and the share without carbs are in the private findings file.

The comparison with a trailing median, rather than zero, is there because the unexplained change runs above zero over long periods in this data. Either the insulin effect implied by the pump's correction factor is larger than what glucose shows, or there is intake the model never sees. Telling those apart needs the owner's knowledge.

`forecasting/patterns.py` (record 0305): time-of-day blocks over a 28-day window, tested by shuffling block labels within each day and holding the set to a 5% false-discovery rate. Built so that "the worst of eight blocks" is not reported as a finding when it is only the largest of eight noisy numbers. Which blocks differ in the stored data is in the private findings file. A window can show nothing significant, which is the point of testing.

### Glucose by day of infusion-set wear

`forecasting/site_age.py` (record 0306) compares each set only with its own first day, balances time of day, and drops the 12 hours before each change. That last step matters: a set is often changed because it is failing, so the hours before a change inflate any wear effect. The results are in the private findings file, since they are personal health statistics.

### Day-level drift outside meals

`forecasting/drift.py` (record 0307) is oref's autosens idea without the dosing parts. How well one day's or week's value predicts the next is in the private findings file. No daily "sensitivity" number is reported, because a single day is too noisy to carry one.

### Likely meals behind zero-carb override boluses

`forecasting/override_meals.py` (record 0308) scores each isolated zero-carb override by the carbs its aftermath implies, and calibrates the 15 g threshold on two groups the log already labels: user boluses with carbs, and zero-carb user boluses entered while high. A high score only says glucose fell less than the dose predicts. An override given while high, because insulin is expected to act less, explains that as well as unlogged food does. So a flagged bolus counts as food-like only when glucose also rose afterwards. The share of overrides carrying food is reported as a range: an upper bound from the flag alone, and a lower figure from the rise test. Both are in the private findings file. Only isolated overrides can be scored.

## What is not done

- Labels: carbs and bolus source come from the current tables. The override boluses without carbs are counted as insulin but not as carbs. Record 0308 flags the likely meals among them but the forecasting features don't use the flag yet.
- Clock changes inside the active pump's history are only caught when they duplicate hours. A forward change shifts time-of-day features for its stretch.
- Pump-reported IOB every five minutes and the profile and algorithm basal rates arrive with the data re-pull. The IOB check and the basal baseline (a 7-day trailing median today) should then be redone against them.
- Forced cartridge and tubing fills after a battery shutdown are not yet removed from the site-change events.
- No deep learning was tried. GLYFE and the Prendin paper both found little accuracy gain over well-fed simpler models, and the direction problem is worse there.

## Reproducing

```bash
uv sync --group ml
uv run pytest -q tests/forecasting tests/core/test_pump_settings.py
uv run python scripts/forecast_backtest.py --data data/processed --folds dev
uv run python scripts/forecast_backtest.py --data data/processed --folds final
```

The tables above were produced from a read-only copy of the production tables taken on 2026-12-26. Each fold takes about 20 seconds per horizon on four cores.
