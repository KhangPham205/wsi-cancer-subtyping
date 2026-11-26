"""Joint comparison of the Phase 19/20 context-MIL CV runs (20C-01; ADR-75).

::

    python experiments/compare_context_mil.py
        --run P1=<dir> --run P1-cls=<dir> --run T1=<dir> --run M1=<dir>
        --v4-run <phase9 run dir>
        [--supplementary T1-orig=<dir> ...]
        [--protocol <file>] [--binding <file>] [--inference-cost <json>]
        --out <dir> [--allow-partial]

The CLI only aggregates and delegates (R-36): every statistic comes from
``wsi_ai.evaluation.stats`` (corrected repeated-CV t and CI, Holm, ``d_z``,
win/tie/loss) and every comparison sentence from ``wsi_ai.evaluation.wording``.
It trains nothing, opens no CUDA and reads no held-out data.

Inputs. Each ``--run NAME=DIR`` points at one variant/lr directory written by
``run_context_cv.py`` (``run_config.json``, ``summary.json``,
``r<R>f<F>/{oof.json,report.json,resource.json}``, ``environment.*.json``),
e.g. ``runs/M1/lr1e-4``. ``NAME`` is one of ``P1``, ``P1-cls``, ``T1``, ``M1``.
``--v4-run`` points at the Phase 9 ablation run directory (``variants/V4`` is
resolved inside it; a directory that already is ``variants/V4`` is also
accepted). Supplementary variants (``T1-orig``, ``M1-uni``, ``M1-pe``) use
``--supplementary NAME=DIR`` with the same layout; they are shown
descriptively and never enter the Holm family.

Integrity gate (exit 3) before any statistic: every included context run must
have ``protocol_status`` signed and empty ``deviations``; all included runs
must share ``protocol_sha256``, ``run_binding_sha256``, ``split_sha256``,
``cache_manifest_sha256``, the learning rate and the Kaggle image digest
(``environment.*.json``); all 15 units (3 x 5) must be present; the recorded
``test_access_count`` must be 0. The shared pins are additionally checked
against the frozen reference files (``--protocol``, ``--binding``; by default
the committed ``experiments/configs/phase19_context_protocol.draft.yaml`` and
``experiments/configs/phase19_run_binding.json``). V4 pairing checks that V4
holds the same 15 ``(repeat, fold)`` units with the same per-unit row counts;
whether the per-unit slide-id sets are identical is recorded but not required
(the dev registry re-pin of Phase 19 may rename ids while keeping membership).
Per-unit AUROC is recomputed from the OOF rows and cross-checked against each
unit's report (``|difference| < 1e-9``, else exit 3); units pair on
``(repeat, fold)``.

Outputs (atomic writes, identifier scan, exit 4)::

    comparisons.json   (per comparison: delta, ci95, t, p, p_holm, d_z,
                        win/tie/loss, wording, confirmatory bool)
    models.json        (per-model table: mean +/- SD ROC-AUC + corrected CI,
                        balanced accuracy, macro-F1, Brier, params / VRAM /
                        sec-per-epoch / inference sec-per-slide where
                        available, else null; supplementary rows separate)
    selection.json     (candidate-selection rule trace + selected candidate)
    REPORT.md

``complete`` is true when every primary input holds every unit of the frozen
split. A missing primary input exits 2 unless ``--allow-partial`` is given,
which computes only the comparisons whose both sides exist, sets
``complete: false``, writes a PARTIAL banner and leaves the selection
``undetermined``.

Never writes patient-level rows or slide ids/barcodes/UUIDs to outputs.

Exit codes: 0 ok, 2 usage / an incomplete run, 3 integrity (pin or report
mismatch), 4 an identifier found in an output.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import analyze_cv
import numpy as np
from cv_common import (
    EXIT_CONFIG,
    EXIT_INTEGRITY,
    EXIT_OK,
    EXIT_TEST_REFUSED,
    CliError,
    read_jsonl,
)
from wsi_ai.evaluation import cv_analysis, stats, wording
from wsi_ai.privacy import PrivacyLeakError

COMPARISONS_SCHEMA = "context-mil-comparisons/1.0"
MODELS_SCHEMA = "context-mil-models/1.0"
SELECTION_SCHEMA = "context-mil-selection/1.0"
PRIMARY = ("P1", "P1-cls", "T1", "M1")
COMPARISON_PLAN: tuple[tuple[str, str, str], ...] = (
    ("P1_vs_V4", "P1", "V4"),
    ("T1_vs_P1-cls", "T1", "P1-cls"),
    ("M1_vs_P1-cls", "M1", "P1-cls"),
    ("T1_vs_M1", "T1", "M1"),
)
SUPPLEMENTARY_KNOWN = ("T1-orig", "M1-uni", "M1-pe")
PRIMARY_METRIC = "roc_auc"
METRIC_TITLE = "ROC-AUC"
ALPHA = 0.05
CROSSCHECK_TOLERANCE = 1e-9  # |recomputed unit AUROC - report.json|
EXPECTED_UNITS = frozenset((r, f) for r in range(3) for f in range(5))
TIE_TOLERANCE = 0.0  # win/tie/loss band of the paired AUROC differences
AUC_TIE_GAP = 0.005  # below this, the both-win tie-break uses inference cost
PARTIAL_BANNER = (
    "PARTIAL — not every primary input is present; only the comparisons whose "
    "both sides exist are computed and the selection is undetermined"
)
SYNTHETIC_BANNER = wording.SYNTHETIC_FIXTURE_BANNER
MODEL_SELECTION_LABEL = cv_analysis.MODEL_SELECTION_LABEL


# --------------------------------------------------------------------------- small helpers
def _fail(code: int, reason: str, message: str, **extra: Any) -> CliError:
    payload = {"error": reason, "reason": reason, "message": message, "exit_code": code, **extra}
    return CliError(code, message, payload)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _finite(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def _median(values: Sequence[float]) -> float | None:
    return float(np.median(np.asarray(values, dtype=np.float64))) if values else None


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _num(value: Any, digits: int = 3) -> str:
    number = _finite(value)
    return "undefined" if number is None else f"{number:.{digits}f}"


def _interval(ci: Any) -> str:
    if not isinstance(ci, Sequence) or isinstance(ci, (str, bytes)) or len(ci) != 2:
        return "undefined"
    return f"[{_num(ci[0])}, {_num(ci[1])}]"


def _p(value: Any) -> str:
    number = _finite(value)
    if number is None:
        return "undefined"
    return "< 0.001" if number < 0.001 else f"{number:.3f}"


def _table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    out = ["| " + " | ".join(header) + "|", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(row) + " |" for row in rows]
    return out + [""]


# --------------------------------------------------------------------------- loading a context run
def _check_oof_rows(rows: Any, where: str) -> list[dict[str, Any]]:
    """OOF rows with the D-19 keys and no ``patient_id`` (exit 3 otherwise)."""
    if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in rows):
        raise _fail(EXIT_INTEGRITY, "oof_invalid", f"{where}: oof rows are missing or malformed.")
    for row in rows:
        if "patient_id" in row or cv_analysis.OOF_KEYS - set(row):
            raise _fail(EXIT_INTEGRITY, "oof_invalid", f"{where}: an out-of-fold row is malformed or carries patient_id.")
    return rows


def _report_auroc(report: Mapping[str, Any]) -> tuple[float | None, list[str]]:
    """The positive-class (index 1) AUROC a unit recorded for its outer fold, plus class names."""
    outer = report.get("metrics", {}).get("outer_val", {}) if isinstance(report.get("metrics"), Mapping) else {}
    if not isinstance(outer, Mapping):
        return None, []
    names = list(outer.get("class_names", [])) if isinstance(outer.get("class_names"), list) else []
    per_class = outer.get("per_class")
    auc = None
    if isinstance(per_class, list) and len(per_class) > 1 and isinstance(per_class[1], Mapping):
        auc = _finite(per_class[1].get("auroc"))
    return auc, [str(n) for n in names]


def _load_context_run(name: str, path: Path) -> SimpleNamespace:
    """Units (recomputed metrics), pins and problems of one ``run_context_cv.py`` variant/lr directory."""
    data = SimpleNamespace(
        name=name, path=path, units={}, reports={}, resources={},
        slide_counts={}, slide_ids={}, config=None, summary=None, images=set(), problems=[],
        architecture=None, mixer=None, encoder_id=None, n_slides=None, honesty=None,
    )
    config = _read_json(path / "run_config.json")
    if config is None:
        data.problems.append(f"{name}: run_config.json is missing or unreadable")
        return data
    data.config = config
    summary = _read_json(path / "summary.json")
    if summary is None:
        data.problems.append(f"{name}: summary.json is missing or unreadable")
    else:
        data.summary = summary
    for repeat, fold in sorted(EXPECTED_UNITS):
        unit_dir = path / f"r{repeat}f{fold}"
        oof_path, report_path = unit_dir / "oof.json", unit_dir / "report.json"
        if not oof_path.is_file() or not report_path.is_file():
            data.problems.append(f"{name}: unit r{repeat}f{fold} is missing oof.json or report.json")
            continue
        try:
            rows = _check_oof_rows(json.loads(oof_path.read_text(encoding="utf-8")), f"{name} r{repeat}f{fold}")
        except (OSError, ValueError):
            raise _fail(EXIT_INTEGRITY, "oof_unreadable", f"{name}: unit r{repeat}f{fold} oof.json is not readable.") from None
        report = _read_json(report_path)
        if report is None:
            raise _fail(EXIT_INTEGRITY, "unit_report_missing", f"{name}: unit r{repeat}f{fold} report.json is not readable.")
        unit = report.get("unit") if isinstance(report.get("unit"), Mapping) else {}
        if (unit.get("repeat"), unit.get("fold")) != (repeat, fold):
            raise _fail(EXIT_INTEGRITY, "unit_mismatch", f"{name}: unit r{repeat}f{fold} report names another unit.")
        recorded_auc, names = _report_auroc(report)
        if len(names) != 2:
            raise _fail(EXIT_INTEGRITY, "unit_report_missing", f"{name}: unit r{repeat}f{fold} has no two class names.")
        try:
            metrics = cv_analysis.unit_metrics(rows, names)
        except ValueError:
            raise _fail(EXIT_INTEGRITY, "oof_invalid", f"{name}: unit r{repeat}f{fold} rows fail the OOF checks.") from None
        auc = metrics["roc_auc"]
        if (auc is None) != (recorded_auc is None) or (
            auc is not None and recorded_auc is not None and abs(auc - recorded_auc) >= CROSSCHECK_TOLERANCE
        ):
            raise _fail(
                EXIT_INTEGRITY, "auroc_crosscheck_mismatch",
                f"{name}: the AUROC of unit r{repeat}f{fold} recomputed from the OOF rows differs from its report.json.",
            )
        data.units[(repeat, fold)] = metrics
        data.slide_counts[(repeat, fold)] = len(rows)
        data.slide_ids[(repeat, fold)] = frozenset(str(r["slide_id"]) for r in rows)
        data.reports[(repeat, fold)] = {
            "best_epoch": _finite(report.get("best_epoch")),
            "unit_seconds": _finite(report.get("unit_seconds")),
            "class_names": names,
            "model_id": rows[0].get("unit_model_id") if isinstance(rows[0].get("unit_model_id"), str) else None,
        }
        resource = _read_json(unit_dir / "resource.json") or {}
        data.resources[(repeat, fold)] = {
            "epoch_seconds": _finite(resource.get("epoch_seconds")),
            "unit_seconds": _finite(resource.get("unit_seconds")),
            "gpu_name": resource.get("gpu_name") if isinstance(resource.get("gpu_name"), str) else None,
            "peak_allocated_mib": _finite(resource.get("peak_allocated_mib")),
        }
    for env_path in sorted(path.glob("environment.*.json")):
        env = _read_json(env_path) or {}
        if isinstance(env.get("kaggle_image"), str):
            data.images.add(env["kaggle_image"])
    data.architecture = config.get("architecture")
    model = config.get("model") if isinstance(config.get("model"), Mapping) else {}
    data.mixer = model.get("mixer")
    data.encoder_id = config.get("encoder_id")
    if isinstance(summary, dict):
        data.n_slides = summary.get("n_slides")
        data.honesty = summary.get("honesty")
    return data


def _check_context_integrity(data: SimpleNamespace) -> None:
    """Exit-3 checks on one included context run (signed protocol, no deviations, clean test lock)."""
    name, config, summary = data.name, data.config, data.summary
    assert config is not None and summary is not None
    if config.get("schema") != "context-cv-run/1.0":
        raise _fail(EXIT_INTEGRITY, "config_schema", f"{name}: run_config.json is not a context-cv-run/1.0.")
    if config.get("protocol_status") != "signed":
        raise _fail(EXIT_INTEGRITY, "protocol_unsigned", f"{name}: protocol_status is not signed.")
    if config.get("deviations") not in ([], None):
        raise _fail(EXIT_INTEGRITY, "protocol_deviation", f"{name}: deviations is not empty.")
    if summary.get("test_access_count", 0) != 0:
        raise _fail(EXIT_INTEGRITY, "test_accessed", f"{name}: test_access_count is not 0.")
    mean_block = ((summary.get("metrics") or {}).get("roc_auc") or {}) if isinstance(summary.get("metrics"), Mapping) else {}
    recorded_mean = _finite(mean_block.get("mean"))
    values = [m["roc_auc"] for m in data.units.values() if m["roc_auc"] is not None]
    if recorded_mean is None or not values or abs(float(np.mean(values)) - recorded_mean) >= CROSSCHECK_TOLERANCE:
        raise _fail(EXIT_INTEGRITY, "summary_mismatch", f"{name}: the summary ROC-AUC mean differs from the OOF recompute.")


# --------------------------------------------------------------------------- loading V4
def _resolve_v4_base(v4_run: Path) -> Path:
    nested = v4_run / "variants" / "V4"
    if (nested / "cv" / "oof_predictions.jsonl").is_file():
        return nested
    return v4_run


def _load_v4(v4_run: Path | None) -> SimpleNamespace:
    """V4 units from a Phase 9 ablation run (``variants/V4/cv/oof_predictions.jsonl`` + per-unit reports)."""
    data = SimpleNamespace(name="V4", units={}, reports={}, slide_counts={}, slide_ids={},
                           problems=[], class_names=[])
    if v4_run is None:
        data.problems.append("V4: no --v4-run given")
        return data
    base = _resolve_v4_base(v4_run)
    oof_path = base / "cv" / "oof_predictions.jsonl"
    if not oof_path.is_file():
        data.problems.append("V4: cv/oof_predictions.jsonl is missing")
        return data
    try:
        rows = read_jsonl(oof_path)
    except (OSError, ValueError):
        raise _fail(EXIT_INTEGRITY, "oof_unreadable", "V4: cv/oof_predictions.jsonl is not readable.") from None
    grouped: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for row in rows:
        if not isinstance(row, dict) or "patient_id" in row or cv_analysis.OOF_KEYS - set(row):
            raise _fail(EXIT_INTEGRITY, "oof_invalid", "V4: an out-of-fold row is malformed or carries patient_id.")
        grouped.setdefault((int(row["repeat"]), int(row["fold"])), []).append(row)
    if set(grouped) != set(EXPECTED_UNITS):
        raise _fail(
            EXIT_INTEGRITY, "v4_units_mismatch",
            f"V4 holds {len(set(grouped) & set(EXPECTED_UNITS))} of {len(EXPECTED_UNITS)} expected units.",
        )
    names: list[str] | None = None
    for key in sorted(grouped):
        repeat, fold = key
        report = _read_json(base / "cv" / f"fold_{fold}_rep_{repeat}" / "report.json")
        if report is None:
            raise _fail(EXIT_INTEGRITY, "unit_report_missing", f"V4: unit repeat {repeat} fold {fold} has no readable report.json.")
        recorded_auc, unit_names = _report_auroc(report)
        if len(unit_names) != 2:
            # Fall back to the sorted OOF labels, checked below (schema assumption, documented in the report).
            unit_names = sorted({str(r["true_label"]) for r in grouped[key]})
            if len(unit_names) != 2:
                raise _fail(EXIT_INTEGRITY, "unit_report_missing", f"V4: unit repeat {repeat} fold {fold} names no two classes.")
        if names is None:
            names = unit_names
        elif unit_names != names:
            raise _fail(EXIT_INTEGRITY, "v4_classes_mismatch", "V4: unit reports name different classes.")
        try:
            metrics = cv_analysis.unit_metrics(grouped[key], names)
        except ValueError:
            raise _fail(EXIT_INTEGRITY, "oof_invalid", f"V4: unit repeat {repeat} fold {fold} rows fail the OOF checks.") from None
        auc = metrics["roc_auc"]
        if recorded_auc is not None and (auc is None or abs(auc - recorded_auc) >= CROSSCHECK_TOLERANCE):
            raise _fail(
                EXIT_INTEGRITY, "auroc_crosscheck_mismatch",
                f"V4: the AUROC of unit repeat {repeat} fold {fold} recomputed from the OOF rows differs from its report.json.",
            )
        data.units[key] = metrics
        data.slide_counts[key] = len(grouped[key])
        data.slide_ids[key] = frozenset(str(r["slide_id"]) for r in grouped[key])
        data.reports[key] = {
            "best_epoch": _finite(report.get("best_epoch")),
            "unit_seconds": _finite(report.get("unit_seconds")),
            "class_names": names,
        }
    data.class_names = names or []
    return data


# --------------------------------------------------------------------------- references and cross-run pins
def _load_reference(path: Path, kind: str) -> tuple[dict[str, Any], str]:
    if not path.is_file():
        raise _fail(EXIT_CONFIG, "reference_missing", f"The {kind} reference file is missing: {path}.")
    if kind == "protocol":
        import yaml

        try:
            data = yaml.safe_load(path.read_bytes())
        except (OSError, yaml.YAMLError):
            raise _fail(EXIT_CONFIG, "reference_unreadable", "The protocol reference file is not readable.") from None
        if not isinstance(data, dict):
            raise _fail(EXIT_CONFIG, "reference_unreadable", "The protocol reference file is not readable.")
        return data, _sha256(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise _fail(EXIT_CONFIG, "reference_unreadable", f"The {kind} reference file is not readable.") from None
    if not isinstance(data, dict):
        raise _fail(EXIT_CONFIG, "reference_unreadable", f"The {kind} reference file is not readable.")
    return data, _sha256(path)


def _check_references(
    runs: Mapping[str, SimpleNamespace], protocol_path: Path, binding_path: Path
) -> dict[str, Any]:
    """Every included run against the frozen protocol and run binding (exit 3 on any pin mismatch)."""
    protocol, protocol_sha = _load_reference(protocol_path, "protocol")
    binding, binding_sha = _load_reference(binding_path, "binding")
    if protocol.get("schema") != "phase19-context-protocol/1":
        raise _fail(EXIT_INTEGRITY, "protocol_schema", "The protocol reference is not a phase19-context-protocol/1.")
    if protocol.get("status") != "frozen":
        raise _fail(EXIT_INTEGRITY, "protocol_pending", "The protocol reference is not frozen.")
    if binding.get("schema") != "phase19-lr-binding/1" or binding.get("status") != "frozen":
        raise _fail(EXIT_INTEGRITY, "binding_schema", "The run-binding reference is not frozen.")
    expected = {
        "protocol_sha256": protocol_sha,
        "run_binding_sha256": binding_sha,
        "split_sha256": ((protocol.get("split") or {}).get("cv_split_sha256")),
        "cache_manifest_sha256": ((protocol.get("feature_cache") or {}).get("manifest_sha256")),
        "kaggle_image": ((protocol.get("environment") or {}).get("kaggle_image")),
        "learning_rate": binding.get("selected_learning_rate"),
    }
    if binding.get("split_sha256") != expected["split_sha256"]:
        raise _fail(EXIT_INTEGRITY, "binding_split_mismatch", "The binding and protocol reference name different splits.")
    if binding.get("cache_manifest_sha256") != expected["cache_manifest_sha256"]:
        raise _fail(EXIT_INTEGRITY, "binding_cache_mismatch", "The binding and protocol reference name different caches.")
    if binding.get("protocol_sha256") != expected["protocol_sha256"]:
        raise _fail(EXIT_INTEGRITY, "binding_protocol_mismatch", "The binding was made under another protocol.")
    for name, data in runs.items():
        config = data.config or {}
        for key in ("protocol_sha256", "run_binding_sha256", "split_sha256", "cache_manifest_sha256"):
            if config.get(key) != expected[key]:
                raise _fail(EXIT_INTEGRITY, "pin_mismatch", f"{name}: {key} differs from the frozen reference.")
        if _finite(config.get("learning_rate")) != _finite(expected["learning_rate"]):
            raise _fail(EXIT_INTEGRITY, "pin_mismatch", f"{name}: learning_rate differs from the frozen binding.")
        if not data.images or len(data.images) != 1 or next(iter(data.images)) != expected["kaggle_image"]:
            raise _fail(EXIT_INTEGRITY, "pin_mismatch", f"{name}: Kaggle image digest differs from the frozen reference.")
        if config.get("training_defaults_sha256") != protocol.get("training_defaults_sha256"):
            raise _fail(EXIT_INTEGRITY, "pin_mismatch", f"{name}: training_defaults_sha256 differs from the frozen reference.")
    return {
        "protocol_path": str(protocol_path),
        "binding_path": str(binding_path),
        "protocol_sha256": protocol_sha,
        "run_binding_sha256": binding_sha,
        "split_sha256": expected["split_sha256"],
        "cache_manifest_sha256": expected["cache_manifest_sha256"],
        "kaggle_image": expected["kaggle_image"],
        "learning_rate": _finite(expected["learning_rate"]),
    }


def _check_cross_run_identity(runs: Mapping[str, SimpleNamespace]) -> None:
    """The shared pins are identical across every included run (exit 3 otherwise)."""
    keys = ("protocol_sha256", "run_binding_sha256", "split_sha256", "cache_manifest_sha256")
    for key in keys:
        values = {(d.config or {}).get(key) for d in runs.values()}
        if len(values) != 1:
            raise _fail(EXIT_INTEGRITY, "pin_mismatch", f"The included runs disagree on {key}.")
    lrs = {_finite((d.config or {}).get("learning_rate")) for d in runs.values()}
    if len(lrs) != 1:
        raise _fail(EXIT_INTEGRITY, "pin_mismatch", "The included runs disagree on learning_rate.")
    images = {img for d in runs.values() for img in d.images}
    if len(images) != 1:
        raise _fail(EXIT_INTEGRITY, "pin_mismatch", "The included runs disagree on the Kaggle image digest.")
    slides = {d.n_slides for d in runs.values()}
    if len(slides) != 1:
        raise _fail(EXIT_INTEGRITY, "pin_mismatch", "The included runs disagree on n_slides.")


# --------------------------------------------------------------------------- comparisons and selection
def _paired(
    a: Mapping[tuple[int, int], Mapping[str, Any]], b: Mapping[tuple[int, int], Mapping[str, Any]], metric: str
) -> tuple[list[tuple[int, int]], list[float]]:
    keys = sorted(k for k in set(a) & set(b) if a[k].get(metric) is not None and b[k].get(metric) is not None)
    return keys, [float(a[k][metric]) - float(b[k][metric]) for k in keys]


def _compare(
    cid: str, a: str, b: str, units: Mapping[str, Mapping], ratio: float
) -> dict[str, Any]:
    """The statistics of "a minus b" over the paired units (Holm and wording added once the family is known)."""
    keys, diffs = _paired(units[a], units[b], PRIMARY_METRIC)
    test = stats.corrected_repeated_cv_ttest(diffs, ratio)  # R-36: delegation only
    ci = stats.corrected_cv_mean_ci(diffs, ratio)
    d_z, d_z_reason = stats.dz_effect_size(diffs)
    wtl = stats.win_tie_loss(diffs, tie_tolerance=TIE_TOLERANCE)
    return {
        "id": cid, "family": "confirmatory", "a": a, "b": b, "metric": PRIMARY_METRIC, "J": len(keys),
        "mean_delta": test.mean,
        "sd_delta": None if test.variance is None else math.sqrt(test.variance),
        "ci95": None if ci.ci_low is None else [ci.ci_low, ci.ci_high],
        "t": test.statistic, "df": test.df, "p_raw": test.p_value, "p_holm": None,
        "d_z": d_z, "wins": wtl["win"], "ties": wtl["tie"], "losses": wtl["loss"],
        "reason": test.reason or ci.reason or d_z_reason,
        "conclusion_code": None, "wording": None, "confirmatory": False,
    }


def _holm_fixed_family(raw: Mapping[str, float | None], family_size: int) -> dict[str, float | None]:
    """Holm-adjust with a fixed family size: an undefined p counts as 1.0 for the adjustment (never rejects).

    ``stats.holm_adjust`` drops ``None`` entries from the family size; for the adjustment only, an undefined p
    counts as 1.0 so it keeps the pre-registered family size without ever rejecting. The stored value of an
    undefined entry stays ``None``.
    """
    filled = {key: (1.0 if p is None else p) for key, p in raw.items()}
    if len(filled) != family_size:
        raise ValueError(f"Holm family has {len(filled)} p-values, expected {family_size}.")
    adjusted = stats.holm_adjust(filled)
    return {key: (None if raw[key] is None else adjusted[key]) for key in raw}


def _word_comparison(comp: dict[str, Any]) -> None:
    text = wording.comparison_wording(
        a=comp["a"], b=comp["b"], metric=METRIC_TITLE, delta=comp["mean_delta"], ci95=comp["ci95"],
        p_adj=comp["p_holm"], alpha=ALPHA, family="confirmatory",
    )
    comp["conclusion_code"] = text["code"]
    comp["wording"] = text["text"]
    comp["confirmatory"] = text["code"] in (wording.CODE_BETTER, wording.CODE_WORSE)
    lowered = comp["wording"].lower()
    if any(phrase in lowered for phrase in wording.BANNED_PHRASES):
        raise ValueError(f"the wording of {comp['id']} contains a banned phrase")


def _build_comparisons(
    units: Mapping[str, Mapping], ratio: float, wanted: Sequence[tuple[str, str, str]]
) -> tuple[list[dict[str, Any]], list[str]]:
    comparisons = [_compare(cid, a, b, units, ratio) for cid, a, b in wanted]
    # Holm over the computed family: the four pre-registered ids in a complete
    # run, the computed subset in a partial run (recorded in "holm_family").
    holm = _holm_fixed_family({c["id"]: c["p_raw"] for c in comparisons}, len(comparisons))
    for comp in comparisons:
        comp["p_holm"] = holm[comp["id"]]
        _word_comparison(comp)
    return comparisons, [cid for cid, _, _ in wanted]


def _mean_auc(units: Mapping[str, Mapping], name: str) -> float | None:
    values = [float(u[PRIMARY_METRIC]) for u in units[name].values() if u.get(PRIMARY_METRIC) is not None]
    return float(np.mean(values)) if values else None


def _select_candidate(
    comparisons: Sequence[Mapping[str, Any]],
    units: Mapping[str, Mapping],
    inference_cost: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """The ADR-75 candidate rule with a full trace; partial families select "undetermined"."""
    by_id = {c["id"]: c for c in comparisons}
    trace: dict[str, Any] = {"rule": (
        "A mixer wins vs P1-cls only when its paired difference is positive and both confirmatory "
        "conditions hold (Holm-adjusted p < 0.05 and the corrected 95 % CI wholly above zero). "
        f"If both mixers win, the higher mean unit ROC-AUC is chosen; a gap below {AUC_TIE_GAP} "
        "chooses the cheaper inference model. If neither wins, P1 is selected only when it wins "
        "vs V4 under the same rule; otherwise V4 is retained."
    )}
    need = [cid for cid, _, _ in COMPARISON_PLAN]
    missing = [cid for cid in need if cid not in by_id]
    if missing:
        return {
            **trace, "selected": "undetermined",
            "reason": f"partial family: {', '.join(missing)} not computed; selection needs all four comparisons",
            "missing": missing,
        }
    t1 = by_id["T1_vs_P1-cls"]
    m1 = by_id["M1_vs_P1-cls"]
    t1_win = bool(t1["confirmatory"] and (t1["mean_delta"] or 0.0) > 0.0)
    m1_win = bool(m1["confirmatory"] and (m1["mean_delta"] or 0.0) > 0.0)
    trace["mixers"] = {
        "T1": {"comparison": "T1_vs_P1-cls", "mean_delta": t1["mean_delta"], "ci95": t1["ci95"],
               "p_holm": t1["p_holm"], "win": t1_win, "wording": t1["wording"]},
        "M1": {"comparison": "M1_vs_P1-cls", "mean_delta": m1["mean_delta"], "ci95": m1["ci95"],
               "p_holm": m1["p_holm"], "win": m1_win, "wording": m1["wording"]},
    }
    if t1_win and m1_win:
        mean_t1, mean_m1 = _mean_auc(units, "T1"), _mean_auc(units, "M1")
        gap = None if mean_t1 is None or mean_m1 is None else abs(mean_t1 - mean_m1)
        trace["both_win"] = {"mean_auc": {"T1": mean_t1, "M1": mean_m1}, "gap": gap, "tie_gap": AUC_TIE_GAP}
        if gap is None:
            return {**trace, "selected": "undetermined", "reason": "both mixers win but a mean AUC is undefined"}
        higher = "T1" if (mean_t1 or 0.0) >= (mean_m1 or 0.0) else "M1"
        if gap >= AUC_TIE_GAP:
            trace["both_win"]["tie_break"] = f"gap {gap:.4f} >= {AUC_TIE_GAP}: higher mean AUC wins"
            return {**trace, "selected": higher, "reason": f"both mixers win; {higher} has the higher mean unit ROC-AUC"}
        costs = {m: _finite((inference_cost or {}).get(m)) for m in ("T1", "M1")}
        trace["both_win"]["inference_cost"] = costs
        if costs["T1"] is None or costs["M1"] is None:
            return {**trace, "selected": "undetermined",
                    "reason": "both mixers win within the tie gap; tie-break needs inference cost"}
        cheaper = "T1" if costs["T1"] <= costs["M1"] else "M1"
        trace["both_win"]["tie_break"] = f"gap {gap:.4f} < {AUC_TIE_GAP}: cheaper inference model wins"
        return {**trace, "selected": cheaper, "reason": f"both mixers win within the tie gap; {cheaper} is cheaper per slide"}
    if t1_win or m1_win:
        winner = "T1" if t1_win else "M1"
        return {**trace, "selected": winner, "reason": f"only {winner} wins vs P1-cls under the confirmatory rule"}
    p1 = by_id["P1_vs_V4"]
    p1_win = bool(p1["confirmatory"] and (p1["mean_delta"] or 0.0) > 0.0)
    trace["fallback"] = {"comparison": "P1_vs_V4", "mean_delta": p1["mean_delta"], "ci95": p1["ci95"],
                         "p_holm": p1["p_holm"], "p1_wins": p1_win, "wording": p1["wording"]}
    if p1_win:
        return {**trace, "selected": "P1", "reason": "no mixer wins; P1 wins vs V4 under the confirmatory rule"}
    return {**trace, "selected": "V4", "reason": "no mixer wins and P1 does not win vs V4; V4 is retained"}


# --------------------------------------------------------------------------- model table
def _metric_row(unit_values: Sequence[float | None], ratio: float) -> dict[str, Any]:
    values = [float(v) for v in unit_values if v is not None]
    ci = stats.corrected_cv_mean_ci(values, ratio)
    sd = float(np.std(np.asarray(values, dtype=np.float64), ddof=1)) if len(values) >= 2 else None
    return {"mean": ci.mean, "sd": sd, "ci95_corrected": None if ci.ci_low is None else [ci.ci_low, ci.ci_high],
            "n_units": len(values), "reason": ci.reason}


def _parameter_count(data: SimpleNamespace) -> int | None:
    """Parameters of the model's first unit contract (``None`` when it cannot be built; never invented)."""
    units = sorted(data.units)
    if not units:
        return None
    repeat, fold = units[0]
    model_id = (data.reports.get((repeat, fold)) or {}).get("model_id") or ""
    if not model_id:
        return None
    contract_path = data.path / f"r{repeat}f{fold}" / "checkpoint" / model_id / "checkpoint.json"
    if not contract_path.is_file():
        return None
    contract = _read_json(contract_path)
    if contract is None:
        return None
    try:
        from wsi_ai.models.factory import (
            build_model,  # lazy: torch only for this one number
        )

        model = build_model(str(contract["architecture"]), contract["model_config"])
        return int(sum(p.numel() for p in model.parameters()))
    except Exception:  # noqa: BLE001 - a number that cannot be built is reported as absent, never invented
        return None


def _checkpoint_flags(data: SimpleNamespace) -> tuple[bool | None, list[str]]:
    """``(supports_exact_contribution, licences)`` of the first unit contract, else ``(None, [])``."""
    units = sorted(data.units)
    if not units:
        return None, []
    repeat, fold = units[0]
    model_id = (data.reports.get((repeat, fold)) or {}).get("model_id") or ""
    if not model_id:
        return None, []
    contract_path = data.path / f"r{repeat}f{fold}" / "checkpoint" / model_id / "checkpoint.json"
    if not contract_path.is_file():
        return None, []
    contract = _read_json(contract_path)
    if contract is None:
        return None, []
    flag = contract.get("supports_exact_contribution")
    licences: list[str] = []
    encoders = contract.get("encoders")
    if isinstance(encoders, list):
        for entry in encoders:
            if isinstance(entry, Mapping) and isinstance(entry.get("license"), str):
                licences.append(entry["license"])
    return (None if not isinstance(flag, bool) else flag), licences


def _build_model_row(
    data: SimpleNamespace, ratio: float, inference_cost: Mapping[str, Any] | None, supplementary: bool
) -> dict[str, Any]:
    keys = sorted(data.units)
    by_metric = {m: [data.units[k].get(m) for k in keys] for m in ("roc_auc", "balanced_accuracy", "accuracy", "macro_f1", "brier")}
    resources = [data.resources.get(k, {}) for k in keys]
    reports = [data.reports.get(k, {}) for k in keys]
    exact, licences = _checkpoint_flags(data)
    cost = _finite((inference_cost or {}).get(data.name))
    unit_seconds = [r["unit_seconds"] for r in resources if r["unit_seconds"] is not None]
    if not unit_seconds:
        unit_seconds = [r["unit_seconds"] for r in reports if r["unit_seconds"] is not None]
    return {
        "model": data.name,
        "supplementary": supplementary,
        "architecture": data.architecture,
        "mixer": data.mixer,
        "encoder_id": data.encoder_id,
        "licences": licences,
        "supports_exact_contribution": exact,
        "n_units": len(keys),
        "roc_auc": _metric_row(by_metric["roc_auc"], ratio),
        "balanced_accuracy": _metric_row(by_metric["balanced_accuracy"], ratio),
        "accuracy": _metric_row(by_metric["accuracy"], ratio),
        "macro_f1": _metric_row(by_metric["macro_f1"], ratio),
        "brier": _metric_row(by_metric["brier"], ratio),
        "params": _parameter_count(data),
        "vram_peak_mib_median": _median([r["peak_allocated_mib"] for r in resources if r["peak_allocated_mib"] is not None]),
        "epoch_seconds_median": _median([r["epoch_seconds"] for r in resources if r["epoch_seconds"] is not None]),
        "unit_seconds_median": _median(unit_seconds),
        "best_epoch_median": _median([r["best_epoch"] for r in reports if r["best_epoch"] is not None]),
        "inference_seconds_per_slide": cost,
        "honesty": data.honesty,
        "n_slides": data.n_slides,
    }


def _compute_ratio(loaded: Mapping[str, SimpleNamespace]) -> float:
    """The unanimous test/train ratio recorded in the summaries (exit 3 when the runs disagree)."""
    ratios = set()
    for data in loaded.values():
        summary = data.summary or {}
        metrics = summary.get("metrics") if isinstance(summary.get("metrics"), Mapping) else {}
        block = metrics.get("roc_auc") if isinstance(metrics, Mapping) else {}
        ratio = _finite(block.get("ratio")) if isinstance(block, Mapping) else None
        if ratio is None:
            raise _fail(EXIT_INTEGRITY, "ratio_missing", f"{data.name}: summary.json records no ROC-AUC ratio.")
        ratios.add(ratio)
    if len(ratios) != 1:
        raise _fail(EXIT_INTEGRITY, "ratio_mismatch", "The included runs disagree on the CV test/train ratio.")
    return next(iter(ratios))


def _v4_pairing_note(
    v4: SimpleNamespace, loaded: Mapping[str, SimpleNamespace]
) -> dict[str, Any]:
    """What was checked to pair V4 with the context units (counts and one boolean; no slide ids are stored)."""
    note: dict[str, Any] = {
        "v4_included": bool(v4.units),
        "checked": [
            "V4 holds the same 15 (repeat, fold) units as the frozen split",
            "every paired unit holds the same number of OOF rows in V4 and in each context run",
            "whether the per-unit slide-id sets are identical (informational only, not required)",
        ],
        "v4_unit_keys_match": set(v4.units) == set(EXPECTED_UNITS),
        "per_unit_counts_match": None,
        "slide_id_sets_identical": None,
    }
    if not loaded or not v4.units:
        return note
    counts_match = all(
        all(v4.slide_counts.get(k) == d.slide_counts.get(k) for k in EXPECTED_UNITS) for d in loaded.values()
    )
    note["per_unit_counts_match"] = bool(counts_match)
    if not counts_match:
        raise _fail(EXIT_INTEGRITY, "v4_counts_mismatch", "A V4 unit holds another row count than the context units.")
    note["slide_id_sets_identical"] = bool(all(
        all(v4.slide_ids.get(k) == d.slide_ids.get(k) for k in EXPECTED_UNITS) for d in loaded.values()
    ))
    return note


def _v4_row(v4: SimpleNamespace, ratio: float, inference_cost: Mapping[str, Any] | None) -> dict[str, Any]:
    keys = sorted(v4.units)
    by_metric = {m: [v4.units[k].get(m) for k in keys] for m in ("roc_auc", "balanced_accuracy", "accuracy", "macro_f1", "brier")}
    reports = [v4.reports.get(k, {}) for k in keys]
    return {
        "model": "V4",
        "supplementary": False,
        "architecture": "dual_path_abmil",
        "mixer": None,
        "encoder_id": "convnextv2_tiny_in22k_imagenet+swin_tiny_in22k_imagenet",
        "licences": [],
        "supports_exact_contribution": True,
        "n_units": len(keys),
        "roc_auc": _metric_row(by_metric["roc_auc"], ratio),
        "balanced_accuracy": _metric_row(by_metric["balanced_accuracy"], ratio),
        "accuracy": _metric_row(by_metric["accuracy"], ratio),
        "macro_f1": _metric_row(by_metric["macro_f1"], ratio),
        "brier": _metric_row(by_metric["brier"], ratio),
        "params": 627875,
        "vram_peak_mib_median": None,
        "epoch_seconds_median": None,
        "unit_seconds_median": _median([r["unit_seconds"] for r in reports if r["unit_seconds"] is not None]),
        "best_epoch_median": _median([r["best_epoch"] for r in reports if r["best_epoch"] is not None]),
        "inference_seconds_per_slide": _finite((inference_cost or {}).get("V4")),
        "honesty": MODEL_SELECTION_LABEL,
        "n_slides": None,
    }


# --------------------------------------------------------------------------- the whole computation
def compute(
    primary_runs: Mapping[str, Path],
    v4_run: Path | None,
    supplementary_runs: Mapping[str, Path],
    protocol_path: Path,
    binding_path: Path,
    inference_cost: Mapping[str, Any] | None,
    *,
    allow_partial: bool,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], str]:
    """``(comparisons.json, models.json, selection.json, REPORT.md)``; refuses incomplete inputs unless allowed."""
    loaded: dict[str, SimpleNamespace] = {}
    for name, path in primary_runs.items():
        loaded[name] = _load_context_run(name, path)
    for name, path in supplementary_runs.items():
        loaded[name] = _load_context_run(name, path)
    v4 = _load_v4(v4_run)
    problems = [p for data in loaded.values() for p in data.problems] + list(v4.problems)
    if not allow_partial and problems:
        raise _fail(
            EXIT_CONFIG, "incomplete_run",
            "The inputs are incomplete (" + "; ".join(problems) + "); nothing was written.",
            problems=problems,
        )
    # Partial mode drops every incomplete input and continues with the rest.
    loaded = {name: data for name, data in loaded.items() if not data.problems}
    v4_included = not v4.problems
    if not loaded:
        raise _fail(EXIT_CONFIG, "no_usable_input", "No complete primary input remains; nothing was written.")
    refs = _check_references(loaded, protocol_path, binding_path)
    for data in loaded.values():
        _check_context_integrity(data)
    _check_cross_run_identity(loaded)

    ratio = _compute_ratio(loaded) if loaded else 0.25
    units: dict[str, Mapping] = {name: data.units for name, data in loaded.items()}
    pairing = _v4_pairing_note(v4, loaded)
    if v4_included:
        units["V4"] = v4.units

    wanted = [t for t in COMPARISON_PLAN if t[1] in units and t[2] in units]
    comparisons, family = _build_comparisons(units, ratio, wanted)
    selection = _select_candidate(comparisons, units, inference_cost)

    model_names = [m for m in PRIMARY if m in loaded]
    supp_names = [m for m in SUPPLEMENTARY_KNOWN if m in loaded] + [
        m for m in loaded if m not in PRIMARY and m not in SUPPLEMENTARY_KNOWN
    ]
    rows = [_build_model_row(loaded[m], ratio, inference_cost, False) for m in model_names]
    if v4_included:
        rows.append(_v4_row(v4, ratio, inference_cost))
    supp_rows = [_build_model_row(loaded[m], ratio, inference_cost, True) for m in supp_names]

    complete = not problems
    n_dev = {d.n_slides for d in loaded.values()}
    if len(n_dev) != 1:
        raise _fail(EXIT_INTEGRITY, "pin_mismatch", "The included runs disagree on n_slides.")
    comparisons_doc: dict[str, Any] = {
        "schema": COMPARISONS_SCHEMA,
        "protocol_sha256": refs["protocol_sha256"],
        "run_binding_sha256": refs["run_binding_sha256"],
        "cv_split_sha256": refs["split_sha256"],
        "cache_manifest_sha256": refs["cache_manifest_sha256"],
        "kaggle_image": refs["kaggle_image"],
        "learning_rate": refs["learning_rate"],
        "estimate_label": MODEL_SELECTION_LABEL,
        "test_access_count": 0,
        "alpha": ALPHA,
        "J": len(EXPECTED_UNITS),
        "n_ratio": ratio,
        "tie_tolerance": TIE_TOLERANCE,
        "auc_tie_gap": AUC_TIE_GAP,
        "family": [cid for cid, _, _ in COMPARISON_PLAN],
        "holm_family": family,
        "n_dev_slides": next(iter(n_dev)),
        "complete": complete,
        "problems": problems,
        "comparisons": comparisons,
        "v4_pairing": pairing,
    }
    models_doc = {
        "schema": MODELS_SCHEMA,
        "complete": complete,
        "banner": None if complete else PARTIAL_BANNER,
        "estimate_label": MODEL_SELECTION_LABEL,
        "rows": rows,
        "supplementary_rows": supp_rows,
    }
    selection_doc = {
        "schema": SELECTION_SCHEMA,
        "complete": complete,
        "inference_cost": {k: _finite(v) for k, v in (inference_cost or {}).items()},
        **selection,
    }
    half_width = None
    first = next((c for c in comparisons if c["id"] == "P1_vs_V4"), (comparisons or [None])[0])
    if first is not None and first.get("ci95") is not None:
        half_width = (first["ci95"][1] - first["ci95"][0]) / 2.0
    extras = {
        "detectable_delta_note": wording.detectable_delta_statement(
            int(next(iter(n_dev))), observed_ci_half_width=half_width
        ),
    }
    report = render_report(comparisons_doc, models_doc, selection_doc, extras)
    return comparisons_doc, models_doc, selection_doc, report


# --------------------------------------------------------------------------- REPORT.md
def render_report(
    comparisons: Mapping[str, Any],
    models: Mapping[str, Any],
    selection: Mapping[str, Any],
    extras: Mapping[str, Any],
) -> str:
    """REPORT.md, generated from the JSON documents only. The text holds aggregates only."""
    partial = comparisons.get("complete") is not True
    items = list(comparisons["comparisons"])
    rows = list(models["rows"])
    supp_rows = list(models.get("supplementary_rows") or [])
    lines: list[str] = []
    if partial:
        lines += [PARTIAL_BANNER, ""]
    lines += [
        "# Context-MIL comparison report (Phase 19/20, ADR-75)",
        "",
        f"Every score below is a {comparisons['estimate_label']}.",
        "",
        f"Pins: protocol {comparisons['protocol_sha256']}, binding {comparisons['run_binding_sha256']}, "
        f"split {comparisons['cv_split_sha256']}, cache {comparisons['cache_manifest_sha256']}.",
        f"Learning rate {comparisons['learning_rate']}, image {comparisons['kaggle_image']}.",
        f"Data: {comparisons['n_dev_slides']} development slides. Units: J = {comparisons['J']} (repeat x fold), "
        "paired on their (repeat, fold) key.",
        f"Held-out test accessed {comparisons['test_access_count']} times.",
        "",
    ]

    lines += ["## Model table", ""]
    header = ["Model", "Architecture", "ROC-AUC mean +/- SD", "Corrected 95 % CI",
              "Bal. acc.", "Macro-F1", "Brier", "Params", "VRAM peak (MiB)", "s/epoch",
              "s/slide (infer)", "Exact contrib."]
    body = []
    for r in rows:
        auc = r["roc_auc"]
        body.append([
            r["model"], str(r.get("architecture") or "n/a"),
            f"{_num(auc['mean'])} +/- {_num(auc['sd'])}", _interval(auc["ci95_corrected"]),
            _num(r["balanced_accuracy"]["mean"]), _num(r["macro_f1"]["mean"]), _num(r["brier"]["mean"]),
            "n/a" if r.get("params") is None else f"{r['params']:,}",
            _num(r.get("vram_peak_mib_median"), 1), _num(r.get("epoch_seconds_median"), 1),
            _num(r.get("inference_seconds_per_slide")),
            "n/a" if r.get("supports_exact_contribution") is None else str(r["supports_exact_contribution"]),
        ])
    lines += _table(header, body)
    lines += [
        f"CI method: corrected repeated-CV t interval with n_te/n_tr = {_num(comparisons['n_ratio'])}. "
        "Params are counted from the first unit checkpoint contract; VRAM and s/epoch are medians over units. "
        "A null entry means the number is not available, never zero.",
        "",
    ]

    if supp_rows:
        lines += ["## Supplementary rows (descriptive only, outside the Holm family)", ""]
        sbody = []
        for r in supp_rows:
            auc = r["roc_auc"]
            sbody.append([
                r["model"], str(r.get("architecture") or "n/a"),
                f"{_num(auc['mean'])} +/- {_num(auc['sd'])}", _interval(auc["ci95_corrected"]),
            ])
        lines += _table(["Model", "Architecture", "ROC-AUC mean +/- SD", "Corrected 95 % CI"], sbody)
        lines += ["No significance claim is made for these rows.", ""]

    lines += [
        "## Primary comparisons",
        "",
        f"Corrected repeated-CV t-test on the paired unit {METRIC_TITLE} differences, Holm-adjusted over "
        f"{', '.join(comparisons['holm_family']) if comparisons['holm_family'] else 'no computed comparison'} "
        f"at alpha = {comparisons['alpha']:g}.",
        "",
    ]
    table_rows = []
    for c in items:
        table_rows.append([
            c["id"], f"{c['a']} vs {c['b']}", f"{c['mean_delta']:+.3f}" if _finite(c["mean_delta"]) is not None else "undefined",
            _interval(c["ci95"]), f"{_num(c['t'])} (df {c['df']})" if c["df"] is not None else "undefined",
            _p(c["p_raw"]), _p(c["p_holm"]), _num(c["d_z"]), f"{c['wins']}/{c['ties']}/{c['losses']}",
            "yes" if c["confirmatory"] else "no", str(c["conclusion_code"]),
        ])
    lines += _table(["ID", "Comparison", "Mean delta", "Corrected 95 % CI", "t",
                     "p raw", "p Holm", "d_z", "W/T/L", "Confirmatory", "Code"], table_rows)
    for c in items:
        lines += [f"- {c['id']}: {c['wording']}"]
    lines += [""]
    pairing = comparisons.get("v4_pairing") or {}
    if pairing.get("v4_included"):
        lines += [
            "## V4 pairing",
            "",
            "Checked before any statistic: " + "; ".join(pairing.get("checked", [])) + ".",
            f"V4 unit keys match the frozen split: {pairing.get('v4_unit_keys_match')}. "
            f"Per-unit OOF row counts match: {pairing.get('per_unit_counts_match')}. "
            f"Per-unit slide-id sets identical: {pairing.get('slide_id_sets_identical')}.",
            "",
        ]

    lines += [
        "## Candidate selection",
        "",
        str(selection.get("rule")),
        "",
        f"Selected: {selection.get('selected')}. {selection.get('reason')}.",
        "",
    ]

    lines += ["## Detectable difference", "", str(extras.get("detectable_delta_note")), ""]
    lines += [
        "## Limitations",
        "",
        "- CV scores are model-selection estimates; only the once-evaluated test set gives a held-out estimate.",
        "- Attention weights are an association with the prediction, not an explanation of it.",
        "- The Phikon-v2 encoder was pre-trained on data that likely includes TCGA slides; "
        "the P1 vs V4 comparison carries that pre-training caveat.",
        "",
    ]
    text = "\n".join(lines)
    lowered = text.lower()
    for phrase in wording.BANNED_PHRASES:
        if phrase in lowered:
            raise ValueError(f"the report text contains a banned phrase: {phrase!r}")
    return text


# --------------------------------------------------------------------------- CLI
def _parse_name_dir(value: str, used: set[str]) -> tuple[str, Path]:
    if "=" not in value:
        raise _fail(EXIT_CONFIG, "config_invalid", f"Expected NAME=<dir>, got {value!r}.")
    name, _, raw = value.partition("=")
    name, raw = name.strip(), raw.strip()
    if not name or not raw:
        raise _fail(EXIT_CONFIG, "config_invalid", f"Expected NAME=<dir>, got {value!r}.")
    if name in used:
        raise _fail(EXIT_CONFIG, "config_invalid", f"Duplicate model name {name!r}.")
    path = Path(raw)
    if not path.is_absolute():
        raise _fail(EXIT_CONFIG, "config_invalid", f"The directory of {name!r} must be absolute.")
    used.add(name)
    return name, path


def _run(args: argparse.Namespace) -> int:
    used: set[str] = set()
    primary_runs: dict[str, Path] = {}
    for value in args.run or []:
        name, path = _parse_name_dir(value, used)
        if name not in PRIMARY:
            raise _fail(EXIT_CONFIG, "config_invalid", f"{name!r} is not a primary model {list(PRIMARY)}; use --supplementary.")
        primary_runs[name] = path
    supplementary_runs: dict[str, Path] = {}
    for value in args.supplementary or []:
        name, path = _parse_name_dir(value, used)
        if name in PRIMARY or name == "V4":
            raise _fail(EXIT_CONFIG, "config_invalid", f"{name!r} is not a supplementary name.")
        supplementary_runs[name] = path
    inference_cost: dict[str, Any] | None = None
    if args.inference_cost is not None:
        if not args.inference_cost.is_file():
            raise _fail(EXIT_CONFIG, "config_invalid", "The --inference-cost file is missing.")
        try:
            inference_cost = json.loads(args.inference_cost.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise _fail(EXIT_CONFIG, "config_invalid", "The --inference-cost file is not readable.") from None
        if not isinstance(inference_cost, dict):
            raise _fail(EXIT_CONFIG, "config_invalid", "The --inference-cost file must hold a JSON object.")
    out = args.out
    comparisons, models, selection, report = compute(
        primary_runs, args.v4_run, supplementary_runs,
        args.protocol, args.binding, inference_cost, allow_partial=bool(args.allow_partial),
    )
    written = [out / "comparisons.json", out / "models.json", out / "selection.json"]
    try:
        analyze_cv._write_json(written[0], comparisons)
        analyze_cv._write_json(written[1], models)
        analyze_cv._write_json(written[2], selection)
        analyze_cv._atomic_write_text(out / "REPORT.md", analyze_cv._checked_report(report))
        written.append(out / "REPORT.md")
    except PrivacyLeakError:  # pragma: no cover - _write_json maps its own findings; this is the backstop
        raise _fail(4, "identifier_in_output", "An output would carry an identifier or a path.") from None
    print(json.dumps({
        "complete": comparisons["complete"],
        "holm_family": comparisons["holm_family"],
        "files": sorted(p.relative_to(out).as_posix() for p in written),
        "conclusions": {c["id"]: c["conclusion_code"] for c in comparisons["comparisons"]},
        "selected": selection["selected"],
    }, indent=2))
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    repo = Path(__file__).resolve().parents[1]
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", action="append", default=[],
                    help="a primary input as NAME=<absolute dir>; NAME is one of P1, P1-cls, T1, M1 (repeatable)")
    ap.add_argument("--v4-run", type=Path, default=None, help="the Phase 9 ablation run directory (absolute path)")
    ap.add_argument("--supplementary", action="append", default=[],
                    help="a supplementary input as NAME=<absolute dir> (repeatable; descriptive only)")
    ap.add_argument("--protocol", type=Path, default=repo / "experiments" / "configs" / "phase19_context_protocol.draft.yaml",
                    help="the frozen Phase 19 protocol reference")
    ap.add_argument("--binding", type=Path, default=repo / "experiments" / "configs" / "phase19_run_binding.json",
                    help="the frozen P1-cls learning-rate binding reference")
    ap.add_argument("--inference-cost", type=Path, default=None,
                    help="optional JSON object {model: inference seconds per slide} for the both-win tie-break")
    ap.add_argument("--out", type=Path, required=True, help="output directory (absolute path)")
    ap.add_argument("--allow-partial", action="store_true",
                    help="compute only the comparisons whose both sides exist instead of exiting 2")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    for label, path in (("out", args.out), ("v4-run", args.v4_run), ("protocol", args.protocol),
                        ("binding", args.binding), ("inference-cost", args.inference_cost)):
        if path is not None and not path.is_absolute():
            print(json.dumps({"error": "config", "message": f"--{label} must be an absolute path.",
                              "exit_code": EXIT_CONFIG}), file=sys.stderr)
            return EXIT_CONFIG
    try:
        return _run(args)
    except CliError as exc:
        print(json.dumps(exc.stderr_payload()), file=sys.stderr)
        return exc.code
    except PrivacyLeakError as exc:  # pragma: no cover - defensive; writers scan first
        print(json.dumps({"error": "identifier_in_output", "message": str(exc)[:200],
                          "exit_code": EXIT_TEST_REFUSED}), file=sys.stderr)
        return EXIT_TEST_REFUSED
    except ValueError as exc:  # a wording or report guard fired: nothing was written
        print(json.dumps({"error": "report_guard", "message": str(exc)[:300],
                          "exit_code": EXIT_INTEGRITY}), file=sys.stderr)
        return EXIT_INTEGRITY


if __name__ == "__main__":
    sys.exit(main())