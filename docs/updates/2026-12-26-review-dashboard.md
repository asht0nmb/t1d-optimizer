# 2026-12-26: Review dashboard

The web dashboard has new pages that show one review period at a time: overview, day, patterns, insulin, findings and data quality. They draw a file exported from Python and compute no metrics.

## How to see it

- Synthetic data: `uv run python main.py review --demo`
- Your own data: `uv run python main.py review --open`. The export goes to `data/review/review.json`, which git ignores, and the page answers only on this computer.

The first run installs web packages and builds the site. Later runs start at once unless the code changed.

## What changed

- `apps/review/` builds the bundle, holds the list of doubtful labels, and generates four weeks of synthetic data with known patterns in it (`PLANTED` in `synthetic.py`).
- `apps/web` runs in one of three modes, chosen in `lib/review/mode.ts`. With no setting it behaves as before, with the Supabase login and the earlier pages, now under `components/legacy/`. The colours and typeface changed on those pages too.
- `lib/queries/day.ts` read a suspension column that does not exist (`reason`). It now reads `suspend_reason`.
- The typeface is Atkinson Hyperlegible Next, made for readers with low vision, which diabetes can cause.

- Findings come from `insights.review.build_review`, with links that open the day and mark the time. The export uses no language model.
- Changes between two periods come from `core.metrics.compare` and are shown with their range.
- The data page lists every stored column from `core/field_labels.py` and whether its label has been checked.
- `npm run preview:file` in `apps/web` puts the synthetic demo into one HTML file.
- The insights report command is now `main.py insights`, because `main.py review` opens the dashboard.

## What a separate review found

A second agent reviewed the first version and found 15 problems. The most serious was that addresses ending in `.png` skipped the check that keeps a personal review on the owner's computer. The check now also runs where the file is read. The others included a page hidden by `.gitignore`, suspensions with no resume drawn over every later day, and unfinished days drawn as complete. All 15 were addressed, with tests for the data rules and the host check. The fixes themselves have not had a second review.

Display rules are in `docs/decisions/0500-review-bundle-display-rules.md`, marked proposed.

## Tried on the owner's data

The export ran on the owner's computer, from a temporary copy that was deleted afterwards. It finished without errors for 28 days, 90 days and an older period, and no pump serial appeared in the files. It turned up two things, both fixed:

- The data on that computer is in format 3 and the code expects 5, so carb ratio and correction factor were blank with no explanation. Every page now says so at the top, and so does the command.
- The longest period was never compared with the one before it, because only the days on show were passed to the metrics. The metrics now get the earlier period too.

## What two later reviews found

A second agent and the metrics thread each reviewed the pages. The metrics thread compared the file with the metric suite on ten 28-day periods of real data, and every metric, change and insulin average matched. The display had faults, now fixed with tests:

- An interval ending within a minute after midnight filled the whole next day.
- Once true times are stored, the curve would have moved away from the boluses whenever the pump clock was wrong. Everything now follows the pump clock.
- Boluses and carbs read as zero when their log was missing. They now read "Not known".
- The note about two pumps never appeared. Overlapping basal records are no longer drawn as one line.
- The overview could say time in range fell while the patterns page said it rose. Both now use the same comparison.
- Dose lines from the bolus calculator are named as calculated, and an unknown override no longer reads "No".
- Suspended insulin has its own pattern, separate from missing readings.
- `npm run start` and `npm run dev` now answer only on this computer.

## Differences left on real data, traced

The metrics thread's comparison left eight days in ten 28-day periods where the day page did not add up. Each was traced on a temporary copy of the real tables, since deleted.

- Missing readings (4 days): single readings lost here and there, in gaps too short to draw. The page already gives their total.
- Carbs (3 days): one bolus on each of two nights was entered just before midnight and delivered just after. The page now says how many grams fall on the other side of midnight.
- Basal (1 day): the day the clocks went back. The drawn line adds up to the day's total once the repeated hour is summed in order, so that figure was right. The same day did show a false hour of "no readings", because the pump does not repeat the hour. That is fixed.

A review of the combined branch found two more faults, both fixed: the steps of one site change could show as three changes, and a retired pump's suspension could cover the new pump's basal.

## The earlier hosted pages

Day, compare, trends, AGP, heatmap and search read glucose straight from the database, so a stored zero counted as a low. They now follow the cleaning rule in records 0001 and 0200, from one file, `apps/web/lib/cgm-clean.ts`. The day page counts a basal rate for at most 15 minutes, as the insulin page already did. Neither page takes suspensions out of basal, which the Python metrics do. The queries work before and after migration 0004.

The SQL was compared with the TypeScript rule on generated readings in a throwaway database, with and without the new status column, and gave the same counts. That comparison is not part of the test suite because it needs an extra package.

## Not verified

- The site change and pump swap fixes were tested on synthetic tables only.
- The export was checked for errors and counts. Nobody has compared its values with t:connect, and the pages have not been opened on real data.
- The earlier Supabase pages were not opened with a real login after the restyle.
