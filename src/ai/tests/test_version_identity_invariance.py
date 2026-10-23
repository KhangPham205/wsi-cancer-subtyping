"""Release version 1.0.0 feeds no identity (18-07, D-19, research F-8).

``wsi_ai.__version__`` is recorded in software/runtime blocks only (extractor, checkpoint and run-manifest
``software`` blocks, the index manifest ``runtime`` block). It must never reach ``feat_``, ``inf_`` or
``idx_`` ids, otherwise bumping the release number would orphan every cached feature, inference and index.
"""

from __future__ import annotations

import importlib.metadata
import inspect

import pytest

import wsi_ai
from wsi_ai.features import feature_store
from wsi_ai.features.feature_store import FeatureCacheIdentity
from wsi_ai.inference import results
from wsi_ai.inference.results import INFERENCE_PIPELINE_VERSION, compute_inference_id
from wsi_ai.knowledge import identity
from wsi_ai.knowledge.canonical import canonical_json_bytes
from wsi_ai.knowledge.chunking import ChunkerConfig
from wsi_ai.knowledge.embedders import EMBEDDER_SPECS
from wsi_ai.knowledge.identity import (
    IdentitySource,
    RagIndexIdentity,
    RagVectorsIdentity,
)

FAKE_SPEC = EMBEDDER_SPECS["fake:hash-v1"]

_SOURCES = [
    IdentitySource("synthetic_html_guideline_a", "aa" * 32, "rules-fp-1", "Guideline A", "en", "11" * 32),
    IdentitySource("synthetic_jats_review_b", "bb" * 32, "rules-fp-1", "Review B", "en", "22" * 32),
]


def _feature_id() -> str:
    return FeatureCacheIdentity(
        slide_id="slide_" + "0" * 16,
        slide_version="sv_" + "1" * 16,
        extraction_id="ext_" + "2" * 16,
        manifest_fingerprint="3" * 64,
        encoder_id="resnet50_trunc_imagenet",
        encoder_version="1",
        encoder_weights_sha256="4" * 64,
        preprocessing_fingerprint="5" * 64,
    ).feature_id()


def _index_id() -> str:
    vectors = RagVectorsIdentity.build(
        corpus_id="synthetic_kb",
        sources=_SOURCES,
        chunker_config=ChunkerConfig(),
        embedder=FAKE_SPEC,
    )
    return RagIndexIdentity.build(
        vectors_id=vectors.vectors_id(),
        sources_json_bytes=canonical_json_bytes({"corpus_id": "synthetic_kb", "sources": {}}),
        kg_version="kg_" + "0" * 16,
        kg_schema_version="1.0",
        kg_compiler_version="kgc-1.0.0",
        embedder=FAKE_SPEC,
    ).index_id()


def _identities() -> dict[str, str]:
    feature_id = _feature_id()
    return {
        "feature_id": feature_id,
        "inference_id": compute_inference_id(feature_id, "model_" + "6" * 16, "7" * 64),
        "index_id": _index_id(),
    }


def test_identities_ignore_the_wsi_ai_version_string(monkeypatch: pytest.MonkeyPatch) -> None:
    before = _identities()
    pipeline_before = INFERENCE_PIPELINE_VERSION

    monkeypatch.setattr(wsi_ai, "__version__", "9.9.9")
    assert wsi_ai.__version__ == "9.9.9"  # the patch is real, so equality below is meaningful
    after = _identities()

    assert after == before
    assert results.INFERENCE_PIPELINE_VERSION == pipeline_before == "1.1.0"


@pytest.mark.parametrize("module", [results, feature_store, identity], ids=lambda m: m.__name__)
def test_identity_modules_never_read_the_package_version(module: object) -> None:
    """Static guard: no identity module even mentions ``__version__`` (no later edit can feed it in unnoticed)."""
    assert "__version__" not in inspect.getsource(module)  # type: ignore[arg-type]


def test_installed_metadata_reports_release_version() -> None:
    assert importlib.metadata.version("wsi-ai") == "1.0.0"
    assert wsi_ai.__version__ == "1.0.0"
