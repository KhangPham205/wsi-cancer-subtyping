"""Tests of the torch-free batch-prepare decisions (Phase 7 plan 07-04, BAS-01, D-05..D-09).

All identifiers are synthetic (``SYNPAT-001``, ``slide_<hex>`` built from a counter); nothing here is a
real TCGA identity and no value is a performance claim.
"""

from __future__ import annotations

import copy
import hashlib
import json
import random
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from conftest import build_manifest, make_textured_tiff
from fixtures.committed_artifact_shapes import (
    PHASE7_COHORT_EXTRACTIONS,
    PHASE7_PILOT,
    PHASE8_COHORT_FEATURES,
)

from wsi_ai import privacy
from wsi_ai.datasets import cohort_batch as cb
from wsi_ai.datasets import tcga_nsclc
from wsi_ai.features.feature_store import (
    FEATURE_MANIFEST,
    FeatureCacheIdentity,
    FeatureCacheWriter,
    features_root,
)
from wsi_ai.runtime.paths import PathLeakError

TASK_ID = "tcga_nsclc_luad_lusc"
SHA = "ab" * 32


def _slide_id(n: int) -> str:
    return f"slide_{n:016x}"


def _qc_rows() -> list[dict[str, str]]:
    """2 classes x 12 dev sites x 2 rows, plus test rows and QC failures that must never be picked."""
    rows: list[dict[str, str]] = []
    counter = 0
    for cls in ("LUAD", "LUSC"):
        for site in range(12):
            for rep in range(2):
                counter += 1
                rows.append(
                    {
                        "patient_id": f"SYNPAT-{counter:03d}",
                        "slide_id": _slide_id(counter),
                        "class_label": cls,
                        "site_id": f"S{site:02d}",
                        "split": "train" if rep == 0 else "val",
                        "qc_status": "pass",
                        "mag_class": "40x",
                        "compression": "JPEG",
                        "mpp_x": "0.2525",
                        "est_tissue_patches": "1000",
                    }
                )
        for extra in range(3):
            counter += 1
            rows.append(
                {
                    "patient_id": f"SYNPAT-{counter:03d}",
                    "slide_id": _slide_id(counter),
                    "class_label": cls,
                    "site_id": "S00",
                    "split": "test",
                    "qc_status": "pass",
                    "mag_class": "20x",
                    "compression": "J2K",
                    "mpp_x": "0.5",
                    "est_tissue_patches": "500",
                }
            )
        counter += 1
        rows.append(
            {
                "patient_id": f"SYNPAT-{counter:03d}",
                "slide_id": _slide_id(counter),
                "class_label": cls,
                "site_id": "S01",
                "split": "train",
                "qc_status": "fail",
                "mag_class": "20x",
                "compression": "J2K",
                "mpp_x": "0.5",
                "est_tissue_patches": "10",
            }
        )
    return rows


def _by_id(rows: list[dict[str, str]]) -> dict[str, dict[str, str]]:
    return {r["slide_id"]: r for r in rows}


# --------------------------------------------------------------------------- select_pilot
def test_select_pilot_deterministic_class_balanced_dev_only():
    rows = _qc_rows()
    first = cb.select_pilot(rows, task_id=TASK_ID, n=10, seed=1337)
    again = cb.select_pilot(list(reversed(rows)), task_id=TASK_ID, n=10, seed=1337)
    assert first == again
    assert len(first) == len(set(first)) == 10
    by_id = _by_id(rows)
    picked = [by_id[s] for s in first]
    assert [r["class_label"] for r in picked].count("LUAD") == 5
    assert [r["class_label"] for r in picked].count("LUSC") == 5
    assert all(r["split"] in {"train", "val"} and r["qc_status"] == "pass" for r in picked)
    for cls in ("LUAD", "LUSC"):
        sites = [r["site_id"] for r in picked if r["class_label"] == cls]
        assert len(sites) == len(set(sites)), "at most one slide per site while sites remain"
    assert cb.select_pilot(rows, task_id=TASK_ID, n=10, seed=7) != first


def test_select_pilot_includes_rare_acquisition_kinds():
    rows = _qc_rows()
    for cls, (twenty, j2k) in {"LUAD": (3, 7), "LUSC": (5, 9)}.items():
        dev = [r for r in rows if r["class_label"] == cls and r["split"] in {"train", "val"} and r["qc_status"] == "pass"]
        dev[twenty]["mag_class"] = "20x"
        dev[j2k]["compression"] = "J2K"
    picked = [_by_id(rows)[s] for s in cb.select_pilot(rows, task_id=TASK_ID)]
    for cls in ("LUAD", "LUSC"):
        mine = [r for r in picked if r["class_label"] == cls]
        assert sum(r["mag_class"] == "20x" for r in mine) == 1
        assert sum(r["compression"] == "J2K" for r in mine) == 1
        assert len(mine) == 5


# --------------------------------------------------------------------------- pilot benchmark (tracer)
def _key_tree(obj):
    if isinstance(obj, dict):
        return {k: _key_tree(v) for k, v in obj.items()}
    return None


def _pilot_report(rows: list[dict[str, str]], picked: list[str]) -> dict:
    roles = cb.pilot_roles(picked)
    report_rows = []
    for index, (role, slide_id) in enumerate(roles.items()):
        fixture_row = PHASE7_PILOT["rows"][role]
        report_rows.append(
            {
                "slide_id": slide_id,
                "pilot_role": role,
                "patient_key": "pat_" + f"{index:016x}",
                "status": "ok",
                "extraction_id": "ext_" + f"{index:016x}",
                "feature_id": "feat_" + f"{index:016x}",
                **{k: fixture_row[k] for k in fixture_row if k not in {"role", "mpp", "mag_class", "compression"}},
            }
        )
    return {"schema": cb.PREPARE_REPORT_SCHEMA, "rows": report_rows, "patch_config": dict(PHASE7_PILOT["patch_config"])}


def _benchmark(**overrides):
    rows = _qc_rows()
    picked = cb.select_pilot(rows, task_id=TASK_ID)
    kwargs = {
        "report_sha256": SHA,
        "qc_rows": rows,
        "host": PHASE7_PILOT["host"],
        "gpu_idle_snapshot": PHASE7_PILOT["gpu_idle_snapshot"],
        "software": PHASE7_PILOT["software"],
        "measured_at": "2026-10-11T15:47:55Z",
        "honesty_level": "SYNTHETIC-TESTED",
        "adopted_num_workers": 2,
    }
    kwargs.update(overrides)
    return cb.build_pilot_benchmark(_pilot_report(rows, picked), **kwargs), picked


def test_build_pilot_benchmark_matches_phase7_pilot_shape():
    payload, picked = _benchmark()
    assert _key_tree(payload) == _key_tree(PHASE7_PILOT)
    assert list(payload["rows"]) == [f"pilot_{n:02d}" for n in range(1, 11)]
    for role, row in payload["rows"].items():
        assert set(row) == set(PHASE7_PILOT["rows"][role])
        assert row["role"] == role
    assert payload["sources"] == [privacy.artifact_ref("tcga_nsclc_prepare_resnet_pilot_v1_prepare_report", SHA)]
    assert payload["schema"] == cb.PILOT_BENCHMARK_SCHEMA
    text = repr(payload)
    assert not any(slide_id in text for slide_id in picked)
    assert "pat_" not in text and "ext_" not in text and "feat_" not in text
    # the aggregate is filled from the rows and the projection from the qc estimates
    assert payload["aggregate"]["patches_per_second"]["min"] == min(r["patches_per_second"] for r in payload["rows"].values())
    assert payload["aggregate"]["projected_cohort_hours"] > 0
    assert payload["replaces_estimates"] == list(cb.REPLACED_ESTIMATES)
    cb.assert_public_json(payload)


def test_build_pilot_benchmark_requires_explicit_honesty_level():
    with pytest.raises(ValueError):
        _benchmark(honesty_level="MEASURED")
    with pytest.raises(TypeError):
        rows = _qc_rows()
        cb.build_pilot_benchmark(
            _pilot_report(rows, cb.select_pilot(rows, task_id=TASK_ID)),
            report_sha256=SHA, qc_rows=rows, host={}, gpu_idle_snapshot={}, software={},
            measured_at="2026-10-11T15:47:55Z", adopted_num_workers=2,
        )


def test_assert_public_json_is_assert_committed_json_clean(monkeypatch):
    calls: list[tuple[tuple, dict]] = []
    real = privacy.assert_committed_json_clean

    def spy(*args, **kwargs):
        calls.append((args, kwargs))
        return real(*args, **kwargs)

    monkeypatch.setattr(privacy, "assert_committed_json_clean", spy)
    cb.assert_public_json({"a": [1, 2, {"b": "LUAD/LUSC"}]})
    assert len(calls) == 1
    args, kwargs = calls[0]
    assert len(args) == 1 and kwargs == {}
    monkeypatch.undo()
    for leak in (
        "TCGA-AB-1234",
        "123e4567-e89b-12d3-a456-426614174000",
        "/home/someone/data/x",
        _slide_id(1),
        "pat_" + "0" * 16,
    ):
        with pytest.raises(privacy.PrivacyLeakError):
            cb.assert_public_json({"rows": {"pilot_01": {"note": leak}}})
    with pytest.raises(privacy.PrivacyLeakError):  # tuples are scanned as the lists they become
        cb.assert_public_json({"rows": (_slide_id(2),)})


def test_pilot_roles_and_registry_order():
    rows = _qc_rows()
    by_id = _by_id(rows)
    picked = cb.select_pilot(rows, task_id=TASK_ID, class_order=["LUSC", "LUAD"])
    roles = cb.pilot_roles(picked)
    assert list(roles) == [f"pilot_{n:02d}" for n in range(1, 11)]
    assert [by_id[roles[f"pilot_{n:02d}"]]["class_label"] for n in range(1, 6)] == ["LUSC"] * 5
    assert [by_id[roles[f"pilot_{n:02d}"]]["class_label"] for n in range(6, 11)] == ["LUAD"] * 5
    default = cb.select_pilot(rows, task_id=TASK_ID)
    assert [by_id[s]["class_label"] for s in default[:5]] == ["LUAD"] * 5


def test_registry_order_is_independent_of_row_order(tmp_path):
    report = _extractions_report(40)
    shuffled = copy.deepcopy(report)
    random.Random(5).shuffle(shuffled["rows"])
    first = tmp_path / "a" / "cohort_extractions_v1.json"
    second = tmp_path / "b" / "cohort_extractions_v1.json"
    sha_a = cb.write_cohort_extractions(report, first, prepare_report_sha256=SHA)
    sha_b = cb.write_cohort_extractions(shuffled, second, prepare_report_sha256=SHA)
    assert sha_a == sha_b and first.read_bytes() == second.read_bytes()
    ids = [slide["slide_id"] for slide in json.loads(first.read_text())["slides"]]
    assert ids == sorted(ids) and len(ids) == 40


def test_select_pilot_short_class_raises_naming_class_and_count():
    rows = _qc_rows()
    thin = [r for r in rows if r["class_label"] == "LUAD"] + [
        r for r in rows if r["class_label"] == "LUSC" and r["split"] == "train" and r["qc_status"] == "pass"
    ][:3]
    with pytest.raises(ValueError, match=r"class LUSC has 3 eligible dev rows, needs 5"):
        cb.select_pilot(thin, task_id=TASK_ID)


def test_cohort_batch_imports_without_torch():
    code = (
        "import sys, wsi_ai.datasets.cohort_batch;"
        "assert 'torch' not in sys.modules, 'torch imported';"
        "assert 'openslide' not in sys.modules, 'openslide imported'"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr


# --------------------------------------------------------------------------- failure taxonomy (D-07)
def _foreign(name: str, base: type = Exception) -> type:
    """A class named like a heavy-module exception, built without importing that module."""
    return type(name, (base,), {})


FOREIGN_CODES = {
    "MppOutOfToleranceError": "mpp_out_of_tolerance",
    "PatchCountLimitError": "candidate_cap_reached",
    "OpenSlideError": "slide_unreadable",
    "OpenSlideUnsupportedFormatError": "slide_unreadable",
    "ExtractionOOMError": "cuda_out_of_memory",
    "OutOfMemoryError": "cuda_out_of_memory",
    "FeatureCacheError": "feature_cache_error",
    "PatchManifestError": "manifest_error",
}


def test_classify_failure_codes():
    own = {
        cb.SlideMissingError: "slide_missing",
        cb.SlideIdMismatchError: "slide_id_mismatch",
        cb.NoMppError: "no_mpp",
        cb.MppPrecheckError: "mpp_out_of_tolerance",
        cb.TooFewPatchesError: "too_few_patches",
    }
    for cls, code in own.items():
        assert cb.classify_failure(cls("x")) == code
        assert cls.code == code
    for name, code in FOREIGN_CODES.items():
        assert cb.classify_failure(_foreign(name)("boom")) == code, name
    sub = _foreign("CacheCorrupt", _foreign("FeatureCacheError", RuntimeError))
    assert cb.classify_failure(sub("boom")) == "feature_cache_error"
    # the message is never read
    assert cb.classify_failure(ValueError("openslide could not open the file: out of memory")) == "internal_error"
    assert cb.classify_failure(_foreign("OpenSlideError")("")) == "slide_unreadable"
    with pytest.raises(cb.TooFewPatchesError) as caught:
        cb.check_patch_count(49, 50)
    assert cb.classify_failure(caught.value) == "too_few_patches"
    assert set(FOREIGN_CODES.values()) | set(own.values()) | {"internal_error"} == set(cb.FAILURE_CODES)
    assert len(cb.FAILURE_CODES) == 11


def test_foreign_exception_class_names_exist_in_their_modules():
    """The names cohort_batch matches on are the real class names (read as text, never imported)."""
    root = Path(__file__).resolve().parents[1] / "wsi_ai"
    expected = {
        "imaging/patch_extraction.py": ("MppOutOfToleranceError", "PatchCountLimitError"),
        "imaging/patch_manifest.py": ("PatchManifestError",),
        "features/extractor.py": ("ExtractionOOMError",),
        "features/feature_store.py": ("FeatureCacheError",),
        "features/encoder.py": ("EncoderUnavailableError",),
        "runtime/device.py": ("DeviceUnavailableError",),
        "runtime/gpu_lease.py": ("GpuBusyError",),
    }
    for rel, names in expected.items():
        text = (root / rel).read_text(encoding="utf-8")
        for name in names:
            assert re.search(rf"^class {name}\b", text, re.MULTILINE), (rel, name)


def test_replaceable_codes_match_phase6_map():
    assert cb.REPLACEABLE_CODES == set(tcga_nsclc.PREPARE_FAILURE_REASONS)
    assert isinstance(cb.REPLACEABLE_CODES, frozenset)
    for code in cb.REPLACEABLE_CODES:
        assert cb.route_failure(code) == "replace"
    assert cb.route_failure("slide_missing") == "refetch"
    for code in tcga_nsclc.NOT_REPLACEABLE_PREPARE_CODES - {"slide_missing"}:
        assert cb.route_failure(code) == "fix_and_rerun"
    assert set(cb.FAILURE_CODES) == set(tcga_nsclc.PREPARE_FAILURE_REASONS) | tcga_nsclc.NOT_REPLACEABLE_PREPARE_CODES
    with pytest.raises(ValueError):
        cb.route_failure("not_a_code")


def test_redact_error_strips_paths_barcodes_uuids():
    slide_ref = "TCGA-LUAD/TCGA-AB-1234-01Z-00-DX1.123e4567-e89b-12d3-a456-426614174000.svs"
    barcode_name = "TCGA-AB-1234-01Z-00-DX1.123e4567-e89b-12d3-a456-426614174000.svs"
    messages = [
        f"cannot open /media/Data/x/data/raw/tcga_nsclc/{slide_ref}: unsupported",
        f"bad file {slide_ref} (truncated)",
        f"bad file {barcode_name}.",
        "case TCGA-AB-1234 has no tissue",
        "file 123e4567-e89b-12d3-a456-426614174000 missing",
        "weights x.safetensors, table labels.csv, cache feat.h5 and 'model.pt'",
        r"C:\Users\someone\slide.svs failed",
        "see https://api.gdc.cancer.gov/data/123e4567-e89b-12d3-a456-426614174000 now",
        "path=~/data/raw/x and name=a.svs_extra",
    ]
    for text in messages:
        result = cb.redact_error(OSError(text), slide_ref)
        assert result.startswith("OSError: "), result
        assert len(result) <= 300
        assert privacy.scan_public_payload({"e": result}) == [], result
        for fragment in ("TCGA-AB-1234", "123e4567", ".svs", "/media", "data/raw", "someone", "gdc.cancer"):
            assert fragment not in result, (fragment, result)
    kept = cb.redact_error(ValueError("tissue fraction 0.04 below 0.1"), slide_ref)
    assert kept == "ValueError: tissue fraction 0.04 below 0.1"
    assert "<slide>" in cb.redact_error(ValueError(f"cannot read {slide_ref}"), slide_ref)
    assert len(cb.redact_error(ValueError("word " * 500), slide_ref)) == 300


def test_boundaries_inclusive_as_specified():
    # min-patches: exactly min passes, one fewer is too_few_patches
    cb.check_patch_count(50, 50)
    with pytest.raises(cb.TooFewPatchesError):
        cb.check_patch_count(49, 50)
    # MPP pre-check: target/slide exactly 1 - tol passes, a hair below fails
    cb.precheck_mpp(0.5, 0.5 / 0.95, 0.5 / 0.95, 0.05)
    cb.precheck_mpp(0.5, 0.25, 0.25, 0.05)
    with pytest.raises(cb.MppPrecheckError):
        cb.precheck_mpp(0.5, 0.5 / 0.9499, 0.5 / 0.9499, 0.05)
    with pytest.raises(cb.MppPrecheckError):  # either axis
        cb.precheck_mpp(0.5, 0.25, 0.6, 0.05)
    for bad in (None, 0.0, -0.25, float("nan")):
        with pytest.raises(cb.NoMppError):
            cb.precheck_mpp(0.5, bad, 0.25, 0.05)
        with pytest.raises(cb.NoMppError):
            cb.precheck_mpp(0.5, 0.25, bad, 0.05)


# --------------------------------------------------------------------------- runtime aggregates (D-08)
def _ok_rows(n: int = 10) -> list[dict]:
    return [
        {
            "slide_id": _slide_id(i),
            "pilot_role": f"pilot_{i:02d}",
            "status": "ok",
            "patch_count": 100 * i,
            "patches_per_second": 10.0 * i,
            "read_wait_share": 0.01 * i,
            "peak_gpu_memory_allocated_bytes": 1_000_000 * i,
            "process_peak_rss_bytes": 2_000_000 * i,
        }
        for i in range(1, n + 1)
    ]


def test_summarize_runtime_and_read_wait_share():
    assert cb.read_wait_share({"main_process_wait_for_data_seconds": 2.0, "runtime_seconds": 10.0}) == pytest.approx(0.2)
    assert cb.read_wait_share({"main_process_wait_for_data_seconds": 2.0, "runtime_seconds": 0}) is None
    assert cb.read_wait_share({"main_process_wait_for_data_seconds": 2.0}) is None
    assert cb.read_wait_share({}) is None and cb.read_wait_share(None) is None
    rows = _ok_rows() + [
        {"slide_id": _slide_id(99), "status": "failed", "patch_count": 10**9, "patches_per_second": 0.001,
         "read_wait_share": 0.99, "peak_gpu_memory_allocated_bytes": 10**12, "process_peak_rss_bytes": 10**12},
    ]
    agg = cb.summarize_runtime(rows)
    assert agg["patches_per_slide"] == {"mean": 550.0, "median": 550.0, "p90": 900, "max": 1000}
    assert agg["patches_per_second"] == {"median": 55.0, "min": 10.0}
    assert agg["read_wait_share"]["median"] == pytest.approx(0.055)
    assert agg["read_wait_share"]["max"] == pytest.approx(0.10)
    assert agg["peak_vram_bytes_max"] == 10_000_000 and agg["peak_rss_bytes_max"] == 20_000_000
    assert "reason" not in agg
    assert set(agg) == set(PHASE7_PILOT["aggregate"]) - {"projected_cohort_hours"}
    assert set(agg["patches_per_slide"]) == set(PHASE7_PILOT["aggregate"]["patches_per_slide"])
    assert cb.project_cohort_hours([{"est_tissue_patches": "3600"}, {"est_tissue_patches": ""}], 1.0) == 1.0
    assert cb.project_cohort_hours([{"est_tissue_patches": "100"}], None) is None
    assert cb.project_cohort_hours([{"est_tissue_patches": "100"}], 0) is None


def test_worker_trial_thresholds():
    def rows_with(shares):
        return [{"status": "ok", "slide_id": _slide_id(i), "read_wait_share": v} for i, v in enumerate(shares)]

    assert cb.needs_worker_trial(rows_with([0.10, 0.10, 0.10])) is False  # exactly 0.10 does not trigger
    assert cb.needs_worker_trial(rows_with([0.0, 0.10, 0.5])) is False
    assert cb.needs_worker_trial(rows_with([0.1001, 0.1001, 0.0])) is True
    assert cb.needs_worker_trial(rows_with([0.2, 0.3, 0.4])) is True
    slow = cb.slowest_rows(_ok_rows() + [{"slide_id": "x", "status": "failed", "patches_per_second": 0.1}], k=2)
    assert [r["pilot_role"] for r in slow] == ["pilot_01", "pilot_02"]
    tied = [
        {"slide_id": "slide_b", "status": "ok", "patches_per_second": 5.0},
        {"slide_id": "slide_a", "status": "ok", "patches_per_second": 5.0},
        {"slide_id": "slide_c", "status": "ok", "patches_per_second": 9.0},
    ]
    assert [r["slide_id"] for r in cb.slowest_rows(tied, k=2)] == ["slide_a", "slide_b"]


def _trial(pps: float, rss: int, role: str) -> dict:
    return {"status": "ok", "pilot_role": role, "patches_per_second": pps, "process_peak_rss_bytes": rss}


def test_boundaries_worker_trial_adoption_inclusive_as_specified():
    base = [_trial(20.0, 2 * 1024**3, "pilot_03"), _trial(20.0, 2 * 1024**3, "pilot_07")]
    adopt = cb.adopt_num_workers(base, [_trial(23.0, 2 * 1024**3, "pilot_03"), _trial(23.0, 2 * 1024**3, "pilot_07")],
                                 base_workers=2)
    assert adopt["adopted"] is True and adopt["num_workers"] == 4  # gain exactly 15 % adopts
    assert adopt["median_pps_gain"] == pytest.approx(0.15) and adopt["roles"] == ["pilot_03", "pilot_07"]
    assert adopt["median_pps_base"] == 20.0 and adopt["median_pps_trial"] == 23.0
    below = cb.adopt_num_workers(base, [_trial(22.9, 1024**3, "pilot_03")] * 2, base_workers=2)
    assert below["adopted"] is False and below["num_workers"] == 2
    at_limit = cb.adopt_num_workers(base, [_trial(40.0, 3 * 1024**3, "pilot_03")] * 2, base_workers=2)
    assert at_limit["adopted"] is False and at_limit["peak_rss_bytes_max"] == 3 * 1024**3  # < 3 GiB only
    under = cb.adopt_num_workers(base, [_trial(40.0, 3 * 1024**3 - 1, "pilot_03")] * 2, base_workers=2)
    assert under["adopted"] is True
    assert set(adopt) == {"num_workers", "roles", "median_pps_base", "median_pps_trial", "median_pps_gain",
                          "peak_rss_bytes_max", "adopted"}


# --------------------------------------------------------------------------- empty inputs
def test_empty_inputs_are_explicit():
    empty = cb.summarize_runtime([])
    assert empty["reason"] == "no ok rows"
    assert empty["patches_per_slide"] == {"mean": None, "median": None, "p90": None, "max": None}
    assert empty["patches_per_second"] == {"median": None, "min": None}
    assert empty["read_wait_share"] == {"median": None, "max": None}
    assert empty["peak_vram_bytes_max"] is None and empty["peak_rss_bytes_max"] is None
    only_failed = cb.summarize_runtime([{"status": "failed", "patch_count": 5}])
    assert only_failed["reason"] == "no ok rows"
    assert cb.needs_worker_trial([]) is False and cb.slowest_rows([]) == []
    none_adopted = cb.adopt_num_workers([], [], base_workers=2)
    assert none_adopted["adopted"] is False and none_adopted["median_pps_gain"] is None
    assert cb.project_cohort_hours([], 10.0) is None
    with pytest.raises(ValueError, match="class LUAD has 0 eligible dev rows"):
        cb.select_pilot([{"slide_id": "s", "class_label": "LUAD", "split": "test", "qc_status": "pass"}], task_id=TASK_ID)
    assert cb.is_real_cohort(SimpleNamespace(extra={})) is False
    assert cb.is_real_cohort(SimpleNamespace(extra={"dataset": {"cohort_id": "coh_x"}})) is False  # synthetic undeclared
    assert cb.is_real_cohort(SimpleNamespace(extra={"dataset": {"cohort_id": "coh_x", "synthetic": True}})) is False
    assert cb.is_real_cohort(SimpleNamespace(extra={"dataset": {"synthetic": False}})) is False
    assert cb.is_real_cohort(SimpleNamespace(extra={"dataset": {"cohort_id": "coh_x", "synthetic": False}})) is True


# --------------------------------------------------------------------------- pinned extractions (D-09)
def _extractions_report(n: int = 3) -> dict:
    return {
        "schema": cb.PREPARE_REPORT_SCHEMA,
        "task_id": PHASE7_COHORT_EXTRACTIONS["task_id"],
        "cohort_id": PHASE7_COHORT_EXTRACTIONS["cohort_id"],
        "dataset_sha256": PHASE7_COHORT_EXTRACTIONS["dataset_sha256"],
        "label_csv_sha256": PHASE7_COHORT_EXTRACTIONS["label_csv_sha256"],
        "encoder_id": PHASE7_COHORT_EXTRACTIONS["encoder_id"],
        "tissue_config_key": PHASE7_COHORT_EXTRACTIONS["tissue_config_key"],
        "patch_config": {**PHASE7_COHORT_EXTRACTIONS["patch_config"], "batch_size": 32, "precision": "auto",
                         "num_workers": 2},
        "rows": [
            {
                "slide_id": _slide_id(0xABC000 + i),
                "partition": "dev" if i % 3 else "test",
                "status": "ok",
                "extraction_id": f"ext_{i:016x}",
                "feature_id": f"feat_{i:016x}",
                "patch_count": 1000 + i,
                "class_label": "LUAD",
                "error": None,
            }
            for i in range(n)
        ],
    }


def test_write_cohort_extractions_canonical_no_paths_no_labels(tmp_path):
    out = tmp_path / "cohort_extractions_v1.json"
    report = _extractions_report(5)
    sha = cb.write_cohort_extractions(report, out, prepare_report_sha256=SHA)
    raw = out.read_bytes()
    assert sha == hashlib.sha256(raw).hexdigest()
    assert raw.endswith(b"\n") and raw.isascii()
    payload = json.loads(raw)
    assert raw == (json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode("ascii")
    assert set(payload) == set(PHASE7_COHORT_EXTRACTIONS)
    assert payload["schema"] == cb.COHORT_EXTRACTIONS_SCHEMA
    assert payload["prepare_report_sha256"] == SHA
    assert payload["patch_config"] == PHASE7_COHORT_EXTRACTIONS["patch_config"]  # runtime-only keys are not pins
    ids = [s["slide_id"] for s in payload["slides"]]
    assert ids == sorted(ids)
    assert all(set(s) == {"slide_id", "partition", "extraction_id", "patch_count", "feature_id"} for s in payload["slides"])
    text = raw.decode("ascii")
    assert "LUAD" not in text and "class_label" not in text and "/" not in text.replace("cohort-extractions/1.0", "")
    assert privacy.scan_public_payload(payload) == []
    assert (tmp_path / "cohort_extractions_v1.json.sha256").read_text() == f"{sha}  cohort_extractions_v1.json\n"
    # same pins, a different prepare_report_sha256 (timings change every rerun) -> no-op
    assert cb.write_cohort_extractions(report, out, prepare_report_sha256="cd" * 32) == sha
    assert out.read_bytes() == raw
    # a changed extraction_id is refused, and the message carries counts only
    changed = copy.deepcopy(report)
    changed["rows"][0]["extraction_id"] = "ext_" + "f" * 16
    with pytest.raises(cb.CohortExtractionsConflict) as conflict:
        cb.write_cohort_extractions(changed, out, prepare_report_sha256=SHA)
    assert "ext_" not in str(conflict.value) and "slide_" not in str(conflict.value)
    assert out.read_bytes() == raw
    # any failed row, or no rows: nothing is written
    failed = copy.deepcopy(report)
    failed["rows"][1]["status"] = "failed"
    fresh = tmp_path / "other" / "cohort_extractions_v1.json"
    assert cb.write_cohort_extractions(failed, fresh, prepare_report_sha256=SHA) is None
    assert not fresh.exists() and not fresh.parent.exists()
    assert cb.write_cohort_extractions({**report, "rows": []}, fresh, prepare_report_sha256=SHA) is None
    assert not fresh.exists()


def test_write_cohort_extractions_refuses_leaking_payload(tmp_path):
    report = _extractions_report(2)
    report["rows"][0]["feature_id"] = "TCGA-AB-1234"
    with pytest.raises(privacy.PrivacyLeakError):
        cb.write_cohort_extractions(report, tmp_path / "x.json", prepare_report_sha256=SHA)
    assert not (tmp_path / "x.json").exists()


# --------------------------------------------------------------------------- prepare report registry profile
def _prepare_report() -> dict:
    rows = []
    for i in range(1, 4):
        rows.append(
            {
                "slide_id": _slide_id(i),
                "partition": "dev",
                "patient_key": "pat_" + f"{i:016x}",
                "pilot_role": f"pilot_{i:02d}",
                "status": "ok",
                "extraction_id": "ext_" + f"{i:016x}",
                "feature_id": "feat_" + f"{i:016x}",
                "patch_count": 1000,
                "error_code": None,
                "error": None,
            }
        )
    return {
        "schema": cb.PREPARE_REPORT_SCHEMA,
        "task_id": TASK_ID,
        "label_csv_sha256": SHA,
        "cohort_id": "coh_753356f030c51ef1",
        "patch_config": dict(PHASE7_PILOT["patch_config"]),
        "tissue_config_key": "tissue_default",
        "paths": {
            "data": "data/raw/tcga_nsclc",
            "processed": "data/processed/tcga_nsclc",
            "weights": "data/weights",
            "lock": "$WSI_JOBS_DIR/gpu.lock",
        },
        "lease": {"required": True, "acquired": True, "lock_file_rel": "$WSI_JOBS_DIR/gpu.lock", "wait_s": 0.0,
                  "hold_s": 12.5},
        "ollama_unload": {"unloaded": []},
        "rows": rows,
    }


def test_prepare_report_registry_profile_allows_ids_rejects_barcodes_and_abs_paths():
    cb.check_prepare_report(_prepare_report())  # ids, patient_key, pilot_role and repo-relative paths pass
    injections = {
        "barcode": ("rows", 0, "error", "OSError: case TCGA-AB-1234 failed"),
        "uuid": ("rows", 1, "error", "OSError: 123e4567-e89b-12d3-a456-426614174000"),
        "svs name": ("rows", 2, "error", "OSError: x.svs failed"),
        "abs path": ("rows", 0, "error", "OSError: /media/Data/x/slide"),
    }
    for _, index, key, value in injections.values():
        bad = _prepare_report()
        bad["rows"][index][key] = value
        with pytest.raises(privacy.PrivacyLeakError):
            cb.check_prepare_report(bad)
    # the paths{} block and lease.lock_file_rel are excused from PATH_LIKE only: still no absolute path,
    # barcode, UUID or file name
    for where, value in (
        (("paths", "data"), "/media/Data/x"),
        (("paths", "weights"), "~/weights"),
        (("paths", "processed"), "C:\\data\\processed"),
        (("paths", "data"), "data/raw/TCGA-AB-1234"),
        (("paths", "data"), "data/raw/123e4567-e89b-12d3-a456-426614174000"),
        (("paths", "data"), "data/raw/slide.svs"),
        (("lease", "lock_file_rel"), "/home/someone/jobs/gpu.lock"),
        (("lease", "lock_file_rel"), "jobs/TCGA-AB-1234/gpu.lock"),
    ):
        bad = _prepare_report()
        bad[where[0]][where[1]] = value
        with pytest.raises((privacy.PrivacyLeakError, PathLeakError)):
            cb.check_prepare_report(bad)
    bad = _prepare_report()
    bad["rows"][0]["note"] = "/abs/path/here"
    with pytest.raises((privacy.PrivacyLeakError, PathLeakError)):
        cb.check_prepare_report(bad)


def test_run_registry_paths_are_git_ignored():
    root = Path(__file__).resolve().parents[3]
    done = subprocess.run(
        ["git", "check-ignore", "--no-index", "-q", "experiments/runs/tcga_nsclc_prepare_resnet_v1/prepare_report.json"],
        cwd=root,
        capture_output=True,
        check=False,
    )
    assert done.returncode == 0


# --------------------------------------------------------------------------- cohort feature coverage (D-39, tracer)
EMBEDDING_DIM = 4
_FEATURES_PINS = {
    "task_id": TASK_ID,
    "dataset_sha256": PHASE8_COHORT_FEATURES["dataset_sha256"],
    "cohort_extractions_sha256": PHASE8_COHORT_FEATURES["cohort_extractions_sha256"],
    "cv_split_sha256": PHASE8_COHORT_FEATURES["cv_split_sha256"],
}


def _encoder_identities() -> list[dict]:
    """The fixture's encoder block (ids read at test time, never hard-coded) with a small test dim."""
    return [{**encoder, "embedding_dim": EMBEDDING_DIM} for encoder in PHASE8_COHORT_FEATURES["encoders"]]


def _write_cache(processed_dir, manifest, encoder: dict):
    identity = FeatureCacheIdentity.build(
        manifest,
        encoder_id=encoder["encoder_id"],
        encoder_version=encoder["encoder_version"],
        encoder_weights_sha256=encoder["weights_sha256"],
        preprocessing_fingerprint=encoder["preprocessing_fingerprint"],
    )
    embeddings = np.random.default_rng(0).normal(size=(manifest.patch_count, EMBEDDING_DIM)).astype(np.float32)
    with FeatureCacheWriter(processed_dir, identity, manifest, EMBEDDING_DIM, {"encoder_id": encoder["encoder_id"]}) as w:
        w.write_batch(np.arange(manifest.patch_count), embeddings)
        w.commit({"note": "synthetic"})
    return identity


def _features_cohort(tmp_path, n: int = 2):
    """``n`` synthetic slides with a manifest and one cache per fixture encoder; returns rows, identities, dir."""
    data_dir, processed_dir = tmp_path / "raw", tmp_path / "processed"
    data_dir.mkdir()
    processed_dir.mkdir()
    encoders = _encoder_identities()
    rows, manifests = [], []
    for index in range(n):
        slide = make_textured_tiff(data_dir / f"slide{index}.tif", base=512, seed=index)
        manifest = build_manifest(slide, data_dir, processed_dir)
        manifests.append(manifest)
        rows.append(
            {
                "slide_id": manifest.slide_id,
                "partition": "dev" if index % 2 == 0 else "test",
                "extraction_id": manifest.extraction_id,
                "patch_count": manifest.patch_count,
                "feature_id": "feat_" + f"{index:016x}",
            }
        )
        for encoder in encoders:
            _write_cache(processed_dir, manifest, encoder)
    return rows, encoders, processed_dir, manifests


def _verify(rows, encoders, processed_dir, **overrides):
    return cb.verify_cohort_features(processed_dir, rows, encoders, **{**_FEATURES_PINS, **overrides})


def test_verify_cohort_features_all_ok_key_tree(tmp_path):
    rows, encoders, processed_dir, manifests = _features_cohort(tmp_path)
    registry = _verify(rows, encoders, processed_dir)
    assert _key_tree(registry) == _key_tree(PHASE8_COHORT_FEATURES)
    assert set(registry) == set(PHASE8_COHORT_FEATURES)
    assert registry["schema"] == cb.COHORT_FEATURES_SCHEMA == "cohort-features/1.0"
    assert [set(s) for s in registry["slides"]] == [set(s) for s in PHASE8_COHORT_FEATURES["slides"]]
    assert set(registry["summary"]) == set(PHASE8_COHORT_FEATURES["summary"])
    assert [s["slide_id"] for s in registry["slides"]] == [r["slide_id"] for r in rows], "input order is kept"
    encoder_ids = [e["encoder_id"] for e in encoders]
    for slide, row, manifest in zip(registry["slides"], rows, manifests):
        assert slide["status"] == "ok" and slide["error_code"] is None
        assert slide["patch_count"] == row["patch_count"] and slide["partition"] == row["partition"]
        assert list(slide["feature_ids"]) == encoder_ids
        assert all(re.fullmatch(r"feat_[0-9a-f]{16}", f) for f in slide["feature_ids"].values())
    assert registry["summary"]["n_slides"] == 2 and registry["summary"]["n_ok"] == 2
    assert registry["summary"]["n_failed"] == 0
    assert set(registry["summary"]["bytes_by_encoder"]) == set(encoder_ids)
    assert all(size > 0 for size in registry["summary"]["bytes_by_encoder"].values())
    assert cb.build_feature_failures(registry) == []

    out = tmp_path / "out" / "cohort_features_v1.json"
    sha = cb.write_cohort_features(registry, out)
    raw = out.read_bytes()
    assert sha == hashlib.sha256(raw).hexdigest()
    assert raw.endswith(b"\n") and raw.isascii()
    payload = json.loads(raw)
    assert raw == (json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode("ascii")
    assert (tmp_path / "out" / "cohort_features_v1.json.sha256").read_text() == f"{sha}  cohort_features_v1.json\n"
    assert privacy.scan_public_payload(payload) == []
    # a rerun differs only in created_at
    again = tmp_path / "out" / "again.json"
    cb.write_cohort_features(_verify(rows, encoders, processed_dir, created_at="2030-01-01T00:00:00Z"), again)
    first = json.loads(raw)
    second = json.loads(again.read_bytes())
    first.pop("created_at"), second.pop("created_at")
    assert first == second


def test_verify_cohort_features_detects_misalignment(tmp_path):
    rows, encoders, processed_dir, manifests = _features_cohort(tmp_path, n=4)
    first_encoder, second_encoder = encoders[0], encoders[1]

    # slide 0: a cache whose recorded patch count lies -> misaligned_features
    identity = FeatureCacheIdentity.build(
        manifests[0],
        encoder_id=first_encoder["encoder_id"],
        encoder_version=first_encoder["encoder_version"],
        encoder_weights_sha256=first_encoder["weights_sha256"],
        preprocessing_fingerprint=first_encoder["preprocessing_fingerprint"],
    )
    manifest_file = features_root(processed_dir, manifests[0].slide_id) / identity.feature_id() / FEATURE_MANIFEST
    tampered = json.loads(manifest_file.read_text())
    tampered["patch_count"] += 1
    manifest_file.write_text(json.dumps(tampered))

    # slide 1: one encoder's cache deleted -> missing_features
    deleted = FeatureCacheIdentity.build(
        manifests[1],
        encoder_id=second_encoder["encoder_id"],
        encoder_version=second_encoder["encoder_version"],
        encoder_weights_sha256=second_encoder["weights_sha256"],
        preprocessing_fingerprint=second_encoder["preprocessing_fingerprint"],
    )
    shutil.rmtree(features_root(processed_dir, manifests[1].slide_id) / deleted.feature_id())

    # slide 2: the registry row claims another patch count than the manifest -> manifest_mismatch
    rows[2] = {**rows[2], "patch_count": rows[2]["patch_count"] + 1}

    # slide 3: the manifest directory is gone -> manifest_missing
    shutil.rmtree(processed_dir / manifests[3].slide_id / manifests[3].extraction_id)

    registry = _verify(rows, encoders, processed_dir)
    statuses = [(s["status"], s["error_code"]) for s in registry["slides"]]
    assert statuses == [
        ("misaligned", "misaligned_features"),
        ("missing", "missing_features"),
        ("misaligned", "manifest_mismatch"),
        ("missing", "manifest_missing"),
    ]
    assert registry["summary"]["n_ok"] == 0 and registry["summary"]["n_failed"] == 4
    assert first_encoder["encoder_id"] not in registry["slides"][0]["feature_ids"]
    assert second_encoder["encoder_id"] in registry["slides"][0]["feature_ids"]
    assert second_encoder["encoder_id"] not in registry["slides"][1]["feature_ids"]
    assert registry["slides"][3]["feature_ids"] == {}
    assert all(s["status"] in cb.VERIFY_STATUSES for s in registry["slides"])

    failures = cb.build_feature_failures(registry)
    assert [f["slide_id"] for f in failures] == [r["slide_id"] for r in rows]
    assert [f["error_code"] for f in failures] == [code for _, code in statuses]
    assert failures[0]["missing_encoder_ids"] == [first_encoder["encoder_id"]]
    assert failures[1]["missing_encoder_ids"] == [second_encoder["encoder_id"]]
    assert failures[3]["missing_encoder_ids"] == [e["encoder_id"] for e in encoders]
    assert all(set(f) == {"slide_id", "partition", "error_code", "missing_encoder_ids"} for f in failures)
    assert "Error" not in json.dumps(failures) and "/" not in json.dumps(failures)



def test_verify_cohort_features_refuses_empty_registry(tmp_path):
    _, encoders, processed_dir, _ = _features_cohort(tmp_path, n=1)
    with pytest.raises(ValueError, match="no slides"):
        _verify([], encoders, processed_dir)
    with pytest.raises(ValueError):
        _verify([{"slide_id": "slide_0", "extraction_id": "ext_0", "patch_count": 1}] * 2, encoders, processed_dir)
    with pytest.raises(ValueError, match="encoder"):
        _verify([{"slide_id": "slide_0", "extraction_id": "ext_0", "patch_count": 1}], [], processed_dir)
    with pytest.raises(ValueError, match="plain identifier"):
        _verify([{"slide_id": "../x", "extraction_id": "ext_0", "patch_count": 1}], encoders, processed_dir)


def test_cohort_features_schema_has_no_paths(tmp_path):
    rows, encoders, processed_dir, _ = _features_cohort(tmp_path)
    registry = _verify(rows, encoders, processed_dir)
    privacy.assert_public_payload_clean(json.loads(json.dumps(registry)))
    text = json.dumps(registry)
    assert "slide_" in text and "ext_" in text and "feat_" in text
    leaks = {
        "barcode": "TCGA-AB-1234-01Z-00-DX1",
        "gdc_uuid": "123e4567-e89b-12d3-a456-426614174000",
        "path": "/home/someone/data/raw/x",
    }
    for kind, leak in leaks.items():
        poisoned = copy.deepcopy(registry)
        poisoned["encoders"][0]["license_id"] = leak
        target = tmp_path / f"leak_{kind}" / "cohort_features_v1.json"
        with pytest.raises(privacy.PrivacyLeakError):
            cb.write_cohort_features(poisoned, target)
        assert not target.exists() and not target.with_name(target.name + ".sha256").exists(), kind
        failing = copy.deepcopy(registry)
        failing["slides"][0].update(status="missing", error_code=leak, feature_ids={})
        with pytest.raises(privacy.PrivacyLeakError):
            cb.build_feature_failures(failing)
    with pytest.raises(ValueError, match="schema"):
        cb.write_cohort_features({**registry, "schema": "other/1.0"}, tmp_path / "x.json")
    assert not (tmp_path / "x.json").exists()


# --------------------------------------------------------------------------- benchmark slide (D-42) and Phase 8 codes (F-03)
def _bench_rows(spec: list[tuple]) -> tuple[list[dict], list[dict]]:
    """``(qc_rows, extraction_rows)`` from ``(n, partition, qc, split, mag, compression, patches)`` tuples."""
    qc, registry = [], []
    for n, partition, qc_status, split, mag, compression, patches in spec:
        qc.append(
            {
                "patient_id": f"SYNPAT-{n:03d}",
                "slide_id": _slide_id(n),
                "barcode": f"TCGA-AB-{n:04d}-01Z-00-DX1",
                "gdc_file_id": f"123e4567-e89b-12d3-a456-4266141740{n:02d}",
                "split": split,
                "qc_status": qc_status,
                "mag_class": mag,
                "compression": compression,
            }
        )
        registry.append(
            {
                "slide_id": _slide_id(n),
                "partition": partition,
                "extraction_id": f"ext_{n:016x}",
                "patch_count": patches,
                "feature_id": f"feat_{n:016x}",
            }
        )
    return qc, registry


def test_select_benchmark_slide_rule():
    qc, registry = _bench_rows(
        [
            (1, "dev", "pass", "train", "40x", "JPEG", 10),
            (2, "dev", "pass", "val", "40x", "JPEG", 20),
            (3, "dev", "pass", "train", "40x", "JPEG", 30),
            (4, "dev", "pass", "val", "40x", "JPEG", 40),
            (5, "dev", "fail", "train", "40x", "JPEG", 25),  # QC failure
            (6, "test", "pass", "test", "40x", "JPEG", 25),  # test partition
            (7, "dev", "pass", "train", "20x", "JPEG", 25),  # wrong magnification
            (8, "dev", "pass", "train", "40x", "J2K", 25),  # wrong compression
        ]
    )
    # median of [10, 20, 30, 40] is 25: 20 and 30 tie, the smaller slide_id wins
    slide_id, selection = cb.select_benchmark_slide(qc, registry)
    assert slide_id == _slide_id(2)
    assert selection == {
        "rule": "D-42",
        "mag_class": "40x",
        "compression": "JPEG",
        "compression_relaxed": False,
        "n_candidates": 4,
    }
    # row order and registry order do not matter
    assert cb.select_benchmark_slide(list(reversed(qc)), list(reversed(registry)))[0] == slide_id
    # odd candidate counts pick the median row
    odd_qc, odd_registry = _bench_rows([(n, "dev", "pass", "train", "40x", "JPEG", c) for n, c in ((1, 5), (2, 50), (3, 9))])
    assert cb.select_benchmark_slide(odd_qc, odd_registry)[0] == _slide_id(3)
    # nothing but the id and the selection block leaves the picker (barcodes and GDC ids stay inside)
    text = repr((slide_id, selection))
    assert "TCGA" not in text and "123e4567" not in text and "SYNPAT" not in text
    # no JPEG candidate: relax to J2K only when allowed
    jpegless_qc, jpegless_registry = _bench_rows(
        [(1, "dev", "pass", "train", "40x", "J2K", 100), (2, "dev", "pass", "val", "40x", "J2K", 300)]
    )
    relaxed_id, relaxed = cb.select_benchmark_slide(jpegless_qc, jpegless_registry)
    assert relaxed_id == _slide_id(1) and relaxed["compression_relaxed"] is True and relaxed["n_candidates"] == 2
    with pytest.raises(LookupError):
        cb.select_benchmark_slide(jpegless_qc, jpegless_registry, allow_relax=False)
    # nothing left at all
    with pytest.raises(LookupError):
        cb.select_benchmark_slide(qc, [r for r in registry if r["partition"] == "test"] + [])
    with pytest.raises(LookupError):
        cb.select_benchmark_slide([], [])


def test_select_benchmark_slide_registry_qc_disagreement():
    qc, registry = _bench_rows([(1, "test", "pass", "train", "40x", "JPEG", 10)])
    with pytest.raises(ValueError, match="disagree"):
        cb.select_benchmark_slide(qc, registry)
    qc, registry = _bench_rows([(1, "dev", "pass", "test", "40x", "JPEG", 10)])
    with pytest.raises(ValueError, match="disagree"):
        cb.select_benchmark_slide(qc, registry)


def test_select_benchmark_slide_rejects_unknown_vocabulary():
    for column, bad in (("qc_status", "ok"), ("mag_class", "40X"), ("compression", "jpeg"), ("split", "holdout")):
        qc, registry = _bench_rows([(1, "dev", "pass", "train", "40x", "JPEG", 10)])
        qc[0][column] = bad
        with pytest.raises(ValueError, match=column):
            cb.select_benchmark_slide(qc, registry)
    qc, registry = _bench_rows([(1, "dev", "pass", "train", "40x", "JPEG", 10)])
    with pytest.raises(ValueError, match="mag_class"):
        cb.select_benchmark_slide(qc, registry, mag_class="60x")
    with pytest.raises(ValueError, match="compression"):
        cb.select_benchmark_slide(qc, registry, compression="PNG")


def test_select_benchmark_slide_j2k_never_relaxed():
    qc, registry = _bench_rows(
        [
            (1, "dev", "pass", "train", "40x", "JPEG", 100),
            (2, "dev", "pass", "val", "40x", "JPEG", 100),
        ]
    )
    with pytest.raises(LookupError):
        cb.select_benchmark_slide(qc, registry, compression="J2K", allow_relax=False)
    # with a J2K candidate the strict pick is that slide, never relaxed
    qc, registry = _bench_rows(
        [(1, "dev", "pass", "train", "40x", "JPEG", 100), (2, "dev", "pass", "val", "40x", "J2K", 5000)]
    )
    slide_id, selection = cb.select_benchmark_slide(qc, registry, compression="J2K", allow_relax=False)
    assert slide_id == _slide_id(2)
    assert selection["compression"] == "J2K" and selection["compression_relaxed"] is False


def test_classify_failure_new_codes():
    assert cb.FEATURE_FAILURE_CODES == (
        "manifest_missing",
        "manifest_mismatch",
        "encoder_unavailable",
        "device_unavailable",
        "gpu_busy",
    )
    assert len(cb.FAILURE_CODES) == 11
    assert not set(cb.FEATURE_FAILURE_CODES) & set(cb.FAILURE_CODES)
    assert cb.ManifestMissingError.code == "manifest_missing"
    assert cb.ManifestMismatchError.code == "manifest_mismatch"
    assert cb.classify_failure(cb.ManifestMissingError("x")) == "manifest_missing"
    assert cb.classify_failure(cb.ManifestMismatchError("x")) == "manifest_mismatch"
    encoder_error = _foreign("EncoderUnavailableError", RuntimeError)
    assert cb.classify_failure(encoder_error("boom")) == "encoder_unavailable"
    assert cb.classify_failure(_foreign("UnsupportedPreprocessingError", encoder_error)("boom")) == "encoder_unavailable"
    assert cb.classify_failure(_foreign("DeviceUnavailableError", RuntimeError)("boom")) == "device_unavailable"
    assert cb.classify_failure(_foreign("GpuBusyError", RuntimeError)("boom")) == "gpu_busy"
    # the message is never read
    assert cb.classify_failure(ValueError("the gpu is busy and the encoder is unavailable")) == "internal_error"
    for code in cb.FEATURE_FAILURE_CODES:
        assert cb.route_failure(code) == "fix_and_rerun"
        assert code not in cb.REPLACEABLE_CODES
    with pytest.raises(ValueError):
        cb.route_failure("not_a_code")


# --------------------------------------------------------------------------- 09-12: load_cohort_features (D-39)
def _registry_file(tmp_path, *, name: str = "cohort_features_v1.json"):
    path = tmp_path / "splits" / TASK_ID / name
    return path, cb.write_cohort_features(copy.deepcopy(PHASE8_COHORT_FEATURES), path)


def test_cohort_features_file_name():
    assert cb.COHORT_FEATURES_FILE == "cohort_features_v1.json"


def test_load_cohort_features_checks_schema_and_sidecar(tmp_path):
    path, sha = _registry_file(tmp_path)
    registry, loaded_sha = cb.load_cohort_features(path)
    assert loaded_sha == sha == hashlib.sha256(path.read_bytes()).hexdigest()
    assert registry["schema"] == cb.COHORT_FEATURES_SCHEMA
    assert [s["slide_id"] for s in registry["slides"]] == [s["slide_id"] for s in PHASE8_COHORT_FEATURES["slides"]]

    sidecar = path.with_name(path.name + ".sha256")
    sidecar.write_text(f"{'0' * 64}  {path.name}\n", encoding="ascii")  # sidecar mismatch
    with pytest.raises(ValueError, match="sidecar"):
        cb.load_cohort_features(path)
    sidecar.unlink()  # a missing sidecar is never trusted
    with pytest.raises(ValueError, match="sidecar"):
        cb.load_cohort_features(path)

    wrong, _ = _registry_file(tmp_path, name="wrong_schema.json")
    payload = json.loads(wrong.read_bytes())
    payload["schema"] = "cohort-extractions/1.0"
    data = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("ascii")
    wrong.write_bytes(data)
    wrong.with_name(wrong.name + ".sha256").write_text(f"{hashlib.sha256(data).hexdigest()}  {wrong.name}\n")
    with pytest.raises(ValueError, match="schema"):
        cb.load_cohort_features(wrong)

    bad_json = tmp_path / "bad.json"
    bad_json.write_bytes(b"{not json")
    bad_json.with_name("bad.json.sha256").write_text(f"{hashlib.sha256(b'{not json').hexdigest()}  bad.json\n")
    with pytest.raises(ValueError):
        cb.load_cohort_features(bad_json)
    with pytest.raises(FileNotFoundError):
        cb.load_cohort_features(tmp_path / "no_such_file.json")
