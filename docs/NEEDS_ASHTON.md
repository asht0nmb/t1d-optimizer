# Needs Ashton

One list for all the overnight threads. Each entry says what is blocked or undecided, what was done in the meantime, and what to do to settle it. The repo is public, so no personal health values, dates tied to readings, or identifiers here.

## Data foundation

## Metrics

- Undecided: are the definitions in `docs/decisions/0200` to `0208` right? They are marked proposed and the code already follows them. To settle: read them, then mark each accepted or say what to change. The two most open to opinion are 0200 (values beyond 40 to 400 are counted as 40 or 400, not dropped) and 0206 (a meal needs entered carbs, so an override without carbs is not a meal).
- Partly settled: stored glucose readings and boluses were checked against the t:connect CSV in the project folder and agree (`docs/updates/2026-12-26-tconnect-export-check.md`). Still wanted: a Dexcom Clarity summary and a t:connect summary that shows basal and total daily insulin, for the same 14 days. Do not commit them.

## Glucose algorithms

- Ready for review: `docs/forecasting/README.md` and draft records `docs/decisions/0300` to `0308`. The code follows them. Most open to opinion: 0304 (what counts as an unexplained rise, thresholds in `patterns` in the config) and 0302 (recovering correction factor and carb ratio from past bolus calculations, which assumes the correction target in `forecasting.correction_target_mgdl`; if the target changed over the years, say when).
- Undecided, needs your knowledge: over long periods, glucose rises more than the pump's correction factor and logged carbs explain. Either insulin acts less than the correction factor says, or there is intake that isn't logged. The pattern code works around it by comparing with a trailing median. Which do you think it is?
- Would help: label a sample of unexplained-rise episodes (meal, site, illness, other). Without labels there is no precision figure for 0304. A private list is in the project files under `forecasting/`.
- Would help: say whether a `cannula` site-change event reliably marks a new site for you, and how long you usually wear one. Record 0306 compares glucose by day of wear and depends on that.
- Would help: when you override a bolus upward without entering carbs, is it usually for food you didn't count, or a correction you thought was too small? Record 0308 estimates the mix from glucose afterwards; your answer is the check on it.
- Waiting on the re-pull, not on you: redo the insulin-on-board check against the pump's own five-minute IOB.

## AI insights

## Dashboard

- Undecided: are the display rules in `docs/decisions/0500` right? They are marked proposed and the code follows them. To settle: read the record, then compare three of your own days with t:connect using `uv run python main.py review --open`.
- Blocked: the new pages do not run on the hosted site, because it has nowhere to keep a review file. The hosted site still shows the earlier pages. To settle: choose where a review is stored, for example a private Supabase table, which needs a production migration.
- Undecided: upgrade Next.js. `npm audit --omit=dev` in `apps/web` reports a critical advisory for the installed version, and `main` and the hosted site use the same one. No version was changed here, so that the upgrade can be its own pull request. To settle: approve a pull request that runs `npm audit fix`.
