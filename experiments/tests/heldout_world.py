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

import hashlib
import json
import shutil
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from site_cohort_fixtures import ABLATION_VARIANTS, SYNTHETIC_V0_MODEL_ID, load_task_dataset, run_ablation_world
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
from wsi_ai.models.checkpoint import read_contract
from wsi_ai.models.model_card import build_synthetic_card

from cv_common import QC_REQUIRED_COLUMNS

DEPLOYED_VARIANT = "V4"
FROZEN_FILES = ("frozen_set.json", "frozen_set.json.sha256")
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

