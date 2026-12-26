# Walkthrough of the December 2026 build

What was built overnight on 26 December 2026, in plain words. It says what each part does, in what order to read it, and how to check it against data you know.

## In one paragraph

The pump writes a log of small events. This project turns that log into tables, cleans the glucose readings, computes metrics, looks for patterns, and shows the result in a dashboard. The values in the old tables were right, but many names and joins were wrong, so anything built on them could mislead. The table code was rewritten first, and the parts after it were built on the corrected names. Nothing here changes a pump or suggests a dose.

```
pump log -> tables -> cleaning -> metrics -> patterns -> report and dashboard
         ingestion/          core/          insights/    apps/review, apps/web
                                            forecasting/ (research only)
```

## What changed in each part

### 1. Tables (`ingestion/`, `core/`)

The old code kept part of each event, gave some columns names that did not match their contents, and paired events only inside one download. Now:

- Dropped fields are kept, for example carb ratio, correction factor and the programmed basal rate.
- One bolus can be a meal, a correction and an override at once.
- Suspensions, glucose gaps, sensor sessions and site changes are worked out from the full history instead of one download.
- Every alarm has one documented name, found by its type and number together.
- The raw log is saved, so a later labelling fix needs no new download.

### 2. Metrics (`core/metrics/`)

There are 40 metrics, each with a definition, a unit and a sample count. A metric is left out, with a reason, when there is too little data. The old code counted stored zeros as very low glucose. A zero is really a reading above or below the sensor's range, or an unexplained one, and is now treated as such.

### 3. Patterns and report (`insights/`)

This looks for things that recur, such as a rise before breakfast. A pattern is reported only if it passes a statistical test that allows for how many patterns were tried. Every sentence points to the numbers behind it. No language model is needed or used unless you configure one.

### 4. Glucose forecasting (`forecasting/`)

Research on past data, not a feature. Recent glucose carries most of what can be forecast. The most accurate model still got the direction of insulin wrong in about a quarter of cases, so it can't be used to ask what a dose would do.

### 5. Dashboard (`apps/review/`, `apps/web/`)

Python writes one file and the web pages draw it. These pages compute no metrics, so they show the same numbers as the command line. They run on your computer only. The older hosted pages still query Supabase and do their own sums.

## Reading order

About an hour and a half in all. You can stop after any step.

1. `docs/operating_docs/DATA_REVIEW_2026-12-26.md`: your notes, with what was found and done for each.
2. `docs/decisions/0004-bolus-labels.md`, then `core/bolus_labels.py`. This is the shortest rule, and it answers your `enrich.py` question.
3. `docs/decisions/0003-delivered-basal.md`, then `core/insulin_delivery.py`. This is where the most insulin was miscounted.
4. `ingestion/builders.py`, `build_request_df` first. It shows how one bolus request is put together from several pump messages.
5. `ingestion/derive.py`: suspensions, gaps, sensor sessions and site changes.
6. `docs/decisions/0200-*` and `core/metrics/suite.py`: how the metrics are assembled.
7. `docs/operating_docs/INSIGHTS.md` and `docs/forecasting/README.md`, if you want them.

The other files support these. `docs/operating_docs/DATA_CATALOG_V5.md` explains every column when you meet one you don't know.

## Check it yourself

Set up the second folder with step 1 of `docs/operating_docs/V5_CUTOVER.md`. Replace the dates with ones you remember.

**1. A bolus you changed by hand.** Pick a day when you raised or lowered a suggested dose.

```bash
uv run python main.py check --date YYYY-MM-DD --view enriched
```

Find it by time under "Bolus labels". It should say `override`, how far you moved it, and also `meal` if you entered carbs. Compare the units and carbs with t:connect. The time can be a few minutes later than in t:connect, because we store when delivery finished.

**2. A day the pump stopped.** Pick a day with an occlusion, an empty cartridge or a dead battery. The same command lists the suspension with its start, length and cause. "Total basal insulin" should count nothing for that stretch.

**3. A stretch without readings.** Pick a day you changed the sensor or left the pump behind. Open that day in `uv run python main.py review --open --end YYYY-MM-DD`. The hatched area should match the empty part of the t:connect graph. Gaps under 15 minutes are not drawn.

**4. Two weeks of glucose.** Compare `uv run python main.py metrics --days 14 --end YYYY-MM-DD` with a t:connect or Clarity report for the same dates. Mean glucose and time in range should agree within about a point. A bigger difference is worth a note, with the dates.

**5. Basal, after the new download only.** `uv run python main.py audit` compares our basal total with the pump's own counter. This is the strongest check there is, because the pump did the adding.

If one of these fails, write down the date and what you expected. That is more useful than knowing which file is wrong.

## What is still unproven

- No new download has been run. The new table code has seen one real raw day and made-up events.
- Patterns were tested on made-up patients with known answers. Nobody has compared their findings on your data with what really happened.
- The decision records are proposals until you accept them.
