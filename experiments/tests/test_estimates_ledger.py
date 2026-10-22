"""Estimates ledger (04-04 Task 8, D-38).

``experiments/benchmarks/estimates_ledger.json`` maps every planning estimate (the E rows of the
research SUMMARY and the 04-CONTEXT reference values) to a measurement, a derivation, an owner
phase or an analytic formula. These tests need no network, GPU or live service: they read the
committed spike JSONs only.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

import spikelib

REPO = Path(__file__).resolve().parents[2]
BENCHMARKS = REPO / "experiments" / "benchmarks"
LEDGER = BENCHMARKS / "estimates_ledger.json"

REQUIRED_ENTRY_IDS = [
    "patches_per_slide",
    "cohort_extraction_triple_pass_h",
    "qwen_decode_tok_s",
    "qwen_prefill_tok_s",
    "qwen_cold_load_s",
    "report_latency_s",
    "followup_latency_s",
    "expected_auc",
    "detectable_delta_auroc",
    "test_set_ci_pp",
    "corpus_v1_size",
    "embed_warm_query_ms",
    "embed_cold_s",
    "qdrant_hydration_2k_s",
    "gdc_mb_s",
    "j2k_decode_patches_per_s",
    "weasyprint_render_5p_s",
    "timm_grn_speed_ratio",
    "fp16_cosine_min",
]
STATUSES = {"measured", "derived", "deferred", "analytic"}


def _builder():
    import build_estimates_ledger

    return build_estimates_ledger


def _as_pairs(evidence, value):
    """(label, pointer, value) triples for the scalar and the per-label forms."""
    if isinstance(evidence, dict):
        assert isinstance(value, dict) and set(value) == set(evidence)
        return [(label, evidence[label], value[label]) for label in sorted(evidence)]
    return [("", evidence, value)]


def test_ledger_entries_resolve_or_are_deferred():
    if not LEDGER.is_file():
        pytest.skip("ledger not built yet (04-04 task 8)")
    builder = _builder()
    ledger = json.loads(LEDGER.read_text(encoding="utf-8"))
    assert ledger["schema"] == "estimates-ledger/1.0"
    assert ledger["entries"], "the ledger has no entries"
    for entry in ledger["entries"]:
        name = entry["id"]
        assert entry["status"] in STATUSES, name
        assert isinstance(entry["planning_value"], str) and entry["planning_value"], name
        assert entry["source_ref"] in ("SUMMARY key numbers", "04-CONTEXT specifics"), name
        assert entry["honesty_level"] in ("REAL-VERIFIED", "BLOCKED", "UNVERIFIED"), name
        if entry["honesty_level"] == "BLOCKED":
            assert entry["status"] == "deferred" and entry["blocked_reason"], name
        if entry["status"] == "measured":
            assert entry["honesty_level"] == "REAL-VERIFIED", name
            for label, pointer, value in _as_pairs(entry["evidence"], entry["measured_value"]):
                assert spikelib.resolve_evidence_pointer(pointer) == value, (name, label)
                level, _reason = builder.item_honesty(pointer)
                assert level == "REAL-VERIFIED", (name, label)
        elif entry["status"] == "derived":
            assert entry["formula"], name
            assert entry["evidence_inputs"], name
            for label, pointer in entry["evidence_inputs"].items():
                assert isinstance(spikelib.resolve_evidence_pointer(pointer), (int, float)), (name, label)
                assert builder.item_honesty(pointer)[0] == "REAL-VERIFIED", (name, label)
            assert "derived_value" in entry, name
        elif entry["status"] == "deferred":
            assert isinstance(entry["deferred_to"], str) and entry["deferred_to"].strip(), name
        else:  # analytic
            assert entry["formula"], name
            assert "computed_value" in entry and entry["assumptions"], name


def test_ledger_covers_every_summary_e_row():
    builder = _builder()
    ids = [spec["id"] for spec in builder.ENTRIES]
    assert len(ids) == len(set(ids)), "duplicate ledger ids"
    assert set(ids) == set(REQUIRED_ENTRY_IDS)
    if LEDGER.is_file():
        built = [e["id"] for e in json.loads(LEDGER.read_text(encoding="utf-8"))["entries"]]
        assert set(built) == set(REQUIRED_ENTRY_IDS)


def test_derived_values_recompute_from_their_inputs():
    builder = _builder()
    ledger = builder.build(REPO)
    entries = {e["id"]: e for e in ledger["entries"]}
    inputs = entries["cohort_extraction_triple_pass_h"]["evidence_inputs"]
    rates = {label: spikelib.resolve_evidence_pointer(pointer) for label, pointer in inputs.items()}
    seconds_per_patch = sum(1.0 / rate for rate in rates.values())
    expected_h = 150 * 10_000 * seconds_per_patch / 3600.0
    assert entries["cohort_extraction_triple_pass_h"]["derived_value"] == pytest.approx(expected_h, rel=1e-9)
    report = entries["report_latency_s"]
    assert report["derived_value"] == pytest.approx(
        spikelib.resolve_evidence_pointer(report["evidence_inputs"]["est_report_s"]), rel=1e-12
    )


def test_hanley_mcneil_and_wilson_reference_values():
    builder = _builder()
    # Hanley-McNeil SE of an AUC of 0.90 with 60 + 60 cases: hand-computed 0.029288
    assert builder.hanley_mcneil_se(0.90, 60, 60) == pytest.approx(0.029288, abs=2e-5)
    # Wilson 95 % half-width at p = 0.5, n = 30: hand-computed 0.16846
    assert builder.wilson_half_width(0.5, 30) == pytest.approx(0.16846, abs=2e-4)
    # monotone: a larger paired correlation lowers the minimum detectable difference
    assert builder.min_detectable_delta_auc(0.9, 60, 60, 0.7) < builder.min_detectable_delta_auc(0.9, 60, 60, 0.6)


def _copy_benchmarks(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    target = repo / "experiments" / "benchmarks"
    target.mkdir(parents=True)
    for source in BENCHMARKS.glob("*.json"):
        shutil.copy(source, target / source.name)
    return repo


def test_blocked_evidence_item_becomes_deferred_with_the_reason(tmp_path):
    builder = _builder()
    repo = _copy_benchmarks(tmp_path)
    path = repo / "experiments" / "benchmarks" / "timm_encoders.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    item = data["results"]["encoders"]["convnextv2_tiny_in22k_imagenet"]
    item["honesty_level"] = "BLOCKED"
    item["blocked_reason"] = "licence_not_accepted"
    path.write_text(json.dumps(data), encoding="utf-8")
    ledger = builder.build(repo)
    entry = {e["id"]: e for e in ledger["entries"]}["fp16_cosine_min"]
    assert entry["status"] == "deferred"
    assert entry["honesty_level"] == "BLOCKED"
    assert entry["blocked_reason"] == "licence_not_accepted"
    assert entry["deferred_to"].startswith("Phase 8")
    assert "measured_value" not in entry
    # an untouched entry stays measured
    assert {e["id"]: e for e in ledger["entries"]}["qwen_decode_tok_s"]["status"] == "measured"


def test_missing_evidence_file_becomes_deferred(tmp_path):
    builder = _builder()
    repo = _copy_benchmarks(tmp_path)
    (repo / "experiments" / "benchmarks" / "weasyprint_vi.json").unlink()
    entry = {e["id"]: e for e in builder.build(repo)["entries"]}["weasyprint_render_5p_s"]
    assert entry["status"] == "deferred"
    assert entry["honesty_level"] == "BLOCKED"
    assert entry["blocked_reason"] == "evidence_unavailable"
    assert entry["deferred_to"].startswith("Phase 15")


def test_ledger_output_passes_the_sanitizer():
    builder = _builder()
    spikelib.sanitize(builder.build(REPO), forbid_internal_ids=True)
