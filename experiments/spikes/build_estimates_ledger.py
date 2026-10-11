"""Estimates ledger over the Phase 4 spike JSONs (D-38, ROADMAP success criterion 3).

Every planning estimate (the E rows of the research SUMMARY "Key numbers" and the 04-CONTEXT
reference values) is mapped to exactly one of

* ``measured``  - a value read from a REAL-VERIFIED item of a committed spike JSON, with a
  resolving ``experiments/benchmarks/<file>.json#/<json-pointer>`` evidence pointer;
* ``derived``   - computed here from measured inputs with a stated formula;
* ``deferred``  - owned by a later phase (``deferred_to``); partial evidence may be attached;
* ``analytic``  - computed from a closed formula and stated assumptions, not measured.

When an evidence item is BLOCKED (or the evidence file is unavailable) the entry becomes
``deferred`` with honesty ``BLOCKED`` and the reason, pointing at the phase that re-measures it.
Nothing is estimated-as-measured (R-23).

    src/backend/.venv/bin/python experiments/spikes/build_estimates_ledger.py \\
        --out experiments/benchmarks/estimates_ledger.json

CPU only; reads committed JSON only; no network.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from statistics import NormalDist
from typing import Any, Sequence

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import spikelib  # noqa: E402

LEDGER_SCHEMA = "estimates-ledger/1.0"
SRC_SUMMARY = "SUMMARY key numbers"
SRC_CONTEXT = "04-CONTEXT specifics"
RESULT_NAME = "estimates_ledger"

_REF_RE = re.compile(r"^experiments/benchmarks/([A-Za-z0-9_.-]+\.json)#(/.*)$")
_B = "experiments/benchmarks/"
_LLM = _B + "llm_runtime.json#/results/"
_EMB = _B + "embedder_runtime.json#/results/"
_QDR = _B + "qdrant_memory.json#/results/"
_TIMM = _B + "timm_encoders.json#/results/"
_GDC = _B + "gdc_download.json#/results/"
_PDF = _B + "weasyprint_vi.json#/results/"
_CONVNEXT = "convnextv2_tiny_in22k_imagenet"
_SWIN = "swin_tiny_in22k_imagenet"

# Planning assumptions of the cohort-extraction estimate (SUMMARY rows "v1 subset" and "Patches / slide").
COHORT_SLIDES = 150
COHORT_PATCHES_PER_SLIDE = 10_000


# --------------------------------------------------------------------------- statistics (analytic entries)
def hanley_mcneil_se(auc: float, n_pos: int, n_neg: int) -> float:
    """Hanley-McNeil (1982) standard error of an AUC."""
    if not 0.0 < auc < 1.0 or n_pos < 2 or n_neg < 2:
        raise ValueError("AUC must lie in (0, 1) and each class needs at least 2 cases")
    q1 = auc / (2.0 - auc)
    q2 = 2.0 * auc * auc / (1.0 + auc)
    variance = (auc * (1.0 - auc) + (n_pos - 1) * (q1 - auc * auc) + (n_neg - 1) * (q2 - auc * auc)) / (n_pos * n_neg)
    return math.sqrt(variance)


def min_detectable_delta_auc(
    auc: float, n_pos: int, n_neg: int, correlation: float, *, alpha: float = 0.05, power: float = 0.8
) -> float:
    """Smallest paired AUC difference detectable at the given power (two-sided alpha, normal approximation)."""
    if not -1.0 < correlation < 1.0:
        raise ValueError("correlation must lie in (-1, 1)")
    normal = NormalDist()
    z = normal.inv_cdf(1.0 - alpha / 2.0) + normal.inv_cdf(power)
    return z * hanley_mcneil_se(auc, n_pos, n_neg) * math.sqrt(2.0 * (1.0 - correlation))


def wilson_half_width(p: float, n: int, *, z: float = 1.959964) -> float:
    """Half-width of the Wilson 95 % interval for a proportion p over n cases."""
    if n < 1 or not 0.0 <= p <= 1.0:
        raise ValueError("n must be positive and p within [0, 1]")
    denominator = 1.0 + z * z / n
    return z * math.sqrt(p * (1.0 - p) / n + z * z / (4.0 * n * n)) / denominator


# --------------------------------------------------------------------------- evidence helpers
def item_honesty(ref: str, *, repo: Path | str | None = None) -> tuple[str, str | None]:
    """(honesty_level, blocked_reason) of the nearest item at or above the pointer target.

    The walk starts at the document root (the envelope) and every dict on the way that carries
    its own ``honesty_level`` overrides the level of its ancestors. Raises ``ValueError`` when
    the pointer does not resolve.
    """
    spikelib.resolve_evidence_pointer(ref, repo=repo)
    match = _REF_RE.match(ref)
    assert match is not None  # resolve_evidence_pointer already validated the form
    base = Path(repo) if repo is not None else spikelib.repo_root()
    node: Any = json.loads((base / "experiments" / "benchmarks" / match.group(1)).read_text(encoding="utf-8"))
    level: str | None = None
    reason: str | None = None

    def note(candidate: Any) -> None:
        nonlocal level, reason
        if isinstance(candidate, dict) and isinstance(candidate.get("honesty_level"), str):
            level = candidate["honesty_level"]
            blocked = candidate.get("blocked_reason")
            reason = blocked if isinstance(blocked, str) else None

    note(node)
    for raw in match.group(2).split("/")[1:]:
        token = raw.replace("~1", "/").replace("~0", "~")
        node = node[token] if isinstance(node, dict) else node[int(token)]
        note(node)
    return (level or "UNKNOWN", reason)


def _pointers(spec: dict[str, Any]) -> list[str]:
    evidence = spec.get("evidence")
    found: list[str] = []
    if isinstance(evidence, str):
        found.append(evidence)
    elif isinstance(evidence, dict):
        found.extend(evidence.values())
    found.extend((spec.get("inputs") or {}).values())
    return found


def _blocking(spec: dict[str, Any], repo: Path | str | None) -> str | None:
    """Reason of the first evidence item that is not REAL-VERIFIED, or None."""
    for pointer in _pointers(spec):
        try:
            level, reason = item_honesty(pointer, repo=repo)
        except (ValueError, KeyError, IndexError, OSError):
            return "evidence_unavailable"
        if level != "REAL-VERIFIED":
            return reason or "evidence_not_real_verified"
    return None


def _value(pointer: str, repo: Path | str | None) -> Any:
    return spikelib.resolve_evidence_pointer(pointer, repo=repo)


# --------------------------------------------------------------------------- derived / analytic computations
def _cohort_hours(values: dict[str, float]) -> float:
    seconds_per_patch = sum(1.0 / rate for rate in values.values())
    return COHORT_SLIDES * COHORT_PATCHES_PER_SLIDE * seconds_per_patch / 3600.0


def _detectable_delta() -> tuple[dict[str, float], dict[str, Any]]:
    auc, n_per_class = 0.90, 60
    correlations = (0.6, 0.7)
    computed = {
        f"corr_{str(c).replace('.', '_')}": round(min_detectable_delta_auc(auc, n_per_class, n_per_class, c), 4)
        for c in correlations
    }
    computed["hanley_mcneil_se"] = round(hanley_mcneil_se(auc, n_per_class, n_per_class), 5)
    assumptions = {
        "auc": auc,
        "cases_per_class": n_per_class,
        "paired_correlations": list(correlations),
        "alpha_two_sided": 0.05,
        "power": 0.8,
    }
    return computed, assumptions


def _test_set_ci() -> tuple[dict[str, float], dict[str, Any]]:
    n = 30
    accuracies = (0.78, 0.83, 0.88)
    computed = {f"acc_{str(a).replace('.', '_')}": round(100.0 * wilson_half_width(a, n), 2) for a in accuracies}
    return computed, {"patients": n, "expected_accuracies": list(accuracies), "interval": "Wilson 95 %"}


# --------------------------------------------------------------------------- the entry table
# Each spec: id, quantity, planning_value, source_ref, kind (= status), owner (phase that re-measures
# the quantity; used when the evidence is BLOCKED) plus kind-specific fields.
ENTRIES: list[dict[str, Any]] = [
    {
        "id": "patches_per_slide",
        "quantity": "tissue patches per slide at 0.5 mpp, 256 px",
        "planning_value": "about 10k mean, up to 30k (E)",
        "source_ref": SRC_SUMMARY,
        "kind": "deferred",
        "deferred_to": "Phase 7 BAS-01",
        "partial": {
            "A_j2k": _GDC + "roles/A_j2k/manifest/tissue_patches",
            "B_jpeg40x": _GDC + "roles/B_jpeg40x/manifest/tissue_patches",
        },
        "note": (
            "partial evidence only: two slides, chosen smallest-file-first among files of at least 100 MiB, "
            "tissue fraction threshold 0.1; they say nothing about the cohort mean. The 10-slide pilot of Phase 7 replaces this."
        ),
    },
    {
        "id": "cohort_extraction_triple_pass_h",
        "quantity": "cohort feature extraction time, three encoders, hours",
        "planning_value": "about 3.6 h at 10k patches per slide (E)",
        "source_ref": SRC_SUMMARY,
        "kind": "derived",
        "owner": "Phase 8",
        "deferred_to": "Phase 8 ENC-05",
        "unit": "hours",
        "formula": (
            "slides * patches_per_slide * (1/resnet_pps + 1/convnextv2_pps + 1/swin_pps) / 3600, "
            "the three real-path rates (2 workers) taken as three separate passes"
        ),
        "assumptions": {"slides": COHORT_SLIDES, "patches_per_slide": COHORT_PATCHES_PER_SLIDE},
        "inputs": {
            "resnet50_pps": _TIMM + "baseline_resnet/real_path/workers_2/patches_per_second",
            "convnextv2_pps": _TIMM + f"encoders/{_CONVNEXT}/real_path/workers_2/patches_per_second",
            "swin_pps": _TIMM + f"encoders/{_SWIN}/real_path/workers_2/patches_per_second",
        },
        "compute": _cohort_hours,
        "note": (
            "three separate passes is an upper bound for a shared-read triple pass, which Phase 8 ENC-05 builds and measures; "
            "slides = 150 assumes one diagnostic slide per patient of the v1 subset and patches_per_slide is itself an unverified estimate"
        ),
    },
    {
        "id": "qwen_decode_tok_s",
        "quantity": "Qwen2.5-7B Q4 decode speed, warm, num_ctx 8192",
        "planning_value": "5-7 tok/s (E)",
        "source_ref": SRC_CONTEXT,
        "kind": "measured",
        "owner": "Phase 13",
        "unit": "tok/s",
        "evidence": _LLM + "runs/ctx8192/summary/decode_tok_s_median",
    },
    {
        "id": "qwen_prefill_tok_s",
        "quantity": "Qwen2.5-7B Q4 prefill speed, warm, num_ctx 8192",
        "planning_value": "200-280 tok/s (E)",
        "source_ref": SRC_CONTEXT,
        "kind": "measured",
        "owner": "Phase 13",
        "unit": "tok/s",
        "evidence": _LLM + "runs/ctx8192/summary/prefill_tok_s_median",
    },
    {
        "id": "qwen_cold_load_s",
        "quantity": "Qwen2.5-7B Q4 cold load, num_ctx 8192",
        "planning_value": "3-15 s (E)",
        "source_ref": SRC_CONTEXT,
        "kind": "measured",
        "owner": "Phase 13",
        "unit": "s",
        "evidence": _LLM + "runs/ctx8192/summary/load_s_cold",
    },
    {
        "id": "report_latency_s",
        "quantity": "report generation latency (2600 prompt tokens, 450 output tokens)",
        "planning_value": "about 1.5-2 min (E)",
        "source_ref": SRC_SUMMARY,
        "kind": "derived",
        "owner": "Phase 17",
        "deferred_to": "Phase 17 EVR-05",
        "unit": "s",
        "formula": "2600/prefill_tok_s + 450/decode_tok_s (the spike's est_report_s)",
        "assumptions": {"prompt_tokens": 2600, "output_tokens": 450},
        "inputs": {
            "est_report_s": _LLM + "derived/est_report_s/value",
            "est_report_s_with_cold_load": _LLM + "derived/est_report_s_with_cold_load/value",
        },
        "compute": lambda v: v["est_report_s"],
        "note": "the end-to-end latency with retrieval, validation and PDF rendering is measured in Phase 17 EVR-05",
    },
    {
        "id": "followup_latency_s",
        "quantity": "follow-up answer latency (2000 prompt tokens, 300 output tokens)",
        "planning_value": "about 1 min (E)",
        "source_ref": SRC_SUMMARY,
        "kind": "derived",
        "owner": "Phase 17",
        "deferred_to": "Phase 17 EVR-05",
        "unit": "s",
        "formula": "2000/prefill_tok_s + 300/decode_tok_s (the spike's est_followup_s)",
        "assumptions": {"prompt_tokens": 2000, "output_tokens": 300},
        "inputs": {"est_followup_s": _LLM + "derived/est_followup_s/value"},
        "compute": lambda v: v["est_followup_s"],
        "note": "the end-to-end latency with retrieval and validation is measured in Phase 17 EVR-05",
    },
    {
        "id": "expected_auc",
        "quantity": "expected LUAD-vs-LUSC AUC",
        "planning_value": "0.85-0.93 (E, literature at this n)",
        "source_ref": SRC_SUMMARY,
        "kind": "deferred",
        "deferred_to": "Phase 7 / Phase 16",
        "note": "needs real features, a trained baseline and the evaluation protocol; no Phase 4 spike can measure it",
    },
    {
        "id": "detectable_delta_auroc",
        "quantity": "smallest detectable paired AUROC difference at about 120 development patients",
        "planning_value": "about 0.04 or more (E, computed)",
        "source_ref": SRC_SUMMARY,
        "kind": "analytic",
        "formula": (
            "(z_(1-alpha/2) + z_power) * SE_HM(auc, n1, n2) * sqrt(2 * (1 - r)), "
            "SE_HM = Hanley-McNeil standard error of an AUC, r = correlation between the two models"
        ),
        "analytic": _detectable_delta,
        "note": (
            "with 80 % power the computed minimum is above the 0.04 planning figure, which corresponds to about two standard errors "
            "of the paired difference (significance without a power requirement); the paper's ablation gaps stay far below either value"
        ),
    },
    {
        "id": "test_set_ci_pp",
        "quantity": "95 % interval half-width of the test accuracy at about 30 patients, percentage points",
        "planning_value": "+-11 to 13 pp (computed)",
        "source_ref": SRC_SUMMARY,
        "kind": "analytic",
        "formula": "Wilson 95 % half-width: z*sqrt(p*(1-p)/n + z^2/(4*n^2)) / (1 + z^2/n), times 100",
        "analytic": _test_set_ci,
        "note": "the planning range corresponds to an accuracy of about 0.83-0.90; at the lower expected accuracy of 0.78 the half-width is larger",
    },
    {
        "id": "corpus_v1_size",
        "quantity": "knowledge corpus v1 size",
        "planning_value": "20 docs, about 72k tokens, about 260-290 chunks (E)",
        "source_ref": SRC_SUMMARY,
        "kind": "deferred",
        "deferred_to": "Phase 11 KB-06",
        "note": "depends on the sources actually curated in Phase 11",
    },
    {
        "id": "embed_warm_query_ms",
        "quantity": "bge-m3 warm single-query embedding latency on the CPU, p50",
        "planning_value": "50-150 ms (E)",
        "source_ref": SRC_CONTEXT,
        "kind": "measured",
        "owner": "Phase 12",
        "unit": "ms",
        "evidence": _EMB + "warm_cpu/p50_ms",
    },
    {
        "id": "embed_cold_s",
        "quantity": "bge-m3 cold embedding latency on the CPU (unload, then one embed), median",
        "planning_value": "1-3 s (E)",
        "source_ref": SRC_CONTEXT,
        "kind": "measured",
        "owner": "Phase 12",
        "unit": "ms",
        "evidence": _EMB + "cold_cpu/cold_ms_median",
    },
    {
        "id": "qdrant_hydration_2k_s",
        "quantity": "qdrant-client local mode hydration of 2000 points",
        "planning_value": "< 2 s (E)",
        "source_ref": SRC_CONTEXT,
        "kind": "measured",
        "owner": "Phase 12",
        "unit": "s",
        "evidence": _QDR + "hydrate_from_files_s/total",
    },
    {
        "id": "gdc_mb_s",
        "quantity": "GDC direct-API download throughput, overall per slide",
        "planning_value": "5-20 MB/s (E)",
        "source_ref": SRC_CONTEXT,
        "kind": "measured",
        "owner": "Phase 6",
        "unit": "MB/s",
        "evidence": {
            "A_j2k": _GDC + "roles/A_j2k/network/mb_s_overall",
            "B_jpeg40x": _GDC + "roles/B_jpeg40x/network/mb_s_overall",
        },
        "note": "two streams on one network path at one time of day; the slides were downloaded in two separate runs",
    },
    {
        "id": "j2k_decode_patches_per_s",
        "quantity": "OpenSlide decode rate of a J2K (MIRAX-converted) slide",
        "planning_value": "UNVERIFIED (no planning figure; DATASET risk row says J2K decodes slowly)",
        "source_ref": SRC_CONTEXT,
        "kind": "measured",
        "owner": "Phase 6",
        "unit": "patches/s",
        "evidence": {
            "raw_read_region_512": _GDC + "roles/A_j2k/raw_read_region_512/patches_per_second",
            "dataset_workers_0": _GDC + "roles/A_j2k/read_rate/num_workers_0/patches_per_second",
            "dataset_workers_2": _GDC + "roles/A_j2k/read_rate/num_workers_2/patches_per_second",
            "dataset_workers_4": _GDC + "roles/A_j2k/read_rate/num_workers_4/patches_per_second",
        },
        "note": "one slide, sampled regions only, page cache warmed",
    },
    {
        "id": "weasyprint_render_5p_s",
        "quantity": "WeasyPrint render time of a 5-page report",
        "planning_value": "<= 5 s (E)",
        "source_ref": SRC_CONTEXT,
        "kind": "measured",
        "owner": "Phase 15",
        "unit": "ms",
        "evidence": _PDF + "render/render_ms_5p",
        "note": "the fixture is a text report with embedded Noto fonts and no images; the real report is measured in Phase 15",
    },
    {
        "id": "timm_grn_speed_ratio",
        "quantity": "ConvNeXtV2-T GPU-only throughput divided by the 256 patches/s reference (batch 32)",
        "planning_value": "1.0 +- 15 % (UNVERIFIED)",
        "source_ref": SRC_CONTEXT,
        "kind": "measured",
        "owner": "Phase 8",
        "unit": "ratio",
        "evidence": _TIMM + f"encoders/{_CONVNEXT}/microbench/bs32/ratio_to_reference/value",
        "note": "the ratio is computed inside the JSON as measured / vision_reference; at batch 64 the same ratio is stored beside it",
    },
    {
        "id": "fp16_cosine_min",
        "quantity": "minimum patch cosine of fp16 features against fp32 over 256 patches",
        "planning_value": ">= 0.999 (target)",
        "source_ref": SRC_CONTEXT,
        "kind": "measured",
        "owner": "Phase 8",
        "unit": "cosine",
        "evidence": {
            _CONVNEXT: _TIMM + f"encoders/{_CONVNEXT}/precision/fp16_vs_fp32/min",
            _SWIN: _TIMM + f"encoders/{_SWIN}/precision/fp16_vs_fp32/min",
        },
    },
]

_OWNER_DEFAULT = "Phase 8"


# --------------------------------------------------------------------------- build
def _base(spec: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": spec["id"],
        "quantity": spec["quantity"],
        "planning_value": spec["planning_value"],
        "source_ref": spec["source_ref"],
    }


def _blocked_entry(spec: dict[str, Any], reason: str) -> dict[str, Any]:
    entry = _base(spec)
    entry.update(
        {
            "status": "deferred",
            "honesty_level": "BLOCKED",
            "blocked_reason": reason,
            "deferred_to": f"{spec.get('owner', _OWNER_DEFAULT)} (re-measure)",
        }
    )
    return entry


def build_entry(spec: dict[str, Any], repo: Path | str | None) -> dict[str, Any]:
    kind = spec["kind"]
    if kind in ("measured", "derived"):
        reason = _blocking(spec, repo)
        if reason is not None:
            return _blocked_entry(spec, reason)
    entry = _base(spec)
    entry["status"] = kind
    if spec.get("unit"):
        entry["unit"] = spec["unit"]
    if kind == "measured":
        evidence = spec["evidence"]
        if isinstance(evidence, dict):
            entry["evidence"] = dict(evidence)
            entry["measured_value"] = {label: _value(pointer, repo) for label, pointer in evidence.items()}
        else:
            entry["evidence"] = evidence
            entry["measured_value"] = _value(evidence, repo)
        entry["honesty_level"] = "REAL-VERIFIED"
    elif kind == "derived":
        values = {label: _value(pointer, repo) for label, pointer in spec["inputs"].items()}
        entry["formula"] = spec["formula"]
        entry["assumptions"] = spec["assumptions"]
        entry["evidence_inputs"] = dict(spec["inputs"])
        entry["derived_value"] = spec["compute"](values)
        if "deferred_to" in spec:
            entry["deferred_to"] = spec["deferred_to"]
        if spec["id"] == "report_latency_s":
            entry["derived_value_with_cold_load"] = values["est_report_s_with_cold_load"]
        entry["honesty_level"] = "REAL-VERIFIED"
    elif kind == "deferred":
        entry["deferred_to"] = spec["deferred_to"]
        entry["honesty_level"] = "UNVERIFIED"
        partial = spec.get("partial") or {}
        usable: dict[str, str] = {}
        for label, pointer in partial.items():
            try:
                if item_honesty(pointer, repo=repo)[0] == "REAL-VERIFIED":
                    usable[label] = pointer
            except (ValueError, KeyError, IndexError, OSError):
                continue
        if usable:
            entry["partial_evidence"] = usable
            entry["partial_values"] = {label: _value(pointer, repo) for label, pointer in usable.items()}
    else:  # analytic
        computed, assumptions = spec["analytic"]()
        entry["formula"] = spec["formula"]
        entry["assumptions"] = assumptions
        entry["computed_value"] = computed
        entry["honesty_level"] = "UNVERIFIED"
    if spec.get("note"):
        entry["note"] = spec["note"]
    return entry


def build(repo: Path | str | None = None) -> dict[str, Any]:
    """The ``estimates-ledger/1.0`` document, built from the committed spike JSONs under ``repo``."""
    entries = [build_entry(spec, repo) for spec in ENTRIES]
    counts: dict[str, int] = {}
    for entry in entries:
        counts[entry["status"]] = counts.get(entry["status"], 0) + 1
    return {
        "schema": LEDGER_SCHEMA,
        "definitions": {
            "measured": "read from a REAL-VERIFIED item of a committed spike JSON; evidence is a resolving pointer",
            "derived": "computed here from measured inputs with the stated formula",
            "deferred": "owned by a later phase (deferred_to); BLOCKED when its evidence item was BLOCKED or missing",
            "analytic": "computed from a closed formula and stated assumptions; not a measurement",
            "REAL-VERIFIED": "measured or derived from measured inputs on this machine; not a product evaluation result",
            "UNVERIFIED": "planning figure or analytic value; no measurement on this machine",
            "BLOCKED": "the evidence item was BLOCKED or unavailable; see blocked_reason",
        },
        "counts": dict(sorted(counts.items())),
        "entries": entries,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the Phase 4 estimates ledger from the committed spike JSONs.")
    parser.add_argument("--out", default="experiments/benchmarks/estimates_ledger.json")
    args = parser.parse_args(argv)
    try:
        out = spikelib.resolve_cli_path(args.out, kind="benchmark_out")
    except spikelib.SpikePathError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    ledger = build()
    written = spikelib.write_result(out, ledger)
    print(f"entries: {len(ledger['entries'])} {ledger['counts']}")
    print(written)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
