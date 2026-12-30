# Dashboard: how each label was checked

The Data quality page listed every stored column with its status but not the evidence. It now also shows what each label was compared with, from `core/field_checks.py`.

Checks: `uv run pytest -q tests/review`, and in `apps/web` the tests, `tsc`, lint and build. The page was opened on made-up data only.
