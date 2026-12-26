"""The generated docs match the code they describe."""

from scripts.generate_data_docs import stale


def test_generated_docs_are_current():
    assert stale() == [], "run: uv run python scripts/generate_data_docs.py"
