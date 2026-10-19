"""Table-5 comparisons, Table-5 numbers and REPORT.md of a completed ablation run (FUS-03; D-32..D-34, R-36).

::

    python experiments/stats_compare.py --run-dir <run id or run dir> [--render-report] [--allow-partial]

The CLI only aggregates and delegates (R-36): every statistic comes from ``wsi_ai.evaluation.stats`` (corrected repeated-CV
t and CI, Holm, ``d_z``, win/tie/loss, the labelled paper-style Welch column), the per-unit metrics from
``wsi_ai.evaluation.cv_analysis.unit_metrics`` and every comparison sentence from ``wsi_ai.evaluation.wording``. Nothing
is trained, no CUDA context is opened and no held-out slide is read.

Inputs (all inside the run directory): the byte copies ``config.yaml`` / ``eval_protocol.yaml``, the top-level
``run_manifest.json`` and, per variant, ``variants/<V>/cv/oof_predictions.jsonl`` + ``report.json`` of every unit and the
Phase 7 analysis files (``cv/summary.json``, ``calibration/temperature.json``) written by ``run_ablation.py --stage
analyze``. Per-unit AUROC is recomputed from the out-of-fold rows (positive class index 1) and cross-checked against the
unit's ``report.json`` (|difference| < 1e-9, else exit 3). Units are paired on their ``(repeat, fold)`` key.

Writes, atomically and through the registry privacy profile::

    stats/comparisons.json   (schema in COMPARISONS_SCHEMA)   stats/table5.json   [REPORT.md with --render-report]

``complete`` is true when every enabled variant holds every unit of the frozen split and its analysis files; a run that
is not complete exits 2 unless ``--allow-partial`` is given, which writes ``complete: false`` and a PARTIAL banner.

Exit codes (07 D-05): 0 ok, 2 usage / an incomplete run, 3 integrity (sha mismatch, an edited unit report, a protocol that
is not the one the run was made under), 4 an identifier found in an output.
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

import numpy as np
import yaml
from cv_common import EXIT_CONFIG, EXIT_INTEGRITY, EXIT_OK, CliError
from wsi_ai.evaluation import cv_analysis, stats, wording
from wsi_ai.evaluation.run_manifest import RunManifestError, load_run_manifest
from wsi_ai.privacy import PrivacyLeakError
from wsi_ai.runtime.paths import PathConfigError, relative_to_repo

import analyze_cv
import cv_common

COMPARISONS_SCHEMA = "ablation-comparisons/1.0"
TABLE5_SCHEMA = "ablation-table5/1.0"
RUN_KIND = "ablation"
VARIANT_IDS = ("V0", "V1", "V2", "V3", "V4", "V5", "V6")
SINGLE_BRANCH_VARIANTS = ("V1", "V2")  # H2 compares V3 with the better of these two (D-32)
PRIMARY_METRIC = "roc_auc"
METRIC_TITLE = "ROC-AUC"
CO_REPORTED = ("balanced_accuracy", "accuracy", "brier")
CROSSCHECK_TOLERANCE = 1e-9  # |recomputed unit AUROC - report.json| (D-32)
SYNTHETIC_BANNER = "SYNTHETIC FIXTURE — pipeline check only, not performance"
PARTIAL_BANNER = "PARTIAL — not every unit or analysis file of this run is present; nothing below is a complete result"
MODEL_SELECTION_LABEL = cv_analysis.MODEL_SELECTION_LABEL
TRAINED = "TRAINED-ON-REAL"
R24_CONFOUND_NOTE = (
    "Confound (R-24): V0 reads 256-native patches, V1-V5 read the 256→224 bicubic resize, so this comparison also "
    "contains the input-size change."
)
PAPER_REFERENCE = {
    "source": "PAPER §4 Table 5",
    "label": "CT, 4 classes — not comparable",
    "rows": [
        {"variant": "V1", "table5_row": "single CNN", "accuracy": 96.85, "f1": 96.40},
        {"variant": "V2", "table5_row": "single transformer", "accuracy": 97.42, "f1": 96.98},
        {"variant": "V3", "table5_row": "dual-path concatenation only", "accuracy": 97.88, "f1": 97.45},
        {"variant": "V4", "table5_row": "dual-path + channel attention", "accuracy": 98.67, "f1": 98.21},
    ],
}
#: Deviations from the paper (09-CONTEXT "Deviations", PAPER §8; R-24); the report prints them verbatim.
DEVIATIONS = (
    ("P1", "CT image classifier → WSI multiple-instance learning. Fusion is per patch, inside the ABMIL instance encoder, "
           "so chunked inference stays exact."),
    ("P2", "The learning-rate inconsistency is resolved by Phase 7 pilot G on V0 and shared by every variant (the plan "
           "had the pilot on V0 and V4, but V4 did not exist yet)."),
    ("P3", "Model selection uses site-preserved cross-validation; the held-out test set is evaluated once, in Phase 16."),
    ("P4", "Institution-grouped folds are primary; patient-grouped folds are the FUS-05 sensitivity analysis (R-10)."),
    ("P5", "No image augmentation; seeded 8192-instance subsampling plus class weights."),
    ("P6", "Attention and contributions instead of Grad-CAM (association, not localisation)."),
    ("R-24", "Symmetric alignment of both branches (the paper aligns only the CNN branch)."),
    ("R-24", "Global-average-pooled 768-d features instead of the flattened Swin map (37,632-d)."),
    ("R-24", "256→224 bicubic GPU resize for the new encoders; V0 stays at 256 native (a V0 versus V1-V5 confound, "
             "stated in the H3 wording)."),
    ("R-24", "One bag per optimiser step, and paired corrected statistics instead of the paper's Welch tests."),
)
#: Mandatory limitations (EVALUATION §8 honest-reporting item 5, 07-REVIEW WR-11), rendered with every report; ``{j}`` is J.
LIMITATIONS = (
    "TCGA-NSCLC is a research cohort, not a clinical screening population.",
    "Only FFPE diagnostic slides are used.",
    "The encoders are ImageNet-trained backbones, not pathology foundation models.",
    "There is no external test set.",
    "Site and scanner effects may remain in the features; the patient-grouped sensitivity analysis is descriptive only.",
    "Attention weights are an association with the prediction, not an explanation of it.",
    (
        "The trainer keeps the noisy best-epoch rule on purpose (a strict improvement test with patience 5; "
        "07-REVIEW WR-11): on the initial loss plateau tiny fluctuations pick the best epoch, so the stopping epoch of "
        "a unit is noisy."
    ),
    "The learning rate was chosen on V0 repeat 0 and shared by every variant; it was not re-tuned for V1-V5.",
    "The temperature comes from the CV fold models and is applied to a refit model as an approximation.",
    (
        "The {j} cross-validation units are not independent; the corrected repeated-CV t-test accounts for that only "
        "approximately."
    ),
    (
        "V1, V3, V4 and V5 use ConvNeXtV2 features (CC-BY-NC-4.0): the non-commercial restriction propagates to every "
        "checkpoint trained on them."
    ),
)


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
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(row) + " |" for row in rows]
    return out + [""]


# --------------------------------------------------------------------------- loading a run
def _enabled_variants(abl_cfg: Mapping[str, Any]) -> list[str]:
    variants = abl_cfg.get("variants")
    if not isinstance(variants, Mapping):
        raise _fail(EXIT_CONFIG, "config_invalid", "The run's config.yaml has no variants mapping.")
    return [
        v for v in VARIANT_IDS
        if isinstance(variants.get(v), Mapping) and variants[v].get("enabled", True) is not False
    ]


def _load_oof_rows(path: Path, variant: str) -> list[dict[str, Any]]:
    """The out-of-fold rows of one variant, checked for the D-19 keys and for the absence of ``patient_id`` (exit 3)."""
    try:
        rows = cv_common.read_jsonl(path)
    except (OSError, ValueError):
        raise _fail(EXIT_INTEGRITY, "oof_unreadable", f"{variant}: cv/oof_predictions.jsonl is not readable.") from None
    for row in rows:
        if not isinstance(row, dict) or "patient_id" in row or cv_analysis.OOF_KEYS - set(row):
            raise _fail(EXIT_INTEGRITY, "oof_invalid", f"{variant}: an out-of-fold row is malformed or carries patient_id.")
    return rows


def _group_units(rows: Sequence[dict[str, Any]]) -> dict[tuple[int, int], list[dict[str, Any]]]:
    grouped: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for row in rows:
        grouped.setdefault((int(row["repeat"]), int(row["fold"])), []).append(row)
    for key in grouped:  # row order inside a unit never matters (identical floats whatever the file order)
        grouped[key].sort(key=lambda r: str(r["slide_id"]))
    return grouped


def _report_auroc(report: Mapping[str, Any]) -> float | None:
    """The positive-class (index 1) AUROC a unit recorded for its outer validation fold."""
    outer = (report.get("metrics") or {}).get("outer_val") or {}
    per_class = outer.get("per_class")
    if isinstance(per_class, list) and len(per_class) > 1 and isinstance(per_class[1], Mapping):
        return _finite(per_class[1].get("auroc"))
    return None


def _load_variant(
    run_dir: Path, variant: str, class_names: list[str], split_sha: str, expected: set[tuple[int, int]]
) -> SimpleNamespace:
    """Units (recomputed metrics), report facts and the problems of one variant; a missing directory is an empty variant."""
    directory = run_dir / "variants" / variant
    data = SimpleNamespace(
        variant=variant, units={}, reports={}, manifest=None, problems=[], summary=None, temperature=None,
        directory=directory, n_patients=0,
    )
    if not directory.is_dir():
        data.problems.append(f"{variant}: variant directory is missing")
        return data
    try:
        manifest = load_run_manifest(directory)
    except RunManifestError:
        data.problems.append(f"{variant}: run_manifest.json is missing or unreadable")
        return data
    data.manifest = manifest
    recorded = ((manifest.get("inputs") or {}).get("cv_split") or {}).get("sha256")
    if recorded != split_sha:
        raise _fail(EXIT_INTEGRITY, "split_sha_mismatch", f"{variant}: the variant was trained on another frozen split.")
    units = manifest.get("units") if isinstance(manifest.get("units"), Mapping) else {}
    if units.get("failed"):
        data.problems.append(f"{variant}: {len(units['failed'])} failed unit(s)")
    if manifest.get("status") != "completed":
        data.problems.append(f"{variant}: manifest status {manifest.get('status')!r}")

    oof_path = directory / "cv" / "oof_predictions.jsonl"
    rows = _load_oof_rows(oof_path, variant) if oof_path.is_file() else []
    data.n_patients = len({str(r["patient_key"]) for r in rows if int(r["repeat"]) == 0})
    for key, unit_rows in sorted(_group_units(rows).items()):
        repeat, fold = key
        report = _read_json(directory / "cv" / f"fold_{fold}_rep_{repeat}" / "report.json")
        if report is None:
            raise _fail(
                EXIT_INTEGRITY, "unit_report_missing", f"{variant}: unit repeat {repeat} fold {fold} has no readable report.json."
            )
        metrics = cv_analysis.unit_metrics(unit_rows, class_names)  # delegation: binary_auroc on class index 1
        recorded_auc, auc = _report_auroc(report), metrics["roc_auc"]
        if (auc is None) != (recorded_auc is None) or (
            auc is not None and recorded_auc is not None and abs(auc - recorded_auc) >= CROSSCHECK_TOLERANCE
        ):
            raise _fail(
                EXIT_INTEGRITY, "auroc_crosscheck_mismatch",
                f"{variant}: the AUROC of unit repeat {repeat} fold {fold} recomputed from the out-of-fold rows differs "
                "from its report.json.",
            )
        data.units[key] = metrics
        data.reports[key] = {
            "best_epoch": _finite(report.get("best_epoch")), "unit_seconds": _finite(report.get("unit_seconds")),
        }
    if set(data.units) != expected:
        data.problems.append(f"{variant}: {len(set(data.units) & expected)} of {len(expected)} units present")
    data.summary = _read_json(directory / "cv" / "summary.json")
    data.temperature = _read_json(directory / "calibration" / "temperature.json")
    if data.summary is None or data.temperature is None:
        data.problems.append(f"{variant}: analysis files missing (run --stage analyze)")
    return data


# --------------------------------------------------------------------------- the comparisons
def _paired(a: Mapping[tuple[int, int], Mapping[str, Any]], b: Mapping[tuple[int, int], Mapping[str, Any]], metric: str):
    keys = sorted(k for k in set(a) & set(b) if a[k].get(metric) is not None and b[k].get(metric) is not None)
    return keys, [float(a[k][metric]) - float(b[k][metric]) for k in keys]


def _co_reported(a, b, ratio: float) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for metric in CO_REPORTED:
        _, diffs = _paired(a, b, metric)
        ci = stats.corrected_cv_mean_ci(diffs, ratio)
        out[metric] = {"mean_delta": ci.mean, "ci95": None if ci.ci_low is None else [ci.ci_low, ci.ci_high],
                       "J": ci.n, "reason": ci.reason}
    return out


def _compare(
    cid: str, family: str, a: str, b: str, units: Mapping[str, Mapping], ratio: float, tie_tolerance: float
) -> dict[str, Any]:
    """The statistics of "a minus b" over the paired units (wording and Holm are added once the family is known)."""
    keys, diffs = _paired(units[a], units[b], PRIMARY_METRIC)
    test = stats.corrected_repeated_cv_ttest(diffs, ratio)  # R-36: delegation only
    ci = stats.corrected_cv_mean_ci(diffs, ratio)
    d_z, d_z_reason = stats.dz_effect_size(diffs)
    wtl = stats.win_tie_loss(diffs, tie_tolerance=tie_tolerance)
    a_rep0 = [float(units[a][k][PRIMARY_METRIC]) for k in sorted(units[a]) if k[0] == 0 and units[a][k][PRIMARY_METRIC] is not None]
    b_rep0 = [float(units[b][k][PRIMARY_METRIC]) for k in sorted(units[b]) if k[0] == 0 and units[b][k][PRIMARY_METRIC] is not None]
    paper = stats.paper_style_comparison(a_rep0, b_rep0)
    return {
        "id": cid, "family": family, "a": a, "b": b, "metric": PRIMARY_METRIC, "J": len(keys),
        "mean_delta": test.mean,
        "sd_delta": None if test.variance is None else math.sqrt(test.variance),
        "ci95": None if ci.ci_low is None else [ci.ci_low, ci.ci_high],
        "t": test.statistic, "df": test.df, "p_raw": test.p_value, "p_holm": None,
        "d_z": d_z, "wins": wtl["win"], "ties": wtl["tie"], "losses": wtl["loss"],
        "reason": test.reason or ci.reason or d_z_reason,
        "conclusion_code": None, "wording": None,
        "co_reported": _co_reported(units[a], units[b], ratio),
        "paper_style": {
            "repeat": 0, "n_a": len(a_rep0), "n_b": len(b_rep0),
            "welch_t": paper["welch"]["statistic"], "welch_df": paper["welch"]["df"], "welch_p": paper["welch"]["p_value"],
            "welch_reason": paper["welch"]["reason"], "holm_p": None,
            "cohen_d": paper["cohens_d"]["value"], "cohen_d_reason": paper["cohens_d"]["reason"], "label": paper["label"],
        },
    }


def _choose_h2_comparator(units: Mapping[str, Mapping], rule: str) -> tuple[str, str]:
    """The better single-branch variant by mean unit AUROC; an exact tie falls back to V1 and says so (T-09-78)."""
    first, second = SINGLE_BRANCH_VARIANTS
    keys = sorted(set(units[first]) & set(units[second]))
    keys = [k for k in keys if units[first][k][PRIMARY_METRIC] is not None and units[second][k][PRIMARY_METRIC] is not None]
    if not keys:
        return first, f"{rule}; no paired units are available, so {first} is used as the pre-declared fallback"
    m1 = float(np.mean([units[first][k][PRIMARY_METRIC] for k in keys]))
    m2 = float(np.mean([units[second][k][PRIMARY_METRIC] for k in keys]))
    if m1 == m2:
        return first, f"{rule}; exact tie in the mean unit ROC-AUC, so {first} is used as the pre-declared tie fallback"
    return (first if m1 > m2 else second), f"{rule}; chosen by the higher mean unit ROC-AUC over {len(keys)} paired units"


def _protocol_plan(protocol: Mapping[str, Any]) -> dict[str, Any]:
    """The comparison plan read from the frozen protocol (never from the results)."""
    try:
        hyp = protocol["hypotheses"]
        plan = {
            "alpha": float(protocol["alpha"]),
            "family": list(protocol["multiplicity"]["family"]),
            "tie_tolerance": float((protocol.get("stats") or {}).get("tie_tolerance", 0.0)),
            "H1": (hyp["H1"]["a"], hyp["H1"]["b"]),
            "H2": (hyp["H2"]["a"], hyp["H2"]["b"], str(hyp["H2"].get("comparator_rule", ""))),
            "H3": (hyp["H3"]["a"], hyp["H3"]["b"]),
            "descriptive": [tuple(pair) for pair in hyp["descriptive"]],
            "baseline_variant": protocol["baseline_variant"],
            "deployed_variant": protocol["deployed_variant"],
            "shortcut": float(protocol["shortcut_review_trigger"]["cv_roc_auc_mean_gt"]),
        }
    except (KeyError, TypeError, ValueError):
        raise _fail(EXIT_INTEGRITY, "protocol_invalid", "The run's frozen protocol lacks a hypothesis or statistics key.") from None
    if plan["H2"][1] != "best_single_branch" or plan["family"] != ["H1", "H2", "H3"] or len(plan["descriptive"]) != 2:
        raise _fail(EXIT_INTEGRITY, "protocol_invalid", "The protocol's hypothesis plan is not the one this build implements.")
    return plan


def _holm_fixed_family(raw: Mapping[str, float | None]) -> dict[str, float | None]:
    """Holm-adjust a pre-registered family WITHOUT shrinking it when a p-value is undefined (WR-01).

    ``stats.holm_adjust`` drops ``None`` entries from the family size ``m``, so one undefined confirmatory p would
    correct the other two for ``m = 2`` instead of the registered 3 (anti-conservative). For the adjustment only, an
    undefined p counts as 1.0 (it can never reject and keeps ``m`` fixed); the returned value of an undefined entry
    stays ``None`` so its stored p and its wording remain "undefined".
    """
    filled = {key: (1.0 if p is None else p) for key, p in raw.items()}
    adjusted = stats.holm_adjust(filled)
    return {key: (None if raw[key] is None else adjusted[key]) for key in raw}


def _build_comparisons(units: Mapping[str, Mapping], plan: Mapping[str, Any], ratio: float) -> tuple[list[dict], dict[str, str]]:
    tol, alpha = plan["tie_tolerance"], plan["alpha"]
    h2_variant, h2_rule = _choose_h2_comparator(units, plan["H2"][2])
    comparisons = [
        _compare("H1", "confirmatory", *plan["H1"], units, ratio, tol),
        _compare("H2", "confirmatory", plan["H2"][0], h2_variant, units, ratio, tol),
        _compare("H3", "confirmatory", *plan["H3"], units, ratio, tol),
    ]
    for index, (a, b) in enumerate(plan["descriptive"], start=1):
        comparisons.append(_compare(f"X{index}", "descriptive", a, b, units, ratio, tol))

    confirmatory = [c for c in comparisons if c["family"] == "confirmatory"]
    holm = _holm_fixed_family({c["id"]: c["p_raw"] for c in confirmatory})
    holm_paper = _holm_fixed_family({c["id"]: c["paper_style"]["welch_p"] for c in confirmatory})
    for c in comparisons:
        if c["family"] == "confirmatory":
            c["p_holm"] = holm[c["id"]]
            c["paper_style"]["holm_p"] = holm_paper[c["id"]]
        text = wording.comparison_wording(
            a=c["a"], b=c["b"], metric=METRIC_TITLE, delta=c["mean_delta"], ci95=c["ci95"],
            p_adj=c["p_holm"], alpha=alpha, family=c["family"],
        )
        c["conclusion_code"] = text["code"]
        c["wording"] = text["text"] + (f" {R24_CONFOUND_NOTE}" if c["id"] == "H3" else "")
        lowered = c["wording"].lower()
        if any(phrase in lowered for phrase in wording.BANNED_PHRASES):
            raise ValueError(f"the wording of {c['id']} contains a banned phrase")
    return comparisons, {"variant": h2_variant, "rule": h2_rule}


# --------------------------------------------------------------------------- Table 5
def _metric_row(units: Mapping[tuple[int, int], Mapping], metric: str, ratio: float) -> dict[str, Any]:
    values = [float(u[metric]) for _, u in sorted(units.items()) if u.get(metric) is not None]
    ci = stats.corrected_cv_mean_ci(values, ratio)
    sd = float(np.std(np.asarray(values), ddof=1)) if len(values) >= 2 else None
    return {"mean": ci.mean, "sd": sd, "ci95_corrected": None if ci.ci_low is None else [ci.ci_low, ci.ci_high],
            "n_units": len(values), "reason": ci.reason}


def _parameter_count(data: SimpleNamespace) -> int | None:
    """Parameters of the variant's model, built from the contract of its first unit (``None`` when it cannot be built)."""
    manifest = data.manifest or {}
    models = [m for m in manifest.get("models") or [] if isinstance(m, Mapping) and m.get("role") == "cv_unit"]
    models.sort(key=lambda m: (m.get("repeat", 0), m.get("fold", 0)))
    for entry in models[:1]:
        unit_dir = data.directory / "cv" / f"fold_{entry.get('fold')}_rep_{entry.get('repeat')}" / "checkpoint" / str(entry.get("model_id"))
        contract = _read_json(unit_dir / "checkpoint.json")
        if contract is None:
            return None
        try:
            from wsi_ai.models.dual_path import count_parameters  # lazy: torch only for this one number
            from wsi_ai.models.factory import build_model

            return int(count_parameters(build_model(str(contract["architecture"]), contract["model_config"])))
        except Exception:  # noqa: BLE001 - a number that cannot be built is reported as absent, never invented
            return None
    return None


def _build_table5(
    variants: Sequence[str], loaded: Mapping[str, SimpleNamespace], abl_cfg: Mapping[str, Any], manifest: Mapping[str, Any],
    ratio: float,
) -> list[dict[str, Any]]:
    by_role = {e.get("role"): e for e in manifest.get("encoders") or [] if isinstance(e, Mapping)}
    rows = []
    for variant in variants:
        spec = abl_cfg["variants"][variant]
        data = loaded[variant]
        encoders = [by_role[r].get("encoder_id") for r in spec.get("branches") or [] if r in by_role]
        licences = [by_role[r].get("license") for r in spec.get("branches") or [] if r in by_role]
        pooled_src = ((data.summary or {}).get("pooled_oof") or {})
        pooled = {
            rep: {"value": (block.get("roc_auc") or {}).get("value"), "ci95": (block.get("roc_auc") or {}).get("ci95")}
            for rep, block in sorted(pooled_src.items()) if isinstance(block, Mapping)
        }
        reports = data.reports
        rows.append({
            "variant": variant,
            "table5_row": spec.get("table_row"),
            "architecture": spec.get("architecture"),
            "encoders": encoders,
            "licences": licences,
            "fusion": spec.get("fusion"),
            "params": _parameter_count(data),
            "roc_auc": _metric_row(data.units, PRIMARY_METRIC, ratio),
            "pooled_oof_roc_auc": pooled,
            "balanced_accuracy": _metric_row(data.units, "balanced_accuracy", ratio),
            "accuracy": _metric_row(data.units, "accuracy", ratio),
            "macro_f1": _metric_row(data.units, "macro_f1", ratio),
            "brier": _metric_row(data.units, "brier", ratio),
            "temperature": (data.temperature or {}).get("temperature"),
            "best_epoch_median": _median([r["best_epoch"] for r in reports.values() if r["best_epoch"] is not None]),
            "unit_seconds_median": _median([r["unit_seconds"] for r in reports.values() if r["unit_seconds"] is not None]),
        })
    return rows


# --------------------------------------------------------------------------- the whole computation
def compute(run_dir: Path, *, allow_partial: bool) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """``(comparisons.json, table5.json, report extras)`` of ``run_dir``; refuses an incomplete run unless allowed."""
    try:
        manifest = load_run_manifest(run_dir)
    except RunManifestError as exc:
        raise _fail(EXIT_CONFIG, "config_invalid", f"The run manifest is not usable: {exc}") from None
    if manifest.get("kind") != RUN_KIND:
        raise _fail(EXIT_CONFIG, "config_invalid", f"The run directory is not an {RUN_KIND} run.")

    protocol_path = run_dir / "eval_protocol.yaml"
    protocol = cv_common.load_frozen_protocol(protocol_path)
    protocol_sha = _sha256(protocol_path)
    # ``inputs.eval_protocol`` is the sha run_ablation recorded for the protocol it ran under (the top-level
    # ``eval_protocol`` core key always names the repository's live file, whatever world the run was made in)
    if ((manifest.get("inputs") or {}).get("eval_protocol") or {}).get("sha256") != protocol_sha:
        raise _fail(EXIT_INTEGRITY, "protocol_sha_mismatch", "The run's protocol copy differs from the sha its manifest records.")
    plan = _protocol_plan(protocol)

    config_path = run_dir / "config.yaml"
    recorded_cfg = (manifest.get("config") or {}).get("sha256")
    if recorded_cfg and _sha256(config_path) != recorded_cfg:
        raise _fail(EXIT_INTEGRITY, "config_sha_mismatch", "The run's config copy differs from the sha its manifest records.")
    try:
        abl_cfg = yaml.safe_load(config_path.read_bytes())
    except (OSError, yaml.YAMLError):
        raise _fail(EXIT_CONFIG, "config_invalid", "The run's config.yaml is not readable.") from None
    variants = _enabled_variants(abl_cfg if isinstance(abl_cfg, Mapping) else {})
    needed = {plan["H1"][0], plan["H1"][1], plan["H2"][0], plan["H3"][0], plan["H3"][1], *SINGLE_BRANCH_VARIANTS}
    needed |= {v for pair in plan["descriptive"] for v in pair}
    if not needed <= set(variants):
        raise _fail(EXIT_CONFIG, "config_invalid", "The run does not hold every variant the hypotheses name.")

    base_dir = run_dir / "variants" / plan["baseline_variant"]
    try:
        base_manifest = load_run_manifest(base_dir)
    except RunManifestError:
        raise _fail(EXIT_CONFIG, "config_invalid", "The baseline variant's run manifest is not usable.") from None
    inputs = analyze_cv.load_run_inputs(base_dir, base_manifest)  # re-verifies the split and registry shas (exit 3)
    class_names = list(inputs.task.class_names)
    ratio = cv_analysis.cv_test_train_ratio(inputs.split)
    expected = {(f.repeat, f.fold) for f in inputs.split.folds}

    loaded = {v: _load_variant(run_dir, v, class_names, inputs.split_sha256, expected) for v in variants}
    problems = [p for v in variants for p in loaded[v].problems]
    if problems and not allow_partial:
        raise _fail(
            EXIT_CONFIG, "incomplete_run", "The run is incomplete (" + "; ".join(problems) + "); nothing was written.",
            problems=problems,
        )
    complete = not problems
    units = {v: loaded[v].units for v in variants}
    comparisons, h2 = _build_comparisons(units, plan, ratio)

    honesty = str(manifest.get("honesty_level"))
    trained = honesty == TRAINED
    access_counts = [manifest.get("test_access_count", 0)] + [
        (loaded[v].manifest or {}).get("test_access_count", 0) for v in variants
    ]
    test_access_count = max(int(c) if isinstance(c, int) and not isinstance(c, bool) else 1 for c in access_counts)
    h1 = next(c for c in comparisons if c["id"] == "H1")
    half_width = None if h1["ci95"] is None else (h1["ci95"][1] - h1["ci95"][0]) / 2.0
    n_dev = len(inputs.dev_ids)
    run_id = run_dir.name
    comparisons_doc: dict[str, Any] = {
        "schema": COMPARISONS_SCHEMA,
        "run_id": run_id,
        "protocol_sha256": protocol_sha,
        "cv_split_sha256": inputs.split_sha256,
        "honesty_level": honesty,
        # the Phase 7 convention (cv_analysis summaries): the label of a synthetic run is its banner, never the
        # model-selection wording; register_model needs a non-empty label for either level
        "estimate_label": MODEL_SELECTION_LABEL if trained else SYNTHETIC_BANNER,
        "test_access_count": test_access_count,
        "alpha": plan["alpha"],
        "J": len(expected),
        "n_ratio": ratio,
        "tie_tolerance": plan["tie_tolerance"],
        "family": plan["family"],
        "h2_comparator": h2,
        "n_dev_slides": n_dev,
        "n_patients": loaded[plan["baseline_variant"]].n_patients,
        "detectable_delta_note": wording.detectable_delta_statement(n_dev, observed_ci_half_width=half_width),
        "complete": complete,
        "problems": problems,
        "comparisons": comparisons,
    }
    rows = _build_table5(variants, loaded, abl_cfg, manifest, ratio)
    table5_doc = {
        "schema": TABLE5_SCHEMA,
        "run_id": run_id,
        "honesty_level": honesty,
        "complete": complete,
        "banner": None if complete else PARTIAL_BANNER,
        "rows": rows,
        "paper_reference": PAPER_REFERENCE,
    }
    extras = _load_extras(run_dir, variants, manifest, plan)
    return comparisons_doc, table5_doc, extras


def _load_extras(run_dir: Path, variants: Sequence[str], manifest: Mapping[str, Any], plan: Mapping[str, Any]) -> dict[str, Any]:
    """The remaining JSON a report reads: reproducibility, per-variant temperature, the sensitivity file, run deviations."""
    return {
        "reproducibility": _read_json(run_dir / "stats" / "v0_reproducibility.json"),
        "temperature": {v: _read_json(run_dir / "variants" / v / "calibration" / "temperature.json") for v in variants},
        "site_effect": _read_json(run_dir / "sensitivity" / "site_effect.json"),
        "deviations": [d for d in manifest.get("deviations") or [] if isinstance(d, Mapping)],
        "overrides": dict(manifest.get("overrides") or {}),
        "shortcut_threshold": plan["shortcut"],
        "baseline_variant": plan["baseline_variant"],
        "deployed_variant": plan["deployed_variant"],
    }


# --------------------------------------------------------------------------- REPORT.md
SITE_EFFECT_SCHEMA = "site-effect/1.0"  # written by run_ablation.py --stage sensitivity (09-21); this module only reads it
#: What each ``interpretation_code`` of ``sensitivity/site_effect.json`` says in the report. Descriptive wording only (09-10
#: wording module): the two partitions differ, so there is no test, no p-value and no better / worse claim.
_SENSITIVITY_SENTENCES = {
    "no_material_gap": "the unit-mean AUROC of the two partitions is within {threshold} of each other",
    "patient_grouped_higher": "the unit-mean AUROC under patient-grouped folds is higher than under site-preserved folds by more than {threshold}",
    "patient_grouped_lower": "the unit-mean AUROC under patient-grouped folds is lower than under site-preserved folds by more than {threshold}",
    "undefined": "the unit-mean AUROC gap is undefined because an AUROC is missing",
}


def _signed(value: Any, digits: int = 3) -> str:
    number = _finite(value)
    return "undefined" if number is None else f"{number:+.{digits}f}"


def _pooled_cell(pooled: Any) -> str:
    """``rep_0 0.712 [0.601, 0.809]; rep_1 ...`` of one scheme's pooled-OOF AUROC with its patient-cluster bootstrap CIs."""
    if not isinstance(pooled, Mapping) or not pooled:
        return "not available"
    keys = sorted(pooled, key=lambda k: (len(str(k)), str(k)))
    return "; ".join(
        f"{k} {_num((pooled[k] or {}).get('auroc'))} {_interval((pooled[k] or {}).get('ci95'))}" for k in keys
    )


def _sensitivity_lines(site_effect: Mapping[str, Any]) -> list[str]:
    """The sensitivity section, rendered from ``sensitivity/site_effect.json`` (schema ``site-effect/1.0``) alone.

    Per variant a table with the two schemes (unit AUROC mean and SD, the number of units, the pooled-OOF AUROC per repeat
    with its 95 % patient-cluster bootstrap CI), the gap patient-grouped minus site-preserved and the descriptive reading of
    its ``interpretation_code``. Descriptive only: the file's own label is printed, no p-value and no better / worse claim
    appear, because the two partitions differ.
    """
    lines = ["## Site-effect sensitivity (patient-grouped folds)", ""]
    label = site_effect.get("label")
    lines += [f"{label}." if isinstance(label, str) and not label.endswith(".") else str(label or ""), ""]
    lines += ["No p-value is reported: the two partitions differ and the comparison is descriptive.", ""]
    if site_effect.get("schema") != SITE_EFFECT_SCHEMA:
        return lines + [f"sensitivity/site_effect.json has another schema than {SITE_EFFECT_SCHEMA}; its numbers are not rendered.", ""]
    rule = site_effect.get("interpretation_rule") if isinstance(site_effect.get("interpretation_rule"), Mapping) else {}
    threshold = _num(rule.get("threshold", 0.02), 2)
    override = (site_effect.get("overrides") or {}).get("sensitivity_repeats")
    if override is not None:
        lines += [
            (
                f"Run-level override (D-40): sensitivity_repeats = {override}; the patient-grouped side holds only the first "
                f"{override} repeat(s) of units, the site-preserved side all of its units."
            ),
            "",
        ]
    for variant, block in sorted((site_effect.get("variants") or {}).items()):
        if not isinstance(block, Mapping):
            continue
        rows = []
        for key, name in (("site_preserved", "site-preserved"), ("patient_grouped", "patient-grouped")):
            side = block.get(key) if isinstance(block.get(key), Mapping) else {}
            rows.append([
                name, str(side.get("n_units", "not available")), _num(side.get("unit_auroc_mean")),
                _num(side.get("unit_auroc_sd")), _pooled_cell(side.get("pooled_oof")),
            ])
        gap = block.get("gap") if isinstance(block.get("gap"), Mapping) else {}
        pooled = gap.get("pooled") if isinstance(gap.get("pooled"), Mapping) else {}
        pooled_text = "; ".join(f"{k} {_signed(pooled[k])}" for k in sorted(pooled, key=lambda k: (len(str(k)), str(k))))
        code = str(block.get("interpretation_code"))
        sentence = _SENSITIVITY_SENTENCES.get(code, _SENSITIVITY_SENTENCES["undefined"]).format(threshold=threshold)
        lines += [f"{variant}:", ""]
        lines += _table(
            ["Scheme", "Units", "Unit AUROC mean", "SD", "Pooled OOF AUROC per repeat [95 % patient-cluster bootstrap CI]"], rows
        )
        lines += [
            f"Gap (patient-grouped minus site-preserved): unit mean {_signed(gap.get('unit_mean'))}"
            + (f"; pooled {pooled_text}" if pooled_text else "")
            + f"; interpretation code {code}.",
            "",
            (
                f"{wording.DESCRIPTIVE_PREFIX}{sentence}. The partitions differ, so this is a description and not a test, "
                "and it says nothing about generalisation to another institution."
            ),
            "",
        ]
    return lines


def _calibration_lines(variants: Sequence[str], temperature: Mapping[str, Any]) -> list[str]:
    rows = []
    for variant in variants:
        t = temperature.get(variant)
        if not isinstance(t, Mapping):
            rows.append([variant, "not available", "", "", "", "", ""])
            continue
        before, after = t.get("before") or {}, t.get("after_crossfit") or {}
        rows.append([
            variant, _num(t.get("temperature")), _num(before.get("brier")), _num(after.get("brier")),
            _num(before.get("ece_em5")), _num(after.get("ece_em5")), "yes" if t.get("at_bound") else "no",
        ])
    return [
        "## Calibration",
        "",
        "Temperature T is fitted on all pooled out-of-fold logits of a variant; the after-T values are cross-fitted "
        "(each fold scaled by a T fitted on the other folds of its repeat).",
        "",
        *_table(["Variant", "T", "Brier before", "Brier after (cross-fitted)", "ECE before", "ECE after (cross-fitted)", "T at bound"], rows),
    ]


def render_report(comparisons: Mapping[str, Any], table5: Mapping[str, Any], extras: Mapping[str, Any]) -> str:
    """REPORT.md of an ablation run, generated from the JSON documents only (D-34).

    A synthetic run starts with the synthetic banner, carries no paper reference table and never uses the
    model-selection wording (D-01). The text holds aggregates only. Every comparison sentence is the
    ``wording.comparison_wording`` output stored in ``comparisons``.
    """
    trained = comparisons.get("honesty_level") == TRAINED
    partial = comparisons.get("complete") is not True
    rows = list(table5["rows"])
    items = list(comparisons["comparisons"])
    lines: list[str] = []
    if partial:
        lines += [PARTIAL_BANNER, ""]
    if not trained:
        lines += [SYNTHETIC_BANNER, ""]
    lines += [
        "# Table-5 ablation report",
        "",
        f"Run: {comparisons['run_id']}. Honesty level: {comparisons['honesty_level']}.",
        "",
    ]
    if trained:
        lines += [f"Every score below is a {comparisons['estimate_label']}.", ""]
    else:
        lines += ["Every number below comes from a synthetic fixture world and says nothing about model performance.", ""]
    lines += [
        f"Data: {comparisons['n_patients']} development patients, {comparisons['n_dev_slides']} slides. "
        f"Units: J = {comparisons['J']} (repeat x fold), paired on their (repeat, fold) key.",
        f"Held-out test accessed {comparisons['test_access_count']} times.",
        "",
    ]

    lines += ["## Table 5 (cross-validation)", ""]
    header = ["Variant", "Table-5 row", "Fusion", "Params", "ROC-AUC mean ± SD", "Corrected 95 % CI",
              "Pooled OOF AUROC (repeat 0)", "Bal. acc.", "Acc.", "Macro-F1", "Brier", "T", "Median best epoch"]
    body = []
    for r in rows:
        pooled = (r.get("pooled_oof_roc_auc") or {}).get("rep_0") or {}
        auc = r["roc_auc"]
        body.append([
            r["variant"], str(r.get("table5_row")), str(r.get("fusion") or "none"),
            "n/a" if r.get("params") is None else f"{r['params']:,}",
            f"{_num(auc['mean'])} ± {_num(auc['sd'])}", _interval(auc["ci95_corrected"]),
            f"{_num(pooled.get('value'))} {_interval(pooled.get('ci95'))}" if pooled else "n/a",
            _num(r["balanced_accuracy"]["mean"]), _num(r["accuracy"]["mean"]), _num(r["macro_f1"]["mean"]),
            _num(r["brier"]["mean"]), _num(r.get("temperature")), _num(r.get("best_epoch_median"), 1),
        ])
    lines += _table(header, body)
    lines += [
        f"CI method: corrected repeated-CV t interval with n_te/n_tr = {_num(comparisons['n_ratio'])}. "
        "The pooled out-of-fold interval is a patient-cluster bootstrap.",
        "",
    ]

    confirmatory = [c for c in items if c["family"] == "confirmatory"]
    lines += [
        "## Confirmatory hypotheses H1-H3",
        "",
        f"Corrected repeated-CV t-test on the paired unit {METRIC_TITLE} differences, Holm-adjusted over "
        f"{', '.join(comparisons['family'])} at alpha = {comparisons['alpha']:g}. "
        f"H2 comparator: {comparisons['h2_comparator']['variant']} ({comparisons['h2_comparator']['rule']}).",
        "",
    ]
    table_rows = []
    for c in confirmatory:
        table_rows.append([
            c["id"], f"{c['a']} vs {c['b']}", f"{c['mean_delta']:+.3f}" if _finite(c["mean_delta"]) is not None else "undefined",
            _interval(c["ci95"]), f"{_num(c['t'])} (df {c['df']})" if c["df"] is not None else "undefined",
            _p(c["p_raw"]), _p(c["p_holm"]), _num(c["d_z"]), f"{c['wins']}/{c['ties']}/{c['losses']}", c["conclusion_code"],
        ])
    lines += _table(["ID", "Comparison", "Mean Δ", "Corrected 95 % CI", "t", "p raw", "p Holm", "d_z", "W/T/L", "Code"], table_rows)
    for c in confirmatory:
        lines += [f"- {c['id']}: {c['wording']}"]
    lines += [""]

    lines += ["## Descriptive comparisons (outside the Holm family)", ""]
    for c in items:
        if c["family"] == "descriptive":
            lines += [f"- {c['id']}: {c['wording']}"]
    lines += [""]

    lines += ["## Co-reported metrics (descriptive only)", ""]
    co_rows = []
    for c in items:
        for metric in CO_REPORTED:  # a fixed order: the JSON file is written with sorted keys
            block = c["co_reported"][metric]
            delta = block.get("mean_delta")
            co_rows.append([c["id"], f"{c['a']} vs {c['b']}", metric, f"{delta:+.3f}" if _finite(delta) is not None else "undefined", _interval(block.get("ci95"))])
    lines += _table(["ID", "Comparison", "Metric", "Mean Δ", "Corrected 95 % CI"], co_rows)

    if confirmatory:
        sample = confirmatory[0]["paper_style"]["label"]
        lines += [
            "## Paper-style column (comparability only)",
            "",
            f"{sample}. This column is not the primary test and sits outside the Holm family of the table above; it "
            "uses the repeat-0 fold scores only.",
            "",
        ]
        ps_rows = []
        for c in confirmatory:
            ps = c["paper_style"]
            ps_rows.append([
                c["id"], f"{c['a']} vs {c['b']}", _num(ps["welch_t"]), _p(ps["welch_p"]), _p(ps["holm_p"]), _num(ps["cohen_d"]),
            ])
        lines += _table(["ID", "Comparison", "Welch t", "Welch p", "Holm p (3 tests)", "Cohen's d (pooled SD)"], ps_rows)

    if trained:
        ref = table5["paper_reference"]
        lines += [
            f"## Paper reference ({ref['label']})",
            "",
            f"{ref['source']}: accuracy and F1 of the paper's own task, listed for orientation only.",
            "",
            *_table(["Variant", "Paper row", "Accuracy", "F1"], [[r["variant"], r["table5_row"], f"{r['accuracy']:.2f}", f"{r['f1']:.2f}"] for r in ref["rows"]]),
        ]

    repro = extras.get("reproducibility")
    lines += ["## V0 reproducibility check", ""]
    if isinstance(repro, Mapping):
        lines += [
            f"The re-run V0 is compared with the Phase 7 reference run per (repeat, fold) unit: maximum |ΔAUROC| = "
            f"{_num(repro.get('max_abs_delta'), 4)} against the flag threshold {repro.get('threshold')}; "
            f"flagged: {'yes' if repro.get('flagged') else 'no'}. This is a flag, not a gate.",
            "",
        ]
    else:
        lines += ["stats/v0_reproducibility.json is not available for this run.", ""]

    lines += _calibration_lines([r["variant"] for r in rows], extras.get("temperature") or {})
    if isinstance(extras.get("site_effect"), Mapping):
        lines += _sensitivity_lines(extras["site_effect"])

    lines += ["## Detectable difference", "", str(comparisons["detectable_delta_note"]), ""]

    nc = [r["variant"] for r in rows if any("CC-BY-NC" in str(x) for x in r.get("licences") or [])]
    lines += [
        "## Licences",
        "",
        f"Variants whose encoders carry CC-BY-NC-4.0 weights (non-commercial use only; the restriction propagates to every "
        f"checkpoint trained on their features): {', '.join(nc) if nc else 'none'}.",
        "",
        *_table(["Variant", "Encoders", "Licences"], [[r["variant"], ", ".join(map(str, r["encoders"])), "; ".join(map(str, r["licences"]))] for r in rows]),
    ]

    lines += ["## Deviations", "", "Deviations from the paper (P1-P6) and the design choices of R-24:", ""]
    lines += [f"- {ident}: {text}" for ident, text in DEVIATIONS] + [""]
    run_dev = extras.get("deviations") or []
    if run_dev:
        lines += ["Run-level deviations recorded in the run manifest:", ""]
        lines += [f"- {d.get('kind')} ({d.get('decision')}): {d.get('message')}" for d in run_dev] + [""]

    over = [r for r in rows if _finite(r["roc_auc"]["mean"]) is not None and r["roc_auc"]["mean"] > extras.get("shortcut_threshold", 0.95)]
    if over:
        lines += [
            "## Shortcut review required",
            "",
            f"The mean CV ROC-AUC of {', '.join(r['variant'] for r in over)} is above {extras.get('shortcut_threshold', 0.95):g}. "
            "Before this result is relied on, check that the model does not read the scanner, the magnification or the site "
            "instead of the tissue; the per-variant REPORT.md files hold the strata tables.",
            "",
        ]

    lines += ["## Limitations", ""]
    lines += [f"- {text.format(j=comparisons['J'])}" for text in LIMITATIONS]
    if trained:
        lines += ["- CV scores are model-selection estimates; only the once-evaluated test set gives a held-out estimate."]
    lines += [""]
    text = "\n".join(lines)
    lowered = text.lower()
    for phrase in wording.BANNED_PHRASES:
        if phrase in lowered:
            raise ValueError(f"the report text contains a banned phrase: {phrase!r}")
    return text


# --------------------------------------------------------------------------- CLI
def _run(args: argparse.Namespace) -> int:
    run_dir = cv_common.resolve_run_ref(args.run_dir)
    comparisons, table5, extras = compute(run_dir, allow_partial=bool(args.allow_partial))
    report = render_report(comparisons, table5, extras) if args.render_report else None
    written = [run_dir / "stats" / "comparisons.json", run_dir / "stats" / "table5.json"]
    try:
        analyze_cv._write_json(written[0], comparisons)
        analyze_cv._write_json(written[1], table5)
        if report is not None:
            analyze_cv._atomic_write_text(run_dir / "REPORT.md", analyze_cv._checked_report(report))
            written.append(run_dir / "REPORT.md")
    except PrivacyLeakError:  # pragma: no cover - _write_json maps its own findings; this is the backstop
        raise _fail(4, "identifier_in_output", "An output would carry an identifier or a path.") from None
    print(json.dumps({
        "run_id": comparisons["run_id"],
        "run_dir": relative_to_repo(run_dir),
        "honesty_level": comparisons["honesty_level"],
        "complete": comparisons["complete"],
        "files": sorted(p.relative_to(run_dir).as_posix() for p in written),
        "conclusions": {c["id"]: c["conclusion_code"] for c in comparisons["comparisons"]},
    }, indent=2))
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-dir", required=True, help="run id or run directory of an ablation run (inside the runs dir)")
    ap.add_argument("--render-report", action="store_true", help="also write REPORT.md (generated from the JSON only)")
    ap.add_argument(
        "--allow-partial", action="store_true",
        help="write complete: false and a PARTIAL banner instead of exiting 2 when units or analysis files are missing",
    )
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return _run(args)
    except CliError as exc:
        print(json.dumps(exc.stderr_payload()), file=sys.stderr)
        return exc.code
    except PathConfigError as exc:  # RunDirError is a subclass
        print(json.dumps({"error": "config", "message": str(exc), "exit_code": EXIT_CONFIG}), file=sys.stderr)
        return EXIT_CONFIG
    except ValueError as exc:  # a wording or report guard fired: nothing was written
        print(json.dumps({"error": "report_guard", "message": str(exc), "exit_code": EXIT_INTEGRITY}), file=sys.stderr)
        return EXIT_INTEGRITY


if __name__ == "__main__":
    sys.exit(main())
