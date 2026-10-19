"""Synthetic corpus builder plus the D-20 index-open wrapper tests (D-43, D-20, D-21).

Task 1 (tracer) ships the ``synthetic``/``phase11_built`` tests: the thin
builder over Phase 11's build path, the fixture-source acceptance and the
Phase 11 open/refusal pair straight through the public opener.  Task 3
appends the wrapper, signature, delegation-spy, failure-matrix and templates
tests to this file.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from wsi_ai.knowledge.errors import IndexIncompatibleError
from wsi_ai.knowledge.registry import is_fixture_source
from wsi_ai.retrieval import knowledge_io
from wsi_ai.retrieval.testing.synthetic import (
    CORPUS_DIR,
    CORPUS_SOURCE_IDS,
    SYNTHETIC_TEXT_PREFIX,
    ScriptedQueryEmbedder,
    build_synthetic_index,
)


def _switch_environ() -> dict[str, str]:
    return {**os.environ, "WSI_ALLOW_SYNTHETIC_CORPUS": "1"}


def test_synthetic_corpus_ids_are_fixture_sources() -> None:
    """Every corpus source id satisfies ``is_fixture_source`` (D-43, R-32)."""
    assert len(CORPUS_SOURCE_IDS) == 4
    for source_id in CORPUS_SOURCE_IDS:
        assert source_id.startswith("synthetic_")
        assert is_fixture_source(source_id, {"synthetic": True})
    raw_files = sorted((CORPUS_DIR / "raw").glob("*.md"))
    assert [path.stem for path in raw_files] == sorted(CORPUS_SOURCE_IDS)
    for path in raw_files:
        text = path.read_text(encoding="utf-8")
        assert SYNTHETIC_TEXT_PREFIX in text


def test_synthetic_index_builds_in_tmp(tmp_path: Path) -> None:
    """The thin builder produces a genuine 4-source Phase 11 index in tmp."""
    before = dict(os.environ)
    built = build_synthetic_index(tmp_path / "synth")
    assert dict(os.environ) == before
    assert built.index_id.startswith("idx_")
    manifest = json.loads(
        (built.indexes_dir / built.index_id / "index_manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["synthetic"] is True
    assert manifest["embedder"]["key"] == "fake:hash-v1"
    assert manifest["counts"]["n_sources"] == 4
    assert manifest["counts"]["n_quotes"] == 18
    for name in ("chunks.jsonl", "vectors.npy", "kg.json", "sources.json"):
        assert (built.indexes_dir / built.index_id / name).is_file()


def test_synthetic_build_is_deterministic(tmp_path: Path) -> None:
    """Two builds in separate tmp dirs converge on the same index id."""
    first = build_synthetic_index(tmp_path / "first")
    second = build_synthetic_index(tmp_path / "second")
    assert first.index_id == second.index_id


def test_phase11_built_synthetic_opens_via_phase11_opener(tmp_path: Path) -> None:
    """The built index opens through Phase 11's public opener with the switch."""
    built = build_synthetic_index(tmp_path / "synth")
    opened = knowledge_io.open_verified_index(
        built.indexes_dir,
        built.index_id,
        knowledge_dir=built.knowledge_dir,
        environ=_switch_environ(),
    )
    assert opened.verified is True
    assert opened.synthetic is True
    assert len(opened.chunks) == opened.vectors.shape[0]
    assert set(opened.by_chunk_id) == {chunk.chunk_id for chunk in opened.chunks}
    for chunk in opened.chunks:
        assert is_fixture_source(chunk.source_id, chunk.flags)
        assert chunk.flags.synthetic is True


def test_phase11_built_synthetic_refuses_without_switch(tmp_path: Path) -> None:
    """Without the switch the same built index is refused (``synthetic_refused``)."""
    built = build_synthetic_index(tmp_path / "synth")
    environ = {
        key: value for key, value in os.environ.items() if key != "WSI_ALLOW_SYNTHETIC_CORPUS"
    }
    with pytest.raises(IndexIncompatibleError) as caught:
        knowledge_io.open_verified_index(
            built.indexes_dir,
            built.index_id,
            knowledge_dir=built.knowledge_dir,
            environ=environ,
        )
    assert caught.value.reason == "synthetic_refused"


def test_scripted_query_embedder_answers_canned_rows() -> None:
    """The scripted double returns canned rows, zeros by default, shape-checked."""
    import numpy as np

    embedder = ScriptedQueryEmbedder(4, {"hello": [1.0, 0.0, 0.0, 0.0]})
    vectors = embedder.embed_queries(["hello", "unknown"])
    assert vectors.shape == (2, 4)
    assert vectors.dtype == np.dtype("<f4")
    assert list(vectors[0]) == [1.0, 0.0, 0.0, 0.0]
    assert list(vectors[1]) == [0.0, 0.0, 0.0, 0.0]
    assert embedder.embed_queries([]).shape == (0, 4)
    with pytest.raises(ValueError):
        ScriptedQueryEmbedder(0)
    with pytest.raises(ValueError):
        ScriptedQueryEmbedder(4, {"bad": [1.0, 2.0]}).embed_queries(["bad"])
