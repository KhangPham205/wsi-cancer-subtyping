"""Synthetic site-cohort fixtures shared by the Phase 7 suites (07-08).

Importable from both pytest suites (``src/ai/tests`` is on ``sys.path`` for ``src/ai`` and, through
``experiments/tests/conftest.py``, for ``experiments``). Everything here is SYNTHETIC: ids are
``SYNPAT-<site>-<class><n>`` patients and ``slide_`` ids derived from ``synthetic/...`` refs, nothing is a
TCGA identity, and nothing is evidence of classification performance.

Helpers
-------
``phase6_shaped_rows``     label rows with the Phase 6 shape (dev sites + whole test sites, a ``fold`` column).
``write_task``             labels CSV + task YAML (``dataset.cohort_id`` / ``label_csv_sha256`` / ``synthetic``).
``write_frozen_protocol``  a frozen ``eval-protocol/1.0`` built from the committed template fixture.
``write_registry``         a ``cohort-extractions/1.0`` pin file through the production writer.
``build_freeze_inputs``    task + dataset + frozen protocol + registry in one namespace.
``run_cv_world``           the 8-site D-17 cohort with pinned resnet-style caches for the ``run_cv`` suites
                           (``encoders=`` writes one cache per slide and encoder, 09-18).
``make_v2_protocol``       the pilot-G amendment of a frozen world (07-13): fake pilot run dir, v2 protocol, shared hparams.
``make_v3_protocol``       the refit-rule amendment of a v2 world (07-27): v3 protocol through ``record_refit_rule``.
``synthetic_refit_block``  the canonical ``cv.refit`` block with another guard (SYNTHETIC fixtures only);
                           ``PERMISSIVE_GUARD`` disables every check, ``IMPOSSIBLE_GUARD`` no refit can pass.
``write_v0_config``        a SYNTHETIC-TESTED V0 CV config (cpu, lease off, few epochs) for ``experiments/run_cv.py``.
``run_ablation_world``     the three-encoder sited world of Phase 9 (09-18): frozen primary and patient splits, a v3
                           protocol, a synthetic V0 reference CV run and registered V0, the ``cohort-features/1.0``
                           registry and a synthetic ``ablation.yaml`` for ``experiments/run_ablation.py``.

Tests that use a registry or caches pass ``tmp_path``: the autouse isolation fixture points
``WSI_SPLITS_DIR`` at ``tmp_path/"splits"`` and ``WSI_PROCESSED_DIR`` at ``tmp_path/"processed"``, which is
where these helpers write.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import yaml
from wsi_ai.datasets.cohort_batch import write_cohort_extractions
from wsi_ai.evaluation.refit_rule import canonical_refit_block
from wsi_ai.slide_identity import compute_slide_id
from wsi_ai.tasks.labels import LabeledDataset, load_labeled_dataset
from wsi_ai.tasks.task_config import TaskConfig, load_task_config

CLASSES = ("LUAD", "LUSC")
SYNTHETIC_TASK_ID = "synthetic_site_task"
ENCODER_ID = "resnet50_trunc_imagenet"
#: Patch-definition fingerprint of the pinned caches (the real resnet pilot value).
PATCH_FINGERPRINT = "527fffca099d25b1"
CSV_COLUMNS = (
    "slide_id", "slide_ref", "patient_id", "class_label", "split", "fold", "site_id", "mag_class", "compression",
)
#: Registry patch config (what a prepare run pins); runtime-only keys are dropped by the writer.
REGISTRY_PATCH_CONFIG = {"target_mpp": 0.5, "output_size": 256, "mpp_tolerance": 0.05, "min_patches": 50}
PREPARE_REPORT_SHA256 = "ab" * 32
#: Patch signature of the synthetic caches (``test_training_runner.PATCH_CFG``; the selector compares these keys).
PATCH_EXTRACTION = {
    "resolution_mode": "native_level", "output_width": 256, "output_height": 256,
    "target_mpp_x": None, "target_mpp_y": None, "native_level": 0,
}

_TESTS_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _TESTS_DIR.parents[2]
TEMPLATE_PROTOCOL = _TESTS_DIR / "fixtures" / "eval_protocol_template.yaml"
TRAIN_DEFAULTS = _REPO_ROOT / "experiments" / "configs" / "train_paper_defaults.yaml"


def _hex(*parts: str, n: int = 16) -> str:
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:n]


def default_pin(slide_id: str) -> str:
    """The deterministic synthetic extraction id of a slide."""
    return "ext_" + _hex("extraction", slide_id)


# --------------------------------------------------------------------------- rows
def phase6_shaped_rows(
    n_dev_sites: int = 10, n_test_sites: int = 2, per_class: int = 3, n_folds: int = 5
) -> list[dict[str, Any]]:
    """Phase 6-shaped label rows: dev sites ``S00..`` with a ``fold`` column, whole test sites ``T00..``.

    Every site holds ``per_class`` patients per class with one slide each; dev site ``i`` is in fold
    ``i % n_folds`` (2 sites per fold for 10 sites over 5 folds); test rows have ``split == test`` and an
    empty fold. ``mag_class`` and ``compression`` vary deterministically.
    """
    rows: list[dict[str, Any]] = []

    def add(site: str, index: int, split: str, fold: object) -> None:
        for cls in CLASSES:
            for p in range(per_class):
                rows.append(
                    {
                        "patient_id": f"SYNPAT-{site}-{cls}{p}",
                        "class_label": cls,
                        "site_id": site,
                        "split": split,
                        "fold": fold,
                        "mag_class": "20x" if (index + p) % 5 == 0 else "40x",
                        "compression": "J2K" if (index + p) % 4 == 0 else "JPEG",
                    }
                )

    for i in range(n_dev_sites):
        add(f"S{i:02d}", i, "train", i % n_folds)
    for j in range(n_test_sites):
        add(f"T{j:02d}", n_dev_sites + j, "test", "")
    return rows


def write_task(
    tmp: Path | str,
    rows: Sequence[Mapping[str, Any]],
    *,
    task_id: str = SYNTHETIC_TASK_ID,
    synthetic: bool = True,
    stem: str = "task",
) -> Path:
    """Write ``<stem>_labels.csv`` and ``<stem>.yaml`` under ``tmp``; return the task YAML path.

    The YAML declares ``dataset: {cohort_id, label_csv_sha256, synthetic}`` like the real cohort task
    (``synthetic: false`` makes :func:`wsi_ai.datasets.cohort_batch.is_real_cohort` true).
    """
    tmp = Path(tmp)
    tmp.mkdir(parents=True, exist_ok=True)
    lines = [",".join(CSV_COLUMNS)]
    for row in rows:
        ref = f"synthetic/{row['patient_id']}_s0.tif"
        cells = {
            "slide_id": compute_slide_id(ref),
            "slide_ref": ref,
            "patient_id": row["patient_id"],
            "class_label": row["class_label"],
            "split": row.get("split", ""),
            "fold": row.get("fold", ""),
            "site_id": row.get("site_id", ""),
            "mag_class": row.get("mag_class", ""),
            "compression": row.get("compression", ""),
        }
        lines.append(",".join("" if cells[c] is None else str(cells[c]) for c in CSV_COLUMNS))
    csv_path = tmp / f"{stem}_labels.csv"
    csv_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    sha = hashlib.sha256(csv_path.read_bytes()).hexdigest()
    task = {
        "task_id": task_id,
        "task_name": "Synthetic site cohort (SYNTHETIC fixture, not a performance claim)",
        "label_mapping": {"LUAD": 0, "LUSC": 1},
        "prediction_unit": "slide",
        "grouping": "patient",
        "dataset_manifest": csv_path.name,
        "dataset": {"cohort_id": "coh_" + sha[:16], "label_csv_sha256": sha, "synthetic": bool(synthetic)},
    }
    path = tmp / f"{stem}.yaml"
    path.write_text(yaml.safe_dump(task, sort_keys=False), encoding="utf-8")
    return path


def load_task_dataset(task_path: Path | str) -> tuple[TaskConfig, LabeledDataset]:
    task = load_task_config(task_path)
    return task, load_labeled_dataset(task.dataset_manifest, task, data_dir=None, require_files=False)


# --------------------------------------------------------------------------- protocol
def write_frozen_protocol(
    path: Path | str,
    task_path: Path | str,
    *,
    reduced: bool,
    n_folds: int = 3,
    n_repeats: int = 2,
    tweak: Any = None,
) -> Path:
    """A frozen ``eval-protocol/1.0`` for the task: the committed template filled and frozen.

    ``reduced`` swaps the ``cv`` block for the SYNTHETIC-TESTED reduced shape (``n_folds`` x ``n_repeats``,
    ``fold_columns [fold, null, ...]``); ``tweak(data)`` may edit the dict before it is written.
    """
    task = yaml.safe_load(Path(task_path).read_text(encoding="utf-8"))
    data = yaml.safe_load(TEMPLATE_PROTOCOL.read_text(encoding="utf-8"))
    data["status"] = "frozen"
    data["task_id"] = task["task_id"]
    data["cohort_id"] = task["dataset"]["cohort_id"]
    data["label_csv_sha256"] = task["dataset"]["label_csv_sha256"]
    data["training_defaults_sha256"] = hashlib.sha256(TRAIN_DEFAULTS.read_bytes()).hexdigest()
    data["repeat_index_base"] = 0
    if reduced:
        data["cv"]["n_folds"] = n_folds
        data["cv"]["n_repeats"] = n_repeats
        data["cv"]["fold_columns"] = ["fold"] + [None] * (n_repeats - 1)
    if tweak is not None:
        tweak(data)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return target


# --------------------------------------------------------------------------- registry
def write_registry(
    path: Path | str,
    dataset: LabeledDataset,
    *,
    cohort_id: str,
    pins: Mapping[str, str] | None = None,
    features: Mapping[str, str] | None = None,
    encoder_id: str = ENCODER_ID,
) -> SimpleNamespace:
    """Write ``cohort_extractions_v1.json`` (+ sidecar) through the production writer.

    ``pins`` overrides the extraction id per slide id, ``features`` the feature id; the defaults are
    deterministic synthetic ids. Returns ``path``, ``sha`` (file bytes), ``payload`` and ``pins``.
    """
    rows = []
    for sample in dataset.samples:
        sid = sample.slide_id
        rows.append(
            {
                "slide_id": sid,
                "partition": "test" if sample.split == "test" else "dev",
                "status": "ok",
                "extraction_id": (pins or {}).get(sid, default_pin(sid)),
                "feature_id": (features or {}).get(sid, "feat_" + _hex("feature", sid)),
                "patch_count": 20 + int(_hex("patches", sid, n=2), 16) % 10,
            }
        )
    report = {
        "task_id": dataset.task.task_id,
        "cohort_id": cohort_id,
        "dataset_sha256": dataset.sha256,
        "label_csv_sha256": dataset.sha256,
        "encoder_id": encoder_id,
        "tissue_config_key": "tissue_default",
        "patch_config": dict(REGISTRY_PATCH_CONFIG),
        "rows": rows,
    }
    target = Path(path)
    sha = write_cohort_extractions(report, target, prepare_report_sha256=PREPARE_REPORT_SHA256)
    assert sha is not None
    payload = json.loads(target.read_bytes())
    return SimpleNamespace(
        path=target, sha=sha, payload=payload, pins={s["slide_id"]: s["extraction_id"] for s in payload["slides"]}
    )


# --------------------------------------------------------------------------- one freeze input set
def build_freeze_inputs(
    tmp: Path | str,
    rows: Sequence[Mapping[str, Any]] | None = None,
    *,
    synthetic: bool = True,
    reduced: bool = False,
    tweak: Any = None,
    pins: Mapping[str, str] | None = None,
    features: Mapping[str, str] | None = None,
    make_features: Any = None,
) -> SimpleNamespace:
    """Task YAML, dataset, frozen protocol and registry for one freeze (default rows: the 5-fold fixture).

    ``make_features(dataset, pins)`` (optional) runs after the dataset is loaded and before the registry is
    written; it creates whatever the registry pins (feature caches) and returns ``{slide_id: feature_id}``.
    """
    tmp = Path(tmp)
    rows = list(rows) if rows is not None else phase6_shaped_rows()
    task_path = write_task(tmp, rows, synthetic=synthetic)
    task, dataset = load_task_dataset(task_path)
    protocol_path = write_frozen_protocol(tmp / "eval_protocol_frozen.yaml", task_path, reduced=reduced, tweak=tweak)
    protocol = yaml.safe_load(protocol_path.read_text(encoding="utf-8"))
    cohort_id = task.extra["dataset"]["cohort_id"]
    if make_features is not None:
        full_pins = {s.slide_id: (pins or {}).get(s.slide_id, default_pin(s.slide_id)) for s in dataset.samples}
        features = make_features(dataset, full_pins)
    registry = write_registry(
        tmp / "splits" / task.task_id / "cohort_extractions_v1.json",
        dataset,
        cohort_id=cohort_id,
        pins=pins,
        features=features,
    )
    return SimpleNamespace(
        tmp=tmp,
        rows=rows,
        task_path=task_path,
        labels_path=task.dataset_manifest,
        task=task,
        dataset=dataset,
        task_id=task.task_id,
        cohort_id=cohort_id,
        protocol_path=protocol_path,
        protocol=protocol,
        protocol_sha=hashlib.sha256(protocol_path.read_bytes()).hexdigest(),
        registry_path=registry.path,
        registry_sha=registry.sha,
        registry=registry.payload,
        pins=registry.pins,
        out=tmp / "splits" / task.task_id / "cv_split_v1.json",
        test_ids=sorted(s.slide_id for s in dataset.samples if s.split == "test"),
        dev_ids=sorted(s.slide_id for s in dataset.samples if s.split != "test"),
    )


# --------------------------------------------------------------------------- the freeze CLI
FREEZE_SCRIPT = _REPO_ROOT / "experiments" / "freeze_cv_split.py"


def run_freeze_cli(
    world: SimpleNamespace, *extra_args: str, cwd: Path | str | None = None
) -> subprocess.CompletedProcess[str]:
    """Run ``experiments/freeze_cv_split.py`` of THIS checkout in a fresh interpreter (worktree-safe).

    The child gets ``WSI_REPO_ROOT`` of this checkout and imports the same ``wsi_ai`` tree as the test
    process; the isolation variables of the autouse fixture are inherited through ``os.environ``.
    """
    import wsi_ai

    env = {
        **os.environ,
        "WSI_REPO_ROOT": str(_REPO_ROOT),
        "PYTHONPATH": str(Path(wsi_ai.__file__).resolve().parents[1]),
    }
    argv = [
        sys.executable, str(FREEZE_SCRIPT),
        "--task-config", str(world.task_path),
        "--protocol", str(world.protocol_path),
        "--extractions", str(world.registry_path),
        *extra_args,
    ]
    return subprocess.run(argv, capture_output=True, text=True, env=env, cwd=str(cwd or world.tmp), check=False)


# --------------------------------------------------------------------------- the run_cv world (D-17)
def run_cv_world(
    tmp: Path | str,
    *,
    n_sites: int = 8,
    n_test_sites: int = 2,
    n_folds: int = 3,
    epochs: int = 4,
    synthetic: bool = True,
    encoders: Sequence[tuple[str, int]] = ((ENCODER_ID, 16),),
    protocol_tweak: Any = None,
) -> SimpleNamespace:
    """The D-17 test cohort: ``n_sites`` sites x (3 LUAD + 3 LUSC patients, one slide each).

    ``n_test_sites`` whole sites are the held-out test (empty ``fold``); the dev sites are spread over
    ``n_folds`` folds (2 sites per fold for 6 dev sites over 3 folds). Every slide has a pinned,
    resnet-style feature cache (``encoder_id`` ``resnet50_trunc_imagenet``, dim 16, patch fingerprint
    ``527fffca099d25b1``) under ``tmp/processed``; two dev slides ALSO have a NEWER cache with another
    extraction id (``decoys``) so a consumer that follows the registry pins is distinguishable from one
    that takes the newest cache. The registry is ``tmp/splits/<task_id>/cohort_extractions_v1.json``.
    The frozen protocol uses the reduced D-13 shape (``n_folds`` x 2 repeats) and ``epochs`` is carried for
    the training configs of later plans.

    ``encoders`` (09-18) is ``((encoder_id, embedding_dim), ...)``: every slide gets one cache per encoder on its
    pinned extraction (same patch rows, one ``feature_id`` per encoder). The registry keeps pinning the FIRST
    encoder's feature id and only that encoder has decoy caches, so the default (one resnet encoder) is
    byte-identical to the earlier fixture. ``world.features_by_encoder`` maps ``encoder_id -> {slide_id: feature_id}``.
    ``protocol_tweak(data)`` edits the frozen protocol dict after the reduced-shape tweak.
    """
    import numpy as np
    from test_training_runner import (  # lazy: pulls torch-dependent test helpers
        T_NEW,
        write_cache,
    )

    tmp = Path(tmp)
    rows = phase6_shaped_rows(
        n_dev_sites=n_sites - n_test_sites, n_test_sites=n_test_sites, per_class=3, n_folds=n_folds
    )
    processed = tmp / "processed"
    rng = np.random.default_rng(0)
    decoys: dict[str, dict[str, str]] = {}
    encoders = tuple((str(enc), int(dim)) for enc, dim in encoders)
    first_encoder, first_dim = encoders[0]
    extra_encoder_features: dict[str, dict[str, str]] = {enc: {} for enc, _ in encoders[1:]}

    def make_features(dataset: LabeledDataset, pins: Mapping[str, str]) -> dict[str, str]:
        features: dict[str, str] = {}
        dev_slides = [s for s in dataset.samples if s.split != "test"]
        decoy_ids = {dev_slides[0].slide_id, dev_slides[-1].slide_id}
        for sample in dataset.samples:
            sid = sample.slide_id
            n = 12 + int(rng.integers(0, 8))
            features[sid] = write_cache(
                processed, sid, sample.label_index, rng, encoder_id=first_encoder, dim=first_dim, n=n,
                extraction_id=pins[sid], fingerprint=PATCH_FINGERPRINT,
            )
            if sid in decoy_ids:
                other = "ext_" + _hex("decoy", sid)
                decoys[sid] = {
                    "extraction_id": other,
                    "feature_id": write_cache(
                        processed, sid, sample.label_index, rng, encoder_id=first_encoder, dim=first_dim, n=n,
                        extraction_id=other, fingerprint=PATCH_FINGERPRINT, created_at=T_NEW,
                    ),
                }
            for enc, dim in encoders[1:]:  # after the decoy so the first encoder's random stream is unchanged
                extra_encoder_features[enc][sid] = write_cache(
                    processed, sid, sample.label_index, rng, encoder_id=enc, dim=dim, n=n,
                    extraction_id=pins[sid], fingerprint=PATCH_FINGERPRINT,
                )
        return features

    inputs = build_freeze_inputs(
        tmp, rows, synthetic=synthetic, reduced=True, tweak=_reduced_tweak(n_folds, protocol_tweak),
        make_features=make_features,
    )
    dataset = inputs.dataset
    features = {s["slide_id"]: s["feature_id"] for s in inputs.registry["slides"]}
    inputs.processed = processed
    inputs.features = features
    inputs.decoys = decoys
    inputs.encoders = encoders
    inputs.features_by_encoder = {first_encoder: features, **extra_encoder_features}
    inputs.encoder_id = first_encoder
    inputs.patch_fingerprint = PATCH_FINGERPRINT
    inputs.epochs = epochs
    inputs.n_folds = n_folds
    inputs.n_repeats = 2
    inputs.ids = [s.slide_id for s in dataset.samples]
    return inputs


def _reduced_tweak(n_folds: int, then: Any = None):
    def tweak(data: dict[str, Any]) -> None:
        data["cv"]["n_folds"] = n_folds
        if then is not None:
            then(data)

    return tweak


# --------------------------------------------------------------------------- v2 protocol and the V0 config (07-13)
def make_v2_protocol(world: SimpleNamespace, *, lr: float = 1e-4) -> SimpleNamespace:
    """Amend the frozen v1 protocol of ``world`` to v2 as ``run_cv.py --record-pilot-g`` would (07-13, D-12).

    Call it AFTER the freeze CLI ran: the fake pilot run (``<runs dir>/<stamp>_pilot_g_v0_<sha8>/``) holds the
    byte copy of the v1 protocol and a ``pilot-g/1.0`` summary naming the frozen split's file sha and test-set
    sha, then :func:`wsi_ai.evaluation.protocol.record_pilot_g` rewrites ``world.protocol_path`` as v2 and writes
    ``<tmp>/shared_hparams.yaml``. Returns ``path`` (the v2 protocol), ``shared_path``, ``pilot_dir``, ``v1_bytes``,
    ``v1_sha``, ``v2_sha``, ``split_sha`` and ``summary``.
    """
    from wsi_ai.evaluation.protocol import protocol_file_sha256, record_pilot_g
    from wsi_ai.runtime.paths import experiments_runs_dir

    assert world.out.is_file(), "freeze the split before amending the protocol"
    split_bytes = world.out.read_bytes()
    split_sha = hashlib.sha256(split_bytes).hexdigest()
    test_sha = json.loads(split_bytes)["test"]["slide_ids_sha256"]
    v1_bytes = world.protocol_path.read_bytes()
    v1_sha = hashlib.sha256(v1_bytes).hexdigest()
    runs = experiments_runs_dir()
    pilot_dir = runs / f"20260101-0000_pilot_g_v0_{v1_sha[:8]}"
    pilot_dir.mkdir(parents=True)
    (pilot_dir / "eval_protocol.yaml").write_bytes(v1_bytes)
    (pilot_dir / "pilot_g.json").write_text(
        json.dumps(
            {
                "schema": "pilot-g/1.0",
                "run_id": pilot_dir.name,
                "chosen_lr": lr,
                "cv_split_sha256": split_sha,
                "test_set_sha256": test_sha,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    shared_path = world.tmp / "shared_hparams.yaml"
    summary = record_pilot_g(world.protocol_path, pilot_dir, shared_hparams_out=shared_path)
    return SimpleNamespace(
        path=world.protocol_path, shared_path=shared_path, pilot_dir=pilot_dir, v1_bytes=v1_bytes, v1_sha=v1_sha,
        v2_sha=protocol_file_sha256(world.protocol_path), split_sha=split_sha, summary=summary,
    )


#: Guard with every check disabled (null thresholds, inner-val ROC-AUC not required): the 07-25 synthetic escape,
#: so a few-epoch SYNTHETIC refit always passes. Never valid for a real cohort (canonical block only).
PERMISSIVE_GUARD: dict[str, Any] = {
    "train_nll_margin_below_ln_k": None,
    "train_balanced_accuracy_min": None,
    "inner_val_auroc_required": False,
    "inner_val_chance_auroc_max": None,
    "inner_val_chance_nll_tolerance": None,
}
#: The canonical guard with a margin of 0.69: train NLL <= ln 2 - 0.69 = 0.003, which no synthetic refit reaches.
IMPOSSIBLE_GUARD: dict[str, Any] = {**canonical_refit_block()["guard"], "train_nll_margin_below_ln_k": 0.69}


def synthetic_refit_block(guard: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The canonical ``cv.refit`` block with its ``guard`` replaced (default :data:`PERMISSIVE_GUARD`).

    SYNTHETIC fixtures only: a real cohort records and registers the canonical block, and
    ``validate_refit_block(..., canonical=True)`` refuses this one.
    """
    block = canonical_refit_block()
    block["guard"] = dict(PERMISSIVE_GUARD if guard is None else guard)
    return block


def make_v3_protocol(
    world: SimpleNamespace, cv_run_dir: Path | str, *, refit_block: Mapping[str, Any] | None = None
) -> SimpleNamespace:
    """Amend the v2 protocol of ``world`` to v3 as ``run_cv.py --record-refit-rule`` would (07-27, D-12, ADR-38).

    ``cv_run_dir`` is a run directory under the runs dir whose ``eval_protocol.yaml`` is the byte copy of the
    current v2 file (a real synthetic CV run, or a directory holding just that copy). ``refit_block`` is passed
    to :func:`wsi_ai.evaluation.protocol.record_refit_rule` unchanged (``None`` = the canonical block; a
    synthetic variant comes from :func:`synthetic_refit_block`). The shared-hparams file is not touched.
    Returns ``path`` (the v3 protocol), ``shared_path``, ``sha`` (the v3 file sha) and ``record`` (the result of
    ``record_refit_rule``).
    """
    from wsi_ai.evaluation.protocol import protocol_file_sha256, record_refit_rule

    record = record_refit_rule(world.protocol_path, cv_run_dir, refit_block=refit_block)
    return SimpleNamespace(
        path=world.protocol_path, shared_path=world.tmp / "shared_hparams.yaml",
        sha=protocol_file_sha256(world.protocol_path), record=record,
    )


def write_v0_config(
    world: SimpleNamespace,
    v2: SimpleNamespace | None = None,
    *,
    name: str = "v0_cv.yaml",
    device: str = "cpu",
    lease: bool | str = False,
    epochs: int | None = None,
    split_sha256: str | None = "auto",
    tweak: Any = None,
    **overrides: Any,
) -> Path:
    """Write a SYNTHETIC-TESTED V0 CV config for ``run_cv.py`` next to the world's files; return its path.

    The recipe is the paper default except ``epochs`` (``world.epochs`` by default), a tiny model and ``device``
    (``cpu``) with the GPU lease off (D-13 reduced configuration). ``split_sha256="auto"`` pins the frozen split
    file's sha (``None`` leaves the pin null); ``v2`` supplies the amended protocol and shared-hparams paths
    (default: ``world.protocol_path`` and ``<tmp>/shared_hparams.yaml``). ``overrides`` replace top-level keys,
    ``tweak(cfg)`` edits the dict last. There is no ``learning_rate`` key: it comes from the protocol.
    """
    sha = hashlib.sha256(world.out.read_bytes()).hexdigest() if split_sha256 == "auto" and world.out.is_file() else (
        None if split_sha256 in (None, "auto") else split_sha256
    )
    cfg: dict[str, Any] = {
        "run_kind": "cv",
        "variant": "V0",
        "architecture": "abmil",
        "provenance": "synthetic_test_fixture",
        "test_policy": "locked",
        "task_config": str(world.task_path),
        "eval_protocol": str(v2.path if v2 is not None else world.protocol_path),
        "training_defaults": str(TRAIN_DEFAULTS),
        "shared_hparams": str(v2.shared_path if v2 is not None else world.tmp / "shared_hparams.yaml"),
        "cohort_extractions": str(world.registry_path),
        "cv": {"split_file": str(world.out), "split_sha256": sha},
        "model_id_prefix": "synthetic_v0_abmil",
        "refit_model_id": "synthetic_v0_abmil_v1",
        "features": {"encoder_id": ENCODER_ID, "patch_extraction": dict(PATCH_EXTRACTION)},
        "missing_features": "error",
        "model": {"hidden_dim": 8, "attention_dim": 4, "dropout": 0.35, "gated": True},
        "training": {
            "epochs": int(epochs if epochs is not None else getattr(world, "epochs", 4)),
            "max_instances_train": 32,
            "device": device,
        },
        "lease": {"enabled": lease, "wait_s": 1800},
    }
    cfg.update(overrides)
    if tweak is not None:
        tweak(cfg)
    path = world.tmp / name
    path.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
    return path


# --------------------------------------------------------------------------- the Phase 9 ablation world (09-18)
#: ``(encoder_id, embedding_dim)`` of the three branch encoders of Table 5 (resnet = V0 baseline, cnn, transformer).
ABLATION_ENCODERS: tuple[tuple[str, int], ...] = (
    ("resnet50_trunc_imagenet", 12), ("convnextv2_tiny_in22k_imagenet", 8), ("swin_tiny_in22k_imagenet", 8),
)
ABLATION_ENCODER_ROLES: dict[str, str] = {
    "resnet": "resnet50_trunc_imagenet", "cnn": "convnextv2_tiny_in22k_imagenet",
    "transformer": "swin_tiny_in22k_imagenet",
}
#: The D-26 variant table exactly as ``experiments/configs/ablation_table5.yaml`` carries it (a test pins the equality).
ABLATION_VARIANTS: dict[str, dict[str, Any]] = {
    "V0": {"source": "rerun", "table_row": "baseline", "architecture": "abmil", "branches": ["resnet"], "fusion": None,
           "refit_model_id": "tcga_nsclc_v0_abmil_resnet50trunc_v1"},
    "V1": {"table_row": "single CNN", "architecture": "dual_path_abmil", "branches": ["cnn"], "fusion": "concat",
           "refit_model_id": "tcga_nsclc_v1_dual_path_abmil_convnextv2t_v1"},
    "V2": {"table_row": "single transformer", "architecture": "dual_path_abmil", "branches": ["transformer"],
           "fusion": "concat", "refit_model_id": "tcga_nsclc_v2_dual_path_abmil_swint_v1"},
    "V3": {"table_row": "dual concat", "architecture": "dual_path_abmil", "branches": ["cnn", "transformer"],
           "fusion": "concat", "refit_model_id": "tcga_nsclc_v3_dual_path_abmil_convnextv2t_swint_v1"},
    "V4": {"table_row": "dual + channel attention (deployed)", "architecture": "dual_path_abmil",
           "branches": ["cnn", "transformer"], "fusion": "concat_channel_attention",
           "refit_model_id": "tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1"},
    "V5": {"table_row": "parameter-matched control", "architecture": "dual_path_abmil",
           "branches": ["cnn", "transformer"], "fusion": "concat_residual_mlp",
           "refit_model_id": "tcga_nsclc_v5_dual_path_abmil_convnextv2t_swint_v1"},
    "V6": {"enabled": False},
}
PATIENT_SPLIT_NAME = "cv_split_patient_v1.json"
SYNTHETIC_V0_MODEL_ID = "synthetic_v0_abmil_v1"


def write_ablation_config(
    world: SimpleNamespace, *, name: str = "ablation.yaml", tweak: Any = None, **overrides: Any
) -> Path:
    """Write a SYNTHETIC-TESTED ``ablation-config/1.0`` file next to the files of ``world``; return its path.

    Every file reference is relative to the YAML (the world's tmp dir) except the training defaults, which is the
    committed file. The shas pin the CURRENT bytes of the protocol, shared hparams, primary and patient splits.
    ``overrides`` replace top-level keys, ``tweak(cfg)`` edits the dict last.
    """
    rel = lambda path: Path(path).resolve().relative_to(world.tmp.resolve()).as_posix()
    sha = lambda path: hashlib.sha256(Path(path).read_bytes()).hexdigest()
    cfg: dict[str, Any] = {
        "schema": "ablation-config/1.0",
        "run_kind": "ablation",
        "task_config": rel(world.task_path),
        "data_dir": "raw",
        "processed_dir": "processed",
        "output_dir": ".",
        "encoder_weights_dir": "encoders",
        "training_defaults": str(TRAIN_DEFAULTS),
        "cohort_extractions": rel(world.registry_path),
        "cv": {"split_file": rel(world.out), "split_sha256": sha(world.out)},
        "eval_protocol": rel(world.protocol_path),
        "eval_protocol_sha256": sha(world.protocol_path),
        "shared_hparams": rel(world.shared_path),
        "shared_hparams_sha256": sha(world.shared_path),
        "provenance": "synthetic_test_fixture",
        "test_policy": "locked",
        "missing_features": "error",
        "patch_extraction": dict(PATCH_EXTRACTION),
        "training": {"epochs": int(world.epochs), "max_instances_train": 32},
        "model_common": {"hidden_dim": 8, "attention_dim": 4, "dropout": 0.35, "gated": True},
        "dual_path_common": {
            "input_norm": "layernorm", "align_dim": 4, "align_activation": "gelu", "align_dropout": 0.35,
            "ca_reduction": 2, "ca_gate": "sigmoid",
        },
        "encoders": dict(ABLATION_ENCODER_ROLES),
        "variants": json.loads(json.dumps(ABLATION_VARIANTS)),
        "sensitivity": {
            "patient_grouped": {
                "variants": ["V0", "V4"],
                "split_file": rel(world.patient_out),
                "split_sha256": sha(world.patient_out) if world.patient_out.is_file() else None,
            }
        },
        "reference_runs": {"v0_cv": rel(world.cv_run_dir)},
        "v0_reference": {"model_id": SYNTHETIC_V0_MODEL_ID},
        "budget": {"max_projected_hours": 36},
        "lease": {"enabled": False, "wait_s": 1800},
    }
    cfg.update(overrides)
    if tweak is not None:
        tweak(cfg)
    path = world.tmp / name
    path.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
    return path


def run_ablation_world(
    tmp: Path | str, *, deployed_variant: str = "V4", epochs: int = 3
) -> SimpleNamespace:
    """The Phase 9 test cohort (09-18): ``run_cv_world`` with three encoders, everything a preflight reads.

    36 development patients over 6 sites (+ 2 held-out sites), 3 folds x 2 repeats, three synthetic caches per
    slide (resnet 12-d, ConvNeXtV2 8-d, Swin 8-d) on one extraction, CPU, ``synthetic_test_fixture``. The steps, in
    the order a real run needs them: freeze the primary split, amend the protocol to v2, run one synthetic V0 CV
    run with ``run_cv.py`` (the reference run), amend to v3 with :func:`synthetic_refit_block`, freeze the
    patient-grouped sensitivity split (09-13 flags) under that v3 protocol, write the ``cohort-features/1.0``
    registry + sidecar, save a synthetic V0 checkpoint as the registered V0 and write ``ablation.yaml``.
    ``deployed_variant`` edits the template protocol before the freeze. The autouse isolation fixture of the
    calling suite must be active (the world lives under ``WSI_*`` tmp directories).
    """
    import contextlib
    import dataclasses
    import io

    from wsi_ai.datasets.cohort_batch import (
        COHORT_FEATURES_FILE,
        COHORT_FEATURES_SCHEMA,
        write_cohort_features,
    )
    from wsi_ai.models.checkpoint import load_checkpoint, save_checkpoint
    from wsi_ai.runtime.paths import models_dir, splits_dir

    tmp = Path(tmp)

    def set_deployed(data: dict[str, Any]) -> None:
        data["deployed_variant"] = deployed_variant

    world = run_cv_world(
        tmp, epochs=epochs, encoders=ABLATION_ENCODERS, protocol_tweak=set_deployed
    )
    done = run_freeze_cli(world)
    assert done.returncode == 0, done.stderr
    world.v2 = make_v2_protocol(world)
    world.shared_path = world.v2.shared_path
    world.v0_cfg_path = write_v0_config(world, world.v2)

    experiments_dir = str(_REPO_ROOT / "experiments")
    if experiments_dir not in sys.path:
        sys.path.insert(0, experiments_dir)
    import run_cv  # lazy: experiments/ is only importable from the experiments suite

    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = run_cv.main(["--config", str(world.v0_cfg_path), "--n-boot", "100", "--probe-permutations", "10"])
    assert code == 0, err.getvalue()[-3000:]
    from wsi_ai.runtime.paths import experiments_runs_dir

    (world.cv_run_dir,) = sorted(p for p in experiments_runs_dir().iterdir() if p.is_dir() and "_cv_v0_" in p.name)
    world.v3 = make_v3_protocol(world, world.cv_run_dir, refit_block=synthetic_refit_block())

    patient = run_freeze_cli(
        world, "--grouping", "patient", "--purpose", "sensitivity", "--primary-split", str(world.out)
    )
    assert patient.returncode == 0, patient.stderr
    world.patient_out = world.out.with_name(PATIENT_SPLIT_NAME)

    primary_sha = hashlib.sha256(world.out.read_bytes()).hexdigest()
    slides = []
    for row in world.registry["slides"]:
        sid = row["slide_id"]
        slides.append({
            "slide_id": sid,
            "partition": row["partition"],
            "extraction_id": row["extraction_id"],
            "patch_count": row["patch_count"],
            "feature_ids": {enc: world.features_by_encoder[enc][sid] for enc, _ in world.encoders},
            "status": "ok",
            "error_code": None,
        })
    world.cohort_features = {
        "schema": COHORT_FEATURES_SCHEMA,
        "task_id": world.task_id,
        "dataset_sha256": world.dataset.sha256,
        "cohort_extractions_sha256": world.registry_sha,
        "cv_split_sha256": primary_sha,
        "created_at": "2026-01-01T00:00:00Z",
        "encoders": [
            {"encoder_id": enc, "encoder_version": "0.0.1", "weights_sha256": f"weights-{enc}",
             "preprocessing_fingerprint": f"fp-{enc}", "embedding_dim": dim, "license_id": None}
            for enc, dim in world.encoders
        ],
        "slides": slides,
        "summary": {
            "n_slides": len(slides), "n_ok": len(slides), "n_failed": 0,
            "bytes_by_encoder": {enc: 0 for enc, _ in world.encoders},
        },
    }
    world.cohort_features_path = splits_dir() / world.task_id / COHORT_FEATURES_FILE
    write_cohort_features(world.cohort_features, world.cohort_features_path)

    unit_checkpoint = world.cv_run_dir / "cv" / "fold_0_rep_0" / "checkpoint" / "synthetic_v0_abmil__r0f0"
    contract, model = load_checkpoint(unit_checkpoint, allow_synthetic=True)
    world.v0_model_id = SYNTHETIC_V0_MODEL_ID
    world.v0_checkpoint_dir = models_dir() / SYNTHETIC_V0_MODEL_ID
    save_checkpoint(
        world.v0_checkpoint_dir, dataclasses.replace(contract, model_id=SYNTHETIC_V0_MODEL_ID, weights_sha256=None), model
    )
    world.deployed_variant = deployed_variant
    world.ablation_cfg_path = write_ablation_config(world)
    return world
