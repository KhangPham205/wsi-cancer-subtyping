"""The synthetic Phase 16 held-out test world (16-08, Wave 0, R-40).

Every Phase 16 CLI test (``evaluate_test.py``, the held-out report, the model-card update) runs in a copy of the world
built here: a Phase-9-shaped ablation run under a tmp directory with

* the real Phase 9 chain on synthetic data (``run_ablation_world`` -> ``--stage cv`` -> ``--stage analyze`` ->
  ``--stage refit`` -> V1-V5 registered as trained-provenance copies, V4 with ``--deployed`` -> ``--stage freeze``),
* six registered members (V0 with a ``model-card/1.0`` card, V1-V5 with ``model-card/1.1`` cards) and the frozen set,
* fold checkpoints for V0 and V4, ``stats/{comparisons,table5}.json``, test-partition caches for every encoder, one
  slide per patient, and a QC CSV with ``site_id``, ``scanner_id``, ``mag_class`` and ``compression`` for every slide.

Everything here is SYNTHETIC and lives under tmp. ``trained_on_labeled_data`` provenance in this world is a fixture label
(see :func:`make_trained_provenance`); nothing it produces is evidence of classification performance. No helper reads or
writes the real ``data/eval_locks/``, ``experiments/runs/``, ``docs/vision-heldout-report.md`` or the registered model
cards; :func:`snapshot_real_state` and :func:`guard_real_state` prove that after the fact.
"""

from __future__ import annotations

import contextlib
import copy
import hashlib
import json
import os
import shutil
import subprocess
from collections.abc import Iterator, Mapping
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml
from cv_common import QC_REQUIRED_COLUMNS
from site_cohort_fixtures import (
    ABLATION_VARIANTS,
    SYNTHETIC_V0_MODEL_ID,
    load_task_dataset,
    run_ablation_world,
)
from test_ablation import (
    ANALYSIS_ARGS,
    REFIT_SET,
    ablation_run_dirs,
    document_task,
    point_env,
    register_args,
    run_quiet,
    run_quiet_register,
    trained_copy,
    unbound_temperature,
)
from wsi_ai.models.checkpoint import PROVENANCE_TRAINED, read_contract
from wsi_ai.models.model_card import build_synthetic_card

DEPLOYED_VARIANT = "V4"
FROZEN_FILES = ("frozen_set.json", "frozen_set.json.sha256")
PLAN_NAME = "heldout_eval.yaml"
#: ``fold_models`` variants of the plan (D-10): the checkpoints a fold-stability run scores.
FOLD_VARIANTS = ("V0", "V4")
#: ``scanner_id`` of each synthetic site (three scanners over the six development sites, a fourth for the test sites).
SCANNER_OF_SITE = {"S00": "SCN-A", "S01": "SCN-A", "S02": "SCN-B", "S03": "SCN-B", "S04": "SCN-C", "S05": "SCN-C"}


def sha256_of(path: Path | str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_json(path: Path | str) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


# ----------------------------------------------------------------------------------------------- the world
def write_qc_csv(world: SimpleNamespace, path: Path) -> Path:
    """``slides_qc.csv`` with the D-43 columns for every slide of ``world`` (``scanner_id`` from the site table)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [",".join(QC_REQUIRED_COLUMNS)]
    for i, sample in enumerate(world.dataset.samples):
        cells = {
            "slide_id": sample.slide_id,
            "split": sample.split or "",
            "site_id": sample.site_id or "",
            "mpp_x": "0.25",
            "mag_class": (sample.extra or {}).get("mag_class", "40x"),
            "scanner_id": SCANNER_OF_SITE.get(sample.site_id or "", "SCN-D"),
            "scan_year": str(2010 + i % 3),
            "compression": (sample.extra or {}).get("compression", "JPEG"),
            "est_tissue_patches": "100",
            "qc_status": "ok",
        }
        lines.append(",".join(cells[c] for c in QC_REQUIRED_COLUMNS))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _register_v0_card(world: SimpleNamespace) -> None:
    """Give the registered V0 checkpoint of the synthetic world a ``model-card/1.0`` card (Phase 7 builder).

    The world registers V0 as a bare checkpoint; Phase 16 expects every registered member to carry a card. V0 is a
    synthetic fold checkpoint here, so the card is the minimal SYNTHETIC-TESTED one of ``build_synthetic_card``.
    """
    entry = world.models_dir / SYNTHETIC_V0_MODEL_ID
    contract = read_contract(entry)
    card = build_synthetic_card(contract, contract_sha256=sha256_of(entry / "checkpoint.json"))
    (entry / "model_card.json").write_text(json.dumps(card, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def freeze_args(world: SimpleNamespace) -> list[str]:
    return [
        "--config", str(world.ablation_cfg_path), "--stage", "freeze", "--resume", world.ablation_run_dir.name,
        "--device", "cpu",
    ]


def _paths_of(world: SimpleNamespace, root: Path) -> dict[str, Any]:
    """The path attributes every Phase 16 test reads, derived from ``root`` and the ablation run directory."""
    run_dir = world.ablation_run_dir
    return {
        "root": root,
        "ablation_run_dir": run_dir,
        "frozen_set_path": run_dir / "refit" / FROZEN_FILES[0],
        "models_dir": root / "models",
        "processed_dir": root / "processed",
        "raw_dir": root / "raw",
        "split_path": world.out,
        "protocol_path": world.protocol_path,
        "qc_csv": root / "raw" / "qc" / "slides_qc.csv",
        "label_csv": world.labels_path,
        "registry_path": world.registry_path,
        "runs_dir": root,
        "locks_dir": root / "eval_locks",
    }


def build_heldout_world(root: Path | str) -> SimpleNamespace:
    """Build, under ``root``, the Phase-9-shaped world every Phase 16 test runs in (V4 deployed, six members, frozen).

    Self-contained: the ``WSI_*`` directories are pointed at ``root`` for the whole build (the ``point_env`` pattern), so
    calling it outside a test's autouse isolation can never reach the real ``data/`` tree. Returns a namespace with the
    paths of :func:`_paths_of`, the synthetic ``task``/``dataset``, ``encoders``, ``n_folds``, ``n_repeats``,
    ``test_ids``/``dev_ids`` and the deployed variant. Slow (minutes): build it once per session and copy it.
    """
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    with pytest.MonkeyPatch.context() as mp:
        point_env(mp, root)
        mp.setenv("WSI_DATA_DIR", str(root / "raw"))
        base = run_ablation_world(root, deployed_variant=DEPLOYED_VARIANT)
        document_task(base)  # a model card needs the task's public dataset block (still SYNTHETIC)
        cfg = base.ablation_cfg_path
        code, _, err = run_quiet(["--config", cfg, "--stage", "cv", "--device", "cpu"])
        assert code == 0, err[-3000:]
        (run_dir,) = ablation_run_dirs(root)
        code, _, err = run_quiet(
            ["--config", cfg, "--stage", "analyze", "--resume", run_dir.name, "--device", "cpu", *ANALYSIS_ARGS]
        )
        assert code == 0, err[-3000:]
        unbound_temperature(run_dir, *REFIT_SET)
        code, _, err = run_quiet(["--config", cfg, "--stage", "refit", "--resume", run_dir.name, "--device", "cpu"])
        assert code == 0, err[-3000:]
        models = root / "models"
        for variant in REFIT_SET:
            model_id = ABLATION_VARIANTS[variant]["refit_model_id"]
            trained = trained_copy(run_dir / "refit" / variant / "checkpoint" / model_id, root / f"trained_{variant}")
            extra = ["--deployed"] if variant == DEPLOYED_VARIANT else []
            code, _, err = run_quiet_register(register_args(run_dir, variant, trained, models, *extra))
            assert code == 0, f"register {variant}: {err[-3000:]}"

        world = SimpleNamespace(
            ablation_cfg_path=cfg, ablation_run_dir=run_dir, out=base.out, protocol_path=base.protocol_path,
            labels_path=base.labels_path, registry_path=base.registry_path,
        )
        world.__dict__.update(_paths_of(world, root))
        world.models_dir = models
        _register_v0_card(world)
        code, _, err = run_quiet(freeze_args(world))
        assert code == 0, err[-3000:]

        world.task_path = base.task_path
        world.task_id = base.task_id
        world.task, world.dataset = base.task, base.dataset
        world.encoders = base.encoders
        world.features_by_encoder = base.features_by_encoder
        world.n_folds, world.n_repeats = base.n_folds, base.n_repeats
        world.test_ids, world.dev_ids = base.test_ids, base.dev_ids
        world.ids = base.ids
        world.deployed_variant = DEPLOYED_VARIANT
        world.v0_model_id = SYNTHETIC_V0_MODEL_ID
        write_qc_csv(world, world.qc_csv)
    return world


#: ``world`` attributes that hold a path (remapped when a copy of the world moves).
_PATH_ATTRS = (
    "root", "ablation_cfg_path", "ablation_run_dir", "frozen_set_path", "models_dir", "processed_dir", "raw_dir",
    "split_path", "protocol_path", "qc_csv", "label_csv", "registry_path", "runs_dir", "locks_dir", "task_path",
    "labels_path", "out",
)


def relocate_world(world: SimpleNamespace, new_root: Path | str) -> SimpleNamespace:
    """A namespace like ``world`` whose paths all live under ``new_root`` (the copy of ``world.root``).

    The synthetic ``task``/``dataset`` are reloaded from the copy so no attribute points back into the template.
    """
    old, new = Path(world.root), Path(new_root).resolve()
    moved = SimpleNamespace(**{k: v for k, v in vars(world).items() if k not in ("task", "dataset")})
    for name in _PATH_ATTRS:
        value = getattr(world, name, None)
        if isinstance(value, Path):
            setattr(moved, name, new / value.relative_to(old))
    moved.task, moved.dataset = load_task_dataset(moved.task_path)
    return moved


def copy_heldout_world(template: SimpleNamespace, destination: Path | str) -> SimpleNamespace:
    """Copy the template world (symlinks preserved) to ``destination`` and return the relocated namespace."""
    destination = Path(destination)
    shutil.copytree(template.root, destination, symlinks=True)
    return relocate_world(template, destination)


# ----------------------------------------------------------------------------------------------- the plan
def _deep_merge(base: dict[str, Any], overrides: Mapping[str, Any]) -> dict[str, Any]:
    for key, value in overrides.items():
        if isinstance(value, Mapping) and isinstance(base.get(key), dict):
            _deep_merge(base[key], value)
        else:
            base[key] = copy.deepcopy(value)
    return base


def write_heldout_plan(world: SimpleNamespace, *, name: str = PLAN_NAME, **overrides: Any) -> Path:
    """Write a D-10-shaped ``heldout_eval.yaml`` for the copy ``world`` and return its path.

    File references are relative to the plan file (D-10), the pins are computed from the copy's own files, the
    ``bootstrap`` / ``ece_bins`` / ``wilson_alpha`` / ``fit_on_test`` keys equal the frozen protocol, and
    ``fold_models`` repeats and folds are derived from the split config. ``overrides`` deep-merge into the document
    (``bootstrap={"B": 200}`` keeps the other bootstrap keys); a ``None`` value removes the key. The plan is
    written to ``<world root>/<name>``; commit it with :func:`commit_world_repo` when a test needs the D-10 git check.
    """
    root = world.root
    plan_path = root / name
    protocol = yaml.safe_load(world.protocol_path.read_text(encoding="utf-8"))
    split = read_json(world.split_path)
    frozen = read_json(world.frozen_set_path)
    base = protocol.get("repeat_index_base", 0)
    n_folds, n_repeats = int(protocol["cv"]["n_folds"]), int(protocol["cv"]["n_repeats"])

    def rel(path: Path) -> str:
        return Path(os.path.relpath(path, plan_path.parent)).as_posix()

    document: dict[str, Any] = {
        "plan_version": 1,
        "kind": "vision_heldout",
        "task_id": world.task_id,
        "task_config": rel(world.task_path),
        "eval_protocol": rel(world.protocol_path),
        "eval_protocol_sha256": sha256_of(world.protocol_path),
        "cv_split": rel(world.split_path),
        "cv_split_sha256": sha256_of(world.split_path),
        "test_set_sha256": split["test"]["slide_ids_sha256"],
        "qc_csv": rel(world.qc_csv),
        "ablation_run_id": world.ablation_run_dir.name,
        "ablation_frozen_set_sha256": sha256_of(world.frozen_set_path),
        "members": {
            "frozen_variants": list(frozen["variants"]),
            "deployed_model_id": frozen["deployed_model_id"],
            "registered": "must_alias_frozen",
            "fold_models": {
                "variants": list(FOLD_VARIANTS),
                "repeats": list(range(base, base + n_repeats)),
                "folds": list(range(n_folds)),
            },
            "seed_refits": {"enabled": True, "variant": DEPLOYED_VARIANT, "seeds": [3337, 3338], "max_hours": 3.0},
        },
        "inference": {"device": "cpu", "instance_chunk_size": 16384, "parity_tolerance_logit": 1.0e-3},
        "metrics": {
            "positive_class_for_auc": "LUSC",
            "decision_rule": "argmax",
            "bootstrap": {
                "B": protocol["bootstrap"]["B"], "seed": protocol["bootstrap"]["seed"], "ci": "percentile",
                "stratify_by": "class", "cluster_by": "patient_key",
            },
            "wilson_alpha": protocol["alpha"],
            "ece_bins": dict(protocol["ece_bins"]),
        },
        "calibration": {"temperature_source": "checkpoint", "fit_on_test": not protocol["calibration"]["never_fit_on_test"]},
        "strata": ["site_id", "scanner_id", "mag_class", "compression"],
        "comparisons": {
            "family": "descriptive",
            "tests": ["paired_delta_auc_bootstrap", "mcnemar_exact"],
            "pairs": [
                {"id": "T-H1", "a": "V4", "b": "V3"},
                {"id": "T-H2", "a": "V3", "b": "from_phase9_h2_comparator"},
                {"id": "T-H3", "a": "V4", "b": "V0"},
                {"id": "T-D1", "a": "V1", "b": "V2"},
                {"id": "T-D2", "a": "V5", "b": "V4"},
            ],
        },
        "attention": {
            "variants": list(FOLD_VARIANTS),
            "randomisation": {
                "levels": {"attention_head": "attention_uv", "encoder_and_head": "instance_encoder"},
                "seeds": [1337, 1338, 1339, 1340, 1341],
                "flag_median_abs_rho_ge": 0.5,
                "flag_level": "encoder_and_head",
            },
            "deletion": {
                "q_percent": [1, 5, 10, 20], "random_draws": 20, "seed": 1337,
                "score": "predicted_class_probability_raw",
            },
            "stability": {"fold": True, "seed": True, "topk_fraction": 0.10},
            "channel_gate_summary": True,
        },
        "shortcut_review_trigger": {"test_roc_auc_gt": 0.95},
    }
    removed = [key for key, value in overrides.items() if value is None]
    _deep_merge(document, {key: value for key, value in overrides.items() if value is not None})
    for key in removed:
        document.pop(key, None)
    plan_path.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    return plan_path


# ----------------------------------------------------------------------------------------------- the git repo
_GIT = ["git", "-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid", "-c", "commit.gpgsign=false"]


def commit_world_repo(world: SimpleNamespace, files: list[Path]) -> None:
    """Make the world copy a git repo, point ``WSI_REPO_ROOT`` at it and commit exactly ``files`` (the ``init_repo`` pattern).

    ``src/ai/wsi_ai`` and ``experiments`` are created so ``wsi_ai.runtime.paths.repo_root`` accepts the tmp root. The
    git argv is a fixed list (no shell, no caller text) with a throwaway identity. ``world.monkeypatch`` (set by the
    ``heldout_world`` fixture) carries the env change so it is undone with the test.
    """
    root = world.root
    (root / "src" / "ai" / "wsi_ai").mkdir(parents=True, exist_ok=True)
    (root / "experiments").mkdir(exist_ok=True)
    relative = [str(Path(p).resolve().relative_to(root)) for p in files]
    subprocess.run([*_GIT, "init", "-q"], cwd=root, check=True, capture_output=True)
    subprocess.run([*_GIT, "add", "--", *relative], cwd=root, check=True, capture_output=True)
    subprocess.run([*_GIT, "commit", "-q", "-m", "fixture"], cwd=root, check=True, capture_output=True)
    world.monkeypatch.setenv("WSI_REPO_ROOT", str(root))


def git_status(world: SimpleNamespace, *paths: Path) -> str:
    """``git status --porcelain`` of the world repo, limited to ``paths`` when given."""
    relative = [str(Path(p).resolve().relative_to(world.root)) for p in paths]
    argv = [*_GIT, "status", "--porcelain", *(["--", *relative] if relative else [])]
    return subprocess.run(argv, cwd=world.root, check=True, capture_output=True, text=True).stdout


# ----------------------------------------------------------------------------------------------- trained provenance
def _checkpoint_dirs(world: SimpleNamespace) -> list[Path]:
    """Every checkpoint directory of the world that a trained-provenance member scorer may load: the registered
    members, the refit checkpoints of the ablation run and the fold checkpoints of the fold-stability variants."""
    frozen = read_json(world.frozen_set_path)
    dirs = [world.models_dir / member["model_id"] for member in frozen["variants"].values()]
    run_dir = world.ablation_run_dir
    dirs += sorted((run_dir / "refit").glob("*/checkpoint/*"))
    for variant in FOLD_VARIANTS:
        dirs += sorted((run_dir / "variants" / variant / "cv").glob("*/checkpoint/*"))
    return [d for d in dirs if (d / "checkpoint.json").is_file()]


def make_trained_provenance(world: SimpleNamespace) -> SimpleNamespace:
    """Relabel every checkpoint of the tmp world ``trained_on_labeled_data`` and re-freeze the set.

    FIXTURE LABEL ONLY. The weights are the untouched synthetic ones; only ``checkpoint.json``'s provenance word changes,
    so the Phase 16 code paths that treat synthetic and trained checkpoints differently (a first unlock needs
    ``--confirm-unlock``; ``--allow-synthetic-fixture`` is not in play) can be exercised in a tmp tree (RESEARCH Q5,
    Pitfall 10). The result is never evidence of anything and nothing here may be written outside the tmp world: the
    function refuses a world inside the source checkout.

    Registered members, refit checkpoints and V0/V4 fold checkpoints are relabelled; the V0 card is left as the
    synthetic one it was registered with (a fold checkpoint has no refit block, so no trained card can be built for it).
    The frozen set is a pure function of the registry, so it is deleted and rewritten by ``--stage freeze`` (never edited).
    Returns ``changed`` (number of ``checkpoint.json`` files rewritten) and the new frozen-set sha256.
    """
    _require_tmp(world.root)
    changed = 0
    for directory in _checkpoint_dirs(world):
        path = directory / "checkpoint.json"
        contract = json.loads(path.read_text(encoding="utf-8"))
        if contract.get("provenance") == PROVENANCE_TRAINED:
            continue
        contract["provenance"] = PROVENANCE_TRAINED
        path.write_text(json.dumps(contract, indent=2), encoding="utf-8")
        changed += 1
    for name in FROZEN_FILES:
        (world.ablation_run_dir / "refit" / name).unlink(missing_ok=True)
    code, _, err = run_quiet(freeze_args(world))
    assert code == 0, err[-3000:]
    return SimpleNamespace(changed=changed, frozen_set_sha256=sha256_of(world.frozen_set_path))


def _require_tmp(path: Path) -> None:
    """Refuse to relabel anything inside the source checkout: a fixture label never leaves a temporary directory (T-16-18)."""
    resolved = Path(path).resolve()
    checkout = real_checkout_root()
    if resolved == checkout or checkout in resolved.parents:
        raise RuntimeError("make_trained_provenance only works on a world under a temporary directory.")


# ----------------------------------------------------------------------------------------------- the real-state guard
def real_checkout_root() -> Path:
    """The source checkout this file lives in, from ``__file__`` (never ``repo_root()``, which tests override)."""
    return Path(__file__).resolve().parents[2]


def _stat_listing(directory: Path) -> list[tuple[str, int, int]] | None:
    """``[(relative path, size, mtime_ns)]`` of every file under ``directory``; ``None`` when it does not exist."""
    if not directory.exists():
        return None
    entries = []
    for path in sorted(directory.rglob("*")):
        info = path.lstat()
        entries.append((path.relative_to(directory).as_posix(), info.st_size, info.st_mtime_ns))
    return entries


def snapshot_real_state(checkout_root: Path | str) -> dict[str, Any]:
    """What a Phase 16 test must never change in the SOURCE checkout ``checkout_root`` (T-16-17).

    * ``eval_locks``: the listing of ``data/eval_locks/`` with sizes and mtimes (``None`` = absent, and absent stays absent);
    * ``runs``: the top-level entries of ``experiments/runs/`` and their mtimes;
    * ``report``: the sha256 of ``docs/vision-heldout-report.md`` (``None`` = absent);
    * ``model_cards``: the sha256 of every ``data/models/checkpoints/*/model_card.json``.
    """
    root = Path(checkout_root)
    runs = root / "experiments" / "runs"
    report = root / "docs" / "vision-heldout-report.md"
    cards = root / "data" / "models" / "checkpoints"
    return {
        "eval_locks": _stat_listing(root / "data" / "eval_locks"),
        "runs": None if not runs.is_dir() else {p.name: p.lstat().st_mtime_ns for p in sorted(runs.iterdir())},
        "report": sha256_of(report) if report.is_file() else None,
        "model_cards": (
            {p.parent.name: sha256_of(p) for p in sorted(cards.glob("*/model_card.json"))} if cards.is_dir() else {}
        ),
    }


def _changed_keys(before: Mapping[str, Any], root: Path) -> list[str]:
    after = snapshot_real_state(root)
    return sorted(key for key in before if before[key] != after[key])


@contextlib.contextmanager
def guard_real_state(checkout_root: Path | str | None = None) -> Iterator[dict[str, Any]]:
    """Fail (``AssertionError``) when the real held-out state of ``checkout_root`` changed inside the block.

    The check also runs when the block raised, so a failing test that moved the real state still says so.
    """
    root = Path(checkout_root) if checkout_root is not None else real_checkout_root()
    before = snapshot_real_state(root)
    try:
        yield before
    except BaseException:
        changed = _changed_keys(before, root)
        if changed:
            raise AssertionError(f"the test changed the real held-out state: {', '.join(changed)}") from None
        raise
    changed = _changed_keys(before, root)
    assert not changed, f"the test changed the real held-out state: {', '.join(changed)}"
