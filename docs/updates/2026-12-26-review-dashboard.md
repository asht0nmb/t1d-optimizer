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

## Not verified

- Ten tests fail on the integration branch this one builds on, and the same ten fail here. Three need the `lightgbm` package and seven belong to label changes in progress.
- The export has not been run on real pump data, which was not reachable from the build machine.
- The earlier Supabase pages were not opened with a real login after the restyle.
