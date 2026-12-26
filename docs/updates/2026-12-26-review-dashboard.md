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

Display rules are in `docs/decisions/0500-review-bundle-display-rules.md`, marked proposed.

## Not verified

- The export has not been run on real pump data, which was not reachable from the build machine.
- The earlier Supabase pages were not opened with a real login after the restyle.
