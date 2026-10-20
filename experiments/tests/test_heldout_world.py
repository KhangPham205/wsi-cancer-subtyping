"""The synthetic Phase 16 held-out world (16-08): its shape, its isolation and the guard that protects the real state.

Everything is SYNTHETIC and lives under tmp; nothing here is a performance claim.
"""

from __future__ import annotations

import csv
import hashlib
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from site_cohort_fixtures import ABLATION_VARIANTS

import heldout_world as hw
from wsi_ai.models.checkpoint import read_contract
from wsi_ai.models.model_card import load_model_card

SCHEMA_V0 = "model-card/1.0"
SCHEMA_DUAL_PATH = "model-card/1.1"


def inside(path: Path, root: Path) -> bool:
    return Path(path).resolve() == root.resolve() or root.resolve() in Path(path).resolve().parents


def test_heldout_world_is_phase9_shaped(heldout_world, tmp_path):
    """The world is the Phase 9 chain with V4 deployed, six registered members with cards, fold checkpoints, test caches."""
    world = heldout_world
    frozen = hw.read_json(world.frozen_set_path)
    assert frozen["schema"] == "refit-set/1.0" and frozen["frozen"] is True
    assert frozen["deployed_variant"] == "V4" and frozen["deployed_model_id"] == ABLATION_VARIANTS["V4"]["refit_model_id"]
    assert list(frozen["variants"]) == ["V0", "V1", "V2", "V3", "V4", "V5"]
    assert (world.frozen_set_path.parent / "frozen_set.json.sha256").is_file()

    # six registered members, each with a valid card: V0 at model-card/1.0, V1-V5 at model-card/1.1
    for variant, member in frozen["variants"].items():
        entry = world.models_dir / member["model_id"]
        card = load_model_card(entry)
        assert card is not None, variant
        assert card["schema"] == (SCHEMA_V0 if variant == "V0" else SCHEMA_DUAL_PATH), variant
        assert read_contract(entry).weights_sha256 == member["weights_sha256"]
    assert hw.read_json(world.models_dir / frozen["deployed_model_id"] / "model_card.json")["deployment"]["variant_id"] == "V4"

    # fold checkpoints: repeats x folds for V0 and V4, from the split config
    assert (world.n_folds, world.n_repeats) == (3, 2)
    for variant in ("V0", "V4"):
        units = sorted((world.ablation_run_dir / "variants" / variant / "cv").glob("fold_*_rep_*/checkpoint/*/checkpoint.json"))
        assert len(units) == world.n_repeats * world.n_folds, variant

    # Phase 9 statistics
    for name in ("comparisons.json", "table5.json"):
        assert (world.ablation_run_dir / "stats" / name).is_file(), name

    # test-partition caches for every encoder, one slide per patient
    test_samples = [s for s in world.dataset.samples if s.split == "test"]
    assert test_samples and sorted(s.slide_id for s in test_samples) == world.test_ids
    assert len({s.patient_id for s in test_samples}) == len(test_samples)  # n_patients == n_slides in the test partition
    for encoder, _ in world.encoders:
        features = world.features_by_encoder[encoder]
        for sample in test_samples:
            cache = world.processed_dir / sample.slide_id
            assert cache.is_dir() and any(cache.rglob("*")), (encoder, "cache dir missing")
            assert features[sample.slide_id], encoder

    # the QC CSV carries the four strata columns for every slide
    with world.qc_csv.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert {"site_id", "scanner_id", "mag_class", "compression"} <= set(rows[0])
    assert sorted(r["slide_id"] for r in rows) == sorted(s.slide_id for s in world.dataset.samples)
    assert all(r[c] for r in rows for c in ("site_id", "scanner_id", "mag_class", "compression"))

    # R-40: every path of the copy is inside this test's tmp_path
    for name in hw._PATH_ATTRS:
        value = getattr(world, name, None)
        if isinstance(value, Path):
            assert inside(value, tmp_path), name


def tree_digest(root: Path) -> dict[str, str]:
    """``{relative path: sha256}`` of every file under ``root`` (symlinks are not followed)."""
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and not p.is_symlink()
    }


def test_heldout_world_copies_are_isolated(heldout_world, heldout_world_template, tmp_path, real_dirs_unchanged):
    """Two copies share no file with each other or with the template; writing into one changes none of the others."""
    first = heldout_world
    second = hw.copy_heldout_world(heldout_world_template, tmp_path / "world_b")
    template_before, second_before = tree_digest(heldout_world_template.root), tree_digest(second.root)

    for path in sorted(first.root.rglob("*")):
        if path.is_file() and not path.is_symlink():
            for other in (second.root / path.relative_to(first.root), heldout_world_template.root / path.relative_to(first.root)):
                assert other.exists() and not os.path.samefile(path, other), path.name

    first.frozen_set_path.write_text("{}", encoding="utf-8")
    (first.root / "scratch.txt").write_text("only in the first copy", encoding="utf-8")
    first.qc_csv.unlink()
    assert tree_digest(heldout_world_template.root) == template_before
    assert tree_digest(second.root) == second_before
    assert second.frozen_set_path.read_text(encoding="utf-8") != "{}" and second.qc_csv.is_file()
    assert second.root != first.root and not inside(second.root, first.root)


def test_write_heldout_plan_pins_match_the_copy(heldout_world, real_dirs_unchanged):
    """The plan's pins are the copy's own file shas, its references resolve against the plan file and git sees it clean."""
    world = heldout_world
    plan = hw.write_heldout_plan(world, metrics={"bootstrap": {"B": 200}})
    doc = yaml.safe_load(plan.read_text(encoding="utf-8"))
    assert doc["plan_version"] == 1 and doc["kind"] == "vision_heldout" and doc["task_id"] == world.task_id
    assert doc["cv_split_sha256"] == hw.sha256_of(world.split_path)
    assert doc["eval_protocol_sha256"] == hw.sha256_of(world.protocol_path)
    assert doc["ablation_frozen_set_sha256"] == hw.sha256_of(world.frozen_set_path)
    assert doc["test_set_sha256"] == hw.read_json(world.split_path)["test"]["slide_ids_sha256"]
    assert doc["ablation_run_id"] == world.ablation_run_dir.name
    assert doc["members"]["deployed_model_id"] == hw.read_json(world.frozen_set_path)["deployed_model_id"]
    # the relative references resolve against the plan file, never the CWD
    for key, expected in (("task_config", world.task_path), ("eval_protocol", world.protocol_path),
                          ("cv_split", world.split_path), ("qc_csv", world.qc_csv)):
        assert not Path(doc[key]).is_absolute()
        assert (plan.parent / doc[key]).resolve() == expected.resolve(), key
    # fold models are derived from the split config; the override merged into the bootstrap block only
    assert doc["members"]["fold_models"] == {"variants": ["V0", "V4"], "repeats": [0, 1], "folds": [0, 1, 2]}
    assert doc["metrics"]["bootstrap"]["B"] == 200 and doc["metrics"]["bootstrap"]["seed"] == 1337
    assert doc["calibration"]["fit_on_test"] is False and doc["metrics"]["wilson_alpha"] == 0.05
    assert list(doc["strata"]) == ["site_id", "scanner_id", "mag_class", "compression"]
    assert "ablation_run_id" not in yaml.safe_load(
        hw.write_heldout_plan(world, name="other.yaml", ablation_run_id=None).read_text(encoding="utf-8")
    )

    hw.commit_world_repo(world, [plan])
    assert hw.git_status(world, plan) == ""
    assert os.environ["WSI_REPO_ROOT"] == str(world.root)
    plan.write_text(plan.read_text(encoding="utf-8") + "# edited\n", encoding="utf-8")
    assert hw.git_status(world, plan).strip().startswith("M")  # the D-10 git check would see the edit


def test_make_trained_provenance_refreezes(heldout_world, real_dirs_unchanged):
    """Every member says trained_on_labeled_data and the re-written frozen set matches the rewritten registry."""
    world = heldout_world
    before = hw.read_json(world.frozen_set_path)
    assert any(read_contract(world.models_dir / m["model_id"]).provenance != "trained_on_labeled_data"
               for m in before["variants"].values())  # V0 starts as a synthetic fixture

    result = hw.make_trained_provenance(world)
    assert result.changed >= 1
    after = hw.read_json(world.frozen_set_path)
    assert list(after["variants"]) == list(before["variants"]) and after["frozen"] is True
    for variant, member in after["variants"].items():
        entry = world.models_dir / member["model_id"]
        contract = read_contract(entry)
        assert contract.provenance == "trained_on_labeled_data", variant
        assert member["weights_sha256"] == contract.weights_sha256 == before["variants"][variant]["weights_sha256"]
        assert member["contract_sha256"] == hw.sha256_of(entry / "checkpoint.json"), variant
    sidecar = (world.frozen_set_path.parent / "frozen_set.json.sha256").read_text(encoding="utf-8")
    assert sidecar == f"{hw.sha256_of(world.frozen_set_path)}  frozen_set.json\n" and result.frozen_set_sha256 in sidecar
    # fold checkpoints of the fold-stability variants carry the label too
    for variant in ("V0", "V4"):
        for unit in (world.ablation_run_dir / "variants" / variant / "cv").glob("fold_*_rep_*/checkpoint/*"):
            assert read_contract(unit).provenance == "trained_on_labeled_data", unit.name
    assert hw.make_trained_provenance(world).changed == 0  # idempotent; the frozen set is rewritten with identical bytes
    assert hw.read_json(world.frozen_set_path) == after
    assert "fixture label" in hw.make_trained_provenance.__doc__.lower()

    # a world inside the real checkout is refused before any file is touched
    with pytest.raises(RuntimeError, match="temporary"):
        hw.make_trained_provenance(SimpleNamespace(root=hw.real_checkout_root() / "experiments" / "runs" / "x"))


def test_real_dirs_guard_detects_a_change(tmp_path, monkeypatch):
    """The guard is anchored to this file's checkout (not repo_root) and fails on every kind of change it protects."""
    monkeypatch.setenv("WSI_REPO_ROOT", str(tmp_path))  # a test override must not move the guard
    real = hw.real_checkout_root()
    assert real == Path(hw.__file__).resolve().parents[2] and (real / "src" / "ai" / "wsi_ai").is_dir()
    assert real != tmp_path

    fake = tmp_path / "fake_checkout"
    card = fake / "data" / "models" / "checkpoints" / "m" / "model_card.json"
    card.parent.mkdir(parents=True)
    card.write_text("{}", encoding="utf-8")
    (fake / "experiments" / "runs").mkdir(parents=True)
    (fake / "docs").mkdir()

    with hw.guard_real_state(fake) as before:  # an unchanged checkout passes
        assert before["eval_locks"] is None and before["report"] is None and set(before["model_cards"]) == {"m"}

    def touched(change) -> None:
        with pytest.raises(AssertionError, match="real held-out state"):
            with hw.guard_real_state(fake):
                change()

    touched(lambda: (fake / "data" / "eval_locks").mkdir())  # a lock directory appears
    touched(lambda: (fake / "experiments" / "runs" / "20260101-0000_run").mkdir())  # a run directory appears
    touched(lambda: (fake / "docs" / "vision-heldout-report.md").write_text("report", encoding="utf-8"))
    touched(lambda: card.write_text('{"edited": true}', encoding="utf-8"))  # a registered card changes
    (fake / "data" / "eval_locks" / "k.json").write_text("{}", encoding="utf-8")
    touched(lambda: (fake / "data" / "eval_locks" / "k.json").write_text('{"count": 1}', encoding="utf-8"))
