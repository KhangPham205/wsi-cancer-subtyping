"""Unit tests for the pure parts of ``experiments/run_context_cv.py``.

No training runs here: ``load_inputs`` (proof-sha re-checks, held-out refusal,
fold-partition validation), ``select_units`` (all/pilot/explicit/unknown/shard),
``_lr_tag``, and the pilot rule on fake ``report.json``/``oof.json`` files.

The synthetic fixture builder below is a minimal copy of the one in
``src/ai/tests/test_dev_subset.py`` (kept local on purpose: test packages must
not import across each other). Everything is SYNTHETIC under ``tmp_path``.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
from typing import Any

import pytest
import run_context_cv
import yaml
from run_context_cv import RunError, _lr_tag, cmd_pilot, load_inputs, select_units
from wsi_ai.datasets import dev_subset
from wsi_ai.datasets.dev_subset import (
    DEV_REGISTRY_NAME,
    DEV_TASK_CONFIG_NAME,
    HANDOFF_PATHS,
    PROOF_NAME,
    derive_dev_pins,
    sha256_file,
)
from wsi_ai.slide_identity import compute_slide_id
from wsi_ai.tasks.labels import load_labeled_dataset
from wsi_ai.tasks.splits import CVConfig, make_cv_split
from wsi_ai.tasks.task_config import load_task_config

TASK_ID = "syn_ctx_cv"
CLASSES = ("LUAD", "LUSC")
DEV_SITES = tuple(f"site{chr(ord('A') + i)}" for i in range(6))
TEST_SITES = ("siteT1", "siteT2")
CV_KWARGS: dict[str, Any] = {
    "grouping": "site",
    "n_folds": 3,
    "n_repeats": 2,
    "test_strategy": "predefined",
    "seed": 1337,
}
HEADER = ("slide_id", "slide_ref", "class_label", "patient_id", "split", "site_id")


def _rows() -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    counter = 0

    def add(site: str, cls: str, split: str) -> None:
        nonlocal counter
        ref = f"syn/{site}_{cls}_{counter:04d}.svs"
        rows.append(
            {
                "slide_id": compute_slide_id(PurePosixPath(ref)),
                "slide_ref": ref,
                "class_label": cls,
                "patient_id": f"patient_{counter:04d}",
                "split": split,
                "site_id": site,
            }
        )
        counter += 1

    for site in DEV_SITES:
        for cls in CLASSES:
            add(site, cls, "train")
            add(site, cls, "val")
    for site in TEST_SITES:
        for cls in CLASSES:
            add(site, cls, "test")
    return rows


def _write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(HEADER))
        writer.writeheader()
        writer.writerows(rows)


def _build_pins(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """Synthetic parent + dev handoff + derived pins; returns pins dir, split and ids."""
    root = tmp_path / "world"
    parent_dir = root / "parent"
    handoff = root / "handoff"
    pins_dir = root / "pins"
    parent_dir.mkdir(parents=True)
    handoff.mkdir(parents=True)

    rows = _rows()
    dev_rows = [r for r in rows if r["split"] != "test"]
    parent_csv = parent_dir / "labels.csv"
    _write_csv(parent_csv, rows)
    parent_label_sha = sha256_file(parent_csv)

    selection_csv = parent_dir / "selection.csv"
    selection_csv.write_text("selection_id,note\nsel_0001,synthetic-fixture\n", encoding="utf-8")
    parent_selection_sha = sha256_file(selection_csv)

    task_config = parent_dir / "task.yaml"
    task_config.write_text(
        yaml.safe_dump(
            {
                "task_id": TASK_ID,
                "task_name": "Synthetic context-CV fixture (no clinical meaning)",
                "label_mapping": {"LUAD": 0, "LUSC": 1},
                "prediction_unit": "slide",
                "grouping": "site",
                "dataset_manifest": "labels.csv",
                "label_source": "Synthetic fixture rows generated in tmp_path for unit tests.",
                "dataset": {
                    "cohort_id": "coh_synthetic_ctx_cv",
                    "synthetic": True,
                    "label_csv_sha256": parent_label_sha,
                    "selection_manifest_sha256": parent_selection_sha,
                },
            },
            sort_keys=False,
            allow_unicode=True,
        ),
        encoding="utf-8",
    )

    task = load_task_config(task_config)
    dataset = load_labeled_dataset(task.dataset_manifest, task, data_dir=None, require_files=False)

    extraction_ids = {r["slide_id"]: f"ext_{i:04d}" for i, r in enumerate(dev_rows)}
    registry_doc = {
        "schema": "cohort-extractions/1.0",
        "task_id": TASK_ID,
        "dataset_sha256": parent_label_sha,
        "label_csv_sha256": parent_label_sha,
        "slides": [
            {"slide_id": sid, "extraction_id": ext, "patch_count": 8 + (i % 5)}
            for i, (sid, ext) in enumerate(extraction_ids.items())
        ],
    }
    reg_bytes = (json.dumps(registry_doc, indent=2, sort_keys=True) + "\n").encode()
    (handoff / "registry.json").write_bytes(reg_bytes)
    import hashlib

    parent_registry_sha = hashlib.sha256(reg_bytes).hexdigest()

    split_doc = make_cv_split(dataset, CVConfig(**CV_KWARGS)).to_dict(
        dataset,
        extra={
            "label_csv_sha256": parent_label_sha,
            "cohort_extractions_sha256": parent_registry_sha,
            "extraction_ids": dict(extraction_ids),
            "eval_protocol_sha256": "0" * 64,
        },
    )
    handoff_split = {k: v for k, v in split_doc.items() if k != "test"}
    split_bytes = (json.dumps(handoff_split, indent=2, sort_keys=True) + "\n").encode()
    split_path = handoff / "split.json"
    split_path.write_bytes(split_bytes)

    label_csv = handoff / "labels.csv"
    _write_csv(label_csv, dev_rows)
    handoff_selection = handoff / "selection.csv"
    handoff_selection.write_bytes(selection_csv.read_bytes())
    (handoff / "SHA256SUMS.txt").write_text(
        "".join(
            f"{sha}  {rel}\n"
            for sha, rel in (
                (sha256_file(label_csv), HANDOFF_PATHS["label_csv"]),
                (sha256_file(handoff_selection), HANDOFF_PATHS["selection_csv"]),
                (hashlib.sha256(split_bytes).hexdigest(), HANDOFF_PATHS["split"]),
                (parent_registry_sha, HANDOFF_PATHS["registry"]),
            )
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(dev_subset, "PARENT_LABEL_CSV_SHA256", parent_label_sha)
    monkeypatch.setattr(dev_subset, "PARENT_SELECTION_SHA256", parent_selection_sha)
    monkeypatch.setattr(dev_subset, "PARENT_REGISTRY_SHA256", parent_registry_sha)
    derive_dev_pins(
        task_config=task_config,
        label_csv=label_csv,
        selection_csv=handoff_selection,
        split=split_path,
        registry=handoff / "registry.json",
        handoff_sums=handoff / "SHA256SUMS.txt",
        out_dir=pins_dir,
    )
    return SimpleNamespace(
        pins_dir=pins_dir,
        split=split_path,
        label_csv=label_csv,
        dev_slide_ids=[r["slide_id"] for r in dev_rows],
        extraction_ids=extraction_ids,
    )


# ---------------------------------------------------------------- load_inputs
def test_load_inputs_ok(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = _build_pins(tmp_path, monkeypatch)
    inputs = load_inputs(world.pins_dir, world.split)
    assert len(inputs["units"]) == CV_KWARGS["n_folds"] * CV_KWARGS["n_repeats"]
    for unit in inputs["units"]:
        assert set(unit) == {"repeat", "fold", "seed", "train", "inner_val", "outer_val"}
    assert inputs["extraction_ids"] == world.extraction_ids
    assert inputs["split_sha256"] == sha256_file(world.split)
    assert inputs["proof"]["schema"] == "dev-subset-proof/1.0"


@pytest.mark.parametrize("target", ["task_config", "registry", "split", "label_csv"])
def test_load_inputs_rechecks_proof_shas(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: str
) -> None:
    world = _build_pins(tmp_path, monkeypatch)
    if target == "task_config":
        path = world.pins_dir / DEV_TASK_CONFIG_NAME
    elif target == "registry":
        path = world.pins_dir / DEV_REGISTRY_NAME
    elif target == "split":
        path = world.split
    else:
        path = world.label_csv
    with open(path, "ab") as fh:
        fh.write(b"\n")
    with pytest.raises(RunError) as excinfo:
        load_inputs(world.pins_dir, world.split)
    assert excinfo.value.code == 3


def test_load_inputs_refuses_a_held_out_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = _build_pins(tmp_path, monkeypatch)
    ref = "syn/siteZ_LUAD_9999.svs"
    with open(world.label_csv, "a", newline="", encoding="utf-8") as fh:
        fh.write(f"{compute_slide_id(PurePosixPath(ref))},{ref},LUAD,patient_9999,test,siteZ\n")
    proof_path = world.pins_dir / PROOF_NAME
    proof = json.loads(proof_path.read_text(encoding="utf-8"))
    proof["handoff"]["label_csv"] = sha256_file(world.label_csv)
    proof_path.write_text(json.dumps(proof, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    with pytest.raises(RunError) as excinfo:
        load_inputs(world.pins_dir, world.split)
    assert excinfo.value.code == 3
    assert excinfo.value.error == "held_out_row"


def test_load_inputs_validates_that_folds_partition_the_dev_set(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = _build_pins(tmp_path, monkeypatch)
    split_doc = json.loads(world.split.read_text(encoding="utf-8"))
    split_doc["repeats"][0]["folds"][0]["val_slide_ids"] = split_doc["repeats"][0]["folds"][0][
        "val_slide_ids"
    ][:-1]
    world.split.write_text(json.dumps(split_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    proof_path = world.pins_dir / PROOF_NAME
    proof = json.loads(proof_path.read_text(encoding="utf-8"))
    proof["handoff"]["split"] = sha256_file(world.split)
    proof_path.write_text(json.dumps(proof, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    with pytest.raises(RunError) as excinfo:
        load_inputs(world.pins_dir, world.split)
    assert excinfo.value.code == 3
    assert excinfo.value.error == "split_roles"


# ---------------------------------------------------------------- select_units
def _units() -> list[dict[str, Any]]:
    return [{"repeat": r, "fold": k} for r in range(2) for k in range(3)]


def test_select_units_all_and_pilot() -> None:
    units = _units()
    assert select_units(units, "all", None) == units
    pilot = select_units(units, "pilot", None)
    assert [u["repeat"] for u in pilot] == [0, 0, 0]
    assert [u["fold"] for u in pilot] == [0, 1, 2]


def test_select_units_explicit_list() -> None:
    chosen = select_units(_units(), "r0f0,r1f2", None)
    assert [(u["repeat"], u["fold"]) for u in chosen] == [(0, 0), (1, 2)]


def test_select_units_unknown_unit_is_exit_2() -> None:
    with pytest.raises(RunError) as excinfo:
        select_units(_units(), "r0f0,r9f9", None)
    assert excinfo.value.code == 2


def test_select_units_shards_partition_the_selection() -> None:
    units = _units()
    shards = [select_units(units, "all", f"{i}/3") for i in range(3)]
    assert sorted(len(s) for s in shards) == [2, 2, 2]
    seen = [ (u["repeat"], u["fold"]) for s in shards for u in s]
    assert sorted(seen) == sorted((u["repeat"], u["fold"]) for u in units)
    assert len(set(seen)) == len(seen)


def test_select_units_bad_shard_is_exit_2() -> None:
    with pytest.raises(RunError) as excinfo:
        select_units(_units(), "all", "3/2")
    assert excinfo.value.code == 2


def test_lr_tag() -> None:
    assert _lr_tag(1e-4) == "lr1e-4"
    assert _lr_tag(5e-4) == "lr5e-4"


# ---------------------------------------------------------------- pilot rule
def _write_unit(
    run_dir: Path, variant: str, lr: float, repeat: int, fold: int, auroc: float
) -> None:
    unit_dir = run_dir / variant / _lr_tag(lr) / f"r{repeat}f{fold}"
    unit_dir.mkdir(parents=True, exist_ok=True)
    (unit_dir / "report.json").write_text(
        json.dumps(
            {"unit": {"repeat": repeat, "fold": fold},
             "metrics": {"outer_val": {"macro_auroc": auroc}}}
        )
        + "\n",
        encoding="utf-8",
    )
    (unit_dir / "oof.json").write_text("[]\n", encoding="utf-8")


def _pilot_args(run_dir: Path, variant: str) -> Any:
    from types import SimpleNamespace as NS

    return NS(run_dir=run_dir, variant=variant)


@pytest.mark.parametrize("variant", ["M1", "M1-uni", "M1-pe", "T1", "P1"])
def test_pilot_is_p1_cls_only(tmp_path: Path, variant: str) -> None:
    """ADR-75: the shared learning rate is chosen once, by the P1-cls repeat-0 pilot; no model-specific pilot."""
    with pytest.raises(RunError) as excinfo:
        cmd_pilot(_pilot_args(tmp_path / "runs", variant))
    assert (excinfo.value.code, excinfo.value.error) == (2, "pilot_variant")


def _binding(run_dir: Path, tmp_path: Path) -> dict[str, Any]:
    manifest = tmp_path / "k04_manifest.json"
    manifest.write_text("[]\n", encoding="utf-8")
    protocol = {"feature_cache": {"kaggle_version": 1}, "environment": {"kaggle_image": "img@sha256:x"}}
    return run_context_cv._make_binding(run_dir, protocol, "p" * 64, manifest, "s" * 64)


def test_p1_cls_binding_higher_mean_wins(tmp_path: Path) -> None:
    run_dir = tmp_path / "runs"
    lo, hi = run_context_cv.LR_GRID
    for k in range(5):
        _write_unit(run_dir, "P1-cls", lo, 0, k, 0.70)
        _write_unit(run_dir, "P1-cls", hi, 0, k, 0.72)
    assert _binding(run_dir, tmp_path)["selected_learning_rate"] == hi


def test_p1_cls_binding_small_gap_takes_1e_4(tmp_path: Path) -> None:
    run_dir = tmp_path / "runs"
    lo, hi = run_context_cv.LR_GRID
    for k in range(5):
        _write_unit(run_dir, "P1-cls", lo, 0, k, 0.700)
        _write_unit(run_dir, "P1-cls", hi, 0, k, 0.703)  # delta 0.003 <= LR_TIE
    assert _binding(run_dir, tmp_path)["selected_learning_rate"] == lo == 1e-4


def test_p1_cls_binding_incomplete_is_exit_2(tmp_path: Path) -> None:
    run_dir = tmp_path / "runs"
    lo, hi = run_context_cv.LR_GRID
    for k in range(5):
        _write_unit(run_dir, "P1-cls", lo, 0, k, 0.70)
    for k in range(4):
        _write_unit(run_dir, "P1-cls", hi, 0, k, 0.72)
    with pytest.raises(RunError) as excinfo:
        _binding(run_dir, tmp_path)
    assert (excinfo.value.code, excinfo.value.error) == (2, "pilot_incomplete")


# ---------------------------------------------------------------- Mamba variants on the shared runner
@pytest.mark.parametrize(("variant", "direction", "pe"), [("M1", "bi", False), ("M1-uni", "uni", False), ("M1-pe", "bi", True)])
def test_mamba_variants_build_on_the_shared_base(variant: str, direction: str, pe: bool) -> None:
    from wsi_ai.models.factory import build_model

    spec = run_context_cv.VARIANTS[variant]
    assert spec["architecture"] == "context_mil" and spec["model"]["mixer"] == "mamba"
    cfg = {"in_dim": 16, "num_classes": 2, "hidden_dim": 8, "attention_dim": 4, "dropout": 0.25,
           **{k: v for k, v in spec["model"].items() if k != "mixer_config"},
           "mixer_config": {**spec["model"]["mixer_config"], "scan_backend": "reference"}}
    model = build_model("context_mil", cfg)
    assert (model.requires_coords, model.coord_unit, model.ordering) == (True, "grid", "hilbert")
    assert model.mixer.config.direction == direction and model.mixer.config.positional_encoding is pe


@pytest.mark.parametrize(("variant", "expect"), [("M1", "kernel"), ("M1-pe", "kernel"), ("P1-cls", None), ("P1", None)])
def test_scan_backend_reaches_only_the_mamba_mixer_config(tmp_path: Path, variant: str, expect: Any) -> None:
    """Through the real _context: the scan path is recorded for Mamba variants only (and so enters the config sha)."""
    from types import SimpleNamespace as NS

    protocol, manifest = tmp_path / "protocol.yaml", tmp_path / "k04_manifest.json"
    protocol.write_text("schema: x\n", encoding="utf-8"); manifest.write_text("[]\n", encoding="utf-8")
    inputs = {"task": NS(), "dataset": NS(), "split_sha256": "s" * 64, "proof": {"derived": {}},
              "extraction_map_sha256": None, "extraction_ids": {}, "split": {"extra": {"eval_protocol_sha256": "e" * 64}}}
    args = NS(variant=variant, lr=1e-4, device="cpu", encoder_id="phikon_v2", processed_dir=tmp_path,
              protocol=protocol, cache_manifest=manifest, allow_unsigned_deviation=False, scan_backend="kernel")
    ctx, run_cfg, sha = run_context_cv._context(inputs, args)
    got = (dict(ctx.model_overrides).get("mixer_config") or {}).get("scan_backend")
    assert got == expect and run_cfg["model"] == dict(ctx.model_overrides)
    assert ctx.architecture == run_context_cv.VARIANTS[variant]["architecture"]


if __name__ == "__main__":
    sys.exit(f"run with pytest, not python: {__file__}")
