"""18-21: the no-argument ``rag_run.live_fingerprints()`` the release check (check 2) calls.

Synthetic only: the world (index, knowledge dir, committed freeze file) is built under ``tmp_path`` and the process
environment is pointed at it. The Ollama version is monkeypatched except in the unreachable-server test, which relies on
the autouse fixture's closed port (a test never reaches a real server).
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest
from wsi_ai import release as rel
from wsi_ai.evaluation import rag_run
from wsi_ai.evaluation.rag_config import FROZEN_FILENAME, EvalError
from wsi_ai.evaluation.testing.rag_world import (
    RagWorld,
    build_rag_world,
    write_synthetic_joint_freeze,
)
from wsi_ai.generation.errors import LLMUnavailableError
from wsi_ai.knowledge.index_files import read_index_manifest
from wsi_ai.retrieval.config import RetrieverConfig

THRESHOLDS = {"t_vi": 0.25, "t_en": 0.0}
SYNTHETIC_OLLAMA = "0.0.0-synthetic"


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> RagWorld:
    """The synthetic world with the process environment pointed at it (no Ollama stub)."""
    built = build_rag_world(tmp_path / "world")
    for name, value in built.environ.items():
        if name.startswith("WSI_"):
            monkeypatch.setenv(name, value)
    monkeypatch.setenv("WSI_OLLAMA_HOST", "http://127.0.0.1:9")  # the closed port
    return built


@pytest.fixture
def stub_ollama(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rag_run, "live_ollama_version", lambda settings=None: SYNTHETIC_OLLAMA)


@pytest.mark.usefixtures("stub_ollama")
def test_live_fingerprints_equal_the_joint_block_of_the_same_world(world: RagWorld) -> None:
    frozen = write_synthetic_joint_freeze(world, thresholds=THRESHOLDS)
    live = rag_run.live_fingerprints()
    assert set(live) == {"rcfg", "gcfg"}
    assert live["rcfg"] == frozen.joint.rcfg
    assert live["gcfg"] == frozen.joint.gcfg


@pytest.mark.usefixtures("stub_ollama")
def test_live_fingerprints_apply_the_frozen_tuned_parameters(world: RagWorld) -> None:
    config = RetrieverConfig(similarity_floor=0.0, w_kg=0.5, k_vec=10)
    frozen = write_synthetic_joint_freeze(world, thresholds=THRESHOLDS, retriever_config=config)
    live = rag_run.live_fingerprints()
    assert live["rcfg"] == frozen.joint.rcfg
    assert live["gcfg"] == frozen.joint.gcfg
    manifest = read_index_manifest(world.indexes_dir, world.index_id)
    defaults = rag_run.compute_fingerprints(
        rcfg_identity=rag_run.rcfg_identity(manifest, dataclasses.replace(RetrieverConfig(), mode="hybrid")),
        generation=rag_run.live_generation_identity(ollama_version=SYNTHETIC_OLLAMA),
    )
    assert live["rcfg"] != defaults["rcfg"]


def test_a_different_ollama_version_changes_gcfg_only(world: RagWorld, monkeypatch: pytest.MonkeyPatch) -> None:
    write_synthetic_joint_freeze(world, thresholds=THRESHOLDS)
    monkeypatch.setattr(rag_run, "live_ollama_version", lambda settings=None: SYNTHETIC_OLLAMA)
    before = rag_run.live_fingerprints()
    monkeypatch.setattr(rag_run, "live_ollama_version", lambda settings=None: "9.9.9")
    after = rag_run.live_fingerprints()
    assert after["rcfg"] == before["rcfg"]
    assert after["gcfg"] != before["gcfg"]


@pytest.mark.usefixtures("stub_ollama")
def test_no_active_index_raises_instead_of_defaulting(world: RagWorld) -> None:
    write_synthetic_joint_freeze(world, thresholds=THRESHOLDS)
    (world.indexes_dir / "active.json").unlink()
    with pytest.raises(EvalError) as caught:
        rag_run.live_fingerprints()
    assert caught.value.error_code == "index_unavailable"


@pytest.mark.usefixtures("stub_ollama")
def test_no_freeze_file_raises_instead_of_defaulting(world: RagWorld) -> None:
    assert world.frozen_path.name == FROZEN_FILENAME
    assert not world.frozen_path.exists()
    with pytest.raises(EvalError) as caught:
        rag_run.live_fingerprints()
    assert caught.value.error_code == "protocol_not_frozen"


def test_an_unreachable_ollama_raises_instead_of_defaulting_the_version(world: RagWorld) -> None:
    write_synthetic_joint_freeze(world, thresholds=THRESHOLDS)
    with pytest.raises(LLMUnavailableError):
        rag_run.live_fingerprints()


@pytest.mark.usefixtures("stub_ollama")
def test_the_release_probe_reads_the_live_fingerprints(world: RagWorld) -> None:
    frozen = write_synthetic_joint_freeze(world, thresholds=THRESHOLDS)
    assert rel.default_probes().fingerprints() == {"rcfg_id": frozen.joint.rcfg, "gcfg_id": frozen.joint.gcfg}


@pytest.mark.usefixtures("stub_ollama")
def test_the_release_probe_reports_unavailable_when_an_input_is_missing(world: RagWorld) -> None:
    # no freeze file in this world: the probe names its owner and leaks no path
    with pytest.raises(rel.ProbeUnavailable) as caught:
        rel.default_probes().fingerprints()
    assert "unavailable (owner" in str(caught.value)
    assert str(world.root) not in str(caught.value)


def test_the_release_probe_reports_unavailable_when_ollama_is_unreachable(world: RagWorld) -> None:
    write_synthetic_joint_freeze(world, thresholds=THRESHOLDS)
    with pytest.raises(rel.ProbeUnavailable) as caught:
        rel.default_probes().fingerprints()
    assert "unavailable (owner" in str(caught.value)
