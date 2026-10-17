"""Phase 8 benchmark artifact writer (08-12): fixture-pinned key trees, refusals, D-43 worker rule.

SYNTHETIC payloads only (the shape fixtures); nothing here is a performance measurement.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

from fixtures.committed_artifact_shapes import (
    PHASE8_BENCH_CMU1,
    PHASE8_BENCH_IDS_SIDECAR,
    PHASE8_BENCH_TCGA40X,
)

from wsi_ai.features import multi_encoder_benchmark as meb
from wsi_ai.privacy import artifact_ref


def deep_key_tree(value):
    """Dicts recurse; a non-empty list becomes the key tree of its first element; scalars are None."""
    if isinstance(value, dict):
        return {key: deep_key_tree(item) for key, item in value.items()}
    if isinstance(value, list) and value:
        return deep_key_tree(value[0])
    return None


def _payload_without_inputs(shape: dict) -> dict:
    payload = copy.deepcopy(shape)
    payload.pop("inputs")
    return payload


def _sidecar(role: str) -> dict:
    sidecar = copy.deepcopy(PHASE8_BENCH_IDS_SIDECAR)
    sidecar["slide_role"] = role
    return sidecar


def test_writer_round_trip_matches_fixture_shapes(tmp_path: Path) -> None:
    committed = tmp_path / "out" / "phase8_multi_encoder_cmu1.json"
    sidecars = {"cmu1": _sidecar("cmu1")}
    digests = meb.write_benchmark_artifacts(
        _payload_without_inputs(PHASE8_BENCH_CMU1), sidecars, committed_path=committed
    )

    written = json.loads(committed.read_text(encoding="utf-8"))
    sidecar_file = tmp_path / meb.SIDECAR_DIRNAME / "phase8_bench_ids_cmu1.json"
    sidecar_bytes = sidecar_file.read_bytes()

    assert deep_key_tree(written) == deep_key_tree(PHASE8_BENCH_CMU1)
    assert deep_key_tree(json.loads(sidecar_bytes)) == deep_key_tree(PHASE8_BENCH_IDS_SIDECAR)
    assert list(written) == list(meb.BENCHMARK_TOP_KEYS)
    assert written["inputs"][0] == artifact_ref("phase8_bench_ids_cmu1", hashlib.sha256(sidecar_bytes).hexdigest())
    assert digests["cmu1"] == hashlib.sha256(sidecar_bytes).hexdigest()
    assert digests["committed"] == hashlib.sha256(committed.read_bytes()).hexdigest()
    assert sidecar_bytes == meb.canonical_bytes(sidecars["cmu1"])


def test_tcga_write_matches_fixture_with_j2k_sidecar(tmp_path: Path) -> None:
    committed = tmp_path / "out" / "phase8_multi_encoder_tcga40x.json"
    sidecars = {"tcga_40x_bench_a": _sidecar("tcga_40x_bench_a"), meb.J2K_ROLE: _sidecar(meb.J2K_ROLE)}
    extra = [
        artifact_ref("cv_split_v1", "9" * 64),
        artifact_ref("cohort_extractions_v1", "c" * 64),
    ]
    meb.write_benchmark_artifacts(
        _payload_without_inputs(PHASE8_BENCH_TCGA40X), sidecars, committed_path=committed, extra_inputs=extra
    )
    written = json.loads(committed.read_text(encoding="utf-8"))
    assert deep_key_tree(written) == deep_key_tree(PHASE8_BENCH_TCGA40X)
    assert [ref["artifact"] for ref in written["inputs"]] == [
        "phase8_bench_ids_tcga_40x_bench_a",
        "phase8_bench_ids_tcga_j2k_bench_b",
        "cv_split_v1",
        "cohort_extractions_v1",
    ]
    assert (tmp_path / meb.SIDECAR_DIRNAME / "phase8_bench_ids_tcga_j2k_bench_b.json").is_file()


def test_honesty_levels_match_cohort_batch() -> None:
    from wsi_ai.datasets.cohort_batch import HONESTY_LEVELS

    assert meb.HONESTY_LEVELS == HONESTY_LEVELS


def test_module_is_torch_free() -> None:
    source = Path(meb.__file__).read_text(encoding="utf-8")
    assert "import torch" not in source and "from torch" not in source and "import timm" not in source
