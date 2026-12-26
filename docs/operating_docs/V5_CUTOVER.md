# Moving to pipeline v5

None of this has been done. Production and the local files still hold v4 data. The steps are for Ashton, in this order. Each can be undone until step 5.

## 1. Look at your data without downloading anything

Before the branch is merged, open it in a second folder so your working copy stays as it is. From your `t1d-engine` folder:

```bash
git fetch origin claude/project-thread-nso5tj
git worktree add ../t1d-combined FETCH_HEAD
mkdir -p ../t1d-combined/data && cp -R data/processed ../t1d-combined/data/
cd ../t1d-combined && uv sync --group local
```

Then, in that folder:

```bash
uv run python main.py upgrade                       # writes data/upgraded, leaves data/processed alone
uv run python main.py audit --data data/upgraded    # counts only, nothing personal
uv run python main.py review --open                 # dashboard on this computer, needs Node.js
```

`review`, `metrics`, `insights`, `check`, `viz` and `dashboard` read `data/upgraded` once it exists, until `data/processed` changes or is in the current format. `--data FOLDER` picks another folder.

`upgrade` corrects names, bolus labels, suspension causes, gaps, sensor sessions and site changes. It can't bring back fields v4 threw away.

## 2. Download everything again, locally

```bash
uv run python main.py fetch --clean
uv run python main.py audit
```

Your current files are moved to a folder named `data/processed-before-<date>` and kept. The raw log is saved in `data/raw`, so later fixes need `main.py rebuild` and no download. Expect 7 to 12 minutes, based on the size of the history.

Go on when the audit has no `problem` lines. The one to read is `basal: agrees with the pump's counter`.

If a retired pump comes back with less history than the old files have, stop and keep the old folder. It is then the only copy.

## 3. Check three days by eye

Pick one ordinary day, one with a site problem and one near a clock change. Compare readings, boluses and total basal with t:connect.

## 4. Merge

Pause the nightly workflow first (Actions, Tandem Nightly Sync, Disable). The new sync refuses to write to a v4 database, so a run between this step and the next fails loudly and writes nothing.

## 5. Migrate Supabase

Take a backup. Then run `db/migrations/0004_schema_v5.sql` in the SQL editor. It is one transaction. The v4 tables move to a schema named `archive_v4` with every row, and new empty tables take their names.

Fill the new tables with either of these:

```bash
uv run python scripts/bootstrap_supabase.py         # from the local files of step 2
uv run python scripts/sync_tandem_to_supabase.py    # straight from Tandem
```

Until this finishes, the hosted dashboard shows no data. Turn the nightly workflow back on and check that its next run is green.

The live meal alert stays paused. It reads `requests` and `cgm`, whose old columns are still there, except for renamed ones.

## Going back

`db/migrations/rollback/0004_schema_v5_down.sql` puts the v4 tables back and drops the v5 ones. Rows synced after the migration are lost from Supabase and stay in the local raw archive. Reverting the merge brings back the code. Delete `archive_v4` only when you are sure.
