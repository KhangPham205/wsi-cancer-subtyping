"""Tests for ``experiments/compare_context_mil.py`` (20C-01).

Every run directory below is SYNTHETIC, built in ``tmp_path`` to mirror the
real ``run_context_cv.py`` schema (``run_config.json`` + ``summary.json`` +
``r<R>f<F>/{oof.json,report.json,resource.json}`` + ``environment.*.json``)
and the Phase 9 V4 layout (``variants/V4/cv/oof_predictions.jsonl`` + per-unit
``report.json``). Nothing here trains, opens CUDA or reads held-out data.
"""

from __future__ import annotations

import hashlib
import json
import statistics
from pathlib import Path
from typing import Any

import pytest
import yaml
from compare_context_mil import EXPECTED_UNITS, main

NAMES = ("LUAD", "LUSC")
UNITS = sorted(EXPECTED_UNITS)
IMAGE = "gcr.io/kaggle-gpu-images/python@sha256:" + "ab" * 32
RATIO = 0.25

# Scores (P(LUSC)) for 2 LUSC + 2 LUAD rows giving an exact unit AUROC.
SCORES: dict[float, tuple[list[float], list[float]]] = {
    1.00: ([0.9, 0.8], [0.2, 0.1]),
    0.75: ([0.9, 0.15], [0.8, 0.1]),
    0.50: ([0.9, 0.1], [0.8, 0.2]),
    0.25: ([0.8, 0.1], [0.9, 0.2]),
    0.00: ([0.2, 0.1], [0.9, 0.8]),
}


def _oof_rows(repeat: int, fold: int, auc: float, tag: str) -> list[dict[str, Any]]:
    pos, neg = SCORES[auc]
    rows: list[dict[str, Any]] = []
    for i, score in enumerate(pos):
        rows.append({
            "repeat": repeat, "fold": fold,
            "slide_id": f"slide_{tag}_p{i}", "patient_key": f"pat_{tag}_p{i}",
            "site_id": "siteA", "true_index": 1, "true_label": "LUSC",
            "logits": [1.0 - score, score],
            "probabilities": {"LUAD": 1.0 - score, "LUSC": score},
            "unit_model_id": f"cv_{tag}_r{repeat}f{fold}", "seed": 1337, "lr": 0.0001,
        })
    for i, score in enumerate(neg):
        rows.append({
            "repeat": repeat, "fold": fold,
            "slide_id": f"slide_{tag}_n{i}", "patient_key": f"pat_{tag}_n{i}",
            "site_id": "siteA", "true_index": 0, "true_label": "LUAD",
            "logits": [1.0 - score, score],
            "probabilities": {"LUAD": 1.0 - score, "LUSC": score},
            "unit_model_id": f"cv_{tag}_r{repeat}f{fold}", "seed": 1337, "lr": 0.0001,
        })
    return rows


def _write_context_run(
    path: Path, name: str, pins: dict[str, Any], aucs: list[float],
    *,
    architecture: str = "context_mil",
    mixer: str | None = "identity",
    image: str = IMAGE,
    protocol_status: str = "signed",
    deviations: list[str] | None = None,
    test_access_count: int = 0,
    report_auc_override: dict[tuple[int, int], float] | None = None,
    drop_units: tuple[tuple[int, int], ...] = (),
    slide_tag: str | None = None,
) -> None:
    assert len(aucs) == len(UNITS)
    path.mkdir(parents=True, exist_ok=True)
    (path / "run_config.json").write_text(json.dumps({
        "schema": "context-cv-run/1.0", "variant": name,
        "architecture": architecture,
        "model": {"mixer": mixer} if mixer else {},
        "encoder_id": "phikon_v2",
        "learning_rate": pins["learning_rate"],
        "protocol_sha256": pins["protocol_sha256"],
        "run_binding_sha256": pins["run_binding_sha256"],
        "split_sha256": pins["split_sha256"],
        "cache_manifest_sha256": pins["cache_manifest_sha256"],
        "training_defaults_sha256": pins["training_defaults_sha256"],
        "protocol_status": protocol_status,
        "deviations": [] if deviations is None else deviations,
    }, indent=1, sort_keys=True) + "\n")
    (path / "environment.0of1.json").write_text(json.dumps({
        "kaggle_image": image, "gpu_name": "Tesla T4",
    }, indent=1, sort_keys=True) + "\n")
    for (repeat, fold), auc in zip(UNITS, aucs):
        if (repeat, fold) in drop_units:
            continue
        unit_dir = path / f"r{repeat}f{fold}"
        unit_dir.mkdir(parents=True, exist_ok=True)
        tag = slide_tag if slide_tag is not None else f"{name}{repeat}{fold}"
        rows = _oof_rows(repeat, fold, auc, tag)
        (unit_dir / "oof.json").write_text(json.dumps(rows, indent=1, sort_keys=True) + "\n")
        recorded = (report_auc_override or {}).get((repeat, fold), auc)
        (unit_dir / "report.json").write_text(json.dumps({
            "unit": {"variant": name, "repeat": repeat, "fold": fold, "seed": 1337, "lr": 0.0001},
            "metrics": {"outer_val": {
                "class_names": list(NAMES),
                "per_class": [
                    {"class_name": "LUAD", "auroc": recorded},
                    {"class_name": "LUSC", "auroc": recorded},
                ],
            }},
            "best_epoch": 2, "unit_seconds": 80.0,
        }, indent=1, sort_keys=True) + "\n")
        (unit_dir / "resource.json").write_text(json.dumps({
            "epoch_seconds": 9.0, "unit_seconds": 81.0,
            "gpu_name": "Tesla T4", "peak_allocated_mib": 700.0,
        }, indent=1, sort_keys=True) + "\n")
    kept = [a for (r, f), a in zip(UNITS, aucs) if (r, f) not in drop_units]
    (path / "summary.json").write_text(json.dumps({
        "metrics": {"roc_auc": {"mean": statistics.fmean(kept), "ratio": RATIO}},
        "test_access_count": test_access_count,
        "n_slides": 120, "n_units_completed": len(kept), "n_units_expected": 15,
        "honesty": "SYNTHETIC FIXTURE — pipeline check only, not performance",
    }, indent=1, sort_keys=True) + "\n")


def _write_v4(path: Path, aucs: list[float], *, drop_units: tuple[tuple[int, int], ...] = (),
              slide_tag: str | None = None) -> Path:
    assert len(aucs) == len(UNITS)
    base = path / "variants" / "V4"
    (base / "cv").mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    for (repeat, fold), auc in zip(UNITS, aucs):
        if (repeat, fold) in drop_units:
            continue
        tag = slide_tag if slide_tag is not None else f"v4{repeat}{fold}"
        for row in _oof_rows(repeat, fold, auc, tag):
            lines.append(json.dumps(row, sort_keys=True))
        (base / "cv" / f"fold_{fold}_rep_{repeat}").mkdir(parents=True, exist_ok=True)
        (base / "cv" / f"fold_{fold}_rep_{repeat}" / "report.json").write_text(json.dumps({
            "metrics": {"outer_val": {
                "class_names": list(NAMES),
                "per_class": [
                    {"class_name": "LUAD", "auroc": auc},
                    {"class_name": "LUSC", "auroc": auc},
                ],
            }},
            "best_epoch": 3, "unit_seconds": 90.0,
        }, indent=1, sort_keys=True) + "\n")
    (base / "cv" / "oof_predictions.jsonl").write_text("\n".join(lines) + "\n")
    return path


@pytest.fixture()
def refs(tmp_path: Path) -> dict[str, Any]:
    protocol_path = tmp_path / "protocol.yaml"
    protocol_path.write_text(yaml.safe_dump({
        "schema": "phase19-context-protocol/1", "status": "frozen",
        "training_defaults_sha256": "td" * 32,
        "split": {"cv_split_sha256": "sp" * 32},
        "feature_cache": {"kaggle_version": 1, "manifest_sha256": "ca" * 32},
        "environment": {"kaggle_image": IMAGE},
    }, sort_keys=True))
    protocol_sha = hashlib.sha256(protocol_path.read_bytes()).hexdigest()
    binding_path = tmp_path / "binding.json"
    binding_path.write_text(json.dumps({
        "schema": "phase19-lr-binding/1", "status": "frozen",
        "protocol_sha256": protocol_sha,
        "training_defaults_sha256": "td" * 32,
        "split_sha256": "sp" * 32,
        "cache_manifest_sha256": "ca" * 32,
        "cache_kaggle_version": 1,
        "kaggle_image": IMAGE,
        "pilot_variant": "P1-cls",
        "selected_learning_rate": 0.0001,
        "mean_fold_auroc": {"0.0001": 0.9, "0.0005": 0.8},
        "pilot_arm_sha256": {"0.0001": "aa" * 32, "0.0005": "bb" * 32},
        "pilot_evidence_sha256": "ee" * 32,
    }, indent=1, sort_keys=True) + "\n")
    binding_sha = hashlib.sha256(binding_path.read_bytes()).hexdigest()
    pins = {
        "protocol_sha256": protocol_sha, "run_binding_sha256": binding_sha,
        "split_sha256": "sp" * 32, "cache_manifest_sha256": "ca" * 32,
        "training_defaults_sha256": "td" * 32, "learning_rate": 0.0001,
    }
    return {"protocol": protocol_path, "binding": binding_path, "pins": pins}


def _args(refs: dict[str, Any], tmp_path: Path, extra: list[str] | None = None) -> list[str]:
    return [
        "--protocol", str(refs["protocol"]), "--binding", str(refs["binding"]),
        "--out", str(tmp_path / "out"), *(extra or []),
    ]


def _outputs(tmp_path: Path) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], str]:
    out = tmp_path / "out"
    return (
        json.loads((out / "comparisons.json").read_text()),
        json.loads((out / "models.json").read_text()),
        json.loads((out / "selection.json").read_text()),
        (out / "REPORT.md").read_text(),
    )


HI = [1.00, 0.75, 1.00, 0.75, 1.00, 0.75, 1.00, 0.50, 1.00, 0.75, 1.00, 0.75, 1.00, 0.75, 0.50]
LO = [0.50, 0.25, 0.50, 0.50, 0.25, 0.50, 0.25, 0.50, 0.50, 0.25, 0.50, 0.50, 0.25, 0.50, 0.50]
MID = [0.75, 0.50, 0.75, 0.75, 0.50, 0.75, 0.50, 0.75, 0.75, 0.50, 0.75, 0.75, 0.50, 0.75, 0.50]


def _full_world(tmp_path: Path, pins: dict[str, Any], *,
                p1: list[float], p1cls: list[float], t1: list[float],
                m1: list[float], v4: list[float],
                slide_tag: str | None = None) -> tuple[dict[str, Path], Path]:
    runs = {}
    for name, aucs in (("P1", p1), ("P1-cls", p1cls), ("T1", t1), ("M1", m1)):
        d = tmp_path / name
        _write_context_run(d, name, pins, aucs,
                           architecture="abmil" if name == "P1" else "context_mil",
                           mixer=None if name == "P1" else ("identity" if name == "P1-cls" else name.lower()),
                           slide_tag=slide_tag)
        runs[name] = d
    return runs, _write_v4(tmp_path / "phase9", v4, slide_tag=slide_tag)


def test_partial_m1_only(tmp_path: Path, refs: dict[str, Any]) -> None:
    d = tmp_path / "M1"
    _write_context_run(d, "M1", refs["pins"], HI, mixer="mamba")
    code = main(_args(refs, tmp_path, [f"--run=M1={d}", "--allow-partial"]))
    assert code == 0
    comparisons, models, selection, report = _outputs(tmp_path)
    assert comparisons["complete"] is False
    assert comparisons["comparisons"] == []
    assert comparisons["holm_family"] == []
    assert selection["selected"] == "undetermined"
    assert "tie-break needs inference cost" not in selection["reason"]
    row = models["rows"][0]
    assert row["model"] == "M1" and row["n_units"] == 15
    assert abs(row["roc_auc"]["mean"] - statistics.fmean(HI)) < 1e-9
    assert row["roc_auc"]["ci95_corrected"] is not None
    assert row["params"] is None  # no checkpoint dir in the fixture
    assert "PARTIAL" in report
    assert models["banner"] is not None


def test_missing_primary_exit_2_without_partial(tmp_path: Path, refs: dict[str, Any]) -> None:
    d = tmp_path / "M1"
    _write_context_run(d, "M1", refs["pins"], HI)
    assert main(_args(refs, tmp_path, [f"--run=M1={d}"])) == 2
    assert not (tmp_path / "out").exists()


def test_missing_unit_exit_2_and_partial(tmp_path: Path, refs: dict[str, Any]) -> None:
    d = tmp_path / "M1"
    _write_context_run(d, "M1", refs["pins"], HI, drop_units=[(2, 4)])
    assert main(_args(refs, tmp_path, [f"--run=M1={d}"])) == 2
    assert main(_args(refs, tmp_path, [f"--run=M1={d}", "--allow-partial"])) == 2  # nothing usable remains


def test_integrity_mismatch_exit_3(tmp_path: Path, refs: dict[str, Any]) -> None:
    good = tmp_path / "M1"
    _write_context_run(good, "M1", refs["pins"], HI)
    other_pins = dict(refs["pins"], split_sha256="ff" * 32)
    bad = tmp_path / "T1"
    _write_context_run(bad, "T1", other_pins, HI)
    assert main(_args(refs, tmp_path, [f"--run=M1={good}", f"--run=T1={bad}", "--allow-partial"])) == 3


def test_unsigned_and_test_access_exit_3(tmp_path: Path, refs: dict[str, Any]) -> None:
    unsigned = tmp_path / "M1"
    _write_context_run(unsigned, "M1", refs["pins"], HI, protocol_status="unsigned_deviation",
                       deviations=["19-S3 was not signed"])
    assert main(_args(refs, tmp_path, [f"--run=M1={unsigned}", "--allow-partial"])) == 3
    touched = tmp_path / "T1"
    _write_context_run(touched, "T1", refs["pins"], HI, test_access_count=1)
    assert main(_args(refs, tmp_path, [f"--run=T1={touched}", "--allow-partial"])) == 3


def test_auroc_crosscheck_mismatch_exit_3(tmp_path: Path, refs: dict[str, Any]) -> None:
    d = tmp_path / "M1"
    _write_context_run(d, "M1", refs["pins"], HI, report_auc_override={(0, 0): 0.0})
    assert main(_args(refs, tmp_path, [f"--run=M1={d}", "--allow-partial"])) == 3


def test_only_m1_wins_selects_m1(tmp_path: Path, refs: dict[str, Any]) -> None:
    runs, v4 = _full_world(tmp_path, refs["pins"], p1=LO, p1cls=LO, t1=LO, m1=HI, v4=LO)
    args = _args(refs, tmp_path, [f"--run=P1={runs['P1']}", f"--run=P1-cls={runs['P1-cls']}",
                                  f"--run=T1={runs['T1']}", f"--run=M1={runs['M1']}",
                                  f"--v4-run={v4}"])
    assert main(args) == 0
    comparisons, models, selection, report = _outputs(tmp_path)
    assert comparisons["complete"] is True
    assert comparisons["holm_family"] == ["P1_vs_V4", "T1_vs_P1-cls", "M1_vs_P1-cls", "T1_vs_M1"]
    by_id = {c["id"]: c for c in comparisons["comparisons"]}
    assert by_id["M1_vs_P1-cls"]["confirmatory"] is True
    assert by_id["M1_vs_P1-cls"]["mean_delta"] > 0
    assert by_id["T1_vs_P1-cls"]["confirmatory"] is False
    assert selection["selected"] == "M1"
    assert comparisons["v4_pairing"]["slide_id_sets_identical"] is False
    blob = json.dumps([comparisons, models, selection]) + report
    for prefix in ("slide_P1", "slide_T1", "slide_M1", "slide_v4", "pat_"):
        assert prefix not in blob
    assert "slide_" not in report and "patient_key" not in report


def test_nothing_wins_p1_wins_vs_v4_selects_p1(tmp_path: Path, refs: dict[str, Any]) -> None:
    runs, v4 = _full_world(tmp_path, refs["pins"], p1=HI, p1cls=MID, t1=MID, m1=MID, v4=LO)
    args = _args(refs, tmp_path, [f"--run=P1={runs['P1']}", f"--run=P1-cls={runs['P1-cls']}",
                                  f"--run=T1={runs['T1']}", f"--run=M1={runs['M1']}",
                                  f"--v4-run={v4}"])
    assert main(args) == 0
    _, _, selection, _ = _outputs(tmp_path)
    assert selection["selected"] == "P1"


def test_nothing_wins_retains_v4(tmp_path: Path, refs: dict[str, Any]) -> None:
    runs, v4 = _full_world(tmp_path, refs["pins"], p1=LO, p1cls=MID, t1=MID, m1=MID, v4=MID)
    args = _args(refs, tmp_path, [f"--run=P1={runs['P1']}", f"--run=P1-cls={runs['P1-cls']}",
                                  f"--run=T1={runs['T1']}", f"--run=M1={runs['M1']}",
                                  f"--v4-run={v4}"])
    assert main(args) == 0
    _, _, selection, _ = _outputs(tmp_path)
    assert selection["selected"] == "V4"


def test_both_win_higher_auc(tmp_path: Path, refs: dict[str, Any]) -> None:
    runs, v4 = _full_world(tmp_path, refs["pins"], p1=LO, p1cls=LO, t1=HI, m1=MID, v4=LO)
    args = _args(refs, tmp_path, [f"--run=P1={runs['P1']}", f"--run=P1-cls={runs['P1-cls']}",
                                  f"--run=T1={runs['T1']}", f"--run=M1={runs['M1']}",
                                  f"--v4-run={v4}"])
    assert main(args) == 0
    _, _, selection, _ = _outputs(tmp_path)
    assert selection["selected"] == "T1"


def test_both_win_tie_gap_needs_cost_then_cheaper(tmp_path: Path, refs: dict[str, Any]) -> None:
    alt = [1.00, 0.75, 1.00, 0.75, 1.00, 0.75, 1.00, 0.50, 1.00, 0.75, 1.00, 0.75, 1.00, 0.50, 0.75]
    runs, v4 = _full_world(tmp_path, refs["pins"], p1=LO, p1cls=LO, t1=HI, m1=alt, v4=LO)
    base = [f"--run=P1={runs['P1']}", f"--run=P1-cls={runs['P1-cls']}",
            f"--run=T1={runs['T1']}", f"--run=M1={runs['M1']}", f"--v4-run={v4}"]
    assert main(_args(refs, tmp_path, base)) == 0
    _, _, selection, _ = _outputs(tmp_path)
    assert selection["selected"] == "undetermined"
    assert selection["reason"] == "both mixers win within the tie gap; tie-break needs inference cost"
    cost = tmp_path / "cost.json"
    cost.write_text(json.dumps({"T1": 2.0, "M1": 1.0}))
    assert main(_args(refs, tmp_path, base + [f"--inference-cost={cost}"])) == 0
    _, models, selection, _ = _outputs(tmp_path)
    assert selection["selected"] == "M1"
    by_model = {r["model"]: r for r in models["rows"]}
    assert by_model["M1"]["inference_seconds_per_slide"] == 1.0


def test_supplementary_excluded_from_holm(tmp_path: Path, refs: dict[str, Any]) -> None:
    runs, v4 = _full_world(tmp_path, refs["pins"], p1=LO, p1cls=LO, t1=LO, m1=HI, v4=LO)
    supp = tmp_path / "T1-orig"
    _write_context_run(supp, "T1-orig", refs["pins"], HI)
    args = _args(refs, tmp_path, [f"--run=P1={runs['P1']}", f"--run=P1-cls={runs['P1-cls']}",
                                  f"--run=T1={runs['T1']}", f"--run=M1={runs['M1']}",
                                  f"--v4-run={v4}", f"--supplementary=T1-orig={supp}"])
    assert main(args) == 0
    comparisons, models, selection, report = _outputs(tmp_path)
    assert comparisons["holm_family"] == ["P1_vs_V4", "T1_vs_P1-cls", "M1_vs_P1-cls", "T1_vs_M1"]
    assert "T1-orig" not in json.dumps(comparisons["comparisons"])
    assert [r["model"] for r in models["supplementary_rows"]] == ["T1-orig"]
    assert selection["selected"] == "M1"
    assert "descriptive only" in report


def test_v4_unit_mismatch_exit_3(tmp_path: Path, refs: dict[str, Any]) -> None:
    runs, _v4 = _full_world(tmp_path, refs["pins"], p1=LO, p1cls=LO, t1=LO, m1=HI, v4=LO)
    short = tmp_path / "phase9short"
    _write_v4(short, LO, drop_units=[(2, 4)])
    args = _args(refs, tmp_path, [f"--run=P1={runs['P1']}", f"--run=P1-cls={runs['P1-cls']}",
                                  f"--run=T1={runs['T1']}", f"--run=M1={runs['M1']}",
                                  "--allow-partial", f"--v4-run={short}"])
    assert main(args) == 3


def test_slide_id_sets_identical_true(tmp_path: Path, refs: dict[str, Any]) -> None:
    runs, v4 = _full_world(tmp_path, refs["pins"], p1=LO, p1cls=LO, t1=LO, m1=HI, v4=LO,
                           slide_tag="shared15")
    args = _args(refs, tmp_path, [f"--run=P1={runs['P1']}", f"--run=P1-cls={runs['P1-cls']}",
                                  f"--run=T1={runs['T1']}", f"--run=M1={runs['M1']}",
                                  f"--v4-run={v4}"])
    assert main(args) == 0
    comparisons, _, selection, _ = _outputs(tmp_path)
    assert comparisons["v4_pairing"]["slide_id_sets_identical"] is True
    assert selection["selected"] == "M1"


def test_no_identifiers_in_full_outputs(tmp_path: Path, refs: dict[str, Any]) -> None:
    runs, v4 = _full_world(tmp_path, refs["pins"], p1=LO, p1cls=LO, t1=LO, m1=HI, v4=LO)
    args = _args(refs, tmp_path, [f"--run=P1={runs['P1']}", f"--run=P1-cls={runs['P1-cls']}",
                                  f"--run=T1={runs['T1']}", f"--run=M1={runs['M1']}",
                                  f"--v4-run={v4}"])
    assert main(args) == 0
    comparisons, models, selection, report = _outputs(tmp_path)
    blob = json.dumps([comparisons, models, selection]) + report
    for prefix in ("slide_P1", "slide_T1", "slide_M1", "slide_v4", "slide_P1-cls", "pat_", "siteA"):
        assert prefix not in blob
