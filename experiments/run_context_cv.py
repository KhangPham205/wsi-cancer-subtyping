#!/usr/bin/env python3
"""CV 5x3 for Phase 19/20 context MIL variants on the TV2 dev-only handoff.

Why a separate runner: ``run_cv.py`` / ``run_ablation.py`` bind every input to the 150-slide label table, the frozen
split loader needs held-out rows. The signed 19-S3 protocol uses the dev-subset
proof (``wsi_ai.datasets.dev_subset``). Everything that decides a number is the shared Phase 7/9 seam:
``wsi_ai.training.runner.run_cv_unit`` (one ``run_training`` call per unit: AdamW, the ``train_phase19_defaults.yaml``
recipe, early stopping on the inner validation set, inverse-frequency class weights, the 8192-instance training
subsample), the frozen folds and unit seeds of ``cv_split_v1.json`` (the handoff copy, proven by P4) and
``wsi_ai.evaluation.cv_analysis.summarize_cv`` for the corrected 95 % CI. Only the model differs:
the shared ``context_mil`` base (19-S2b, ADR-74) with a fixed mixer (identity, TransMIL or Mamba), or P1 ABMIL.

A signed run requires the frozen Phase 19 protocol and all its pins. The
explicit ``--allow-unsigned-deviation`` path runs T1 on the development set
under TV3's 2026-11-20 authorization and records the missing 19-S3 signature,
T1-specific learning-rate pilot and dev-only split re-pin as deviations.

Commands (all paths absolute; JSON on stdout; counts, statuses and sha256 only, never an identifier):

``train``    run the units of ``--variant`` at ``--lr`` (``--units all|pilot|r0f0,r1f3``; ``--shard i/n`` splits them
             between processes, e.g. one per GPU); a unit with a ``report.json`` is skipped (resume).
``analyze``  summarise the completed units of one ``--variant``/``--lr`` (per-unit and pooled ROC-AUC, corrected CI).
``pilot``    the fixed repeat-0 lr rule: higher mean fold ROC-AUC, ``|delta| <= 0.005`` takes 1e-4.

Every result is a CV model-selection estimate on the 120 development slides; nothing here touches a held-out slide
(none exists in any input: P3 of the proof).
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path
from types import MappingProxyType
from typing import Any

REPO = Path(__file__).resolve().parents[1]
DEFAULTS = REPO / "experiments" / "configs" / "train_phase19_defaults.yaml"
RUN_SCHEMA = "context-cv-run/1.0"
VARIANTS: dict[str, dict[str, Any]] = {
    "P1": {"architecture": "abmil", "model": {"gated": True}},
    "P1-cls": {"architecture": "context_mil", "model": {"mixer": "identity", "mixer_config": {}, "max_full_bag": 32768}},
    "T1": {"architecture": "context_mil", "model": {"mixer": "transmil", "mixer_config": {"tile_size": 128}, "max_full_bag": 32768}},
    # T1-orig (20A, TV3): square-grid TransMIL, supplementary and descriptive (ADR-75).
    "T1-orig": {"architecture": "context_mil", "model": {"mixer": "transmil_orig", "mixer_config": {}, "max_full_bag": 32768}},
    # MambaMIL (20B, Hung): Hilbert-ordered Mamba mixer on the shared base. M1 is the primary variant (ADR-75);
    # M1-uni and M1-pe are the supplementary, descriptive ablations (outside the primary Holm family).
    "M1": {"architecture": "context_mil",
           "model": {"mixer": "mamba", "mixer_config": {"direction": "bi", "positional_encoding": False}, "max_full_bag": 32768}},
    "M1-uni": {"architecture": "context_mil",
               "model": {"mixer": "mamba", "mixer_config": {"direction": "uni", "positional_encoding": False}, "max_full_bag": 32768}},
    "M1-pe": {"architecture": "context_mil",
              "model": {"mixer": "mamba", "mixer_config": {"direction": "bi", "positional_encoding": True, "pe_bands": 8},
                        "max_full_bag": 32768}},
}
SCAN_BACKENDS = ("auto", "kernel", "reference")  # Mamba only: mamba_ssm CUDA scan or the PyTorch reference (equal by parity test)
LR_GRID = (1e-4, 5e-4)
LR_TIE = 0.005
EXIT_OK, EXIT_CONFIG, EXIT_INTEGRITY = 0, 2, 3


def _emit(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, indent=1, sort_keys=True), flush=True)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_phase19_protocol(path: Path, inputs: dict[str, Any], *, cache_manifest: Path | None = None,
                          variant: str | None = None, lr: float | None = None,
                          units: str | None = None) -> tuple[dict[str, Any], str]:
    """Refuse an unsigned or unpinned real-data run before it reads feature bags."""
    import yaml

    try:
        raw = path.read_bytes()
        protocol = yaml.safe_load(raw)
    except (OSError, yaml.YAMLError) as exc:
        raise RunError(EXIT_CONFIG, "protocol_unreadable", "Phase 19 protocol cannot be read") from exc
    if not isinstance(protocol, dict) or protocol.get("schema") != "phase19-context-protocol/1":
        raise RunError(EXIT_CONFIG, "protocol_schema", "Expected phase19-context-protocol/1")
    if protocol.get("status") != "frozen":
        raise RunError(EXIT_CONFIG, "prereg_pending", "19-S3 must be signed and frozen before labelled training")
    approvals = protocol.get("approvals") or {}
    if not isinstance(approvals, dict) or not approvals.get("HungPham-VNU") or not approvals.get("TV3"):
        raise RunError(EXIT_CONFIG, "prereg_unsigned", "Both 19-S3 approvals are required")
    defaults = protocol.get("training_defaults_sha256")
    if defaults != _sha(DEFAULTS):
        raise RunError(EXIT_INTEGRITY, "recipe_changed", "Phase 19 training recipe SHA does not match protocol")
    split = protocol.get("split") or {}
    if split.get("equivalence_proof") != "dev-subset-proof/1.0" or split.get("held_out_rows_on_kaggle") != 0:
        raise RunError(EXIT_CONFIG, "split_policy", "Protocol must require the dev-only equivalence proof")
    if not split.get("cv_split_sha256") or split["cv_split_sha256"] != inputs["split_sha256"]:
        raise RunError(EXIT_INTEGRITY, "split_changed", "Dev-only CV split SHA is missing or differs")
    if cache_manifest is not None:
        cache = protocol.get("feature_cache") or {}
        if cache.get("kaggle_version") != 1 or cache.get("manifest_sha256") != _sha(cache_manifest):
            raise RunError(EXIT_INTEGRITY, "cache_changed", "K-04 cache version or manifest SHA differs")
        expected_image = (protocol.get("environment") or {}).get("kaggle_image")
        if not expected_image or os.environ.get("KAGGLE_DOCKER_IMAGE") != expected_image:
            raise RunError(EXIT_INTEGRITY, "image_changed", "Pinned Kaggle image is missing or differs")
    if variant is not None and lr is not None:
        if variant == "T1-orig" and (protocol.get("variants") or {}).get("T1", {}).get("mixer") != "transmil":
            raise RunError(EXIT_CONFIG, "supplementary_parent", "T1-orig requires the frozen T1 parent protocol")
        shared_lr = (protocol.get("training") or {}).get("shared_learning_rate")
        pilot_arm = variant == "P1-cls" and units == "pilot" and shared_lr is None
        if pilot_arm:
            if lr not in LR_GRID:
                raise RunError(EXIT_CONFIG, "pilot_lr", "P1-cls pilot uses the fixed learning-rate grid")
        elif shared_lr is not None and (shared_lr not in LR_GRID or lr != shared_lr):
            raise RunError(EXIT_CONFIG, "shared_lr_protocol", "The protocol's frozen learning rate differs from this run")
    return protocol, hashlib.sha256(raw).hexdigest()


def _pilot_evidence(run_dir: Path) -> tuple[dict[float, float], dict[str, str], str]:
    """Verify the ten P1-cls repeat-0 units and hash their reports/OOF records without exposing IDs."""
    import statistics

    means: dict[float, float] = {}
    arms: dict[str, str] = {}
    evidence: list[str] = []
    for lr in LR_GRID:
        vdir = run_dir / "P1-cls" / _lr_tag(lr)
        _oof, reports = _completed(vdir)
        by_fold = {int(r["unit"]["fold"]): r for r in reports if int(r["unit"]["repeat"]) == 0}
        if set(by_fold) != set(range(5)):
            raise RunError(EXIT_CONFIG, "pilot_incomplete", f"P1-cls {lr:g}: expected five repeat-0 folds")
        fold_scores = []
        for fold in range(5):
            unit = vdir / f"r0f{fold}"
            report_path, oof_path = unit / "report.json", unit / "oof.json"
            report = json.loads(report_path.read_text(encoding="utf-8"))
            score = report["metrics"]["outer_val"]["macro_auroc"]
            if not isinstance(score, (int, float)) or not 0 <= float(score) <= 1:
                raise RunError(EXIT_INTEGRITY, "pilot_metric", "P1-cls pilot fold has an invalid AUROC")
            fold_scores.append(float(score))
            evidence.append(f"{lr:.0e}/r0f{fold}:{_sha(report_path)}:{_sha(oof_path)}")
        means[lr] = statistics.fmean(fold_scores)
        arms[f"{lr:g}"] = hashlib.sha256("\n".join(evidence[-5:]).encode()).hexdigest()
    low, high = LR_GRID
    chosen = low if abs(means[high] - means[low]) <= LR_TIE or means[low] >= means[high] else high
    return means, arms, hashlib.sha256("\n".join(evidence).encode()).hexdigest()


def _make_binding(run_dir: Path, protocol: dict[str, Any], protocol_sha: str, cache_manifest: Path,
                  split_sha: str) -> dict[str, Any]:
    means, arm_hashes, evidence_sha = _pilot_evidence(run_dir)
    low, high = LR_GRID
    selected = low if abs(means[high] - means[low]) <= LR_TIE or means[low] >= means[high] else high
    return {
        "schema": "phase19-lr-binding/1",
        "status": "frozen",
        "selection": "P1-cls repeat-0 pilot; higher mean fold AUROC; absolute difference <= 0.005 selects 1e-4",
        "pilot_variant": "P1-cls",
        "mean_fold_auroc": {f"{lr:g}": means[lr] for lr in LR_GRID},
        "pilot_arm_sha256": arm_hashes,
        "pilot_evidence_sha256": evidence_sha,
        "selected_learning_rate": selected,
        "protocol_sha256": protocol_sha,
        "training_defaults_sha256": _sha(DEFAULTS),
        "split_sha256": split_sha,
        "cache_manifest_sha256": _sha(cache_manifest),
        "cache_kaggle_version": (protocol.get("feature_cache") or {}).get("kaggle_version"),
        "kaggle_image": (protocol.get("environment") or {}).get("kaggle_image"),
    }


def _verify_binding(path: Path | None, *, protocol_sha: str, inputs: dict[str, Any], cache_manifest: Path,
                    variant: str, lr: float) -> tuple[dict[str, Any], str]:
    if path is None or not path.is_file():
        raise RunError(EXIT_CONFIG, "binding_missing", "A committed P1-cls learning-rate binding is required for CV")
    try:
        binding = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise RunError(EXIT_CONFIG, "binding_unreadable", "The Phase 19 run binding cannot be read") from None
    if binding.get("schema") != "phase19-lr-binding/1" or binding.get("status") != "frozen":
        raise RunError(EXIT_CONFIG, "binding_schema", "The Phase 19 run binding is not frozen")
    expected = {
        "protocol_sha256": protocol_sha,
        "training_defaults_sha256": _sha(DEFAULTS),
        "split_sha256": inputs["split_sha256"],
        "cache_manifest_sha256": _sha(cache_manifest),
    }
    if any(binding.get(key) != value for key, value in expected.items()):
        raise RunError(EXIT_INTEGRITY, "binding_pin_mismatch", "Run binding pins differ from this signed run")
    if binding.get("cache_kaggle_version") != 1 or not binding.get("kaggle_image"):
        raise RunError(EXIT_INTEGRITY, "binding_cache", "Binding does not pin K-04 version 1 and the Kaggle image")
    if binding.get("pilot_variant") != "P1-cls" or binding.get("selected_learning_rate") not in LR_GRID:
        raise RunError(EXIT_INTEGRITY, "binding_selection", "Binding does not record the registered P1-cls selector")
    means = binding.get("mean_fold_auroc")
    if not isinstance(means, dict):
        raise RunError(EXIT_INTEGRITY, "binding_means", "Binding is missing the two pilot-arm means")
    try:
        low_mean, high_mean = float(means["0.0001"]), float(means["0.0005"])
    except (KeyError, TypeError, ValueError):
        raise RunError(EXIT_INTEGRITY, "binding_means", "Binding pilot means do not match the registered grid") from None
    low, high = LR_GRID
    selected = low if abs(high_mean - low_mean) <= LR_TIE or low_mean >= high_mean else high
    if float(binding["selected_learning_rate"]) != selected:
        raise RunError(EXIT_INTEGRITY, "binding_selection", "Selected learning rate does not follow the signed tie rule")
    if any(not isinstance(v, str) or len(v) != 64 for v in binding.get("pilot_arm_sha256", {}).values()):
        raise RunError(EXIT_INTEGRITY, "binding_evidence", "Binding pilot-arm digests are malformed")
    if float(binding["selected_learning_rate"]) != float(lr):
        raise RunError(EXIT_CONFIG, "binding_learning_rate", "Run learning rate differs from the frozen P1-cls binding")
    if variant not in VARIANTS or not binding.get("pilot_evidence_sha256"):
        raise RunError(EXIT_INTEGRITY, "binding_evidence", "Run binding is missing its pilot evidence digest")
    try:
        rel = path.resolve().relative_to(REPO.resolve()).as_posix()
    except ValueError:
        raise RunError(EXIT_INTEGRITY, "binding_untracked", "Run binding must be stored inside the code bundle") from None
    if not _git("ls-files", "--error-unmatch", rel) or _git("status", "--porcelain", "--", rel):
        raise RunError(EXIT_INTEGRITY, "binding_untracked", "Run binding must be committed and clean before CV")
    return binding, _sha(path)


def _lr_tag(lr: float) -> str:
    return f"lr{lr:.0e}".replace("e-0", "e-")


class RunError(RuntimeError):
    def __init__(self, code: int, error: str, message: str) -> None:
        super().__init__(message)
        self.code, self.error = code, error


# --------------------------------------------------------------------------------------------------------------------
# inputs
# --------------------------------------------------------------------------------------------------------------------
def load_inputs(pins_dir: Path, split_path: Path, extraction_map: Path | None = None) -> dict[str, Any]:
    """The dev-pinned task and dataset, the proven split folds and the extraction pins, with every sha re-checked.

    With ``extraction_map`` (``derive_dev_pins.py map-extractions``, the K-04 re-host on Kaggle) the pins become the
    recomputed extraction ids, after checking that the map was built from this dev registry, covers every dev slide and
    names the split's own pinned ids as the old ones.
    """
    from wsi_ai.datasets.dev_subset import DEV_REGISTRY_NAME, DEV_TASK_CONFIG_NAME, PROOF_NAME
    from wsi_ai.tasks.labels import load_labeled_dataset
    from wsi_ai.tasks.task_config import load_task_config

    proof = json.loads((pins_dir / PROOF_NAME).read_text(encoding="utf-8"))
    task_path = pins_dir / DEV_TASK_CONFIG_NAME
    if _sha(task_path) != proof["derived"]["task_config_sha256"]:
        raise RunError(EXIT_INTEGRITY, "pins_changed", "the dev task config differs from the proof")
    if _sha(pins_dir / DEV_REGISTRY_NAME) != proof["derived"]["cohort_extractions_sha256"]:
        raise RunError(EXIT_INTEGRITY, "pins_changed", "the dev registry differs from the proof")
    split_sha = _sha(split_path)
    if split_sha != proof["handoff"]["split"]:
        raise RunError(EXIT_INTEGRITY, "split_changed", "the split is not the one the proof checked")
    task = load_task_config(task_path)
    dataset = load_labeled_dataset(task.dataset_manifest, task, data_dir=None, require_files=False)
    if dataset.sha256 != proof["handoff"]["label_csv"]:
        raise RunError(EXIT_INTEGRITY, "labels_changed", "the label table is not the one the proof checked")
    if any(s.split == "test" for s in dataset.samples):
        raise RunError(EXIT_INTEGRITY, "held_out_row", "a held-out row is in the label table")
    split = json.loads(split_path.read_text(encoding="utf-8"))
    dev = {s.slide_id for s in dataset.samples}
    units = []
    for rep in split["repeats"]:
        seen: set[str] = set()
        for fold in rep["folds"]:
            tr, iv, ov = (list(fold[k]) for k in ("train_slide_ids", "inner_val_slide_ids", "val_slide_ids"))
            roles = [set(tr), set(iv), set(ov)]
            if any(a & b for i, a in enumerate(roles) for b in roles[i + 1:]) or not set().union(*roles) <= dev:
                raise RunError(EXIT_INTEGRITY, "split_roles", "a fold's roles overlap or leave the dev set")
            if set(tr) | set(iv) | set(ov) != dev:
                raise RunError(EXIT_INTEGRITY, "split_roles", "a fold does not cover the dev set")
            seen |= set(ov)
            units.append({"repeat": int(rep["repeat"]), "fold": int(fold["fold"]), "seed": int(fold["unit_seed"]),
                          "train": tr, "inner_val": iv, "outer_val": ov})
        if seen != dev:
            raise RunError(EXIT_INTEGRITY, "split_roles", "a repeat's outer folds do not partition the dev set")
    pins = dict(split["extra"]["extraction_ids"])
    map_sha = None
    if extraction_map is not None:
        emap = json.loads(extraction_map.read_text(encoding="utf-8"))
        if emap.get("schema") != "dev-extraction-map/1.0" or not emap.get("complete"):
            raise RunError(EXIT_INTEGRITY, "extraction_map", "the extraction map is not a complete dev-extraction-map/1.0")
        if emap.get("dev_registry_sha256") != proof["derived"]["cohort_extractions_sha256"]:
            raise RunError(EXIT_INTEGRITY, "extraction_map", "the extraction map was built from another dev registry")
        rows = {r["slide_id"]: r for r in emap["slides"]}
        if set(rows) != dev or any(rows[s]["pinned_extraction_id"] != pins[s] for s in dev):
            raise RunError(EXIT_INTEGRITY, "extraction_map", "the extraction map does not cover the split's pinned ids")
        pins = {s: rows[s]["extraction_id"] for s in dev}
        map_sha = _sha(extraction_map)
    return {"proof": proof, "task": task, "dataset": dataset, "split": split, "split_sha256": split_sha,
            "units": units, "extraction_ids": pins, "extraction_map_sha256": map_sha}


def select_units(units: list[dict[str, Any]], which: str, shard: str | None) -> list[dict[str, Any]]:
    if which == "all":
        chosen = list(units)
    elif which == "pilot":
        chosen = [u for u in units if u["repeat"] == 0]
    else:
        wanted = {w.strip() for w in which.split(",") if w.strip()}
        chosen = [u for u in units if f"r{u['repeat']}f{u['fold']}" in wanted]
        if len(chosen) != len(wanted):
            raise RunError(EXIT_CONFIG, "units", "an --units entry names no unit (format r<repeat>f<fold>)")
    if shard:
        i, n = (int(x) for x in shard.split("/"))
        if not 0 <= i < n:
            raise RunError(EXIT_CONFIG, "shard", "--shard must be i/n with 0 <= i < n")
        chosen = [u for k, u in enumerate(chosen) if k % n == i]
    return chosen


def _git(*args: str) -> str:
    try:
        return subprocess.check_output(["git", "-C", str(REPO), *args], text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def environment() -> dict[str, Any]:
    import torch

    env: dict[str, Any] = {
        "commit_sha": _git("rev-parse", "HEAD"), "tree_clean": _git("status", "--porcelain") == "",
        "python": platform.python_version(), "torch": torch.__version__, "cuda": torch.version.cuda,
        "kaggle_image": os.environ.get("KAGGLE_DOCKER_IMAGE"), "kaggle_kernel_run_type": os.environ.get("KAGGLE_KERNEL_RUN_TYPE"),
        "gpu_name": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
    }
    return env


# --------------------------------------------------------------------------------------------------------------------
# train
# --------------------------------------------------------------------------------------------------------------------
def _context(inputs: dict[str, Any], args: argparse.Namespace):
    from wsi_ai.training.bag_dataset import FeatureSelector
    from wsi_ai.training.runner import CVContext, load_training_defaults, merge_training_config
    from wsi_ai.training.trainer import TrainingConfig

    defaults = load_training_defaults(DEFAULTS)
    training, base_model = merge_training_config(defaults, {"training": {"learning_rate": args.lr, "device": args.device}})
    variant = VARIANTS[args.variant]
    model_overrides = {**base_model, **variant["model"]}
    if model_overrides.get("mixer") == "mamba":   # the scan path is a run choice, recorded in the config sha
        model_overrides["mixer_config"] = {**model_overrides["mixer_config"],
                                           "scan_backend": getattr(args, "scan_backend", "auto")}
    architecture = variant["architecture"]
    run_cfg = {"schema": RUN_SCHEMA, "variant": args.variant, "learning_rate": args.lr, "architecture": architecture,
               "model": model_overrides, "training": training, "encoder_id": args.encoder_id,
               "split_sha256": inputs["split_sha256"], "dev_subset_proof": inputs["proof"]["derived"],
               "extraction_map_sha256": inputs["extraction_map_sha256"],
               "training_defaults_sha256": _sha(DEFAULTS),
               "protocol_sha256": _sha(args.protocol), "cache_manifest_sha256": _sha(args.cache_manifest),
               "run_binding_sha256": getattr(args, "run_binding_sha256", None),
               "deviation_authorization": (
                   "TV3 2026-11-20: Chạy ngay, ghi sai lệch như M1" if args.allow_unsigned_deviation else None
               ),
               "deviations": ([
                   "19-S3 was not signed by both people before this labelled T1 run (TV3 approval 2026-11-20)",
                   "T1 learning rate selected by its own repeat-0 pilot, not the proposed shared P1-cls pilot",
                   "TV2 dev-only handoff re-pinned through the P1-P4 dev-subset proof",
               ] if args.allow_unsigned_deviation else []),
               "protocol_status": "unsigned_deviation" if args.allow_unsigned_deviation else "signed",
               "comparison_scope": "supplementary_descriptive" if args.variant == "T1-orig" else "primary"}
    config_sha = hashlib.sha256(json.dumps(run_cfg, sort_keys=True).encode()).hexdigest()
    from wsi_ai.tasks.splits import test_set_sha256

    ctx = CVContext(
        task=inputs["task"], dataset=inputs["dataset"], processed_dir=args.processed_dir,
        selectors=(FeatureSelector(encoder_id=args.encoder_id),), training_config=TrainingConfig(**training),
        architecture=architecture, model_overrides=MappingProxyType(model_overrides),
        extraction_ids=MappingProxyType(inputs["extraction_ids"]), encoder_roles=("primary",),
        cfg=MappingProxyType({
            "variant": args.variant, "config_sha256": config_sha,
            "cv_provenance": {"cv_split_sha256": inputs["split_sha256"], "test_set_sha256": test_set_sha256([]),
                              "eval_protocol_sha256": inputs["split"]["extra"]["eval_protocol_sha256"]},
        }),
        # No held-out id exists in any input (proof P3; load_inputs re-checks it), so the locked-test guard has nothing
        # to guard; "evaluate" only skips that read-only lock lookup, it never evaluates a held-out slide.
        test_policy="evaluate",
    )
    return ctx, run_cfg, config_sha


def cmd_train(args: argparse.Namespace) -> int:
    import torch

    from wsi_ai.runtime.gpu_session import gpu_session
    from wsi_ai.training.runner import CVUnitSpec, run_cv_unit

    inputs = load_inputs(args.pins_dir, args.split, args.extraction_map)
    if args.cache_manifest is None or not args.cache_manifest.is_file():
        raise RunError(EXIT_CONFIG, "cache_manifest_missing", "The K-04 cache manifest is required")
    if args.allow_unsigned_deviation:
        import yaml

        try:
            protocol = yaml.safe_load(args.protocol.read_bytes())
        except (OSError, yaml.YAMLError) as exc:
            raise RunError(EXIT_CONFIG, "protocol_unreadable", "The draft protocol cannot be read") from exc
        if not isinstance(protocol, dict) or protocol.get("schema") != "phase19-context-protocol/1" or protocol.get("status") != "proposed":
            raise RunError(EXIT_CONFIG, "protocol_state", "Unsigned deviation requires the proposed Phase 19 protocol")
        if (protocol.get("feature_cache") or {}).get("manifest_sha256") != _sha(args.cache_manifest):
            raise RunError(EXIT_INTEGRITY, "cache_changed", "The K-04 cache manifest differs from its pinned SHA")
    else:
        _protocol, protocol_sha = load_phase19_protocol(
            args.protocol, inputs, cache_manifest=args.cache_manifest,
            variant=args.variant, lr=args.lr, units=args.units,
        )
        is_selector_pilot = args.variant == "P1-cls" and args.units == "pilot"
        if is_selector_pilot:
            if args.binding is not None:
                raise RunError(EXIT_CONFIG, "pilot_binding", "The P1-cls selector pilot must not use a prior binding")
        else:
            binding, binding_sha = _verify_binding(
                args.binding, protocol_sha=protocol_sha, inputs=inputs, cache_manifest=args.cache_manifest,
                variant=args.variant, lr=args.lr,
            )
            args.run_binding_sha256 = binding_sha
            if binding.get("kaggle_image") != os.environ.get("KAGGLE_DOCKER_IMAGE"):
                raise RunError(EXIT_INTEGRITY, "binding_image", "Run binding Kaggle image differs from this session")
    units = select_units(inputs["units"], args.units, args.shard)
    ctx, run_cfg, config_sha = _context(inputs, args)
    vdir = args.run_dir / args.variant / _lr_tag(args.lr)
    vdir.mkdir(parents=True, exist_ok=True)
    cfg_path = vdir / "run_config.json"
    if cfg_path.exists():
        prior = json.loads(cfg_path.read_text(encoding="utf-8"))
        if prior.get("config_sha256") != config_sha:
            raise RunError(EXIT_INTEGRITY, "resume_mismatch", "the run dir holds another configuration")
    else:
        cfg_path.write_text(json.dumps({**run_cfg, "config_sha256": config_sha}, indent=1, sort_keys=True) + "\n")
    env = environment()
    shard_tag = (args.shard or "0/1").replace("/", "of")
    (vdir / f"environment.{shard_tag}.json").write_text(json.dumps(env, indent=1, sort_keys=True) + "\n")
    done = skipped = 0
    started = time.time()
    with gpu_session(device=args.device, mode=args.gpu_lease, holder_kind="cli", holder_id=f"run_context_cv:{os.getpid()}",
                     purpose="cv_training", wait_s=60.0, min_free_bytes=int(args.min_free_vram_gib * 1024**3)) as session:
        ctx = dataclasses.replace(ctx, lease=session.lease)
        for u in units:
            unit_dir = vdir / f"r{u['repeat']}f{u['fold']}"
            if (unit_dir / "report.json").is_file() and (unit_dir / "oof.json").is_file():
                skipped += 1
                continue
            if args.budget_h and (time.time() - started) / 3600 > args.budget_h:
                _emit({"status": "budget_reached", "done": done, "skipped": skipped})
                break
            spec = CVUnitSpec(variant=args.variant, repeat=u["repeat"], fold=u["fold"], train_ids=u["train"],
                              inner_val_ids=u["inner_val"], outer_val_ids=u["outer_val"], seed=u["seed"],
                              learning_rate=args.lr, model_id=f"cv_{args.variant.lower().replace('-', '_')}_r{u['repeat']}f{u['fold']}",
                              unit_dir=unit_dir)
            measure_cuda = args.device.startswith("cuda") and torch.cuda.is_available()
            if measure_cuda:
                torch.cuda.synchronize()
                torch.cuda.reset_peak_memory_stats()
            result = run_cv_unit(spec, ctx, log=lambda m: None)
            resource = {"schema": "context-cv-resource/1.0", "variant": args.variant,
                        "unit": f"r{u['repeat']}f{u['fold']}", "unit_seconds": result.unit_seconds,
                        "epoch_seconds": result.epoch_seconds, "epochs_completed": len(result.report["history"]),
                        "max_instances_train": ctx.training_config.max_instances_train}
            if measure_cuda:
                torch.cuda.synchronize()
                resource.update({"gpu_name": torch.cuda.get_device_name(),
                                 "peak_allocated_mib": round(torch.cuda.max_memory_allocated() / 2**20, 1),
                                 "peak_reserved_mib": round(torch.cuda.max_memory_reserved() / 2**20, 1),
                                 "total_mib": round(torch.cuda.get_device_properties(0).total_memory / 2**20, 1)})
            (unit_dir / "resource.json").write_text(json.dumps(resource, indent=1, sort_keys=True) + "\n")
            (unit_dir / "oof.json").write_text(json.dumps(result.oof_rows, indent=1, sort_keys=True) + "\n")
            done += 1
            m = result.report["metrics"]["outer_val"] or {}
            _emit({"unit": f"r{u['repeat']}f{u['fold']}", "outer_val_auroc": m.get("macro_auroc"),
                   "best_epoch": result.best_epoch, "epoch_s": result.epoch_seconds, "unit_s": round(result.unit_seconds, 1)})
    _emit({"status": "ok", "variant": args.variant, "lr": args.lr, "done": done, "skipped": skipped,
           "gpu": env["gpu_name"], "protocol_status": run_cfg["protocol_status"]})
    return EXIT_OK


# --------------------------------------------------------------------------------------------------------------------
# analyze / pilot
# --------------------------------------------------------------------------------------------------------------------
def _completed(vdir: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    oof, reports = [], []
    for unit_dir in sorted(p for p in vdir.glob("r*f*") if p.is_dir()):
        if (unit_dir / "report.json").is_file() and (unit_dir / "oof.json").is_file():
            oof.extend(json.loads((unit_dir / "oof.json").read_text()))
            reports.append(json.loads((unit_dir / "report.json").read_text()))
    return oof, reports


def cmd_analyze(args: argparse.Namespace) -> int:
    from wsi_ai.evaluation.cv_analysis import summarize_cv

    inputs = load_inputs(args.pins_dir, args.split, args.extraction_map)
    vdir = args.run_dir / args.variant / _lr_tag(args.lr)
    oof, reports = _completed(vdir)
    if not reports:
        raise RunError(EXIT_CONFIG, "no_units", "no completed unit in the run dir")
    run_cfg = json.loads((vdir / "run_config.json").read_text(encoding="utf-8"))
    folds = [u for u in inputs["units"]]
    ratio = sum(len(u["outer_val"]) / (len(u["train"]) + len(u["inner_val"])) for u in folds) / len(folds)
    unit_reports = [{"repeat": r["unit"]["repeat"], "fold": r["unit"]["fold"], "best_epoch": r["best_epoch"],
                     "stopped_early": r["stopped_early"], "epoch_seconds": r["epoch_seconds"]} for r in reports]
    summary = summarize_cv(oof, class_names=inputs["task"].class_names, ratio=ratio,
                           label=f"{args.variant} {run_cfg['architecture']} on phikon_v2 (dev-only CV, {run_cfg['protocol_status']})",
                           variant=args.variant, unit_reports=unit_reports)
    summary["n_units_completed"] = len(reports)
    summary["n_units_expected"] = len(folds)
    summary["honesty"] = (
        "CV model-selection estimate on the 120 development slides; no held-out slide was used; "
        + ("protocol deviation: 19-S3 unsigned, T1-specific lr pilot, dev-subset re-pin"
           if run_cfg["protocol_status"] == "unsigned_deviation" else "signed Phase 19 protocol")
    )
    summary["protocol_sha256"] = run_cfg["protocol_sha256"]
    summary["cache_manifest_sha256"] = run_cfg["cache_manifest_sha256"]
    out = vdir / "summary.json"
    out.write_text(json.dumps(summary, indent=1, sort_keys=True, default=str) + "\n")
    auc = (summary.get("metrics") or {}).get("roc_auc") or {}
    _emit({"variant": args.variant, "lr": args.lr, "units": f"{len(reports)}/{len(folds)}",
           "macro_auroc_mean": auc.get("mean"), "ci95": auc.get("ci95"), "summary": str(out)})
    return EXIT_OK


def cmd_pilot(args: argparse.Namespace) -> int:
    if args.variant != "P1-cls":
        raise RunError(EXIT_CONFIG, "pilot_variant", "The shared learning rate can only be selected by P1-cls")
    inputs = load_inputs(args.pins_dir, args.split, args.extraction_map)
    protocol, protocol_sha = load_phase19_protocol(
        args.protocol, inputs, cache_manifest=args.cache_manifest,
        variant="P1-cls", lr=LR_GRID[0], units="pilot",
    )
    means, arm_hashes, evidence_sha = _pilot_evidence(args.run_dir)
    for lr in LR_GRID:
        config_path = args.run_dir / "P1-cls" / _lr_tag(lr) / "run_config.json"
        run_cfg = json.loads(config_path.read_text(encoding="utf-8"))
        if (run_cfg.get("protocol_sha256") != protocol_sha
                or run_cfg.get("cache_manifest_sha256") != _sha(args.cache_manifest)
                or run_cfg.get("split_sha256") != inputs["split_sha256"]
                or run_cfg.get("training_defaults_sha256") != _sha(DEFAULTS)):
            raise RunError(EXIT_INTEGRITY, "pilot_pin_mismatch", "P1-cls pilot arms do not share the registered pins")
    lo, hi = LR_GRID
    chosen = lo if abs(means[hi] - means[lo]) <= LR_TIE or means[lo] >= means[hi] else hi
    record = {"schema": "context-cv-pilot/1.0", "variant": "P1-cls",
              "rule": "higher mean fold ROC-AUC on repeat 0; |delta| <= 0.005 takes 1e-4 (signed 19-S3)",
              "mean_fold_auroc": {f"{k:g}": v for k, v in means.items()}, "chosen_lr": chosen,
              "arm_sha256": arm_hashes, "pilot_evidence_sha256": evidence_sha,
              "protocol_sha256": protocol_sha, "split_sha256": inputs["split_sha256"],
              "cache_manifest_sha256": _sha(args.cache_manifest),
              "training_defaults_sha256": _sha(DEFAULTS)}
    (args.run_dir / args.variant / "pilot.json").write_text(json.dumps(record, indent=1, sort_keys=True) + "\n")
    _emit(record)
    return EXIT_OK


def cmd_bind(args: argparse.Namespace) -> int:
    inputs = load_inputs(args.pins_dir, args.split, args.extraction_map)
    protocol, protocol_sha = load_phase19_protocol(args.protocol, inputs, cache_manifest=args.cache_manifest)
    binding = _make_binding(args.run_dir, protocol, protocol_sha, args.cache_manifest, inputs["split_sha256"])
    for lr in LR_GRID:
        config_path = args.run_dir / "P1-cls" / _lr_tag(lr) / "run_config.json"
        run_cfg = json.loads(config_path.read_text(encoding="utf-8"))
        if (run_cfg.get("protocol_sha256") != protocol_sha
                or run_cfg.get("variant") != "P1-cls"
                or float(run_cfg.get("learning_rate", -1)) != lr
                or run_cfg.get("architecture") != "context_mil"
                or run_cfg.get("cache_manifest_sha256") != binding["cache_manifest_sha256"]
                or run_cfg.get("split_sha256") != inputs["split_sha256"]
                or run_cfg.get("training_defaults_sha256") != _sha(DEFAULTS)):
            raise RunError(EXIT_INTEGRITY, "pilot_pin_mismatch", "P1-cls pilot arms do not share the registered pins")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(binding, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    _emit({"status": "binding_ready", "selected_learning_rate": binding["selected_learning_rate"],
           "pilot_evidence_sha256": binding["pilot_evidence_sha256"], "binding_sha256": _sha(args.out)})
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("train", "analyze", "pilot", "bind"):
        p = sub.add_parser(name)
        p.add_argument("--pins-dir", type=Path, required=True, help="derive_dev_pins.py --out-dir")
        p.add_argument("--split", type=Path, required=True, help="the handoff cv_split_v1.json the proof checked")
        p.add_argument("--extraction-map", type=Path, default=None,
                       help="map-extractions output: use the re-hosted (recomputed) extraction ids")
        p.add_argument("--run-dir", type=Path, required=True)
        if name != "bind":
            p.add_argument("--variant", choices=sorted(VARIANTS), required=True)
        if name not in ("pilot", "bind"):
            p.add_argument("--lr", type=float, required=True, choices=LR_GRID)
        if name in ("train", "pilot", "bind"):
            p.add_argument("--protocol", type=Path, required=True, help="signed protocol or recorded unsigned-deviation draft")
            p.add_argument("--cache-manifest", type=Path, required=True, help="mounted K-04 k04_manifest.json")
        if name == "train":
            p.add_argument("--allow-unsigned-deviation", action="store_true",
                           help="TV3-authorized dev-only run before 19-S3; records the deviation in every run")
            p.add_argument("--processed-dir", type=Path, required=True, help="feature caches (wsi-feat-phikon2-dev)")
            p.add_argument("--encoder-id", default="phikon_v2")
            p.add_argument("--units", default="all", help="all | pilot (repeat 0) | r0f0,r1f2,...")
            p.add_argument("--binding", type=Path, default=None, help="committed P1-cls selector binding for signed CV")
            p.add_argument("--shard", default=None, help="i/n: this process runs every n-th selected unit")
            p.add_argument("--device", default="auto")
            p.add_argument("--scan-backend", choices=SCAN_BACKENDS, default="auto",
                           help="Mamba variants only: kernel on Kaggle (fails fast without mamba_ssm), reference on CPU")
            p.add_argument("--gpu-lease", choices=("auto", "on", "off"), default="auto")
            p.add_argument("--min-free-vram-gib", type=float, default=2.0)
            p.add_argument("--budget-h", type=float, default=None, help="stop before a new unit after this many hours")
        if name == "bind":
            p.add_argument("--out", type=Path, required=True, help="write the binding for review and commit before CV")
    args = ap.parse_args(argv)
    for name in ("pins_dir", "split", "run_dir", "processed_dir", "extraction_map", "protocol", "cache_manifest", "binding", "out"):
        v = getattr(args, name, None)
        if v is not None and not v.is_absolute():
            ap.error(f"--{name.replace('_', '-')} must be an absolute path")
    try:
        return {"train": cmd_train, "analyze": cmd_analyze, "pilot": cmd_pilot, "bind": cmd_bind}[args.cmd](args)
    except RunError as exc:
        _emit({"ok": False, "error": exc.error, "message": str(exc)})
        return exc.code


if __name__ == "__main__":
    sys.exit(main())
