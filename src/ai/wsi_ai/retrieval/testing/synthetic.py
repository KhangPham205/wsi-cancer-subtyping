"""Synthetic retrieval corpus builder and scripted test doubles (D-43).

:func:`build_synthetic_index` is a thin wrapper over Phase 11's
:func:`~wsi_ai.knowledge.index_build.build_index`: it assembles this phase's
4-source corpus (``testing/corpus/``: ``sources.yaml`` plus ``raw/*.md``,
with the 12-01 ``synthetic.kg.yaml`` fixture as the corpus KG), pins each raw
through Phase 11's :func:`~wsi_ai.knowledge.fetch.pin_file` — the same code
the operator uses — and builds with the real ``FakeHashEmbedder`` spec
(``fake:hash-v1``) and its real document/query templates.  No build step
(normalise, chunk, embed, KG compile, publish) is re-implemented here; every
Phase 11 import goes through :mod:`wsi_ai.retrieval.knowledge_io` (the D-01
seam).

Production modules must never import this package (an import-guard test pins
that): only tests and the synthetic-index builders reach into it.
"""

from __future__ import annotations

import dataclasses
import os
import shutil
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from wsi_ai.retrieval import knowledge_io
from wsi_ai.runtime import paths as paths_mod

__all__ = [
    "CORPUS_DIR",
    "CORPUS_SOURCE_IDS",
    "SYNTHETIC_TEXT_PREFIX",
    "RetrievalSyntheticIndex",
    "ScriptedQueryEmbedder",
    "build_synthetic_index",
    "make_index",
]

#: Package-data directory of the retrieval synthetic corpus (D-43).
CORPUS_DIR = Path(__file__).parent / "corpus"

#: The four project-authored sources, pinned in this order (byte-reproducible).
CORPUS_SOURCE_IDS: tuple[str, ...] = (
    "synthetic_guideline_a",
    "synthetic_review_b",
    "synthetic_glossary_c",
    "synthetic_patient_vi_d",
)

#: Required start of every synthetic text: never real guidance, never quotable.
SYNTHETIC_TEXT_PREFIX = "SYNTHETIC TEST TEXT — not medical guidance"

#: Who/what pinned the synthetic raws (fixed, so locks are byte-reproducible).
_PINNED_BY = "synthetic-fixture"

#: The fixed acquisition moment of every synthetic pin.
_RETRIEVED_AT = "2026-01-01T00:00:00Z"

#: The fixed pin moment of every synthetic pin (naive means UTC, like pin_file).
_PINNED_AT = datetime(2026, 1, 1, tzinfo=timezone.utc)


@dataclass(frozen=True)
class RetrievalSyntheticIndex:
    """A built retrieval synthetic index: ids plus the tmp tree it lives in."""

    index_id: str
    indexes_dir: Path
    knowledge_dir: Path
    knowledge_data_dir: Path


def _refuse_production_root(root: Path) -> None:
    """Refuse an out-root inside the real data tree or on a production dir."""
    data_root = Path(os.path.normpath(str(paths_mod.data_root())))
    if root == data_root or data_root in root.parents:
        raise ValueError("synthetic out_root must not be inside the data tree.")
    for default in (
        paths_mod.knowledge_dir(),
        paths_mod.knowledge_data_dir(),
        paths_mod.rag_indexes_dir(),
    ):
        if root == Path(os.path.normpath(str(default))):
            raise ValueError("synthetic out_root must not be a production directory.")


def _assemble_knowledge_tree(root: Path, corpus: Path) -> tuple[Path, Path, Path]:
    """Copy the corpus registry plus the 12-01 KG fixture into *root*."""
    knowledge_dir = root / "knowledge"
    knowledge_data_dir = root / "knowledge_data"
    raw_root = knowledge_data_dir / "raw"
    knowledge_dir.mkdir(parents=True, exist_ok=True)
    raw_root.mkdir(parents=True, exist_ok=True)
    for name in ("sources.yaml", "CHANGELOG.md"):
        shutil.copyfile(corpus / name, knowledge_dir / name)
    shutil.copytree(corpus / "reviews", knowledge_dir / "reviews", dirs_exist_ok=True)
    corpus_file = (corpus / "sources.yaml").read_text(encoding="utf-8")
    corpus_id = _corpus_id_of(corpus_file)
    kg_target_dir = knowledge_dir / "kg"
    kg_target_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(
        corpus / "kg" / "synthetic.kg.yaml", kg_target_dir / f"{corpus_id}.kg.yaml"
    )
    return knowledge_dir, knowledge_data_dir, raw_root


def _corpus_id_of(sources_text: str) -> str:
    """The ``corpus_id`` line of a ``sources.yaml`` text (no YAML import here)."""
    for line in sources_text.splitlines():
        if line.startswith("corpus_id:"):
            return line.split(":", 1)[1].strip().strip("'\"")
    raise ValueError("the corpus sources.yaml has no corpus_id.")


def build_synthetic_index(
    tmp: Path | str,
    knowledge_src: Path | str | None = None,
    *,
    activate: bool = False,
) -> RetrievalSyntheticIndex:
    """Build this phase's 4-source synthetic index under *tmp* (D-43).

    The corpus (default :data:`CORPUS_DIR`) is assembled into
    ``tmp/knowledge`` with the 12-01 KG fixture, each raw is pinned in
    source-id order through Phase 11's ``pin_file`` with fixed moments, and
    Phase 11's ``build_index`` builds with ``embedder_key="fake:hash-v1"`` on
    CPU.  The synthetic switch (``WSI_ALLOW_SYNTHETIC_CORPUS=1``) is set only
    in the environ passed to the build, never in the process environment.
    With ``activate=True`` the built index is activated inside its own tmp
    indexes dir.  Real data dirs are never touched.
    """
    corpus = Path(knowledge_src) if knowledge_src is not None else CORPUS_DIR
    root = Path(tmp).expanduser()
    if not root.is_absolute():
        root = paths_mod.repo_root() / root
    root = Path(os.path.normpath(str(root)))
    _refuse_production_root(root)
    knowledge_dir, knowledge_data_dir, raw_root = _assemble_knowledge_tree(root, corpus)
    inputs_dir = root / "inputs"
    synthetic_environ = {**os.environ, "WSI_ALLOW_SYNTHETIC_CORPUS": "1"}
    for source_id in sorted(CORPUS_SOURCE_IDS):
        payload = inputs_dir / source_id / f"{source_id}.md"
        payload.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(corpus / "raw" / f"{source_id}.md", payload)
        knowledge_io.pin_raw_file(
            knowledge_dir,
            source_id,
            payload,
            method="repo",
            pinned_by=_PINNED_BY,
            retrieved_at=_RETRIEVED_AT,
            raw_root=raw_root,
            allow_fixtures=True,
            pinned_at=_PINNED_AT,
        )
    indexes_dir = root / "indexes"
    settings = knowledge_io.knowledge_settings_from_env(synthetic_environ)
    settings = dataclasses.replace(
        settings,
        knowledge_dir=knowledge_dir,
        knowledge_data_dir=knowledge_data_dir,
        indexes_dir=indexes_dir,
    )
    build = knowledge_io.run_build_index(
        knowledge_io.make_build_request(
            settings=settings,
            embedder_key="fake:hash-v1",
            device="cpu",
            batch_size=1,
            raw_dirs=(raw_root,),
            normalized_dir=knowledge_data_dir / "normalized",
            indexes_dir=indexes_dir,
            gpu_lease=False,
            environ=synthetic_environ,
        )
    )
    if activate:
        knowledge_io.activate_index(
            indexes_dir,
            build.index_id,
            knowledge_dir=knowledge_dir,
            environ=synthetic_environ,
        )
    return RetrievalSyntheticIndex(
        index_id=build.index_id,
        indexes_dir=indexes_dir,
        knowledge_dir=knowledge_dir,
        knowledge_data_dir=knowledge_data_dir,
    )


class ScriptedQueryEmbedder:
    """Scripted query embedder for unit tests: canned vectors, no I/O (D-43).

    ``embed_queries`` returns the scripted row per text when the text is in
    *script*, else the *default* row (zeros of *dim*).  ``spec`` is an opaque
    pass-through (tests that need an identity hand one in); the production
    output guard never sees this double.
    """

    def __init__(
        self,
        dim: int,
        script: Mapping[str, Sequence[float]] | None = None,
        *,
        spec: Any = None,
    ) -> None:
        if dim < 1:
            raise ValueError("dim must be positive.")
        self._dim = dim
        self._script = {text: list(row) for text, row in (script or {}).items()}
        self.spec = spec

    @property
    def dim(self) -> int:
        """The embedding dimension this double answers with."""
        return self._dim

    def embed_queries(self, texts: Sequence[str]) -> Any:
        """One stacked row per text: the scripted row or zeros (no requests)."""
        rows = []
        for text in texts:
            row = self._script.get(text)
            if row is None:
                rows.append(np.zeros(self._dim, dtype="<f4"))
            else:
                vector = list(row)
                if len(vector) != self._dim:
                    raise ValueError("a scripted row must have dim entries.")
                rows.append(np.asarray(vector, dtype="<f4"))
        if not rows:
            return np.zeros((0, self._dim), dtype="<f4")
        return np.ascontiguousarray(np.stack(rows).astype("<f4"), dtype="<f4")


def make_index(
    *,
    chunks: Sequence[Any],
    vectors: Any,
    kg: Any = None,
    spec: Any = None,
    templates: Mapping[str, Any] | None = None,
    index_id: str = "idx_0000000000000000",
    vectors_id: str = "vec_0000000000000000",
    kg_version: str = "kg_" + "0" * 16,
    corpus_version: str = "2026.01.0",
    store: Any = None,
) -> Any:
    """Build an in-memory unverified ``RagIndex`` for unit tests (D-21).

    *chunks* are validated ``ChunkPayload`` objects, *vectors* the ``float32``
    ``[n, dim]`` matrix with row ``i`` == ``chunks[i]``.  No open check runs:
    the result is ``synthetic=True`` and ``verified=False``.  With *store*
    None a ``QdrantMemoryStore`` is hydrated exactly like production (needs
    ``qdrant_client``); pass any ``VectorStore`` to avoid it.  Production
    modules never call this (import-guard pinned).
    """
    from wsi_ai.retrieval.index import RagIndex  # noqa: PLC0415 — test-only edge
    from wsi_ai.retrieval.linking import AliasIndex  # noqa: PLC0415 — test-only edge
    from wsi_ai.retrieval.vector_store import (  # noqa: PLC0415 — test-only edge
        QdrantMemoryStore,
    )

    rows = list(chunks)
    matrix = np.ascontiguousarray(np.asarray(vectors, dtype="<f4"), dtype="<f4")
    if matrix.ndim != 2 or matrix.shape[0] != len(rows):
        raise ValueError("vectors rows must match the chunk rows.")
    by_chunk_id = {chunk.chunk_id: position for position, chunk in enumerate(rows)}
    if len(by_chunk_id) != len(rows):
        raise ValueError("chunk ids must be unique.")
    target = store
    if target is None:
        target = QdrantMemoryStore(collection_name=index_id, dim=matrix.shape[1])
        target.upsert_many(
            [chunk.chunk_id for chunk in rows],
            matrix,
            [chunk.model_dump(mode="json") for chunk in rows],
        )
    matrix.flags.writeable = False
    return RagIndex(
        index_id=index_id,
        vectors_id=vectors_id,
        kg_version=kg_version,
        corpus_version=corpus_version,
        manifest=None,
        embedder_spec=spec,
        chunks=tuple(rows),
        by_chunk_id=by_chunk_id,
        vectors=matrix,
        kg=kg,
        alias_index=AliasIndex.build(kg) if kg is not None else None,
        registry_snapshot=None,
        live_registry=None,
        templates=dict(templates) if templates is not None else {},
        store=target,
        synthetic=True,
        hydrate_ms=0.0,
        verified=False,
        opened=None,
    )
