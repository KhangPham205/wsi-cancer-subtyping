"""The one fixture retriever (D-58, R-32).

:class:`FixtureRetriever` serves the packaged fixture packs: top-level
``synthetic: true`` with ``synthetic_fixture_*`` items carrying
``flags.synthetic: true``.  Test-mode only: :meth:`retrieve` raises
:class:`TestDoubleRefusedError` unless ``allow_fake_llm`` is set —
``allow_fixture_evidence`` does not admit it (D-08).  Phase 12 ships no
fixture retriever.

Synthetic-honesty note: fixture packs exercise plumbing only.
"""

from __future__ import annotations

import json
from importlib import resources
from pathlib import Path
from typing import Any, Mapping

from wsi_ai.generation.errors import TestDoubleRefusedError

__all__ = ["FixtureRetriever", "pack_path_for"]

#: Pack file per retrieval intent (Phase 12's canonical request order).
PACK_FILES: dict[str, str] = {
    "summary": "evidence_pack.summary.json",
    "next_steps": "evidence_pack.next_steps.json",
    "follow_up": "evidence_pack.follow_up.json",
}


def pack_path_for(pack_dir: Path, intent: str) -> Path:
    """The fixture pack file for *intent* (``KeyError`` for unknown intents)."""
    return pack_dir / PACK_FILES[intent]


class FixtureRetriever:
    """Serve the packaged fixture packs; refused outside test mode (D-08)."""

    def __init__(self, pack_dir: Path | str | None = None, *, allow_fake_llm: bool = False) -> None:
        if pack_dir is None:
            pack_dir = Path(str(resources.files("wsi_ai.generation") / "testing" / "packs"))
        self._pack_dir = Path(pack_dir)
        self._allow_fake_llm = allow_fake_llm

    def attribution_snapshot(self) -> dict[str, Any]:
        """The packaged synthetic snapshot behind :class:`FixtureResolver` (D-58).

        The pipeline's ``Retriever`` seam needs the snapshot every resolver
        reads; the one fixture retriever serves the same synthetic snapshot
        the resolver wraps, so render attribution resolves without a real
        index.  Test-mode only, like :meth:`retrieve`.
        """
        if not self._allow_fake_llm:
            raise TestDoubleRefusedError("Test doubles and fixture evidence are not allowed in this run.")
        path = Path(str(resources.files("wsi_ai.generation") / "testing" / "sources_snapshot.synthetic.json"))
        return json.loads(path.read_bytes())

    def index_identity(self) -> dict[str, Any]:
        """A fixed identity for the fixture packs (D-50/D-58).

        The five retrieval components are constant ``synthetic_fixture_*``
        markers: every pack of one request shares them, and any retriever
        change still invalidates ``ins_``/``ans_`` through them.
        """
        if not self._allow_fake_llm:
            raise TestDoubleRefusedError("Test doubles and fixture evidence are not allowed in this run.")
        return {
            "index_id": "idx_synthetic_fixture",
            "kg_version": "kg_synthetic_fixture",
            "qf_version": "qf_synthetic_fixture",
            "retriever_version": "fixture-retriever-1.0.0",
            "embedding_model_id": "synthetic-fixture-embedder",
            "retrieval_signature": "fixture|fixture|tpl:fixture|cfg:fixture",
        }

    def retrieve(
        self,
        *,
        task_id: str,
        predicted_label: str,
        confidence: Mapping[str, Any] | None = None,
        intent: str,
        question: str | None = None,
        language: str = "en",
    ) -> dict[str, Any]:
        """Return a deep copy of the fixture pack for *intent* (D-58)."""
        if not self._allow_fake_llm:
            raise TestDoubleRefusedError("Test doubles and fixture evidence are not allowed in this run.")
        _ = (task_id, predicted_label, confidence, question, language)
        path = pack_path_for(self._pack_dir, intent)
        return json.loads(path.read_bytes())
