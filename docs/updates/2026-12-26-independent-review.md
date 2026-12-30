# Independent review of the combined branch

Two reviewers that wrote none of the code read the combined branch at `f764532` and ran it on synthetic data. One took storage, download, upgrade and migration 0004. The other took the places where the five branches meet. They confirmed 25 faults. No fault was found in the migration.

The fixes below were written afterwards by the same threads that wrote the code. They have tests, and they have not had a second independent review.

## Download and storage

- A second folder made with `git worktree` loses its download when it is removed. `V5_CUTOVER.md` now copies the login file in and the results back out, and says when the folder can go.
- `fetch --clean` moved the stored files before it had logged in. It now logs in and lists the pumps first.
- A part that failed was only logged, and `fetch` said it was complete. It now names the missing dates and exits with an error. A reply without a list of events is a failure too, and a pump that returns nothing at all is reported.
- Saving a shorter reply over an archived one lost events. An archived file now only grows. `fetch-day` archives as well.
- Tables were written in place, so a crash could leave half a file. They are written beside the old file and swapped, and `upgrade` builds its folder the same way.
- `update` accepted tables without a readable version. It now refuses. Rows with a blank key are never treated as copies of each other.
- `sync --start` with a later date moved the bookmark past the days in between. It no longer does.
- `audit --against FOLDER` counts the hours an older copy has and the new one lacks. The audit also counts days without readings.

## Rows and labels

- Rows are only added, so a clock change or the second part of an extended bolus arriving later never reached rows already stored. Both are now corrected, on all three backends.
- A G7 sensor joined again counted as a second session. It is matched on its signature.
- The comparison with the pump's basal counter reported a pass when no day could be compared. It reports `skipped`, and a day's first row may still hold the previous day's total.
- `algorithm_state` was always empty for G6 readings.
- `check`, `viz` and the local dashboard mixed the rates of two pumps on a swap day. `check` and `viz` also averaged zeros and assumed 288 readings a day. They use the shared cleaning and daily insulin now.

The dashboard, insights, glucose and metric threads fixed the faults in their parts and describe them in their own entries.

## Not settled

- The sensor's own rate of change is divided by ten for every sensor. One raw log confirms that for G7. The library's comments suggest G6 may differ. Compare `trend_mgdl_per_min` with the readings after the download.
- A backfilled reading that spans a clock change is labelled with the clock at its arrival.
- `rebuild` can't restore `pump_settings`, since the pump log doesn't hold it. It says so.
