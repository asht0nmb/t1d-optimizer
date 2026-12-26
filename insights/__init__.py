"""AI insights layer: facts, recurring patterns, checked wording.

Read order: ``review`` (the entry point), ``patterns`` (what counts as a
finding), ``verify`` (what wording is allowed). The rules are in
``docs/decisions/0400`` and ``0401``.

This package reads normalized tables and never writes them. It imports nothing
from ``ingestion/``.
"""
