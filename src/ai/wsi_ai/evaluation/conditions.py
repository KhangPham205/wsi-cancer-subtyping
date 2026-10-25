"""Generation conditions for the Phase 17 RAG evaluation (D-22, D-23, D-34).

Torch-free and qdrant-free at import (``test_eval_import_guard``): the
retriever classes are imported lazily.

* :class:`ModeRetriever` backs the R1 (``vector_only``), R2 (``kg_only``) and
  R3 (``hybrid``) conditions.  It wraps Phase 12's
  :class:`~wsi_ai.retrieval.retriever.GraphRAGRetriever` with the requested
  retrieval mode inside Phase 14's production :class:`RetrieverAdapter`, so the
  Phase 13 :class:`~wsi_ai.generation.pipeline.Retriever` protocol is fully
  satisfied: ``GraphRAGRetriever`` has no ``attribution_snapshot()`` and speaks
  the D-32 wrapper instead of the raw EvidencePack mapping (17-RESEARCH F-03,
  Pitfall 5).  The snapshot is always the wrapped index's own
  ``registry_snapshot`` (T-17-21-03), never re-read or borrowed.
* :data:`OPTIONAL_CONDITION_STATUS` records the optional conditions that are
  not run, with reasons (D-22 discretion).
* :class:`R0Runner` (the LLM-only baseline, outside the pipeline) and
  :func:`no_router_route` (the NOROUTER hook for ``run_generation``'s
  keyword-only ``route_fn``) are added below.

Synthetic-honesty note: nothing here measures retrieval or generation quality;
the tests drive the real code paths with the synthetic corpus and a scripted
provider to prove wiring only.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from typing import Any, Literal

__all__ = [
    "CONDITIONS",
    "OPTIONAL_CONDITIONS",
    "OPTIONAL_CONDITION_STATUS",
    "RETRIEVAL_MODES",
    "ModeRetriever",
]

#: The four mandatory generation conditions of D-22 (R0 is LLM-only).
CONDITIONS: tuple[str, ...] = ("R0", "R1", "R2", "R3")

#: The three optional conditions of D-22, recorded as "not run" (see below).
OPTIONAL_CONDITIONS: tuple[str, ...] = ("R3-O", "R3-ENPIVOT", "R3-DM")

#: Retrieval mode behind each retrieval condition (D-22).
RETRIEVAL_MODES: dict[str, str] = {"R1": "vector_only", "R2": "kg_only", "R3": "hybrid"}

#: Optional conditions that are not run, with the reasons (D-22: "Optional
#: conditions that are skipped are recorded as 'not run'").  None of them enters
#: ``gcfg``, the Holm families or the shipped pipeline, so no identity anchor
#: moves; the 17-13 checkpoint lets the user ask for any of them as follow-up.
OPTIONAL_CONDITION_STATUS: dict[str, dict[str, str]] = {
    "R3-O": {
        "status": "not run",
        "reason": (
            "Phase 12 exposes no public EvidencePack builder that runs its provenance checks: only the "
            "private GraphRAGRetriever._build_pack and a testing helper build a pack, so an oracle pack "
            "from the gold chunks could not be proven to pass the D-26 provenance checks."
        ),
    },
    "R3-ENPIVOT": {
        "status": "not run",
        "reason": (
            "Generating EN, translating with a translation-only prompt and applying the VI filters needs "
            "prompt variants inside run_generation, and D-23 allows route_fn as the only pipeline hook."
        ),
    },
    "R3-DM": {
        "status": "not run",
        "reason": (
            "The datamarking prompt variant needs a prompt variant inside run_generation, and D-23 allows "
            "route_fn as the only pipeline hook."
        ),
    },
}

_MODES: tuple[str, ...] = ("hybrid", "vector_only", "kg_only")


class ModeRetriever:
    """A Phase 13 ``Retriever`` over Phase 12's graph retriever in one mode (D-22, F-03).

    ``ModeRetriever(rag_index, embedder, mode="vector_only")`` builds
    ``GraphRAGRetriever(rag_index, embedder, config=replace(config, mode=mode))``
    and hands it to Phase 14's :class:`~wsi_ai.workers.assistant_jobs.RetrieverAdapter`
    (the R-46 production shape), which supplies the two members
    ``GraphRAGRetriever`` lacks: the unwrap of the D-32 envelope into the raw
    EvidencePack-1.0 mapping the pipeline hashes, and ``attribution_snapshot()``
    from ``rag_index.registry_snapshot`` (a non-empty ``sources`` mapping, or a
    ``ValueError`` when the index carries none).
    """

    def __init__(
        self,
        rag_index: Any,
        embedder: Any,
        *,
        mode: Literal["hybrid", "vector_only", "kg_only"],
        config: Any = None,
    ) -> None:
        if mode not in _MODES:
            raise ValueError(f"mode must be one of {list(_MODES)}, got {mode!r}.")
        from wsi_ai.retrieval.config import RetrieverConfig
        from wsi_ai.retrieval.retriever import GraphRAGRetriever
        from wsi_ai.workers.assistant_jobs import RetrieverAdapter

        base = config if config is not None else RetrieverConfig()
        self._mode = mode
        self._config = dataclasses.replace(base, mode=mode)
        self._graph_retriever = GraphRAGRetriever(rag_index, embedder, config=self._config)
        self._adapter = RetrieverAdapter(rag_index, self._graph_retriever)

    @property
    def mode(self) -> str:
        """The retrieval mode this retriever runs."""
        return self._mode

    @property
    def config(self) -> Any:
        """The frozen retriever configuration with ``mode`` applied."""
        return self._config

    @property
    def graph_retriever(self) -> Any:
        """The wrapped Phase 12 retriever (exposed for the wiring tests)."""
        return self._graph_retriever

    def index_identity(self) -> Mapping[str, Any]:
        """The Phase 12 identity superset of the wrapped retriever (mode is inside the config sha)."""
        return self._adapter.index_identity()

    def retrieve(
        self,
        *,
        task_id: str,
        predicted_label: str,
        confidence: Mapping[str, Any] | None,
        intent: str,
        question: str | None,
        language: str = "en",
    ) -> Mapping[str, Any]:
        """One raw EvidencePack-1.0 mapping for *intent* (the D-32 envelope unwrapped)."""
        return self._adapter.retrieve(
            task_id=task_id,
            predicted_label=predicted_label,
            confidence=confidence,
            intent=intent,
            question=question,
            language=language,
        )

    def attribution_snapshot(self) -> Mapping[str, Any]:
        """The wrapped index's own ``sources.json`` snapshot (D-45, T-17-21-03)."""
        return self._adapter.attribution_snapshot()
