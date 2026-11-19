#!/usr/bin/env python3
"""CV 5x3 for the Phase 20B MambaMIL variants on Phikon-v2 features, on the TV2 dev-only handoff (owner HungPham-VNU).

Why a separate runner: ``run_cv.py`` / ``run_ablation.py`` bind every input to the 150-slide label table, the frozen
split loader needs held-out rows, and the pre-registration chain (19-S3) is not signed yet. The user decided on
2026-11-14 to run the full CV now as a **recorded protocol deviation** and to re-pin the inputs through the dev-subset
proof (``wsi_ai.datasets.dev_subset``). Everything that decides a number is the shared Phase 7/9 seam:
``wsi_ai.training.runner.run_cv_unit`` (one ``run_training`` call per unit: AdamW, the ``train_paper_defaults.yaml``
recipe, early stopping on the inner validation set, inverse-frequency class weights, the 8192-instance training
subsample), the frozen folds and unit seeds of ``cv_split_v1.json`` (the handoff copy, proven by P4) and
``wsi_ai.evaluation.cv_analysis.summarize_cv`` for the corrected 95 % CI. Only the model differs:
the shared ``context_mil`` base (19-S2b, ADR-74) with the Hilbert-ordered ``mamba`` mixer (``ContextMambaMixer``);
the earlier ``context_mil_stub`` is no longer used here (switched 2026-11-19, user decision).

Commands (all paths absolute; JSON on stdout; counts, statuses and sha256 only, never an identifier):

``train``    run the units of ``--variant`` at ``--lr`` (``--units all|pilot|r0f0,r1f3``; ``--shard i/n`` splits them
             between processes, e.g. one per GPU); a unit with a ``report.json`` is skipped (resume).
``analyze``  summarise the completed units of one ``--variant``/``--lr`` (per-unit and pooled ROC-AUC, corrected CI).
``pilot``    the pre-registered lr rule on repeat 0: higher mean fold ROC-AUC, ``|delta| <= 0.005`` takes 1e-4.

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
DEFAULTS = REPO / "experiments" / "configs" / "train_paper_defaults.yaml"
RUN_SCHEMA = "context-cv-run/1.0"
VARIANTS: dict[str, dict[str, Any]] = {  # 19-S3 draft R2: M1, M1-uni, M1-pe (architecture fixed, never tuned)
    "M1": {"direction": "bi", "positional_encoding": False},
    "M1-uni": {"direction": "uni", "positional_encoding": False},
    "M1-pe": {"direction": "bi", "positional_encoding": True, "pe_bands": 8},
}
MODEL_COMMON = {"hidden_dim": 256, "attention_dim": 128, "dropout": 0.25,  # 19-S3 draft R1: dropout 0.25
                "max_full_bag": 32768}  # ADR-74 D7 default; the largest dev bag has ~28k patches
ARCHITECTURE = "context_mil"  # the shared 19-S2b base (ADR-74) with the registered "mamba" mixer
LR_GRID = (1e-4, 5e-4)
LR_TIE = 0.005
EXIT_OK, EXIT_CONFIG, EXIT_INTEGRITY = 0, 2, 3


def _emit(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, indent=1, sort_keys=True), flush=True)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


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
    try:
        import mamba_ssm

        env["mamba_ssm"] = getattr(mamba_ssm, "__version__", "unknown")
    except Exception:  # noqa: BLE001
        env["mamba_ssm"] = None
    return env


# --------------------------------------------------------------------------------------------------------------------
# train
# --------------------------------------------------------------------------------------------------------------------
def _context(inputs: dict[str, Any], args: argparse.Namespace):
    from wsi_ai.training.bag_dataset import FeatureSelector
    from wsi_ai.training.runner import CVContext, load_training_defaults, merge_training_config
    from wsi_ai.training.trainer import TrainingConfig

    defaults = load_training_defaults(DEFAULTS)
    training, _ = merge_training_config(defaults, {"training": {"learning_rate": args.lr, "device": args.device}})
    mixer_config = {**VARIANTS[args.variant], "scan_backend": args.scan_backend}
    model_overrides = {**MODEL_COMMON, "mixer": "mamba", "mixer_config": mixer_config}
    run_cfg = {"schema": RUN_SCHEMA, "variant": args.variant, "learning_rate": args.lr, "architecture": ARCHITECTURE,
               "model": model_overrides, "training": training, "encoder_id": args.encoder_id,
               "split_sha256": inputs["split_sha256"], "dev_subset_proof": inputs["proof"]["derived"],
               "extraction_map_sha256": inputs["extraction_map_sha256"],
               "deviations": ["19-S3 pre-registration not signed by both people before this labelled CV (user 2026-11-14)",
                              "dev-subset re-pin of the TV2 dev-only handoff instead of the frozen 150-slide pins",
                              "the Mamba mixer joins the shared context_mil base through the ContextMambaMixer adapter "
                              "(mixer_config d_model = hidden_dim), not yet reviewed by TV3"]}
    config_sha = hashlib.sha256(json.dumps(run_cfg, sort_keys=True).encode()).hexdigest()
    from wsi_ai.tasks.splits import test_set_sha256

    ctx = CVContext(
        task=inputs["task"], dataset=inputs["dataset"], processed_dir=args.processed_dir,
        selectors=(FeatureSelector(encoder_id=args.encoder_id),), training_config=TrainingConfig(**training),
        architecture=ARCHITECTURE, model_overrides=MappingProxyType(model_overrides),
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
    from wsi_ai.runtime.gpu_session import gpu_session
    from wsi_ai.training.runner import CVUnitSpec, run_cv_unit

    inputs = load_inputs(args.pins_dir, args.split, args.extraction_map)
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
            result = run_cv_unit(spec, ctx, log=lambda m: None)
            (unit_dir / "oof.json").write_text(json.dumps(result.oof_rows, indent=1, sort_keys=True) + "\n")
            done += 1
            m = result.report["metrics"]["outer_val"] or {}
            _emit({"unit": f"r{u['repeat']}f{u['fold']}", "outer_val_auroc": m.get("macro_auroc"),
                   "best_epoch": result.best_epoch, "epoch_s": result.epoch_seconds, "unit_s": round(result.unit_seconds, 1)})
    _emit({"status": "ok", "variant": args.variant, "lr": args.lr, "done": done, "skipped": skipped,
           "scan_backend_requested": args.scan_backend, "gpu": env["gpu_name"]})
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
    folds = [u for u in inputs["units"]]
    ratio = sum(len(u["outer_val"]) / (len(u["train"]) + len(u["inner_val"])) for u in folds) / len(folds)
    unit_reports = [{"repeat": r["unit"]["repeat"], "fold": r["unit"]["fold"], "best_epoch": r["best_epoch"],
                     "stopped_early": r["stopped_early"], "epoch_seconds": r["epoch_seconds"]} for r in reports]
    summary = summarize_cv(oof, class_names=inputs["task"].class_names, ratio=ratio,
                           label=f"{args.variant} context_mil+mamba on phikon_v2 (dev-only CV, deviation)",
                           variant=args.variant, unit_reports=unit_reports)
    summary["n_units_completed"] = len(reports)
    summary["n_units_expected"] = len(folds)
    summary["honesty"] = ("CV model-selection estimate on the 120 development slides; protocol deviation "
                          "(19-S3 unsigned, dev-subset re-pin, Mamba adapter on the shared base not yet reviewed by TV3); "
                          "no held-out slide was used")
    out = vdir / "summary.json"
    out.write_text(json.dumps(summary, indent=1, sort_keys=True, default=str) + "\n")
    auc = (summary.get("metrics") or {}).get("roc_auc") or {}
    _emit({"variant": args.variant, "lr": args.lr, "units": f"{len(reports)}/{len(folds)}",
           "macro_auroc_mean": auc.get("mean"), "ci95": auc.get("ci95"), "summary": str(out)})
    return EXIT_OK


def cmd_pilot(args: argparse.Namespace) -> int:
    means = {}
    for lr in LR_GRID:
        _, reports = _completed(args.run_dir / args.variant / _lr_tag(lr))
        r0 = [r for r in reports if r["unit"]["repeat"] == 0]
        if len(r0) != 5:
            raise RunError(EXIT_CONFIG, "pilot_incomplete", f"lr {lr:g}: {len(r0)}/5 repeat-0 units completed")
        means[lr] = sum(float(r["metrics"]["outer_val"]["macro_auroc"]) for r in r0) / 5
    lo, hi = LR_GRID
    chosen = lo if abs(means[hi] - means[lo]) <= LR_TIE or means[lo] >= means[hi] else hi
    record = {"schema": "context-cv-pilot/1.0", "variant": args.variant, "rule": "higher mean fold ROC-AUC on repeat 0; "
              "|delta| <= 0.005 takes 1e-4 (19-S3 draft R1, Phase 7 amendment v2)",
              "mean_fold_auroc": {f"{k:g}": v for k, v in means.items()}, "chosen_lr": chosen}
    (args.run_dir / args.variant / "pilot.json").write_text(json.dumps(record, indent=1, sort_keys=True) + "\n")
    _emit(record)
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("train", "analyze", "pilot"):
        p = sub.add_parser(name)
        p.add_argument("--pins-dir", type=Path, required=True, help="derive_dev_pins.py --out-dir")
        p.add_argument("--split", type=Path, required=True, help="the handoff cv_split_v1.json the proof checked")
        p.add_argument("--extraction-map", type=Path, default=None,
                       help="map-extractions output: use the re-hosted (recomputed) extraction ids")
        p.add_argument("--run-dir", type=Path, required=True)
        p.add_argument("--variant", choices=sorted(VARIANTS), required=True)
        if name != "pilot":
            p.add_argument("--lr", type=float, required=True, choices=LR_GRID)
        if name == "train":
            p.add_argument("--processed-dir", type=Path, required=True, help="feature caches (wsi-feat-phikon2-dev)")
            p.add_argument("--encoder-id", default="phikon_v2")
            p.add_argument("--units", default="all", help="all | pilot (repeat 0) | r0f0,r1f2,...")
            p.add_argument("--shard", default=None, help="i/n: this process runs every n-th selected unit")
            p.add_argument("--device", default="auto")
            p.add_argument("--scan-backend", choices=("auto", "kernel", "reference"), default="auto")
            p.add_argument("--gpu-lease", choices=("auto", "on", "off"), default="auto")
            p.add_argument("--min-free-vram-gib", type=float, default=2.0)
            p.add_argument("--budget-h", type=float, default=None, help="stop before a new unit after this many hours")
    args = ap.parse_args(argv)
    for name in ("pins_dir", "split", "run_dir", "processed_dir", "extraction_map"):
        v = getattr(args, name, None)
        if v is not None and not v.is_absolute():
            ap.error(f"--{name.replace('_', '-')} must be an absolute path")
    try:
        return {"train": cmd_train, "analyze": cmd_analyze, "pilot": cmd_pilot}[args.cmd](args)
    except RunError as exc:
        _emit({"ok": False, "error": exc.error, "message": str(exc)})
        return exc.code


if __name__ == "__main__":
    sys.exit(main())
