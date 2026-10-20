"""Test doubles for generation tests (D-13, D-58).

Only tests reach into this package; production modules must never import it.
"""

from __future__ import annotations

from wsi_ai.generation.testing.fixture_retriever import FixtureRetriever

__all__ = ["FixtureRetriever"]
