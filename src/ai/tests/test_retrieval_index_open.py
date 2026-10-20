"""Synthetic corpus builder plus the D-20 index-open wrapper tests (D-43, D-20, D-21).

Task 1 (tracer) ships the ``synthetic``/``phase11_built`` tests: the thin
builder over Phase 11's build path, the fixture-source acceptance and the
Phase 11 open/refusal pair straight through the public opener.  Task 3
appends the wrapper, signature, delegation-spy, failure-matrix and templates
tests to this file.
"""

from __future__ import annotations

import ast
import inspect
import json
import os
from pathlib import Path

import numpy as np
import pytest

from wsi_ai.knowledge.errors import (
    IndexIncompatibleError,
    IndexUnavailableError,
)
from wsi_ai.knowledge.registry import is_fixture_source
from wsi_ai.retrieval import knowledge_io
from wsi_ai.retrieval import errors as retrieval_errors
from wsi_ai.retrieval.config import RetrievalSettings
from wsi_ai.retrieval.index import RagIndex, open_rag_index
from wsi_ai.retrieval.testing.synthetic import (
    CORPUS_DIR,
    CORPUS_SOURCE_IDS,
    SYNTHETIC_TEXT_PREFIX,
    ScriptedQueryEmbedder,
    build_synthetic_index,
    make_index,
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


# ------------------------------------------------------------- Task 3: wrapper

COLLISION_FIXTURES = (
    Path(__file__).resolve().parent / "fixtures" / "knowledge" / "alias_collisions"
)

TEMPLATES_YAML = """\
schema_version: "query-templates/1.0"
qf_version: "qf-1.0.0"
intents:
  summary:
    topics: [overview, histopathology]
    relations: {has_feature: 1, marker_positive: 1}
  next_steps:
    topics: [care_pathway]
    relations: {confirmed_by: 1, next_step: 3}
  follow_up:
    topics: "*"
    relations: {"*": 1}
"""


def _write_templates(knowledge_dir: Path, text: str = TEMPLATES_YAML) -> None:
    target_dir = knowledge_dir / "queries"
    target_dir.mkdir(parents=True, exist_ok=True)
    (target_dir / "templates.yaml").write_text(text, encoding="utf-8")


def _settings(
    indexes_dir: Path, knowledge_dir: Path, environ: dict[str, str]
) -> RetrievalSettings:
    return RetrievalSettings.from_env(
        environ, indexes_dir=indexes_dir, knowledge_dir=knowledge_dir
    )


@pytest.fixture(scope="module")
def built_index(tmp_path_factory: pytest.TempPathFactory):
    """One shared activated 4-source synthetic build for every wrapper test."""
    return build_synthetic_index(tmp_path_factory.mktemp("retrieval-synth"), activate=True)


@pytest.fixture()
def opened_settings(built_index, tmp_path: Path) -> RetrievalSettings:
    """Settings pointed at a writable knowledge-dir copy carrying templates."""
    import shutil

    knowledge_dir = tmp_path / "knowledge"
    shutil.copytree(built_index.knowledge_dir, knowledge_dir)
    _write_templates(knowledge_dir)
    return _settings(
        built_index.indexes_dir,
        knowledge_dir,
        {"WSI_ALLOW_SYNTHETIC_CORPUS": "1"},
    )


def test_signature_pinned() -> None:
    """D-20: the wrapper signature is exactly ``(settings, index_id=None, *, embedder=None)``."""
    signature = inspect.signature(open_rag_index)
    assert list(signature.parameters) == ["settings", "index_id", "embedder"]
    assert signature.parameters["index_id"].default is None
    embedder_param = signature.parameters["embedder"]
    assert embedder_param.default is None
    assert embedder_param.kind is inspect.Parameter.KEYWORD_ONLY


def test_retrieval_errors_are_phase11_class_objects() -> None:
    """The wrapper raises the same class objects Phase 11 defines (D-08)."""
    assert retrieval_errors.IndexUnavailableError is IndexUnavailableError
    assert retrieval_errors.IndexIncompatibleError is IndexIncompatibleError


def test_wrapper_opens_phase11_built_index(opened_settings: RetrievalSettings) -> None:
    """A synthetic index opens through the wrapper with hydration (D-20, D-21)."""
    rag = open_rag_index(opened_settings)
    assert isinstance(rag, RagIndex)
    assert rag.verified is True
    assert rag.synthetic is True
    assert rag.opened.embedder_verified is True
    assert rag.embedder_spec.key == "fake:hash-v1"
    assert rag.manifest.index_id == rag.index_id
    assert rag.vectors_id and rag.kg_version and rag.corpus_version
    assert len(rag.chunks) == rag.vectors.shape[0]
    assert rag.vectors.dtype == np.dtype("<f4")
    assert rag.vectors.flags.writeable is False
    assert set(rag.by_chunk_id) == {chunk.chunk_id for chunk in rag.chunks}
    for chunk in rag.chunks:
        assert rag.chunks[rag.by_chunk_id[chunk.chunk_id]].chunk_id == chunk.chunk_id
    assert rag.store.count() == len(rag.chunks)
    assert rag.hydrate_ms >= 0.0
    assert rag.templates["qf_version"] == "qf-1.0.0"
    assert rag.alias_index is not None and len(rag.alias_index) > 0
    hits = rag.store.search(rag.vectors[0], limit=3)
    assert hits[0].chunk_id == rag.chunks[0].chunk_id
    rag.close()
    with pytest.raises(RuntimeError):
        rag.store.search(rag.vectors[0], limit=1)


def test_wrapper_refuses_without_switch(
    built_index, tmp_path: Path
) -> None:
    """Without the switch the wrapper refuses exactly like Phase 11 (D-20)."""
    import shutil

    knowledge_dir = tmp_path / "knowledge"
    shutil.copytree(built_index.knowledge_dir, knowledge_dir)
    _write_templates(knowledge_dir)
    settings = _settings(built_index.indexes_dir, knowledge_dir, {})
    with pytest.raises(IndexIncompatibleError) as caught:
        open_rag_index(settings, built_index.index_id)
    assert type(caught.value) is IndexIncompatibleError
    assert caught.value.reason == "synthetic_refused"
    assert caught.value.error_code == "index_incompatible"


def test_wrapper_delegates_all_artifact_checks(
    opened_settings: RetrievalSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exactly one opener call carries the exact kwarg set (D-20, XR-06)."""
    calls: list[dict] = []
    real = knowledge_io.open_verified_index

    def spy(
        indexes_dir,
        index_id=None,
        *,
        knowledge_dir,
        pinned_index_id=None,
        embedder=None,
        load_vectors=True,
        environ=None,
    ):
        calls.append(
            {
                "indexes_dir": indexes_dir,
                "index_id": index_id,
                "knowledge_dir": knowledge_dir,
                "pinned_index_id": pinned_index_id,
                "embedder": embedder,
                "load_vectors": load_vectors,
                "environ": environ,
            }
        )
        return real(
            indexes_dir,
            index_id,
            knowledge_dir=knowledge_dir,
            pinned_index_id=pinned_index_id,
            embedder=embedder,
            load_vectors=load_vectors,
            environ=environ,
        )

    monkeypatch.setattr(knowledge_io, "open_verified_index", spy)
    rag = open_rag_index(opened_settings)
    try:
        assert len(calls) == 1
        (call,) = calls
        assert call["indexes_dir"] == opened_settings.indexes_dir
        assert call["index_id"] is None
        assert call["knowledge_dir"] == opened_settings.knowledge_dir
        assert call["pinned_index_id"] == opened_settings.pinned_index_id
        assert call["environ"] == {"WSI_ALLOW_SYNTHETIC_CORPUS": "1"}
        assert call["load_vectors"] is True
        assert call["embedder"] is not None
        assert call["embedder"].spec.key == "fake:hash-v1"
    finally:
        rag.close()


def test_index_module_owns_no_phase11_checks() -> None:
    """AST guard: the wrapper owns only the templates check plus hydration."""
    root = Path(__file__).resolve().parents[1] / "wsi_ai" / "retrieval"
    tree = ast.parse((root / "index.py").read_text(encoding="utf-8"))
    opener_calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "open_verified_index"
    ]
    assert len(opener_calls) == 1
    literals = {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }
    forbidden = {
        "index_corrupt",
        "registry_missing",
        "schema_unsupported",
        "alias_collision",
        "synthetic_refused",
        "embedder_missing",
        "embedder_mismatch",
    }
    assert not (literals & forbidden), f"local check logic: {literals & forbidden}"
    assert "templates_incompatible" in literals
    assert "index_missing" in literals
    manifest_attrs = {
        node.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "manifest"
    }
    assert manifest_attrs <= {"embedder", "topics"}, manifest_attrs
    opened_manifest_attrs = {
        node.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Attribute)
        and isinstance(node.value.attr, str)
        and node.value.attr == "manifest"
    }
    assert opened_manifest_attrs <= {"vectors_id", "kg_version", "corpus_version"}, (
        opened_manifest_attrs
    )


def test_pin_precedence_and_no_fallback(tmp_path: Path) -> None:
    """Pinned id wins over active.json; a pinned miss never falls back (D-20)."""
    built = build_synthetic_index(tmp_path / "synth", activate=True)
    import shutil

    knowledge_dir = tmp_path / "knowledge"
    shutil.copytree(built.knowledge_dir, knowledge_dir)
    _write_templates(knowledge_dir)
    switch = {"WSI_ALLOW_SYNTHETIC_CORPUS": "1"}
    active_only = _settings(built.indexes_dir, knowledge_dir, switch)
    assert active_only.pinned_index_id is None
    rag = open_rag_index(active_only)
    try:
        assert rag.index_id == built.index_id
    finally:
        rag.close()
    bogus = "idx_" + "f" * 16
    assert bogus != built.index_id
    pinned = RetrievalSettings.from_env(
        {**switch, "WSI_RAG_INDEX_ID": bogus},
        indexes_dir=built.indexes_dir,
        knowledge_dir=knowledge_dir,
    )
    with pytest.raises(IndexUnavailableError) as caught:
        open_rag_index(pinned)
    assert caught.value.reason == "index_missing"
    explicit = RetrievalSettings.from_env(
        {**switch, "WSI_RAG_INDEX_ID": bogus},
        indexes_dir=built.indexes_dir,
        knowledge_dir=knowledge_dir,
    )
    rag = open_rag_index(explicit, built.index_id)
    try:
        assert rag.index_id == built.index_id
    finally:
        rag.close()


def test_templates_qf_version_rejected(opened_settings: RetrievalSettings) -> None:
    """An unsupported ``qf_version`` raises ``templates_incompatible`` (D-20)."""
    _write_templates(
        opened_settings.knowledge_dir,
        TEMPLATES_YAML.replace('"qf-1.0.0"', '"qf-9.9.9"'),
    )
    with pytest.raises(IndexIncompatibleError) as caught:
        open_rag_index(opened_settings)
    assert type(caught.value) is IndexIncompatibleError
    assert caught.value.reason == "templates_incompatible"


def test_templates_topic_and_relation_rejected(
    opened_settings: RetrievalSettings,
) -> None:
    """A topic outside the manifest (or a relation outside the KG) is refused."""
    _write_templates(
        opened_settings.knowledge_dir,
        TEMPLATES_YAML.replace("[overview, histopathology]", "[overview, no_such_topic]"),
    )
    with pytest.raises(IndexIncompatibleError) as caught:
        open_rag_index(opened_settings)
    assert caught.value.reason == "templates_incompatible"
    _write_templates(
        opened_settings.knowledge_dir,
        TEMPLATES_YAML.replace("{has_feature: 1, marker_positive: 1}", "{no_such_relation: 1}"),
    )
    with pytest.raises(IndexIncompatibleError) as caught:
        open_rag_index(opened_settings)
    assert caught.value.reason == "templates_incompatible"


def test_make_index_builds_unverified_in_memory(built_index) -> None:
    """``make_index`` hydrates in-memory parts with no checks (D-21)."""
    pytest.importorskip("qdrant_client")
    opened = knowledge_io.open_verified_index(
        built_index.indexes_dir,
        built_index.index_id,
        knowledge_dir=built_index.knowledge_dir,
        environ={"WSI_ALLOW_SYNTHETIC_CORPUS": "1"},
    )
    rag = make_index(
        chunks=list(opened.chunks[:2]),
        vectors=opened.vectors[:2],
        kg=opened.kg,
    )
    assert isinstance(rag, RagIndex)
    assert rag.synthetic is True
    assert rag.verified is False
    assert rag.opened is None
    assert set(rag.by_chunk_id) == {chunk.chunk_id for chunk in opened.chunks[:2]}
    assert rag.store.count() == 2
    rag.close()


def test_phase11_failure_matrix_through_wrapper(built_index, tmp_path: Path) -> None:
    """Every corruption row matches Phase 11's class, reason and code (XR-10)."""
    from wsi_ai.knowledge.testing.index_corruptions import (
        INDEX_CORRUPTION_CASES,
        apply_index_corruption,
    )

    case_ids = [case.case_id for case in INDEX_CORRUPTION_CASES]
    assert len(case_ids) == 23
    by_id = {case.case_id: case for case in INDEX_CORRUPTION_CASES}
    failures: list[str] = []
    for case_id in case_ids:
        setup = apply_index_corruption(
            built_index,
            case_id,
            tmp_root=tmp_path / "cases",
            alias_fixture_dir=COLLISION_FIXTURES,
        )
        _write_templates(setup.knowledge_dir)
        try:
            knowledge_io.open_verified_index(
                setup.indexes_dir,
                setup.index_id,
                knowledge_dir=setup.knowledge_dir,
                embedder=setup.embedder,
                environ=setup.environ,
            )
            expected = None
        except Exception as exc:  # noqa: BLE001 - the matrix asserts on it
            expected = (type(exc), getattr(exc, "reason", None), getattr(exc, "error_code", None))
        settings = _settings(setup.indexes_dir, setup.knowledge_dir, dict(setup.environ))
        try:
            rag = open_rag_index(settings, setup.index_id, embedder=setup.embedder)
        except Exception as exc:  # noqa: BLE001 - the matrix asserts on it
            actual = (type(exc), getattr(exc, "reason", None), getattr(exc, "error_code", None))
        else:
            rag.close()
            actual = None
        case = by_id[case_id]
        if expected is None or actual is None:
            failures.append(f"{case_id}: unexpectedly opened")
        elif not (
            actual[0] is expected[0]
            and actual[1:] == expected[1:]
            and expected[0] is case.expected_error
            and expected[1] == case.expected_reason
        ):
            failures.append(f"{case_id}: expected={expected} actual={actual}")
    assert failures == []
