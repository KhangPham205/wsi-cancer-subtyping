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


# --------------------------------------------------------------------------- D-43 cohort worker rule (Task 3)
DUAL = {"convnextv2_tiny_in22k_imagenet", "swin_tiny_in22k_imagenet"}


def _dual(payload: dict, compression: str, workers: int) -> dict:
    configs = payload["configs"] if compression == "JPEG" else payload["j2k"]["configs"]
    for config in configs:
        if set(config["encoders"]) == DUAL and len(config["encoders"]) == 2 and config["num_workers"] == workers:
            return config
    raise AssertionError("fixture has no such dual config")


def _tcga(edits: dict | None = None) -> dict:
    """The TCGA fixture with dual-config edits ``{(compression, workers, field): value}`` (memory.* for memory)."""
    payload = copy.deepcopy(PHASE8_BENCH_TCGA40X)
    for (compression, workers, field), value in (edits or {}).items():
        config = _dual(payload, compression, workers)
        if field.startswith("memory."):
            config["memory"][field.removeprefix("memory.")] = value
        else:
            config[field] = value
    return payload


def _wait(jpeg: float, j2k: float) -> dict:
    return {("JPEG", 2, "read_wait_share"): jpeg, ("J2K", 2, "read_wait_share"): j2k}


def _memory_edit(field: str, value, *, compression: str = "JPEG") -> dict:
    return {**_wait(0.11, 0.11), (compression, 4, f"memory.{field}"): value}


WORKER_RULE_ROWS = {
    "wait_exactly_0.10_is_not_enough": (_wait(0.10, 0.10), 2),
    "wait_0.1001_jpeg_only": (_wait(0.1001, 0.10), 4),
    "wait_0.1001_j2k_only": (_wait(0.10, 0.1001), 4),
    "wait_missing_fails_closed": (_wait(None, None), 2),
    "memory_limits_exactly_met": (
        {
            **_wait(0.11, 0.11),
            ("JPEG", 4, "memory.system_mem_available_min_mib"): 1024,
            ("JPEG", 4, "memory.process_tree_peak_pss_mib"): 3584,
            ("JPEG", 4, "memory.swap_used_delta_mib"): 0,
        },
        4,
    ),
    "available_1023.9": (_memory_edit("system_mem_available_min_mib", 1023.9), 2),
    "pss_3584.1": (_memory_edit("process_tree_peak_pss_mib", 3584.1), 2),
    "swap_0.1": (_memory_edit("swap_used_delta_mib", 0.1), 2),
    "swap_shrank_is_ok": (_memory_edit("swap_used_delta_mib", -12.0), 4),
    "available_none": (_memory_edit("system_mem_available_min_mib", None), 2),
    "pss_none": (_memory_edit("process_tree_peak_pss_mib", None), 2),
    "swap_none": (_memory_edit("swap_used_delta_mib", None), 2),
    "j2k_4_worker_config_alone_fails": (_memory_edit("swap_used_delta_mib", 1.0, compression="J2K"), 2),
    "jpeg_4_worker_config_alone_fails": (_memory_edit("process_tree_peak_pss_mib", 4000.0), 2),
    "memory_block_missing": ({**_wait(0.11, 0.11), ("J2K", 4, "memory"): None}, 2),
}


@pytest.mark.parametrize("row", sorted(WORKER_RULE_ROWS))
def test_cohort_parameters_worker_rule_boundaries(row: str) -> None:
    edits, expected_workers = WORKER_RULE_ROWS[row]
    payload = _tcga(edits)
    result = meb.cohort_parameters(payload)
    assert result["num_workers"] == expected_workers
    assert result["rule"] == "D-43 (swap_used_delta_mib <= 0, F-05)"
    assert set(result["read_wait_share_w2"]) == {"JPEG", "J2K"}
    assert set(result["memory_ok_w4"]) == {"JPEG", "J2K"}
    assert set(result["dual_patches_per_second"]) == {"JPEG", "J2K"}


def test_cohort_parameters_ignores_non_dual_and_unrelated_configs() -> None:
    # a failing triple/resnet config or main-process RSS never decides the worker count (D-43)
    payload = _tcga(_wait(0.11, 0.11))
    for config in payload["configs"]:
        if len(config["encoders"]) != 2:
            config["memory"]["swap_used_delta_mib"] = 500.0
            config["read_wait_share"] = 0.0
        config["main_process_peak_rss_mib"] = 99999.0
    assert meb.cohort_parameters(payload)["num_workers"] == 4


@pytest.mark.parametrize("compression", ["JPEG", "J2K"])
def test_cohort_parameters_refuses_two_dual_configs_at_one_worker_count(compression: str) -> None:
    # WR-01: two batch sizes give two dual configs at the same worker count; the rule must not silently read the first
    payload = _tcga(_wait(0.11, 0.11))
    configs = payload["configs"] if compression == "JPEG" else payload["j2k"]["configs"]
    configs.append(copy.deepcopy(_dual(payload, compression, 2)))
    with pytest.raises(ValueError, match="exactly one"):
        meb.cohort_parameters(payload)


def _projection(jpeg_patches: int, jpeg_rate: float, j2k_patches: int, j2k_rate: float) -> dict:
    payload = _tcga(
        {
            **_wait(0.05, 0.05),
            ("JPEG", 2, "patches_per_second"): jpeg_rate,
            ("J2K", 2, "patches_per_second"): j2k_rate,
        }
    )
    payload["cohort_projection"]["by_compression"]["JPEG"]["patches"] = jpeg_patches
    payload["cohort_projection"]["by_compression"]["J2K"]["patches"] = j2k_patches
    return payload


def test_cohort_parameters_projection_and_split_boundary() -> None:
    result = meb.cohort_parameters(_projection(700_000, 175.0, 800_000, 100.0))
    assert result["projected_hours_dual"] == round(700_000 / 175 / 3600 + 800_000 / 100 / 3600, 2)
    assert result["dual_patches_per_second"] == {"JPEG": 175.0, "J2K": 100.0}
    assert result["split_across_nights"] is False  # 10.67 h would split, 3.37 h does not
    assert result["num_workers"] == 2

    exactly_eight = meb.cohort_parameters(_projection(1_440_000, 100.0, 1_440_000, 100.0))
    assert exactly_eight["projected_hours_dual"] == 8.0
    assert exactly_eight["split_across_nights"] is False  # 8.0 itself does not split

    just_over = meb.cohort_parameters(_projection(1_440_000, 100.0, 1_443_600, 100.0))
    assert just_over["projected_hours_dual"] == 8.01
    assert just_over["split_across_nights"] is True

    # the flag follows the published (2-decimal) figure: 8.002 h rounds to 8.0 and does not split
    rounding = meb.cohort_parameters(_projection(1_440_000, 100.0, 1_440_720, 100.0))
    assert rounding["projected_hours_dual"] == 8.0
    assert rounding["split_across_nights"] is False

    long_run = meb.cohort_parameters(_projection(1_500_000, 100.0, 1_500_000, 100.0))
    assert long_run["split_across_nights"] is True


def test_cohort_parameters_projection_uses_rates_of_the_chosen_worker_count() -> None:
    payload = _tcga(
        {
            **_wait(0.11, 0.11),
            ("JPEG", 2, "patches_per_second"): 100.0,
            ("J2K", 2, "patches_per_second"): 100.0,
            ("JPEG", 4, "patches_per_second"): 200.0,
            ("J2K", 4, "patches_per_second"): 250.0,
        }
    )
    result = meb.cohort_parameters(payload)
    assert result["num_workers"] == 4
    assert result["dual_patches_per_second"] == {"JPEG": 200.0, "J2K": 250.0}


def test_cohort_parameters_requires_dual_configs() -> None:
    def without(payload: dict, compression: str, workers: int) -> dict:
        container = payload if compression == "JPEG" else payload["j2k"]
        container["configs"] = [
            config
            for config in container["configs"]
            if not (set(config["encoders"]) == DUAL and config["num_workers"] == workers)
        ]
        return payload

    with pytest.raises(ValueError, match=r"4 workers in j2k\.configs"):
        meb.cohort_parameters(without(_tcga(), "J2K", 4))
    with pytest.raises(ValueError, match=r"2 workers in configs"):
        meb.cohort_parameters(without(_tcga(), "JPEG", 2))
    no_j2k = _tcga()
    no_j2k["j2k"] = None
    with pytest.raises(ValueError, match="j2k"):
        meb.cohort_parameters(no_j2k)
    no_projection = _tcga()
    no_projection["cohort_projection"] = None
    with pytest.raises(ValueError, match="by_compression"):
        meb.cohort_parameters(no_projection)

    # a dual config is found whatever the encoder order; a 3-encoder config is not a dual config
    reordered = _tcga()
    _dual(reordered, "JPEG", 2)["encoders"].reverse()
    assert meb.cohort_parameters(reordered)["num_workers"] in (2, 4)
    triple_only = _tcga()
    triple_only["configs"] = [c for c in triple_only["configs"] if len(c["encoders"]) == 3]
    with pytest.raises(ValueError, match="no dual-encoder config"):
        meb.cohort_parameters(triple_only)
