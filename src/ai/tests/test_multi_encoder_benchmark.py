"""Phase 8 benchmark artifact writer (08-12): fixture-pinned key trees, refusals, D-43 worker rule.

SYNTHETIC payloads only (the shape fixtures); nothing here is a performance measurement.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest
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


# --------------------------------------------------------------------------- refusals (Task 2, XR-09)
HEX16 = "0123456789abcdef"
BARCODE = "TCGA-Z9-A001"
UUID = "0f1e2d3c-4b5a-4968-8778-695a4b3c2d1e"

#: identifier kinds that the committed profile must refuse anywhere in the payload
COMMITTED_LEAKS = {
    "slide_id": f"slide_{HEX16}",
    "extraction_id": f"ext_{HEX16}",
    "feature_id": f"feat_{HEX16}",
    "barcode": BARCODE,
    "uuid": UUID,
    "file_name": f"{BARCODE}-01Z-00-DX1.{UUID}.svs",
    "svs_file": "CMU-1.svs",
    "path": "/home/x/y",
    "runs_path": "experiments/runs/phase8_benchmarks/phase8_bench_ids_cmu1.json",
}


def _target_paths(tmp_path: Path, role: str = "cmu1") -> tuple[Path, Path]:
    return tmp_path / "out" / "committed.json", tmp_path / meb.SIDECAR_DIRNAME / f"phase8_bench_ids_{role}.json"


@pytest.mark.parametrize("kind", sorted(COMMITTED_LEAKS))
def test_injected_slide_id_writes_neither_file(tmp_path: Path, kind: str) -> None:
    leak = COMMITTED_LEAKS[kind]
    payload = _payload_without_inputs(PHASE8_BENCH_CMU1)
    payload["slide"]["note"] = leak
    committed, sidecar = _target_paths(tmp_path)

    with pytest.raises(meb.BenchmarkArtifactError) as exc_info:
        meb.write_benchmark_artifacts(payload, {"cmu1": _sidecar("cmu1")}, committed_path=committed)

    assert exc_info.value.code == "privacy_leak"
    message = str(exc_info.value)
    assert "/slide/note" in message  # a JSON pointer is named
    assert leak not in message and str(tmp_path) not in message  # never the matched text or a path
    assert not committed.exists() and not sidecar.exists()
    assert not (tmp_path / meb.SIDECAR_DIRNAME).exists()


@pytest.mark.parametrize("kind", ["barcode", "uuid", "file_name", "svs_file", "path"])
def test_sidecar_registry_profile_allows_internal_ids_refuses_paths(tmp_path: Path, kind: str) -> None:
    committed, sidecar_path = _target_paths(tmp_path)
    # slide_/ext_/feat_ ids are the sidecar's whole purpose and are written
    meb.write_benchmark_artifacts(
        _payload_without_inputs(PHASE8_BENCH_CMU1), {"cmu1": _sidecar("cmu1")}, committed_path=committed
    )
    assert "slide_" in sidecar_path.read_text(encoding="utf-8")
    committed.unlink()
    sidecar_path.unlink()

    leaky = _sidecar("cmu1")
    leaky["partition"] = COMMITTED_LEAKS[kind]
    with pytest.raises(meb.BenchmarkArtifactError) as exc_info:
        meb.write_benchmark_artifacts(
            _payload_without_inputs(PHASE8_BENCH_CMU1), {"cmu1": leaky}, committed_path=committed
        )
    assert exc_info.value.code == "privacy_leak"
    assert "/partition" in str(exc_info.value) and COMMITTED_LEAKS[kind] not in str(exc_info.value)
    assert not committed.exists() and not sidecar_path.exists()


def test_synthetic_refused_in_committed_benchmarks_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_repo = tmp_path / "repo"
    (fake_repo / "src" / "ai" / "wsi_ai").mkdir(parents=True)
    (fake_repo / "experiments" / "benchmarks").mkdir(parents=True)
    monkeypatch.setenv("WSI_REPO_ROOT", str(fake_repo))
    payload = _payload_without_inputs(PHASE8_BENCH_CMU1)
    payload["honesty_level"] = "SYNTHETIC-TESTED"
    refused = fake_repo / "experiments" / "benchmarks" / "phase8_multi_encoder_cmu1.json"
    sidecar = tmp_path / meb.SIDECAR_DIRNAME / "phase8_bench_ids_cmu1.json"

    with pytest.raises(meb.BenchmarkArtifactError) as exc_info:
        meb.write_benchmark_artifacts(payload, {"cmu1": _sidecar("cmu1")}, committed_path=refused)
    assert exc_info.value.code == "synthetic_in_committed_dir"
    assert str(tmp_path) not in str(exc_info.value)
    assert not refused.exists() and not sidecar.exists()

    # the same payload to a scratch path is written; a REAL-VERIFIED one may use the committed dir
    scratch = tmp_path / "scratch" / "bench.json"
    meb.write_benchmark_artifacts(payload, {"cmu1": _sidecar("cmu1")}, committed_path=scratch)
    assert json.loads(scratch.read_text(encoding="utf-8"))["honesty_level"] == "SYNTHETIC-TESTED"
    real = _payload_without_inputs(PHASE8_BENCH_CMU1)
    meb.write_benchmark_artifacts(real, {"cmu1": _sidecar("cmu1")}, committed_path=refused)
    assert refused.is_file()


def _drop(key: str):
    def mutate(payload: dict) -> None:
        del payload[key]

    return mutate


def _set(key: str, value):
    def mutate(payload: dict) -> None:
        payload[key] = value

    return mutate


@pytest.mark.parametrize(
    "mutate",
    [
        _drop("configs"),
        _set("unexpected_key", 1),
        _set("slide_role", "cmu2"),
        _set("honesty_level", "IMPLEMENTED"),
        _set("schema", "phase8_multi_encoder_benchmark/9.9"),
        _set("patch_count", float("nan")),
    ],
    ids=["missing_key", "unknown_key", "unknown_role", "bad_honesty", "bad_schema", "nan_value"],
)
def test_invalid_payload_refused(tmp_path: Path, mutate) -> None:
    payload = _payload_without_inputs(PHASE8_BENCH_CMU1)
    mutate(payload)
    committed, sidecar = _target_paths(tmp_path)
    with pytest.raises(meb.BenchmarkArtifactError) as exc_info:
        meb.write_benchmark_artifacts(payload, {"cmu1": _sidecar("cmu1")}, committed_path=committed)
    assert exc_info.value.code == "invalid_payload"
    assert not committed.exists() and not sidecar.exists()


def test_invalid_sidecar_keys_refused(tmp_path: Path) -> None:
    committed, _ = _target_paths(tmp_path)
    payload = _payload_without_inputs(PHASE8_BENCH_CMU1)
    for sidecars in (
        {},
        {"tcga_40x_bench_a": _sidecar("tcga_40x_bench_a")},  # not the payload's role
        {"cmu1": _sidecar("tcga_40x_bench_a")},  # role mismatch inside the sidecar
        {"cmu1": _sidecar("cmu1"), meb.J2K_ROLE: _sidecar(meb.J2K_ROLE)},  # the J2K sidecar is TCGA-only
    ):
        with pytest.raises(meb.BenchmarkArtifactError) as exc_info:
            meb.write_benchmark_artifacts(payload, sidecars, committed_path=committed)
        assert exc_info.value.code == "invalid_payload"
    assert not committed.exists() and not (tmp_path / meb.SIDECAR_DIRNAME).exists()


def test_canonical_sidecar_bytes_stable_and_ref_order(tmp_path: Path) -> None:
    sidecar = _sidecar("tcga_40x_bench_a")
    reordered = dict(reversed(list(sidecar.items())))
    assert meb.canonical_bytes(sidecar) == meb.canonical_bytes(reordered)  # key order never matters

    j2k = _sidecar(meb.J2K_ROLE)
    extra = [artifact_ref("cv_split_v1", "9" * 64), artifact_ref("cohort_extractions_v1", "c" * 64)]
    sidecars = {"tcga_40x_bench_a": sidecar, meb.J2K_ROLE: j2k}
    first = tmp_path / "first" / "bench.json"
    second = tmp_path / "second" / "bench.json"
    payload = _payload_without_inputs(PHASE8_BENCH_TCGA40X)
    meb.write_benchmark_artifacts(payload, sidecars, committed_path=first, extra_inputs=extra)
    directory = tmp_path / meb.SIDECAR_DIRNAME
    snapshot = {path.name: path.read_bytes() for path in directory.iterdir()}
    meb.write_benchmark_artifacts(payload, sidecars, committed_path=second, extra_inputs=extra)

    assert {path.name: path.read_bytes() for path in directory.iterdir()} == snapshot  # byte-identical rewrite
    assert first.read_bytes() == second.read_bytes()
    assert sorted(snapshot) == [
        "phase8_bench_ids_tcga_40x_bench_a.json",
        "phase8_bench_ids_tcga_j2k_bench_b.json",
    ]
    refs = json.loads(first.read_text(encoding="utf-8"))["inputs"]
    assert refs[0]["sha256"] == hashlib.sha256(snapshot["phase8_bench_ids_tcga_40x_bench_a.json"]).hexdigest()
    assert refs[1]["sha256"] == hashlib.sha256(snapshot["phase8_bench_ids_tcga_j2k_bench_b.json"]).hexdigest()
    assert [ref["artifact"] for ref in refs[2:]] == ["cv_split_v1", "cohort_extractions_v1"]
    assert all(b"\r" not in data and data.endswith(b"\n") for data in snapshot.values())
