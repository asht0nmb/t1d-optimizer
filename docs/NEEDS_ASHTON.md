# Needs Ashton

One list for all the overnight threads. Each entry says what is blocked or undecided, what was done in the meantime, and what to do to settle it. The repo is public, so no personal health values, dates tied to readings, or identifiers here.

## Data foundation

In order of how much waits on them.

- Blocked: a full new download. It needs your Tandem login, which these threads did not have. Until then the restored fields and true times are empty. To settle: follow steps 1 to 3 of `docs/operating_docs/V5_CUTOVER.md`. Your current files are kept.
- Blocked: the Supabase change. `db/migrations/0004_schema_v5.sql` is written and was tested forwards, back and forwards again on a throwaway database. Production was only read. To settle: steps 4 and 5 of the same page.
- Undecided: records `docs/decisions/0001` to `0010`. They are marked proposed and the code follows them. These are the choices you may see differently:
  - 0003: time without insulin means suspended time. Control-IQ setting the rate to zero is reported separately.
  - 0008: a gap starts at 15 minutes. Change `cgm_gaps.min_minutes` for another limit.
  - 0009: steps up to 60 minutes apart are one site change. Change `site_changes.step_window_minutes`.
  - 0002: your home time zone labels the pump clock, also while travelling. `timestamp_utc` holds that time converted to UTC, which can be several minutes early because the pump's clock runs slow.
  - 0005: the alarm names, listed in `docs/operating_docs/PUMP_CODES.md`.
- Undecided: `scripts/repair_nightly_sync_tz.py` and two older docs on `main` hold dated bolus ids and one CGM sequence number from your pump. They name nobody and hold no glucose values, and `main` is public. To settle: accept them, or ask for a history rewrite like the October one. The script should not be run again either way.
- Undecided: do totals and averages about you count as personal? `docs/ml-notes/clustering.md`, `supervised-models.md` and `ERRATA-2026-10-14.md` hold the length of your history, its coverage, day-type profiles and shares. They name nobody and hold no dated readings, and copies are on older pushed branches. The same kind of number was taken out of the overnight documents. To settle: keep them, or say to remove them, and whether from the history too.
- Would help: some stretches of the stored history hold neither readings nor basal, although Tandem lists the pump as covering them. Older downloads could lose a part without saying so. The new `fetch` names a part that fails, so the download will show whether Tandem has them. If you remember not using the pump then, that also settles it.
- Would help: three days you know well, compared by eye with t:connect after the download.
- For information: what was found for each of your notes is in `docs/operating_docs/DATA_REVIEW_2026-12-26.md`. Every stored column was checked on 2026-12-30: `docs/updates/2026-12-30-field-label-check.md` lists the wrong labels that were not in your notes, and `DATA_CATALOG_V5.md` says how each one was checked.

## Metrics

- Undecided: are the definitions in `docs/decisions/0200` to `0208` right? They are marked proposed and the code already follows them. To settle: read them, then mark each accepted or say what to change. The two most open to opinion are 0200 (values beyond 40 to 400 are counted as 40 or 400, not dropped) and 0206 (a meal needs entered carbs, so an override without carbs is not a meal). Also new in 0205: when no pump gives basal or a bolus for 24 hours, the pump counts as not worn and those days are left out of insulin and carb averages.
- Partly settled: stored glucose readings and boluses were checked against the t:connect CSV in the project folder and agree (`docs/updates/2026-12-26-tconnect-export-check.md`). Still wanted: a Dexcom Clarity summary and a t:connect summary that shows basal and total daily insulin, for the same 14 days. Do not commit them.
- Undecided, privacy: earlier versions of record 0205 and of the 2026-12-30 metrics update gave figures from your own data: how many days had no pump worn, how long the pump was stopped, and how far average insulin changed. They are gone from the current files but remain in the history of the public overnight branches. To settle: decide this together with the similar item for the glucose record.

## Glucose algorithms

- Ready for review: `docs/forecasting/README.md` and draft records `docs/decisions/0300` to `0308`. The code follows them. Most open to opinion: 0304 (what counts as an unexplained rise, thresholds in `patterns` in the config) and 0302 (recovering correction factor and carb ratio from past bolus calculations, which assumes the correction target in `forecasting.correction_target_mgdl`; if the target changed over the years, say when).
- Undecided, needs your knowledge: over long periods, glucose rises more than the pump's correction factor and logged carbs explain. Either insulin acts less than the correction factor says, or there is intake that isn't logged. The pattern code works around it by comparing with a trailing median. Which do you think it is?
- Would help: label a sample of unexplained-rise episodes (meal, site, illness, other). Without labels there is no precision figure for 0304. A private list is in the project files under `forecasting/`.
- Would help: say whether a `cannula` site-change event reliably marks a new site for you, and how long you usually wear one. Record 0306 compares glucose by day of wear and depends on that.
- Would help: when you override a bolus upward without entering carbs, is it usually for food you didn't count, or a correction you thought was too small? Record 0308 estimates the mix from glucose afterwards; your answer is the check on it.
- Waiting on the re-pull, not on you: redo the insulin-on-board check against the pump's own five-minute IOB.
- Undecided, privacy: earlier versions of `docs/forecasting/README.md` and record 0308 carried summary statistics from your own data. They covered how often unexplained rises happen and when in the day, the effect of infusion-set wear, how day-to-day drift persists, and counts of override boluses. They are gone from the current files but are still in the history of every overnight branch, and of the open pull request into `main`. They never reached `main`. Nothing has been rewritten. To settle: accept them as they are, or have the branches cleaned before merging. A squash merge keeps them out of `main`'s history, but the branches and the pull request would still show them. The same question applies to `scripts/repair_nightly_sync_tz.py` and two older docs, which contain dated pump record numbers.

## AI insights

- Undecided: local or hosted model. It affects only how well plain-language questions are matched to findings, because the findings and their wording need no model. Until you choose, none is connected and keywords do the matching. Test results for four small local models are in `docs/operating_docs/INSIGHTS.md`. On 200 questions the code hadn't been tuned on, models got 66 to 70 of 100 and the current keywords 70, so none is clearly better. Suggested: stay with no model for now, and use Qwen2.5 3B or 7B locally if you want to go further, since nothing then leaves your machine. Hosted models were not tested. To settle: start a local server and fill in `insights.model` in the config, or say you want a hosted one. A hosted one would also need `allow_personal_data_off_device: true`, which nobody but you should set.
- Undecided: are the rules in `docs/decisions/0400` and `0401` right? They are marked proposed and the code follows them. Most open to opinion in 0401: lows skip the chance test, and the size a difference needs before it is reported (`insights` in the config).
- Would help most: run `uv run python main.py insights --end-date YYYY-MM-DD` on a month you remember well, and say which findings match what happened and which look wrong. Nobody has checked the findings on real data in that way. Wait for the new labels if you can, since meal findings use them.
- For your information: having a model reword findings exists but is off. A reviewer got about 60 of 100 false or misleading sentences past the checker, so it should stay off.

## Dashboard

- Undecided: are the display rules in `docs/decisions/0500` right? They are marked proposed and the code follows them. To settle: read the record, then compare three of your own days with t:connect using `uv run python main.py review --open`.
- Blocked: the new pages do not run on the hosted site, because it has nowhere to keep a review file. The hosted site still shows the earlier pages. To settle: choose where a review is stored, for example a private Supabase table, which needs a production migration.
- Waiting on the download under Data foundation: the pump data on your Mac is in format 3, so the dashboard has no carb ratios or correction factors and may show old labels. It says so at the top of every page. `uv run python main.py upgrade` corrects the labels in a new folder without a download.
- Undecided: the Next.js security upgrade for `main`. The integration branch and this one now use a patched version, while `main` and the hosted site still have the affected one. To settle: merge the overnight work, or approve a small pull request with only the upgrade.
- Undecided, privacy: one dashboard test and one row in record 0500 used a carb amount and times of day close to a real entry of yours, with no real date. They now use invented numbers, but the first version is in this branch's history. It belongs with the history question under Glucose algorithms.
