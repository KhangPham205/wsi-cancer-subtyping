"""Preflight CLI tests of ``evaluate_test.py`` on the synthetic Phase 16 held-out world (16-11; D-03, D-07, D-10, D-27, D-40).

Every test that needs the world runs in a private copy under ``tmp_path`` (the ``heldout_world`` fixture, which also
activates ``real_dirs_unchanged``). Everything here is SYNTHETIC; nothing is a performance claim, and no test touches the
real ``data/eval_locks/``, ``experiments/runs/`` or a real test slide.
"""

from __future__ import annotations

import csv
import dataclasses
import hashlib
import itertools
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import evaluate_test
import heldout_world as hw
import pytest
import yaml
from cv_common import CliError
from site_cohort_fixtures import CSV_COLUMNS
from split_rederivation_staging import resolve_split_pin, stage_real_split_rederivations
from wsi_ai.evaluation.test_lock import TestLock, access_count_line
from wsi_ai.slide_identity import compute_slide_id

REPO = Path(__file__).resolve().parents[2]
REAL_PLAN = REPO / "experiments" / "configs" / "heldout_eval.yaml"
REAL_PROTOCOL = REPO / "experiments" / "configs" / "eval_protocol.yaml"
REAL_SPLIT = REPO / "data" / "splits" / "tcga_nsclc_luad_lusc" / "cv_split_v1.json"
RUN_ID = re.compile(r"^\d{8}-\d{4}_heldout_[0-9a-f]{8}$")
_RUN_COUNTER = itertools.count(1)


# ------------------------------------------------------------------------------------------------ helpers
def run_main(args, capsys):
    """``evaluate_test.main`` in-process; returns ``(exit code, stdout, stderr)``."""
    code = evaluate_test.main([str(a) for a in args])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def stderr_json(text: str) -> dict:
    return json.loads(text.strip().splitlines()[-1])


def install_test_caches(world) -> None:
    """Give every test slide a real patch manifest and one cache per encoder, matching the registry's patch counts.

    The shared world (``heldout_world.py``, 16-08) writes feature caches against a stand-in manifest, so
    ``verify_cohort_features`` (which opens ``<processed>/<slide>/<extraction id>``) finds no manifest and the registry's
    patch counts (20-29) differ from the caches' rows. For the TEST slides only, this helper replaces the caches by real
    ones: a one-row grid of ``patch_count`` patches under the pinned extraction id and a cache per world encoder with the
    identity strings the world's checkpoints record. Development slides are untouched. Idempotent (a second call is a no-op).
    """
    import numpy as np
    from wsi_ai.features.feature_store import (
        FeatureCacheIdentity,
        FeatureCacheWriter,
        features_root,
    )
    from wsi_ai.imaging.patch_extraction import (
        ExtractionResolutionMode,
        PatchExtractionConfig,
    )
    from wsi_ai.imaging.patch_manifest import load_patch_manifest, write_patch_manifest
    from wsi_ai.imaging.patch_sampling import PatchGridConfig, generate_patch_grid

    registry = hw.read_json(world.registry_path)
    config = PatchExtractionConfig(
        output_width=256, output_height=256, resolution_mode=ExtractionResolutionMode.NATIVE_LEVEL, native_level=0
    )
    rng = np.random.default_rng(16_13)
    test_ids = set(world.test_ids)
    for row in registry["slides"]:
        sid, pin, n = row["slide_id"], row["extraction_id"], int(row["patch_count"])
        if sid not in test_ids or (world.processed_dir / sid / pin / "patch_manifest.json").exists():
            continue
        shutil.rmtree(features_root(world.processed_dir, sid), ignore_errors=True)
        result = generate_patch_grid(PatchGridConfig(extraction=config), 256 * n, 256, [1.0])
        write_patch_manifest(
            world.processed_dir / sid / pin, slide_id=sid, slide_version="1:1:1", slide_width=256 * n, slide_height=256,
            extraction_id=pin, tissue_mask_id=None, config=config, result=result,
        )
        manifest = load_patch_manifest(world.processed_dir / sid / pin)
        assert manifest.patch_count == n
        for encoder_id, dim in world.encoders:
            identity = FeatureCacheIdentity.build(
                manifest, encoder_id=encoder_id, encoder_version="0.0.1",
                encoder_weights_sha256=f"weights-{encoder_id}", preprocessing_fingerprint=f"fp-{encoder_id}",
            )
            with FeatureCacheWriter(world.processed_dir, identity, manifest, dim, {"encoder_id": encoder_id}) as writer:
                writer.write_batch(np.arange(n), rng.normal(size=(n, dim)).astype(np.float32))
                writer.commit({"note": "synthetic"})


def cache_dirs(world, slide_id: str, encoder_id: str) -> list[Path]:
    """The feature cache directories of ``encoder_id`` under one slide."""
    root = world.processed_dir / slide_id / "features"
    found = []
    for manifest in sorted(root.glob("feat_*/feature_manifest.json")):
        if hw.read_json(manifest)["identity"]["encoder_id"] == encoder_id:
            found.append(manifest.parent)
    return found


def world_pins(world) -> dict[str, str]:
    """``{slide_id: extraction_id}`` of every slide of the world (the Phase 7 pin)."""
    return {row["slide_id"]: row["extraction_id"] for row in hw.read_json(world.registry_path)["slides"]}


def deployed_prediction(world, slide_id: str):
    """``(checkpoint dir, MemberPrediction)`` of the deployed V4 on one slide through the evaluation path (cpu)."""
    from wsi_ai.inference.batch_predict import predict_member

    directory = world.models_dir / model_id_of(world, "V4")
    (prediction,) = predict_member(
        directory, [slide_id], processed_dir=world.processed_dir, dataset=world.dataset, extractions=world_pins(world),
        device="cpu", return_attention=False, allow_synthetic=True,
    )
    return directory, prediction


def write_app_result(world, slide_id: str, *, shift: float = 0.0) -> str:
    """A completed app ``result.json`` of the deployed model on ``slide_id``: the evaluation path's own logits (a stand-in
    for a real app run; the world has no raw slides), with ``shift`` added to the first class logit. Returns its id."""
    from wsi_ai.inference.results import compute_inference_id
    from wsi_ai.models.checkpoint import read_contract

    directory, prediction = deployed_prediction(world, slide_id)
    contract = read_contract(directory)
    inference_id = compute_inference_id(prediction.bag_feature_key, contract.model_id, contract.weights_sha256)
    logits = [float(value) for value in prediction.logits]
    logits[0] += shift
    result = {
        "inference_id": inference_id, "status": "completed", "slide_id": slide_id, "model_id": contract.model_id,
        "model_provenance": contract.provenance, "bag_feature_key": prediction.bag_feature_key,
        "class_names": contract.class_names, "class_logits": dict(zip(contract.class_names, logits, strict=True)),
        "device": {"requested": "cpu", "device": "cpu", "name": "cpu"}, "created_at": "2026-10-01T00:00:00Z",
    }
    path = world.processed_dir / slide_id / "inference" / inference_id / "result.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result), encoding="utf-8")
    return inference_id


def prepare(
    world, *, name: str = hw.PLAN_NAME, commit: bool = True, caches: bool = True, app_result: bool = True, **overrides
) -> Path:
    """Write the world's plan (``qc_csv`` relative to the raw data dir), commit it into the tmp repo and install the protocol.

    ``write_run_manifest`` reads the protocol at ``<repo root>/experiments/configs/eval_protocol.yaml``; the tmp repo gets a
    byte copy of the world's protocol there (untracked, only the plan is committed). ``caches`` installs real test-slide
    caches (:func:`install_test_caches`) so the coverage check can pass; ``app_result`` stores a development-slide app result
    for the deployed model (:func:`write_app_result`) so the parity gate has its reference.
    """
    if caches:
        install_test_caches(world)
    if app_result:
        first_dev = min(world.dev_ids)
        if not list((world.processed_dir / first_dev).glob("inference/inf_*/result.json")):
            write_app_result(world, first_dev)
    overrides.setdefault("qc_csv", "qc/slides_qc.csv")
    plan = hw.write_heldout_plan(world, name=name, **overrides)
    if commit:
        hw.commit_world_repo(world, [plan])
    configs = world.root / "experiments" / "configs"
    configs.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(world.protocol_path, configs / "eval_protocol.yaml")
    return plan


def preflight(plan, capsys, *extra, run_name: str | None = "auto", fixture: bool = True):
    """``--stage preflight`` on ``plan`` in its own run directory; ``(code, out, err)``."""
    args = ["--config", plan, "--stage", "preflight", *extra]
    if fixture:
        args.append("--allow-synthetic-fixture")
    if run_name is not None:
        args += ["--run-dir", f"run-{next(_RUN_COUNTER)}" if run_name == "auto" else run_name]
    return run_main(args, capsys)


def refused(plan, capsys, expected_code: int, expected_reason: str, *extra, **kwargs) -> dict:
    code, out, err = preflight(plan, capsys, *extra, **kwargs)
    assert code == expected_code, (code, out, err)
    payload = stderr_json(err)
    assert payload["error"] == payload["reason"] == expected_reason and payload["exit_code"] == expected_code, payload
    return payload


def lock_files(world) -> list[Path]:
    return sorted(p for p in world.locks_dir.rglob("*") if p.is_file()) if world.locks_dir.exists() else []


def split_doc(world) -> dict:
    return hw.read_json(world.split_path)


def plant_lock(world, count: int = 1) -> TestLock:
    """A Phase 5 lock on the world's TestLock key with ``count`` recorded accesses (tmp lock dir)."""
    lock = TestLock.from_cv_split_dict(split_doc(world))
    for i in range(count):
        lock.acquire(
            subject={"checkpoint_sha256s": [f"{i}" * 64]}, subject_kind="checkpoint_set", run_id=f"plant-{i}",
            honesty_level="SYNTHETIC-TESTED", confirm_first_access=True,
        )
    assert lock.access_count() == count
    return lock


def edit_labels(world, edit) -> None:
    """Rewrite the world's label CSV through ``edit(rows)`` (a list of row dicts)."""
    with world.label_csv.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    edit(rows)
    with world.label_csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(CSV_COLUMNS), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def heldout_rows(rows) -> list[dict]:
    return [r for r in rows if r["split"] == "test"]


def load_world_inputs(world, plan_path):
    """``(plan, HeldoutInputs)`` of a committed plan in the world (fixture mode), for tests that call the checks directly."""
    plan, _ = evaluate_test.load_heldout_plan(plan_path)
    return plan, evaluate_test.load_heldout_inputs(plan, plan_path, allow_synthetic_fixture=True)


def preflight_json(world, run_name: str) -> dict:
    return hw.read_json(world.root / run_name / "preflight.json")


def model_id_of(world, variant: str) -> str:
    return hw.read_json(world.frozen_set_path)["variants"][variant]["model_id"]


# ------------------------------------------------------------------------------------------------ the tracer
def test_preflight_passes_on_heldout_world(heldout_world, capsys):
    """A preflight on the synthetic world creates a held-out run with preflight.json and a heldout manifest, no lock."""
    world = heldout_world
    plan = prepare(world)
    code, out, err = preflight(plan, capsys, run_name=None)
    assert code == 0, err
    lines = out.strip().splitlines()
    assert lines[-1] == access_count_line(0)
    summary = json.loads("\n".join(lines[:-1]))
    assert RUN_ID.fullmatch(summary["run_id"]) and summary["run_id"].endswith("_heldout_" + hw.sha256_of(plan)[:8])
    assert summary["status"] == "pass" and summary["honesty_level"] == "SYNTHETIC-TESTED"
    assert summary["resolved_paths"] and all(Path(p).is_absolute() for p in summary["resolved_paths"].values())

    run_dir = world.root / summary["run_id"]
    pre = hw.read_json(run_dir / "preflight.json")
    assert pre["status"] == "pass" and pre["test_access_count"] == 0 and pre["subject_sha256"] is None
    assert pre["honesty_level"] == "SYNTHETIC-TESTED" and pre["rerun_count"] == 0
    names = [item["name"] for item in pre["items"]]
    assert names[:2] == ["plan_git_check", "plan_protocol"] and "test_lock" in names
    assert {i["status"] for i in pre["items"]} == {"pass"}
    assert list(pre["real_data_gates"]) == [
        "frozen_set", "registrations_v1_v5", "deployed_v4", "split_and_v0", "phase8_test_caches"]
    assert {g["status"] for g in pre["real_data_gates"].values()} == {"pass"}

    manifest = hw.read_json(run_dir / "run_manifest.json")
    assert manifest["kind"] == "heldout" and manifest["status"] == "completed" and manifest["run_id"] == summary["run_id"]
    assert manifest["test_access_count"] == 0 and manifest["test_access"]["status"] == "locked"
    assert manifest["test_access"]["test_set_sha256"] == split_doc(world)["test"]["slide_ids_sha256"]
    assert manifest["plan_git_check"] == "passed" and manifest["config"]["sha256"] == hw.sha256_of(plan)
    assert manifest["test_lock"]["test_set_sha256"] == manifest["test_access"]["test_set_sha256"]
    assert manifest["test_lock"]["task_id"] == world.task_id and set(manifest["stage_seconds"]) == {"preflight"}
    assert manifest["cv_split_sha256"] == hw.sha256_of(world.split_path)
    assert manifest["frozen_set_sha256"] == hw.sha256_of(world.frozen_set_path)
    assert (run_dir / "config.yaml").read_bytes() == plan.read_bytes()
    assert (run_dir / "eval_protocol.yaml").read_bytes() == world.protocol_path.read_bytes()
    for path in run_dir.glob("*.json"):  # files in the run dir hold repo-relative paths only (D-27)
        assert str(world.root) not in path.read_text(encoding="utf-8"), path.name
    assert lock_files(world) == []


def test_reason_exit_table_is_the_d40_table():
    table = evaluate_test.REASON_EXIT
    assert {r for r, c in table.items() if c == 2} == {
        "config_invalid", "run_dir_outside_runs", "outputs_exist_without_rerun", "frozen_set_missing", "synthetic_run_refused"}
    assert {r for r, c in table.items() if c == 3} == {
        "split_sha_mismatch", "test_set_sha_mismatch", "plan_uncommitted", "plan_protocol_mismatch", "frozen_set_mismatch",
        "parity_failed", "leakage_detected", "sanitisation_failed"}
    assert {r for r, c in table.items() if c == 4} == {
        "test_lock_count_nonzero", "first_access_requires_confirmation", "new_test_access_requires_reason", "reason_too_short",
        "attention_before_unlock", "synthetic_member_in_real_run", "no_recorded_access"}
    assert {r for r, c in table.items() if c == 5} == {"gpu_busy"}
    assert {r for r, c in table.items() if c == 6} == {"missing_test_features", "misaligned_features", "slide_set_mismatch"}
    assert set(table.values()) <= {2, 3, 4, 5, 6}  # 7 and 8 belong to update_model_card.py


def test_flag_help_names_the_stages_that_take_it():
    """16-36: the help of the four lock-related flags is derived from STAGE_FLAGS, so it cannot drift from the code."""
    actions = {action.dest: action for action in evaluate_test.build_parser()._actions}
    expected = {
        "confirm_unlock": ["run"],
        "new_test_access": ["preflight", "seed-refits", "freeze", "run"],
        "reason": ["preflight", "seed-refits", "freeze", "run", "attention"],
        "rerun": ["run", "attention"],
    }
    for dest, stages in expected.items():
        text = evaluate_test._stages_taking(dest)
        assert text == "stages: " + ", ".join(stages), dest
        assert text == "stages: " + ", ".join(s for s in evaluate_test.STAGES if dest in evaluate_test.STAGE_FLAGS[s])
        assert text in actions[dest].help, dest
        assert "run only" not in actions[dest].help, dest


def test_unused_stage_flags_and_bad_config_exit_2(heldout_world, capsys, tmp_path):
    """A flag the stage does not take exits 2 before anything is read; a plan with a missing key exits 2 config_invalid."""
    world = heldout_world
    plan = prepare(world)
    for flag in (["--confirm-unlock"], ["--new-test-access"], ["--rerun"], ["--reason", "twelve chars!"]):
        payload = refused(plan, capsys, 2, "config_invalid", *flag, run_name=None)
        assert flag[0] in payload["message"]
    refused(plan, capsys, 2, "config_invalid", "--lease-timeout", "0", run_name=None)
    broken = prepare(world, name="broken.yaml", commit=False)
    document = yaml.safe_load(broken.read_text())
    del document["members"]
    broken.write_text(yaml.safe_dump(document), encoding="utf-8")
    refused(broken, capsys, 2, "config_invalid", run_name=None)
    assert lock_files(world) == [] and not [p for p in world.root.iterdir() if "_heldout_" in p.name]


# ------------------------------------------------------------------------------------------------ Task 2: refusals
def test_plan_uncommitted_or_protocol_mismatch_exit_3(heldout_world, capsys):
    world = heldout_world
    # an untracked plan, then a committed plan edited afterwards (both also under --allow-synthetic-fixture)
    untracked = prepare(world, name="untracked.yaml", commit=False)
    hw.commit_world_repo(world, [world.protocol_path])  # the repo exists, the plan is not in it
    refused(untracked, capsys, 3, "plan_uncommitted")
    edited = prepare(world, name="edited.yaml")
    edited.write_text(edited.read_text() + "# edited after the commit\n", encoding="utf-8")
    refused(edited, capsys, 3, "plan_uncommitted")
    assert lock_files(world) == []

    cases = {
        "bootstrap_B": {"metrics": {"bootstrap": {"B": 200}}},
        "bootstrap_seed": {"metrics": {"bootstrap": {"seed": 7}}},
        "bootstrap_ci": {"metrics": {"bootstrap": {"ci": "bca"}}},
        "wilson_alpha": {"metrics": {"wilson_alpha": 0.1}},
        "ece_bins": {"metrics": {"ece_bins": {"equal_mass": 4, "equal_width": 10}}},
        "fit_on_test": {"calibration": {"fit_on_test": True}},
        "t_d1_pair": {"comparisons": {"pairs": [
            {"id": "T-H1", "a": "V4", "b": "V3"}, {"id": "T-H2", "a": "V3", "b": "from_phase9_h2_comparator"},
            {"id": "T-H3", "a": "V4", "b": "V0"}, {"id": "T-D1", "a": "V2", "b": "V1"},
            {"id": "T-D2", "a": "V5", "b": "V4"}]}},
        "protocol_pin": {"eval_protocol_sha256": "0" * 64},
        "shortcut_trigger": {"shortcut_review_trigger": {"test_roc_auc_gt": 0.9}},  # WR-06: the plan must say the code's 0.95
    }
    for case, overrides in cases.items():
        plan = prepare(world, name=f"{case}.yaml", **overrides)
        payload = refused(plan, capsys, 3, "plan_protocol_mismatch")
        assert payload["message"], case
        if case == "shortcut_trigger":
            assert payload["keys"] == ["shortcut_review_trigger.test_roc_auc_gt"]
    assert lock_files(world) == []


def test_split_sha_mismatch_exit_3(heldout_world, capsys):
    world = heldout_world
    # plan pins first (no file is modified yet): a test-set pin and a split pin that differ
    refused(prepare(world, name="test_pin.yaml", test_set_sha256="0" * 64), capsys, 3, "test_set_sha_mismatch")
    refused(prepare(world, name="split_pin.yaml", cv_split_sha256="0" * 64), capsys, 3, "split_sha_mismatch")
    # the split file re-serialised after the plan was pinned: its bytes differ from the sidecar and the plan pin
    plan = prepare(world, name="reserialised.yaml")
    document = split_doc(world)
    world.split_path.write_text(json.dumps(document, indent=4) + "\n", encoding="utf-8")
    payload = refused(plan, capsys, 3, "split_sha_mismatch")
    assert "provenance" in payload["message"]
    assert lock_files(world) == []


def test_test_identity_labels_sites_and_one_slide_per_patient_exit_3(heldout_world, capsys):
    world = heldout_world
    plan = prepare(world)
    original = world.label_csv.read_bytes()

    def extra_test_row(rows):
        row = dict(heldout_rows(rows)[0])
        row["patient_id"] = "SYNPAT-EXTRA-0"
        row["slide_ref"] = "synthetic/SYNPAT-EXTRA-0_s0.tif"
        row["slide_id"] = compute_slide_id(row["slide_ref"])
        rows.append(row)

    def shared_site(rows):
        heldout_rows(rows)[0]["site_id"] = next(r["site_id"] for r in rows if r["split"] != "test")

    def two_slides_of_one_patient(rows):
        first, second = heldout_rows(rows)[:2]
        second["patient_id"] = first["patient_id"]

    for case, edit in (("extra_row", extra_test_row), ("shared_site", shared_site), ("one_patient", two_slides_of_one_patient)):
        edit_labels(world, edit)
        payload = refused(plan, capsys, 3, "leakage_detected")
        assert payload["message"], case
        world.label_csv.write_bytes(original)
    code, out, err = preflight(plan, capsys)  # the restored labels pass again
    assert code == 0, err
    assert lock_files(world) == []


def test_frozen_set_mismatch_exit_3(heldout_world, capsys):
    world = heldout_world
    refused(prepare(world, name="deployed.yaml", members={"deployed_model_id": "tcga_other_model_v1"}), capsys, 3, "frozen_set_mismatch")
    plan = prepare(world, name="edited_set.yaml")
    document = hw.read_json(world.frozen_set_path)
    document["created_at"] = "2030-01-01T00:00:00Z"  # edited after its sidecar was written
    world.frozen_set_path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    refused(plan, capsys, 3, "frozen_set_mismatch")
    assert lock_files(world) == []


# ------------------------------------------------------------------------------------------------ Task 3: the lock
def test_lock_nonzero_before_first_unlock_exit_4(heldout_world, capsys):
    world = heldout_world
    plan = prepare(world)
    lock = plant_lock(world)
    before = lock.path.read_bytes()
    code, out, err = preflight(plan, capsys, run_name="locked")
    assert code == 4, err
    payload = stderr_json(err)
    assert payload["error"] == payload["reason"] == "test_lock_count_nonzero" and payload["access_count"] == 1
    assert out.strip().splitlines()[-1] == access_count_line(1)
    assert lock.path.read_bytes() == before  # the lock file is unchanged
    assert [p.name for p in lock_files(world) if p.suffix == ".json"] == [lock.path.name]
    failed = hw.read_json(world.root / "locked" / "preflight.json")
    assert failed["status"] == "fail" and failed["failure"]["reason"] == "test_lock_count_nonzero"


def test_repeated_preflight_on_a_spent_lock_keeps_the_passing_record(heldout_world, capsys):
    """CR-01: a repeated preflight in a run whose lock is spent never replaces its passing ``preflight.json`` (the attention
    stage and the code-only rerun read it); the failure is written beside it."""
    world = heldout_world
    plan = prepare(world)
    passed_preflight(plan, capsys, "kept")
    path = world.root / "kept" / "preflight.json"
    before = path.read_bytes()
    plant_lock(world)
    code, _out, err = preflight(plan, capsys, run_name="kept")
    assert code == 4 and stderr_json(err)["reason"] == "test_lock_count_nonzero", err
    assert path.read_bytes() == before and hw.read_json(path)["status"] == "pass"
    beside = sorted((world.root / "kept").glob("preflight.failed.*.json"))
    assert len(beside) == 1 and hw.read_json(beside[0])["failure"]["reason"] == "test_lock_count_nonzero"


def test_preflight_refuses_a_run_dir_with_a_frozen_access_set(heldout_world, capsys):
    """CR-01: a run directory that already holds the frozen access set (or unlock outputs) takes no further preflight."""
    world = heldout_world
    plan = prepare(world, **NO_SEEDS)
    passed_preflight(plan, capsys, "frozen")
    assert run_main(stage_args(plan, "freeze", "frozen"), capsys)[0] == 0
    plant_lock(world)
    path = world.root / "frozen" / "preflight.json"
    before = path.read_bytes()
    payload = refused(plan, capsys, 2, "config_invalid", run_name="frozen")
    assert "frozen access set" in payload["message"]
    assert path.read_bytes() == before and not list((world.root / "frozen").glob("preflight.failed.*.json"))


def test_preflight_never_creates_the_lock_file(heldout_world, capsys, monkeypatch):
    world = heldout_world
    plan = prepare(world)
    calls: list[tuple] = []

    def spy(self, *args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("the preflight must never call TestLock.acquire")

    monkeypatch.setattr(TestLock, "acquire", spy)
    code, out, err = preflight(plan, capsys)
    assert code == 0, err
    assert calls == [] and lock_files(world) == []
    assert not (world.locks_dir / world.task_id).exists() or not any((world.locks_dir / world.task_id).iterdir())


def test_legacy_split_keyed_lock_refused_exit_3(heldout_world, capsys):
    world = heldout_world
    plan = prepare(world)
    legacy = world.locks_dir / world.task_id / f"{hw.sha256_of(world.split_path)}.json"
    legacy.parent.mkdir(parents=True)
    legacy.write_text("{}\n", encoding="utf-8")
    payload = refused(plan, capsys, 3, "split_sha_mismatch")
    assert "lock key is test_set_sha256" in payload["message"]
    assert legacy.read_text() == "{}\n"
    assert [p for p in lock_files(world) if p != legacy] == []


def test_run_dir_outside_experiments_runs_refused_exit_2(heldout_world, capsys):
    world = heldout_world
    plan = prepare(world)
    for target in (world.root.parent / "elsewhere", world.root / "nested" / "run", "../escape"):
        refused(plan, capsys, 2, "run_dir_outside_runs", run_name=str(target))
    assert not (world.root.parent / "elsewhere").exists() and not (world.root / "nested").exists()
    assert lock_files(world) == []


def real_path_state(path: Path):
    """What a refused call must leave identical at a REAL path: ``None`` when absent, else ``[(relative path, sha256 or None
    for a directory, mtime_ns)]`` of the path itself and (for a directory) everything under it. The real lock and the real
    report legitimately exist after the unlock, so the guarantee is "unchanged", never "absent"."""
    if not path.exists():
        return None
    entries = []
    for item in [path, *sorted(path.rglob("*"))] if path.is_dir() else [path]:
        digest = hw.sha256_of(item) if item.is_file() else None
        entries.append((item.relative_to(path).as_posix() if item != path else ".", digest, item.lstat().st_mtime_ns))
    return entries


def test_allow_synthetic_fixture_refuses_real_dirs(real_dirs_unchanged, tmp_path, monkeypatch, capsys):
    """Fixture mode never runs against the checkout's data/ or experiments/runs/; it exits before creating anything."""
    real_locks = REPO / "data" / "eval_locks"
    locks_before = real_path_state(real_locks)  # absent before the real unlock, populated after it: either way it must not move
    monkeypatch.setenv("WSI_EVAL_LOCKS_DIR", str(real_locks))
    code, out, err = run_main(["--config", tmp_path / "plan.yaml", "--stage", "preflight", "--allow-synthetic-fixture"], capsys)
    assert code == 2 and stderr_json(err)["error"] == "config_invalid" and "real checkout" in stderr_json(err)["message"]
    assert real_path_state(real_locks) == locks_before  # nothing created, modified or deleted at the real lock directory
    monkeypatch.setenv("WSI_EVAL_LOCKS_DIR", str(tmp_path / "locks"))
    monkeypatch.setenv("WSI_EXPERIMENTS_RUNS_DIR", str(REPO / "experiments" / "runs"))
    code, out, err = run_main(["--config", tmp_path / "plan.yaml", "--stage", "preflight", "--allow-synthetic-fixture"], capsys)
    assert code == 2 and stderr_json(err)["error"] == "config_invalid"
    assert not (tmp_path / "locks").exists()


def test_allow_synthetic_fixture_refuses_a_real_cohort(heldout_world, capsys, monkeypatch):
    world = heldout_world
    plan = prepare(world)
    monkeypatch.setattr(evaluate_test, "is_real_cohort", lambda task: True)
    refused(plan, capsys, 2, "synthetic_run_refused")
    assert lock_files(world) == []


def test_repeating_a_preflight_in_a_run_dir_keeps_the_ledger(heldout_world, capsys):
    """``--run-dir`` repeats the preflight in its run: the manifest is rewritten with the stage seconds carried forward."""
    world = heldout_world
    plan = prepare(world)
    for _ in range(2):
        code, _, err = preflight(plan, capsys, run_name="again")
        assert code == 0, err
    manifest = hw.read_json(world.root / "again" / "run_manifest.json")
    assert manifest["stages_run"] == ["preflight"] and manifest["test_access_count"] == 0
    other = prepare(world, name="other.yaml", strata=["site_id"])  # another plan, committed
    refused(other, capsys, 2, "config_invalid", run_name="again")  # the run dir was created from the first plan


# ------------------------------------------------------------------------------------------------ 16-13 Task 1: members
def test_preflight_records_members_and_leakage(heldout_world, capsys):
    """Tracer: the preflight lists 6 frozen + 2 x repeats x folds fold members with their aliases and a clean leakage check."""
    world = heldout_world
    plan = prepare(world)
    code, _out, err = preflight(plan, capsys, run_name="members")
    assert code == 0, err
    pre = preflight_json(world, "members")
    ids = [m["member_id"] for m in pre["members"]]
    folds = [f"fold:{v}:r{r}f{k}" for v in hw.FOLD_VARIANTS for r in range(world.n_repeats) for k in range(world.n_folds)]
    assert ids == [f"frozen:V{i}" for i in range(6)] + folds and len(ids) == 6 + 2 * world.n_repeats * world.n_folds
    by_id = {m["member_id"]: m for m in pre["members"]}
    assert [m["member_id"] for m in pre["members"] if m["deployed"]] == ["frozen:V4"]
    assert f"registered:{model_id_of(world, 'V4')}" in by_id["frozen:V4"]["aliases"]
    registered = sorted(p.name for p in world.models_dir.iterdir() if (p / "checkpoint.json").is_file())
    assert sorted(a for m in pre["members"] for a in m["aliases"]) == sorted(f"registered:{r}" for r in registered)
    assert all(len(m["weights_sha256_12"]) == 12 for m in pre["members"])
    assert [r["member_id"] for r in pre["leakage"]] == ids
    assert all(r["n_test_overlap"] == 0 and r["cv_split_sha256"] == "equal" for r in pre["leakage"])
    assert all(run["test_ids_absent"] for r in pre["leakage"] for run in r["source_runs"])
    assert {i["name"] for i in pre["items"]} >= {"members", "leakage"} and {i["status"] for i in pre["items"]} == {"pass"}
    text = (world.root / "members" / "preflight.json").read_text(encoding="utf-8")
    assert not any(sid in text for sid in world.test_ids) and str(world.root) not in text  # counts and ids of models only
    assert lock_files(world) == []


def test_deployed_registered_must_alias_frozen_v4_exit_3(heldout_world):
    """The registered deployed model must be the frozen V4 weights; one that aliases another frozen member exits 3."""
    world = heldout_world
    plan_path = prepare(world)
    plan, inputs = load_world_inputs(world, plan_path)
    members = evaluate_test.enumerate_members(inputs, plan, world.root / "run")
    assert [m.member_id for m in members if m.deployed] == ["frozen:V4"]
    inputs.frozen_set["deployed_model_id"] = model_id_of(world, "V3")  # registered, but it is the weights of frozen:V3
    with pytest.raises(CliError) as caught:
        evaluate_test.enumerate_members(inputs, plan, world.root / "run")
    payload = caught.value.stderr_payload()
    assert caught.value.code == 3 and payload["reason"] == "frozen_set_mismatch" and "alias frozen:V4" in payload["message"]
    inputs.frozen_set["deployed_model_id"] = "tcga_nsclc_not_registered_v1"  # not registered at all
    with pytest.raises(CliError) as caught:
        evaluate_test.enumerate_members(inputs, plan, world.root / "run")
    assert caught.value.code == 3 and caught.value.stderr_payload()["reason"] == "frozen_set_mismatch"


def test_registered_model_not_in_frozen_set_exit_3(heldout_world, capsys):
    """A model in the registry whose full weights sha equals no frozen member is refused (T-16-37)."""
    world = heldout_world
    plan = prepare(world)
    source = world.models_dir / model_id_of(world, "V1")
    extra = world.models_dir / "tcga_nsclc_unfrozen_model_v1"
    shutil.copytree(source, extra)
    document = hw.read_json(extra / "checkpoint.json")
    document["model_id"], document["weights_sha256"] = extra.name, "1" * 64
    (extra / "checkpoint.json").write_text(json.dumps(document, indent=2), encoding="utf-8")
    payload = refused(plan, capsys, 3, "frozen_set_mismatch", run_name="unfrozen")
    assert "not a frozen member" in payload["message"] and extra.name in payload["message"]
    assert preflight_json(world, "unfrozen")["status"] == "fail"
    assert lock_files(world) == []


def test_registered_model_of_another_task_does_not_block_the_members(heldout_world, capsys):
    """WR-04: a model registered later for ANOTHER task is never a candidate member, so it cannot make the attention stage or a
    code-only rerun of the spent access fail; a model of this task that is not frozen is still refused."""
    world = heldout_world
    plan_path = prepare(world)
    plan, inputs = load_world_inputs(world, plan_path)
    before = [m.member_id for m in evaluate_test.enumerate_members(inputs, plan, world.root / "run")]
    extra = world.models_dir / "other_task_unfrozen_model_v1"
    shutil.copytree(world.models_dir / model_id_of(world, "V1"), extra)
    document = hw.read_json(extra / "checkpoint.json")
    document["model_id"], document["weights_sha256"] = extra.name, "1" * 64
    document["task"]["task_id"] = "another_task"
    (extra / "checkpoint.json").write_text(json.dumps(document, indent=2), encoding="utf-8")
    after = evaluate_test.enumerate_members(inputs, plan, world.root / "run")
    assert [m.member_id for m in after] == before
    assert all(extra.name not in alias for m in after for alias in m.aliases)
    document["task"]["task_id"] = inputs.task.task_id  # the same model in this task's registry is a refusal again
    (extra / "checkpoint.json").write_text(json.dumps(document, indent=2), encoding="utf-8")
    with pytest.raises(CliError) as caught:
        evaluate_test.enumerate_members(inputs, plan, world.root / "run")
    assert caught.value.stderr_payload()["reason"] == "frozen_set_mismatch" and "not a frozen member" in str(caught.value)


def test_fold_models_pin_must_equal_the_split(heldout_world, capsys):
    """The plan's fold_models repeats and folds are a pin against the split; a missing fold checkpoint exits 3 too."""
    world = heldout_world
    wrong = {"fold_models": {"variants": list(hw.FOLD_VARIANTS), "repeats": [0], "folds": list(range(world.n_folds))}}
    refused(prepare(world, name="repeats.yaml", members=wrong), capsys, 3, "frozen_set_mismatch")
    plan = prepare(world)
    unit = world.ablation_run_dir / "variants" / "V0" / "cv" / "fold_0_rep_0" / "checkpoint"
    (checkpoint_dir,) = [p for p in unit.iterdir() if p.is_dir()]
    shutil.rmtree(checkpoint_dir)
    payload = refused(plan, capsys, 3, "frozen_set_mismatch")
    assert "fold:V0:r0f0" in payload["message"]
    assert lock_files(world) == []


def test_member_trained_on_test_slide_exit_3(heldout_world, capsys):
    """Leakage (D-03): a source run without test_ids_absent, another split, or training ids that include a test slide."""
    world = heldout_world
    plan = prepare(world)
    manifest = world.ablation_run_dir / "variants" / "V4" / "run_manifest.json"
    original = manifest.read_bytes()
    document = json.loads(original)
    document.pop("test_ids_absent")
    manifest.write_text(json.dumps(document, indent=2), encoding="utf-8")
    payload = refused(plan, capsys, 3, "leakage_detected", run_name="leak_flag")
    assert "test_ids_absent" in payload["message"]
    failed = preflight_json(world, "leak_flag")
    assert failed["status"] == "fail" and failed["failure"]["reason"] == "leakage_detected"
    assert failed["leakage"] and failed["leakage"][-1]["member_id"] == "frozen:V4"  # counts up to the failure
    manifest.write_bytes(original)

    (fold_checkpoint,) = (world.ablation_run_dir / "variants" / "V4" / "cv" / "fold_0_rep_0" / "checkpoint").glob("*/checkpoint.json")
    saved = fold_checkpoint.read_bytes()
    document = json.loads(saved)
    document["training"]["cv"]["cv_split_sha256"] = "0" * 64
    fold_checkpoint.write_text(json.dumps(document, indent=2), encoding="utf-8")
    payload = refused(plan, capsys, 3, "leakage_detected", run_name="leak_split")
    assert "another split" in payload["message"]
    fold_checkpoint.write_bytes(saved)
    code, _out, err = preflight(plan, capsys, run_name="leak_clean")  # everything restored: the preflight passes again
    assert code == 0, err

    # a fold whose recorded training ids include a test slide (the pinned split cannot be edited, so the check is
    # called on a copy of it whose first fold was widened)
    plan_obj, inputs = load_world_inputs(world, plan)
    members = evaluate_test.enumerate_members(inputs, plan_obj, world.root / "run")
    first = inputs.split.folds[0]
    test_id = inputs.test_ids[0]
    inputs.split.folds = (dataclasses.replace(first, train=(*first.train, test_id)), *inputs.split.folds[1:])
    with pytest.raises(CliError) as caught:
        evaluate_test.check_leakage(members, inputs)
    message = caught.value.stderr_payload()["message"]
    assert caught.value.code == 3 and caught.value.stderr_payload()["reason"] == "leakage_detected"
    assert "1 test slide" in message and test_id not in message
    assert lock_files(world) == []


def test_synthetic_member_in_real_run_exit_4(heldout_world, capsys):
    """Without --allow-synthetic-fixture the synthetic world is a real-mode run and its synthetic members exit 4 (D-05)."""
    world = heldout_world
    plan = prepare(world)
    payload = refused(plan, capsys, 4, "synthetic_member_in_real_run", fixture=False, run_name="real_mode")
    assert "frozen:V0" in payload["message"]
    failed = preflight_json(world, "real_mode")
    assert failed["honesty_level"] == "TRAINED-ON-REAL" and failed["failure"]["reason"] == "synthetic_member_in_real_run"
    assert lock_files(world) == []


# ------------------------------------------------------------------------------------------------ 16-13 Task 2: coverage
def test_preflight_missing_test_features_exit_6(heldout_world, capsys):
    """One encoder's cache gone for one test slide: exit 6 missing_test_features, the lock untouched, slide id only."""
    world = heldout_world
    plan = prepare(world)
    victim = min(world.test_ids)
    encoder_id = world.encoders[-1][0]
    (cache,) = cache_dirs(world, victim, encoder_id)
    shutil.rmtree(cache)
    payload = refused(plan, capsys, 6, "missing_test_features", run_name="missing")
    assert victim not in payload["message"] and "1 test slide" in payload["message"]
    coverage = hw.read_json(world.root / "missing" / "preflight_coverage.json")
    assert [s["slide_id"] for s in coverage["slides"] if s["status"] == "missing"] == [victim]
    assert coverage["n_missing"] == 1 and coverage["n_misaligned"] == 0 and coverage["n_slides"] == len(world.test_ids)
    assert {s["error_code"] for s in coverage["slides"] if s["slide_id"] == victim} == {"missing_features"}
    assert set(coverage) == {"schema", "n_slides", "n_ok", "n_missing", "n_misaligned", "encoders", "extraction_pins", "slides"}
    failed = preflight_json(world, "missing")
    assert failed["status"] == "fail" and failed["failure"]["reason"] == "missing_test_features"
    assert lock_files(world) == []


def test_preflight_misaligned_extraction_exit_6(heldout_world, capsys):
    """A test cache recorded for another extraction than the pin is misaligned (exit 6, never 5)."""
    world = heldout_world
    plan = prepare(world)
    victim = min(world.test_ids)
    (cache,) = cache_dirs(world, victim, world.encoders[0][0])
    manifest_file = cache / "feature_manifest.json"
    document = hw.read_json(manifest_file)
    document["identity"]["extraction_id"] = "ext_" + "f" * 16
    manifest_file.write_text(json.dumps(document, indent=2), encoding="utf-8")
    payload = refused(plan, capsys, 6, "misaligned_features", run_name="misaligned")
    assert victim not in payload["message"]
    coverage = hw.read_json(world.root / "misaligned" / "preflight_coverage.json")
    assert [s["slide_id"] for s in coverage["slides"] if s["status"] == "misaligned"] == [victim]
    assert lock_files(world) == []


def test_preflight_coverage_passes_and_fills_the_phase8_gate(heldout_world, capsys):
    """N/N test caches pass: preflight_coverage.json and the phase8_test_caches gate agree, and no registry file is written."""
    world = heldout_world
    plan = prepare(world)
    registry_file = world.root / "splits" / world.task_id / "cohort_features_v1.json"  # Phase 8's R evidence
    before = (registry_file.read_bytes(), registry_file.stat().st_mtime_ns)
    code, _out, err = preflight(plan, capsys, run_name="covered")
    assert code == 0, err
    n = len(world.test_ids)
    coverage = hw.read_json(world.root / "covered" / "preflight_coverage.json")
    assert coverage["n_ok"] == coverage["n_slides"] == n and coverage["n_missing"] == coverage["n_misaligned"] == 0
    assert set(coverage["encoders"]) == {encoder for encoder, _ in world.encoders}
    gate = preflight_json(world, "covered")["real_data_gates"]["phase8_test_caches"]
    assert gate["status"] == "pass" and gate["detail"]["n_ok"] == gate["detail"]["n_slides"] == n
    assert (registry_file.read_bytes(), registry_file.stat().st_mtime_ns) == before  # --verify-only is never run


def plant_result(world, slide_id: str, *, model_id: str, provenance: str, created_at: str) -> str:
    """A completed ``result.json`` of an earlier app inference on ``slide_id`` (metadata only; no logits needed)."""
    inference_id = "inf_" + hashlib.sha256(f"{slide_id}|{model_id}|{provenance}|{created_at}".encode()).hexdigest()[:16]
    directory = world.processed_dir / slide_id / "inference" / inference_id
    directory.mkdir(parents=True)
    result = {
        "inference_id": inference_id, "status": "completed", "slide_id": slide_id, "model_id": model_id,
        "model_provenance": provenance, "created_at": created_at,
    }
    (directory / "result.json").write_text(json.dumps(result), encoding="utf-8")
    return inference_id


def test_prior_test_inference_is_disclosed(heldout_world, capsys):
    """Earlier trained-model inferences on a test slide never block; they are listed in the manifest and counted per model."""
    world = heldout_world
    plan = prepare(world)
    code, _out, err = preflight(plan, capsys, run_name="clean")
    assert code == 0, err
    assert hw.read_json(world.root / "clean" / "run_manifest.json")["prior_test_inferences"] == []
    assert preflight_json(world, "clean")["disclosure"] == {}

    test_ids = sorted(world.test_ids)
    deployed = model_id_of(world, "V4")
    planted = plant_result(world, test_ids[0], model_id=deployed, provenance="trained_on_labeled_data", created_at="2026-10-01T08:00:00Z")
    plant_result(world, test_ids[1], model_id=deployed, provenance="synthetic_test_fixture", created_at="2026-10-01T09:00:00Z")
    plant_result(world, min(world.dev_ids), model_id=deployed, provenance="trained_on_labeled_data", created_at="2026-10-01T10:00:00Z")
    code, _out, err = preflight(plan, capsys, run_name="peeked")
    assert code == 0, err
    manifest = hw.read_json(world.root / "peeked" / "run_manifest.json")
    assert manifest["prior_test_inferences"] == [{"inference_id": planted, "model_id": deployed, "created_at": "2026-10-01T08:00:00Z"}]
    assert preflight_json(world, "peeked")["disclosure"] == {deployed: 1}
    assert lock_files(world) == []


def test_preflight_sanitisation_dry_run_blocks_a_leak(heldout_world, capsys, monkeypatch):
    """The metadata of every (member, test slide) record is scanned before the lock; a barcode in one exits 3."""
    world = heldout_world
    plan = prepare(world)
    barcode = "TCGA-A1-A0SB"
    real_builder = evaluate_test.build_metadata_records

    def leaky(inputs, members):
        records = real_builder(inputs, members)
        records[0]["patient_id"] = barcode  # the in-memory patient barcode reaching an output record
        return records

    acquired: list = []
    monkeypatch.setattr(TestLock, "acquire", lambda self, *a, **k: acquired.append(1))
    monkeypatch.setattr(evaluate_test, "build_metadata_records", leaky)
    payload = refused(plan, capsys, 3, "sanitisation_failed", run_name="leaky")
    assert barcode not in json.dumps(payload) and "finding" in payload["message"]
    assert barcode not in (world.root / "leaky" / "preflight.json").read_text(encoding="utf-8")
    assert acquired == [] and lock_files(world) == []
    monkeypatch.setattr(evaluate_test, "build_metadata_records", real_builder)
    code, _out, err = preflight(plan, capsys, run_name="sane")
    assert code == 0, err
    item = next(i for i in preflight_json(world, "sane")["items"] if i["name"] == "sanitisation_dry_run")
    assert item["detail"]["n_findings"] == 0 and item["detail"]["n_slides"] == len(world.test_ids)


# ------------------------------------------------------------------------------------------------ 16-13 Task 3: parity
def test_preflight_parity_gate_inclusive_tolerance(heldout_world, capsys, monkeypatch):
    """The deployed member's logits equal the stored app result within 1e-3 inclusive; 2e-3 exits 3 parity_failed."""
    world = heldout_world
    plan = prepare(world, app_result=False)
    slide = min(world.dev_ids)
    monkeypatch.setattr(evaluate_test, "run_slide_inference", lambda *a, **k: pytest.fail("a stored result exists"))
    for index, shift in enumerate((0.0, 1e-3)):  # a difference of exactly the tolerance passes
        inference_id = write_app_result(world, slide, shift=shift)
        code, _out, err = preflight(plan, capsys, run_name=f"parity_{index}")
        assert code == 0, err
        parity = hw.read_json(world.root / f"parity_{index}" / "parity.json")
        assert set(parity) == {"slide_id", "inference_id", "max_abs_logit_diff", "tolerance", "device_eval", "device_app"}
        assert parity["slide_id"] == slide and parity["inference_id"] == inference_id and parity["tolerance"] == 1e-3
        assert parity["device_eval"] == parity["device_app"] == "cpu"
        assert parity["max_abs_logit_diff"] == pytest.approx(shift, abs=1e-6)
    write_app_result(world, slide, shift=2e-3)
    payload = refused(plan, capsys, 3, "parity_failed", run_name="parity_fail")
    assert "tolerance" in payload["message"]
    failed = hw.read_json(world.root / "parity_fail" / "parity.json")
    assert failed["max_abs_logit_diff"] == pytest.approx(2e-3, abs=1e-6)
    assert preflight_json(world, "parity_fail")["status"] == "fail" and lock_files(world) == []


def test_preflight_parity_uses_plan_device_and_dev_slide(heldout_world, capsys, monkeypatch):
    """With no stored result the app path runs in process on the first development slide, on the plan's device, never auto."""
    world = heldout_world
    plan = prepare(world, app_result=False)
    calls = []

    def recorder(request, progress=None):
        calls.append(request)
        inference_id = write_app_result(world, request.slide_id)
        return hw.read_json(world.processed_dir / request.slide_id / "inference" / inference_id / "result.json")

    monkeypatch.setattr(evaluate_test, "run_slide_inference", recorder)
    code, _out, err = preflight(plan, capsys, run_name="in_process")
    assert code == 0, err
    (request,) = calls
    slide = min(world.dev_ids)
    assert request.slide_id == slide and slide not in set(world.test_ids)
    assert request.extraction.device == "cpu" and request.extraction.device != "auto"
    assert request.model_id == model_id_of(world, "V4") and request.allow_synthetic_models is True
    assert request.extraction_dir == world.processed_dir / slide / world_pins(world)[slide]
    assert request.processed_dir.resolve() == world.processed_dir.resolve()
    assert request.models_dir.resolve() == world.models_dir.resolve()
    parity = hw.read_json(world.root / "in_process" / "parity.json")
    assert parity["slide_id"] == slide and parity["device_app"] == "cpu" and parity["max_abs_logit_diff"] < 1e-6
    assert lock_files(world) == []


def test_preflight_cuda_busy_gpu_exits_5_without_cpu_fallback(heldout_world, capsys, monkeypatch):
    """--device cuda runs under the GPU session; a busy GPU is exit 5 gpu_busy, never a silent CPU run (R-26)."""
    import contextlib

    from wsi_ai.runtime.gpu_lease import GpuBusyError

    world = heldout_world
    plan = prepare(world)
    seen = {}

    @contextlib.contextmanager
    def busy(**kwargs):
        seen.update(kwargs)
        raise GpuBusyError("the lease is held", reason="lease_held")
        yield  # pragma: no cover

    monkeypatch.setattr(evaluate_test, "gpu_session", busy)
    refused(plan, capsys, 5, "gpu_busy", "--device", "cuda", "--lease-timeout", "7", run_name="busy")
    assert seen["device"] == "cuda" and seen["mode"] == "on" and seen["wait_s"] == 7.0 and seen["purpose"] == "heldout_preflight"
    assert preflight_json(world, "busy")["failure"]["reason"] == "gpu_busy" and lock_files(world) == []


def test_preflight_recipe_dry_check_instantiates_every_stage(heldout_world, capsys):
    """Each plan level of V0 and V4 runs once through the Phase 10 cascade on the development parity slide's bag."""
    world = heldout_world
    plan = prepare(world)
    code, _out, err = preflight(plan, capsys, run_name="recipe")
    assert code == 0, err
    pre = preflight_json(world, "recipe")
    rows = pre["recipe_dry_check"]
    assert [(r["variant_id"], r["level"], r["stage"]) for r in rows] == [
        ("V0", "attention_head", "attention_uv"), ("V0", "encoder_and_head", "instance_encoder"),
        ("V4", "attention_head", "attention_uv"), ("V4", "encoder_and_head", "instance_encoder"),
    ]
    _directory, prediction = deployed_prediction(world, min(world.dev_ids))
    assert {r["status"] for r in rows} == {"ok"} and {r["seed"] for r in rows} == {1337}
    assert {r["n_patches"] for r in rows} == {prediction.patch_count}
    assert all(abs(r["attention_sum"] - 1.0) < 1e-4 for r in rows)
    item = next(i for i in pre["items"] if i["name"] == "recipe_dry_check")
    assert "seed + stage index" in item["detail"]["scheme"] and item["detail"]["n_recipes"] == 4
    bad = prepare(world, name="bad_stage.yaml", attention={"randomisation": {"levels": {"encoder_and_head": "not_a_stage"}}})
    payload = refused(bad, capsys, 2, "config_invalid", run_name="bad_stage")
    assert "not_a_stage" in payload["message"] and lock_files(world) == []


# ------------------------------------------------------------------------------------------------ the real plan
def test_real_heldout_plan_is_pinned():
    """The committed plan names the real protocol, split, test set and frozen set (read-only hashing of metadata files)."""
    plan, plan_sha = evaluate_test.load_heldout_plan(REAL_PLAN)
    frozen_path = REPO / "experiments" / "runs" / plan["ablation_run_id"] / "refit" / "frozen_set.json"
    if not (REAL_SPLIT.is_file() and frozen_path.is_file() and REAL_PROTOCOL.is_file()):
        pytest.skip("the real split, frozen set or protocol is absent")
    assert plan["kind"] == "vision_heldout" and plan["plan_version"] == 1
    assert hashlib.sha256(REAL_PLAN.read_bytes()).hexdigest() == plan_sha
    protocol_sha = hashlib.sha256(REAL_PROTOCOL.read_bytes()).hexdigest()
    split_sha = hashlib.sha256(REAL_SPLIT.read_bytes()).hexdigest()
    frozen_sha = hashlib.sha256(frozen_path.read_bytes()).hexdigest()
    split = json.loads(REAL_SPLIT.read_text(encoding="utf-8"))
    frozen = json.loads(frozen_path.read_text(encoding="utf-8"))
    protocol = yaml.safe_load(REAL_PROTOCOL.read_text(encoding="utf-8"))
    assert plan["eval_protocol_sha256"] == protocol_sha == frozen["eval_protocol_sha256"]
    # The split was re-frozen after the 2026-10-26 re-acquisition (c5cb694, ADR-73): the on-disk sha differs from the plan
    # pin only in provenance, and is accepted solely through the recomputed re-derivation proof (no proof -> None -> fail).
    stage_real_split_rederivations(plan["task_id"])
    resolved = resolve_split_pin(plan["task_id"], split_sha, plan["cv_split_sha256"])
    assert plan["cv_split_sha256"] == resolved == frozen["cv_split_sha256"]
    assert plan["test_set_sha256"] == split["test"]["slide_ids_sha256"] == frozen["test_set_sha256"]
    assert plan["ablation_frozen_set_sha256"] == frozen_sha
    assert plan["members"]["deployed_model_id"] == frozen["deployed_model_id"]
    assert plan["members"]["frozen_variants"] == list(frozen["variants"])
    assert plan["ablation_run_id"] == frozen["ablation_run_id"] == "20261018-1435_ablation_6369376e"
    assert plan["attention"]["randomisation"]["levels"] == {"attention_head": "attention_uv", "encoder_and_head": "instance_encoder"}
    assert evaluate_test.plan_protocol_problems(plan, protocol) == []
    assert evaluate_test.plan_ref(REAL_PLAN, plan["eval_protocol"]).resolve() == REAL_PROTOCOL.resolve()
    assert evaluate_test.plan_ref(REAL_PLAN, plan["cv_split"]).resolve() == REAL_SPLIT.resolve()


# ------------------------------------------------------------------------------------------------ 16-15: freeze
def stage_args(plan, stage: str, run_name: str, *extra, fixture: bool = True) -> list:
    args = ["--config", plan, "--stage", stage, "--run-dir", run_name, *extra]
    if fixture:
        args.append("--allow-synthetic-fixture")
    return args


def passed_preflight(plan, capsys, run_name: str) -> None:
    code, _out, err = preflight(plan, capsys, run_name=run_name)
    assert code == 0, err


def stage_refused(args, capsys, expected_code: int, expected_reason: str) -> dict:
    code, out, err = run_main(args, capsys)
    assert code == expected_code, (code, out, err)
    payload = stderr_json(err)
    assert payload["error"] == payload["reason"] == expected_reason and payload["exit_code"] == expected_code, payload
    return payload


def canonical_sha(subject: dict) -> str:
    return hashlib.sha256(json.dumps(subject, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def access_set_of(world, run_name: str) -> dict:
    return hw.read_json(world.root / run_name / "test" / "test_access_set.json")


NO_SEEDS = {"members": {"seed_refits": {"enabled": False}}}  # the user's skip decision (D-08): freeze needs no seed member


def test_freeze_writes_access_set_with_20_recipes_and_subject_sha(heldout_world, capsys):
    """Tracer: preflight then freeze writes test/test_access_set.json once: 36 members with aliases, 20 recipes and the
    canonical-JSON subject sha that the manifest records (D-05, D-06, D-23)."""
    world = heldout_world
    plan = prepare(world, **NO_SEEDS)
    passed_preflight(plan, capsys, "frz")
    code, out, err = run_main(stage_args(plan, "freeze", "frz"), capsys)
    assert code == 0, err
    lines = out.strip().splitlines()
    assert lines[-1] == access_count_line(0)
    summary = json.loads("\n".join(lines[:-1]))
    run_dir = world.root / "frz"
    document = access_set_of(world, "frz")
    assert list(document) == [
        "schema", "task_id", "cv_split_sha256", "test_set_sha256", "eval_protocol_sha256", "plan_sha256", "ablation_run_id",
        "frozen_set_sha256", "deployed_member_id", "members", "derived", "created_at",
    ]
    split = split_doc(world)
    frozen = hw.read_json(world.frozen_set_path)
    assert document["schema"] == evaluate_test.ACCESS_SET_SCHEMA == "heldout-access-set/1.0"
    assert document["task_id"] == world.task_id and document["deployed_member_id"] == "frozen:V4"
    assert document["cv_split_sha256"] == hw.sha256_of(world.split_path)
    assert document["test_set_sha256"] == split["test"]["slide_ids_sha256"]
    assert document["eval_protocol_sha256"] == hw.sha256_of(world.protocol_path)
    assert document["plan_sha256"] == hw.sha256_of(plan) and document["ablation_run_id"] == world.ablation_run_dir.name
    assert document["frozen_set_sha256"] == hw.sha256_of(world.frozen_set_path)

    members = {m["member_id"]: m for m in document["members"]}
    assert len(members) == len(document["members"]) == 6 + 2 * world.n_repeats * world.n_folds
    assert sorted(m for m in members if members[m]["role"] == "frozen") == [f"frozen:V{k}" for k in range(6)]
    assert not [m for m in members.values() if m["role"] == "seed"]
    assert [m["member_id"] for m in document["members"] if m["deployed"]] == ["frozen:V4"]
    for variant, entry in frozen["variants"].items():
        member = members[f"frozen:{variant}"]
        assert member["weights_sha256"] == entry["weights_sha256"] and member["contract_sha256"] == entry["contract_sha256"]
        assert member["model_id"] == entry["model_id"] and member["variant_id"] == variant
        assert member["aliases"] == [f"registered:{entry['model_id']}"]  # a registered model is an alias, never a member
    for member in members.values():
        assert re.fullmatch(r"[0-9a-f]{64}", member["weights_sha256"]) and re.fullmatch(r"[0-9a-f]{64}", member["contract_sha256"])
        if member["role"] == "fold":
            assert member["aliases"] == [] and member["variant_id"] in {"V0", "V4"} and not member["deployed"]
            assert re.fullmatch(r"fold:V[04]:r\d+f\d+", member["member_id"])

    derived = document["derived"]
    assert len(derived) == 20 and len({r["recipe_id"] for r in derived}) == 20
    assert {(r["parent_member_id"], r["stage"], r["seed"]) for r in derived} == {
        (f"frozen:{v}", stage, seed)
        for v in ("V0", "V4") for stage in ("attention_uv", "instance_encoder") for seed in range(1337, 1342)
    }
    assert all(r["recipe_id"] == f"rand:{r['parent_member_id']}:{r['stage']}:{r['seed']}" for r in derived)
    assert derived[0] == {
        "recipe_id": "rand:frozen:V0:attention_uv:1337", "parent_member_id": "frozen:V0", "stage": "attention_uv", "seed": 1337,
    }

    from wsi_ai.evaluation.test_lock import subject_sha256

    subject = {k: v for k, v in document.items() if k != "created_at"}
    assert evaluate_test.access_subject(document) == subject
    sha = subject_sha256(subject)
    assert sha == canonical_sha(subject) == summary["subject_sha256"]
    manifest = hw.read_json(run_dir / "run_manifest.json")
    assert manifest["subject_sha256"] == manifest["freeze"]["subject_sha256"] == sha
    assert manifest["freeze"]["file"] == "test/test_access_set.json" and manifest["freeze"]["n_derived"] == 20
    assert manifest["freeze"]["sha256"] == hw.sha256_of(run_dir / "test" / "test_access_set.json")
    assert manifest["freeze"]["n_members"] == len(members) and manifest["freeze"]["n_seed"] == 0
    assert manifest["stages_run"] == ["freeze", "preflight"] and set(manifest["stage_seconds"]) == {"preflight", "freeze"}
    assert manifest["test_access_count"] == 0 and manifest["test_access"]["status"] == "locked"
    assert manifest["plan_git_check"] == "passed" and "prior_test_inferences" in manifest and manifest["test_lock"]  # carried forward
    assert manifest["evv02_partial"] is True  # seed refits were disabled by the plan
    assert [d["message"] for d in manifest["deviations"]] == ["seed stability not run; fold stability only"]
    assert manifest["deviations"][0]["reason"] == "disabled_by_plan"
    for path in (run_dir / "run_manifest.json", run_dir / "test" / "test_access_set.json"):
        assert str(world.root) not in path.read_text(encoding="utf-8"), path.name  # repo-relative paths only (D-27)
    assert lock_files(world) == []

    # the subject is a pure function of the members, the pins and the recipes: created_at is not part of it
    plan_doc, inputs = load_world_inputs(world, plan)
    rebuilt = evaluate_test.enumerate_members(inputs, plan_doc, run_dir)
    again = evaluate_test.build_access_set(inputs, plan_doc, rebuilt, hw.sha256_of(plan), created_at="1999-01-01T00:00:00Z")
    assert evaluate_test.access_subject(again) == subject and subject_sha256(evaluate_test.access_subject(again)) == sha


def test_freeze_refuses_overwrite(heldout_world, capsys):
    world = heldout_world
    plan = prepare(world, **NO_SEEDS)
    passed_preflight(plan, capsys, "twice")
    assert run_main(stage_args(plan, "freeze", "twice"), capsys)[0] == 0
    path = world.root / "twice" / "test" / "test_access_set.json"
    before = path.read_bytes()
    payload = stage_refused(stage_args(plan, "freeze", "twice"), capsys, 2, "outputs_exist_without_rerun")
    assert "never overwritten" in payload["message"]
    assert path.read_bytes() == before and lock_files(world) == []


def test_freeze_refuses_missing_member_exit_3(heldout_world, capsys):
    """A fold checkpoint removed after the preflight, and a member whose weights no longer match their SHA, exit 3 and
    leave no access set (T-16-45, T-16-48)."""
    world = heldout_world
    plan = prepare(world, **NO_SEEDS)
    passed_preflight(plan, capsys, "gone")
    corrupt = next((world.ablation_run_dir / "variants" / "V4" / "cv" / "fold_1_rep_1" / "checkpoint").glob("*/model_weights.pt"))
    with corrupt.open("ab") as handle:
        handle.write(b"x")
    payload = stage_refused(stage_args(plan, "freeze", "gone"), capsys, 3, "frozen_set_mismatch")
    assert "r1f1" in payload["message"] and "weights" in payload["message"]
    shutil.rmtree(next((world.ablation_run_dir / "variants" / "V0" / "cv" / "fold_0_rep_0" / "checkpoint").glob("*")))
    payload = stage_refused(stage_args(plan, "freeze", "gone"), capsys, 3, "frozen_set_mismatch")
    assert "fold:V0:r0f0" in payload["message"]
    assert not (world.root / "gone" / "test").exists() and lock_files(world) == []
    assert hw.read_json(world.root / "gone" / "run_manifest.json")["last_failure"]["stage"] == "freeze"


def test_freeze_leaves_lock_untouched(heldout_world, capsys, monkeypatch):
    """freeze never calls acquire and never creates the lock file; the count stays 0 (D-07, D-09)."""
    world = heldout_world
    plan = prepare(world, **NO_SEEDS)
    passed_preflight(plan, capsys, "lock")

    def forbidden(self, *args, **kwargs):
        raise AssertionError("freeze must never acquire the held-out lock")

    monkeypatch.setattr(TestLock, "acquire", forbidden)
    code, out, err = run_main(stage_args(plan, "freeze", "lock"), capsys)
    assert code == 0, err
    assert out.strip().splitlines()[-1] == access_count_line(0) and lock_files(world) == []
    assert TestLock.from_cv_split_dict(split_doc(world)).access_count() == 0
    assert not world.locks_dir.exists() or not any(world.locks_dir.iterdir())


def test_freeze_needs_a_passing_preflight_of_the_same_plan_exit_2(heldout_world, capsys):
    world = heldout_world
    plan = prepare(world, **NO_SEEDS)
    stage_refused(["--config", plan, "--stage", "freeze", "--allow-synthetic-fixture"], capsys, 2, "config_invalid")
    payload = stage_refused(stage_args(plan, "freeze", "never-made"), capsys, 2, "config_invalid")
    assert "preflight" in payload["message"]
    passed_preflight(plan, capsys, "pf")
    path = world.root / "pf" / "preflight.json"
    document = hw.read_json(path)
    path.write_text(json.dumps({**document, "status": "fail"}), encoding="utf-8")
    assert "did not pass" in stage_refused(stage_args(plan, "freeze", "pf"), capsys, 2, "config_invalid")["message"]
    path.write_text(json.dumps({**document, "plan_sha256": "0" * 64}), encoding="utf-8")
    stage_refused(stage_args(plan, "freeze", "pf"), capsys, 2, "config_invalid")
    path.unlink()
    stage_refused(stage_args(plan, "freeze", "pf"), capsys, 2, "config_invalid")
    for flag in (["--confirm-unlock"], ["--device", "cpu"], ["--rerun"]):
        assert flag[0] in stage_refused(stage_args(plan, "freeze", "pf", *flag), capsys, 2, "config_invalid")["message"]
    assert not (world.root / "pf" / "test").exists() and lock_files(world) == []


def test_freeze_requires_the_planned_seed_refits_exit_3(heldout_world, capsys):
    """The default plan asks for two seed refits: a freeze without them is a missing member (exit 3), because a member
    added after the freeze would be a second access (D-08, D-09)."""
    world = heldout_world
    plan = prepare(world)
    passed_preflight(plan, capsys, "noseed")
    payload = stage_refused(stage_args(plan, "freeze", "noseed"), capsys, 3, "frozen_set_mismatch")
    assert "seed:V4:3337" in payload["message"] and "seed-refits" in payload["message"]
    assert not (world.root / "noseed" / "test").exists() and lock_files(world) == []


def test_freeze_synthetic_member_in_real_mode_exit_4(heldout_world, capsys):
    """Without --allow-synthetic-fixture the synthetic checkpoints of the world are refused with exit 4 (D-05)."""
    world = heldout_world
    plan = prepare(world, **NO_SEEDS)
    passed_preflight(plan, capsys, "real")
    stage_refused(stage_args(plan, "freeze", "real", fixture=False), capsys, 4, "synthetic_member_in_real_run")
    assert not (world.root / "real" / "test").exists() and lock_files(world) == []


# ------------------------------------------------------------------------------------------------ 16-15: seed refits
SEEDS = (3337, 3338)


def seed_dir_of(world, run_name: str, seed: int) -> Path:
    return world.root / run_name / "aux" / "seed_refits" / f"V4_seed{seed}"


def seed_contract(world, run_name: str, seed: int) -> dict:
    return hw.read_json(seed_dir_of(world, run_name, seed) / "checkpoint" / f"tcga_nsclc_aux_v4_seed{seed}" / "checkpoint.json")


def set_phase9_refit_seconds(world, seconds: float, variant: str = "V4") -> None:
    """Make the Phase 9 refit time of the tmp world known (the synthetic refit takes milliseconds): epoch_seconds in its report."""
    path = world.ablation_run_dir / "refit" / variant / "report.json"
    document = hw.read_json(path)
    document["epoch_seconds"] = seconds
    path.write_text(json.dumps(document), encoding="utf-8")


def test_seed_refit_changes_weights_default_seed_unchanged(heldout_world, capsys):
    """Two V4 seed refits on split.refit only: seeds 3337 and 3338 in the contracts, other weights than frozen:V4's and
    than each other, the temperature of frozen:V4, aux-only and unregistered; the default refit seed stays 1337; the freeze
    afterwards lists both as role seed (D-08, D-09)."""
    import inspect

    import refit_model

    world = heldout_world
    plan = prepare(world)
    passed_preflight(plan, capsys, "sr")
    registry_before = sorted(p.name for p in world.models_dir.iterdir())
    code, out, err = run_main(stage_args(plan, "seed-refits", "sr"), capsys)
    assert code == 0, err
    lines = out.strip().splitlines()
    assert lines[-1] == access_count_line(0)
    summary = json.loads("\n".join(lines[:-1]))
    assert summary["stage"] == "seed-refits" and summary["status"] == "pass" and summary["evv02_partial"] is False

    frozen = hw.read_json(world.frozen_set_path)["variants"]["V4"]
    default = hw.read_json(
        world.ablation_run_dir / "refit" / "V4" / "checkpoint" / frozen["model_id"] / "checkpoint.json"
    )
    assert default["training"]["refit"]["seed"] == 1337  # the default refit seed is unchanged
    assert hw.read_json(world.ablation_run_dir / "refit" / "V4" / "run_manifest.json")["seeds"]["refit"] == 1337
    assert inspect.signature(refit_model.refit_from_cv_run).parameters["seed"].default is None

    shas = {frozen["weights_sha256"]}
    for seed in SEEDS:
        directory = seed_dir_of(world, "sr", seed)
        contract = seed_contract(world, "sr", seed)
        assert contract["training"]["refit"]["seed"] == seed and contract["model_id"] == f"tcga_nsclc_aux_v4_seed{seed}"
        assert contract["calibration"]["temperature"] == frozen["temperature"]
        assert contract["training"]["refit"]["epochs"] == default["training"]["refit"]["epochs"]
        assert contract["weights_sha256"] not in shas  # other weights than frozen:V4's and than the other seed's
        shas.add(contract["weights_sha256"])
        manifest = hw.read_json(directory / "run_manifest.json")
        assert manifest["status"] == "completed" and manifest["test_ids_absent"] is True and manifest["seeds"]["refit"] == seed
        record = hw.read_json(directory / "seed_refit.json")
        assert record["schema"] == "heldout-seed-refit/1.0" and record["seed"] == seed and record["variant_id"] == "V4"
        assert record["calibration_note"] == "copied from V4 refit; auxiliary" and record["registered"] is False
        assert record["weights_sha256"] == contract["weights_sha256"] and record["test_ids_absent"] is True
        assert record["temperature"] == frozen["temperature"] and record["model_id"] == contract["model_id"]
        assert str(world.root) not in (directory / "seed_refit.json").read_text(encoding="utf-8")
    assert sorted(p.name for p in world.models_dir.iterdir()) == registry_before  # seed refits are never registered
    run_manifest = hw.read_json(world.root / "sr" / "run_manifest.json")
    assert run_manifest["evv02_partial"] is False and run_manifest["deviations"] == []
    assert run_manifest["seed_refits"]["variant"] == "V4" and run_manifest["seed_refits"]["seeds"] == list(SEEDS)
    assert [m["member_id"] for m in run_manifest["seed_refits"]["members"]] == [f"seed:V4:{s}" for s in SEEDS]
    assert run_manifest["stages_run"] == ["preflight", "seed-refits"] and "prior_test_inferences" in run_manifest
    assert lock_files(world) == [] and run_manifest["test_access_count"] == 0

    code, _out, err = run_main(stage_args(plan, "freeze", "sr"), capsys)  # the freeze now includes the seed members
    assert code == 0, err
    document = access_set_of(world, "sr")
    seeds = [m for m in document["members"] if m["role"] == "seed"]
    assert [m["member_id"] for m in seeds] == [f"seed:V4:{s}" for s in SEEDS]
    assert all(m["variant_id"] == "V4" and m["aliases"] == [] and not m["deployed"] for m in seeds)
    assert {m["weights_sha256"] for m in seeds} == shas - {frozen["weights_sha256"]}
    n_fixed = 6 + 2 * world.n_repeats * world.n_folds  # frozen V0..V5 plus the V0 and V4 fold models of the world
    assert len(document["members"]) == n_fixed + 2
    manifest = hw.read_json(world.root / "sr" / "run_manifest.json")
    assert manifest["freeze"]["n_seed"] == 2 and manifest["freeze"]["n_leakage_checked"] == n_fixed + 2
    assert manifest["evv02_partial"] is False and manifest["deviations"] == [] and manifest["seed_refits"]["variant"] == "V4"
    assert lock_files(world) == []


def test_seed_refits_resume_does_not_retrain_and_refuses_a_stub(heldout_world, capsys, monkeypatch):
    import run_ablation

    world = heldout_world
    plan = prepare(world)
    passed_preflight(plan, capsys, "res")
    stub = seed_dir_of(world, "res", 3337)
    stub.mkdir(parents=True)
    payload = stage_refused(stage_args(plan, "seed-refits", "res"), capsys, 2, "outputs_exist_without_rerun")
    assert "V4_seed3337" in payload["message"] and not any(stub.iterdir())
    stub.rmdir()
    assert run_main(stage_args(plan, "seed-refits", "res"), capsys)[0] == 0
    weights = {s: seed_contract(world, "res", s)["weights_sha256"] for s in SEEDS}

    def never(*args, **kwargs):
        raise AssertionError("a completed seed refit must not be trained again")

    monkeypatch.setattr(run_ablation, "refit_variant_with_seed", never)
    code, out, err = run_main(stage_args(plan, "seed-refits", "res"), capsys)
    assert code == 0, err
    summary = json.loads("\n".join(out.strip().splitlines()[:-1]))
    assert [m["status"] for m in summary["seed_refits"]] == ["resumed", "resumed"]
    assert {s: seed_contract(world, "res", s)["weights_sha256"] for s in SEEDS} == weights


def test_seed_refits_budget_skip_records_deviation(heldout_world, capsys):
    """max_hours 0.0001 (the budget rule) and enabled false (the user's skip) each skip both refits, record the deviation
    and evv02_partial true; the freeze then lists no seed member (D-08)."""
    world = heldout_world
    set_phase9_refit_seconds(world, 10.0)
    budget_plan = prepare(world, name="budget.yaml", members={"seed_refits": {"max_hours": 0.0001}})
    off_plan = prepare(world, name="off.yaml", members={"seed_refits": {"enabled": False}})
    for plan, run_name, reason in ((budget_plan, "budget", "budget"), (off_plan, "off", "disabled_by_plan")):
        passed_preflight(plan, capsys, run_name)
        code, out, err = run_main(stage_args(plan, "seed-refits", run_name), capsys)
        assert code == 0, err
        summary = json.loads("\n".join(out.strip().splitlines()[:-1]))
        assert summary["status"] == "skipped" and summary["evv02_partial"] is True and summary["reason"] == reason
        assert not (world.root / run_name / "aux").exists()
        manifest = hw.read_json(world.root / run_name / "run_manifest.json")
        assert manifest["evv02_partial"] is True and manifest["seed_refits"]["skipped"] == reason
        (deviation,) = manifest["deviations"]
        assert deviation["message"] == "seed stability not run; fold stability only" and deviation["reason"] == reason
        assert deviation["kind"] == "seed_refits_skipped" and deviation["decision"] == "D-08"
        if reason == "budget":
            assert deviation["projected_seconds"] > deviation["limit_seconds"] == 0.36
        code, _out, err = run_main(stage_args(plan, "freeze", run_name), capsys)
        assert code == 0, err
        document = access_set_of(world, run_name)
        assert not [m for m in document["members"] if m["role"] == "seed"]
        assert len(document["members"]) == 6 + 2 * world.n_repeats * world.n_folds
        frozen_manifest = hw.read_json(world.root / run_name / "run_manifest.json")
        assert frozen_manifest["evv02_partial"] is True and len(frozen_manifest["deviations"]) == 1
        assert frozen_manifest["freeze"]["n_seed"] == 0
    assert lock_files(world) == []


def test_seed_refit_budget_rule_at_the_measured_cost():
    """At the measured cost of a V4 refit (about 6 minutes, RESEARCH C18) the 3 h budget does not trigger; it triggers only
    when the projection strictly exceeds max_hours (D-08)."""
    cfg = evaluate_test.SeedRefitPlan(True, "V4", SEEDS, 3.0)
    measured = evaluate_test.seed_refit_budget(cfg, 350.0)
    assert measured == {"refit_seconds": 350.0, "projected_seconds": 700.0, "limit_seconds": 10800.0, "exceeded": False}
    assert evaluate_test.seed_refit_budget(cfg, 5400.0)["exceeded"] is False  # exactly the limit is inside the budget
    assert evaluate_test.seed_refit_budget(cfg, 5401.0)["exceeded"] is True


def test_seed_refits_gpu_busy_exit_5_no_cpu_fallback(heldout_world, capsys, monkeypatch):
    """--device cuda holds one gpu_session; a busy GPU is exit 5 gpu_busy with no aux checkpoint and no CPU training (D-08, D-40)."""
    import contextlib

    import refit_model
    import run_ablation
    from wsi_ai.runtime.gpu_lease import GpuBusyError
    from wsi_ai.runtime.gpu_session import GPU_BUSY_EXIT_CODE

    world = heldout_world
    plan = prepare(world)
    passed_preflight(plan, capsys, "busy")
    seen = {}

    @contextlib.contextmanager
    def busy(**kwargs):
        seen.update(kwargs)
        raise GpuBusyError("the lease is held", reason="lease_held")
        yield  # pragma: no cover

    def trained(*args, **kwargs):
        raise AssertionError("nothing may be trained when the GPU is busy")

    monkeypatch.setattr(evaluate_test, "gpu_session", busy)
    monkeypatch.setattr(run_ablation, "refit_variant_with_seed", trained)
    monkeypatch.setattr(refit_model, "run_refit", trained)
    payload = stage_refused(
        stage_args(plan, "seed-refits", "busy", "--device", "cuda", "--lease-timeout", "7"), capsys, GPU_BUSY_EXIT_CODE, "gpu_busy"
    )
    assert GPU_BUSY_EXIT_CODE == 5 and evaluate_test.GPU_BUSY_EXIT_CODE is GPU_BUSY_EXIT_CODE
    assert seen["device"] == "cuda" and seen["wait_s"] == 7.0 and seen["purpose"] == "heldout_seed_refits"
    assert payload["message"].startswith("The GPU cannot be used")
    assert not (world.root / "busy" / "aux").exists() and lock_files(world) == []
    manifest = hw.read_json(world.root / "busy" / "run_manifest.json")
    assert manifest["last_failure"] == {"reason": "gpu_busy", "exit_code": 5, "stage": "seed-refits"}


def test_seed_refits_one_session_for_both_refits_on_the_requested_device(heldout_world, capsys, monkeypatch):
    """With cuda one session is held for both refits: the helper gets the session's lease, session_held and the
    requested device (the Phase 9 manifest device is only the default); the seed and model id follow the plan (D-08)."""
    import contextlib
    from types import SimpleNamespace

    import run_ablation

    world = heldout_world
    plan = prepare(world)
    passed_preflight(plan, capsys, "one")
    opened, calls = [], []

    @contextlib.contextmanager
    def fake_session(**kwargs):
        opened.append(kwargs)
        yield SimpleNamespace(lease="LEASE")

    class Stop(Exception):
        pass

    def recorder(*args, **kwargs):
        calls.append((args, kwargs))
        raise Stop

    monkeypatch.setattr(evaluate_test, "gpu_session", fake_session)
    monkeypatch.setattr(run_ablation, "refit_variant_with_seed", recorder)
    with pytest.raises(Stop):
        evaluate_test.main([str(a) for a in stage_args(plan, "seed-refits", "one", "--device", "cuda")])
    capsys.readouterr()
    assert len(opened) == 1 and opened[0]["device"] == "cuda" and opened[0]["holder_kind"] == "cli"
    ((_, kwargs),) = calls
    assert kwargs["device"] == "cuda" and kwargs["session_held"] is True and kwargs["held_lease"] == "LEASE"
    assert kwargs["variant"] == "V4" and kwargs["seed"] == 3337 and kwargs["model_id"] == "tcga_nsclc_aux_v4_seed3337"
    assert kwargs["run_dir"] == seed_dir_of(world, "one", 3337).resolve()
    assert kwargs["run_id"].endswith("seed_refit_V4_3337")

    calls.clear()
    with pytest.raises(Stop):  # without --device: the device of the Phase 9 run manifest (cpu), no session, no held lease
        evaluate_test.main([str(a) for a in stage_args(plan, "seed-refits", "one")])
    capsys.readouterr()
    assert len(opened) == 1 and calls[0][1]["device"] == "cpu" and calls[0][1]["session_held"] is False
    assert calls[0][1]["held_lease"] is None


def test_seed_refit_temperature_must_equal_frozen_v4_exit_3(heldout_world, capsys, monkeypatch):
    """A seed refit whose calibration temperature differs from frozen:V4's is refused (D-08)."""
    import run_ablation

    world = heldout_world
    plan = prepare(world)
    passed_preflight(plan, capsys, "temp")
    real = run_ablation.refit_variant_with_seed

    def tampered(*args, **kwargs):
        summary = real(*args, **kwargs)
        path = Path(kwargs["run_dir"]) / "checkpoint" / kwargs["model_id"] / "checkpoint.json"
        contract = hw.read_json(path)
        contract["calibration"]["temperature"] = 7.5
        path.write_text(json.dumps(contract), encoding="utf-8")
        return summary

    monkeypatch.setattr(run_ablation, "refit_variant_with_seed", tampered)
    payload = stage_refused_with(plan, "seed-refits", "temp", capsys, 3, "frozen_set_mismatch")
    assert "temperature" in payload["message"] and not (seed_dir_of(world, "temp", 3337) / "seed_refit.json").exists()


def stage_refused_with(plan, stage: str, run_name: str, capsys, code: int, reason: str, *extra) -> dict:
    return stage_refused(stage_args(plan, stage, run_name, *extra), capsys, code, reason)


def test_seed_refits_need_a_preflight_and_take_only_their_flags(heldout_world, capsys):
    world = heldout_world
    plan = prepare(world)
    stage_refused(["--config", plan, "--stage", "seed-refits", "--allow-synthetic-fixture"], capsys, 2, "config_invalid")
    stage_refused_with(plan, "seed-refits", "absent", capsys, 2, "config_invalid")
    passed_preflight(plan, capsys, "flags")
    for flag in (["--confirm-unlock"], ["--rerun"], ["--new-test-access"]):
        assert flag[0] in stage_refused_with(plan, "seed-refits", "flags", capsys, 2, "config_invalid", *flag)["message"]
    stage_refused_with(plan, "seed-refits", "flags", capsys, 2, "config_invalid", "--lease-timeout", "0")
    # a run whose preflight was made in another mode is refused before anything is trained (honesty must match)
    payload = stage_refused(stage_args(plan, "seed-refits", "flags", fixture=False), capsys, 2, "config_invalid")
    assert "SYNTHETIC-TESTED" in payload["message"] or "TRAINED-ON-REAL" in payload["message"]
    assert not (world.root / "flags" / "aux").exists() and lock_files(world) == []


# ------------------------------------------------------------------------------------------------ 16-17: run (the unlock)
D28_FILES = (
    "test_access_set.json", "test_access.json", "predictions.jsonl", "attention.h5", "metrics.json", "calibration.json",
    "strata.json", "comparisons.json", "cv_vs_test.json", "aux_metrics.json",
)
TOP_LEVEL = ("test_access_count", "rerun_count", "subject_sha256", "honesty_level", "label")
JSON_ARTIFACTS = ("metrics.json", "calibration.json", "strata.json", "comparisons.json", "cv_vs_test.json", "aux_metrics.json")


def frozen_run(world, capsys, run_name: str, *, seeds: bool = False, **overrides) -> Path:
    """preflight (+ seed-refits when ``seeds``) + freeze in ``run_name``; returns the committed plan."""
    plan = prepare(world, **({} if seeds else NO_SEEDS), **overrides)
    passed_preflight(plan, capsys, run_name)
    if seeds:
        code, _out, err = run_main(stage_args(plan, "seed-refits", run_name), capsys)
        assert code == 0, err
    code, _out, err = run_main(stage_args(plan, "freeze", run_name), capsys)
    assert code == 0, err
    return plan


def unlock(plan, run_name: str, capsys, *extra, fixture: bool = True):
    """``--stage run`` in ``run_name``; ``(code, out, err)``."""
    return run_main(stage_args(plan, "run", run_name, *extra, fixture=fixture), capsys)


def run_test_dir(world, run_name: str) -> Path:
    return world.root / run_name / "test"


def lock_count(world) -> int:
    return TestLock.from_cv_split_dict(split_doc(world)).access_count()


def read_predictions(world, run_name: str) -> list[dict]:
    path = run_test_dir(world, run_name) / "predictions.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_unlock_single_access_writes_every_evv01_artifact(heldout_world, capsys):
    """Tracer: preflight, seed refits, freeze and one run spend exactly one access and leave every D-28 test/ file, the
    access record and a manifest that mirrors the lock (D-02, D-07, D-14, D-28, D-29)."""
    import h5py

    world = heldout_world
    plan = frozen_run(world, capsys, "unl", seeds=True)
    assert lock_count(world) == 0 and lock_files(world) == []
    code, out, err = unlock(plan, "unl", capsys)
    assert code == 0, err
    lines = out.strip().splitlines()
    assert lines[-1] == access_count_line(1)
    summary = json.loads("\n".join(lines[:-1]))
    assert summary["stage"] == "run" and summary["status"] == "pass" and summary["is_new"] is True
    assert summary["test_access_count"] == 1 and summary["rerun_count"] == 0

    assert lock_count(world) == 1
    tests = run_test_dir(world, "unl")
    assert sorted(p.name for p in tests.iterdir()) == sorted(D28_FILES)  # nothing left in .run_tmp
    document = access_set_of(world, "unl")
    members = [m["member_id"] for m in document["members"]]
    n_seed = sum(m["role"] == "seed" for m in document["members"])
    assert n_seed == 2 and len(members) == 6 + 2 * world.n_repeats * world.n_folds + 2

    # predictions: members x test slides, in access-set member order then slide id
    rows = read_predictions(world, "unl")
    assert len(rows) == len(members) * len(world.test_ids) == summary["n_predictions"]
    assert [(r["member_id"], r["slide_id"]) for r in rows] == [(m, s) for m in members for s in sorted(world.test_ids)]
    assert set(rows[0]) == set(evaluate_test.heldout.REQUIRED_ROW_KEYS)
    assert all(re.fullmatch(r"pat_[0-9a-f]{16}", r["patient_key"]) for r in rows)

    subject = canonical_sha({k: v for k, v in document.items() if k != "created_at"})
    for name in JSON_ARTIFACTS:
        payload = hw.read_json(tests / name)
        assert all(key in payload for key in TOP_LEVEL), name
        assert payload["test_access_count"] == 1 and payload["rerun_count"] == 0 and payload["subject_sha256"] == subject, name
        assert payload["honesty_level"] == "SYNTHETIC-TESTED" and payload["label"].startswith("SYNTHETIC FIXTURE"), name
    metrics = hw.read_json(tests / "metrics.json")
    assert sorted(metrics["members"]) == [f"frozen:V{k}" for k in range(6)]
    assert metrics["deployed_member_id"] == "frozen:V4" and metrics["members"]["frozen:V4"]["deployed"] is True
    assert all(entry["registered"] and len(entry["aliases"]) == 1 for entry in metrics["members"].values())
    assert metrics["members"]["frozen:V0"]["deployed"] is False and "selective_prediction" in metrics
    assert sorted(hw.read_json(tests / "aux_metrics.json")["members"]) == sorted(m for m in members if not m.startswith("frozen:"))
    assert sorted(hw.read_json(tests / "cv_vs_test.json")["variants"]) == [f"V{k}" for k in range(6)]
    assert [p["id"] for p in hw.read_json(tests / "comparisons.json")["pairs"]] == ["T-H1", "T-H2", "T-H3", "T-D1", "T-D2"]
    assert set(hw.read_json(tests / "strata.json")["members"]) == set(metrics["members"])
    assert set(hw.read_json(tests / "calibration.json")["members"]) == set(metrics["members"])

    # the access record carries the lock key (task id and test-set sha) and no absolute path
    record = hw.read_json(tests / "test_access.json")
    assert record["task_id"] == world.task_id and record["test_set_sha256"] == split_doc(world)["test"]["slide_ids_sha256"]
    assert record["test_access_count"] == 1 and record["is_new"] is True and record["subject_sha256"] == subject
    assert str(world.root) not in (tests / "test_access.json").read_text(encoding="utf-8")

    # attention.h5: /<member_key>/<slide_id> with attention float32 [N]; channel_gate_mean for frozen:V4 only
    with h5py.File(tests / "attention.h5", "r") as handle:
        assert sorted(handle) == sorted(m.replace(":", "__") for m in members)
        slide = min(world.test_ids)
        v4 = handle["frozen__V4"][slide]
        assert v4["attention"].dtype.name == "float32" and v4["attention"].ndim == 1
        assert v4["channel_gate_mean"].shape[0] == v4["attention"].shape[0] and v4["channel_gate_mean"].ndim == 2
        assert "channel_gate_mean" not in handle["frozen__V0"][slide] and "channel_gate_mean" not in handle["fold__V4__r0f0"][slide]
        assert int(v4.attrs["patch_count"]) == v4["attention"].shape[0] and re.fullmatch(r"pat_[0-9a-f]{16}", v4.attrs["patient_key"])
        assert v4.attrs["extraction_id"] == world_pins(world)[slide]

    manifest = hw.read_json(world.root / "unl" / "run_manifest.json")
    grant_sha = hw.sha256_of(next(world.locks_dir.rglob("*.json")))
    assert manifest["test_access_count"] == 1 and manifest["test_access"]["status"] == "unlocked" and manifest["status"] == "completed"
    assert manifest["lock_file_sha256_after"] == record["lock_file_sha256_after"] == grant_sha
    assert manifest["test_lock"]["task_id"] == world.task_id and manifest["subject_sha256"] == subject
    assert manifest["stages_run"] == ["freeze", "preflight", "run", "seed-refits"] and "run" in manifest["stage_seconds"]
    assert manifest["torch_threads"] >= 1 and manifest["device"] == "cpu" and "prior_test_inferences" in manifest
    assert manifest["freeze"]["subject_sha256"] == subject and manifest["run"]["n_predictions"] == len(rows)
    assert sorted(m["member_id"] for m in manifest["models"]) == sorted(members)
    assert set(manifest["run"]["outputs"]) == set(D28_FILES) - {"test_access_set.json", "test_access.json"}


def trained_frozen_run(world, capsys, run_name: str) -> Path:
    """Real-mode (TRAINED-ON-REAL label in a tmp world) preflight and freeze; the checkpoints are relabelled by the fixture
    helper (a fixture label, never evidence), so ``--allow-synthetic-fixture`` is not in play (RESEARCH Pitfall 10, Q5)."""
    hw.make_trained_provenance(world)
    plan = prepare(world, **NO_SEEDS)
    code, _out, err = preflight(plan, capsys, run_name=run_name, fixture=False)
    assert code == 0, err
    code, _out, err = run_main(stage_args(plan, "freeze", run_name, fixture=False), capsys)
    assert code == 0, err
    return plan


def no_test_outputs(world, run_name: str) -> bool:
    """Only the frozen access set may be in test/: nothing was scored or published."""
    return sorted(p.name for p in run_test_dir(world, run_name).iterdir()) == ["test_access_set.json"]


def test_run_requires_confirm_unlock_exit_4(heldout_world, capsys):
    """A first TRAINED-ON-REAL access needs --confirm-unlock: without it exit 4 first_access_requires_confirmation, the count
    stays 0, the lock file is never created and nothing is scored; with it the single access is granted (D-07, T-16-53)."""
    world = heldout_world
    plan = trained_frozen_run(world, capsys, "trn")
    payload = stage_refused(stage_args(plan, "run", "trn", fixture=False), capsys, 4, "first_access_requires_confirmation")
    assert payload["exit_code"] == 4 and lock_files(world) == [] and lock_count(world) == 0
    assert no_test_outputs(world, "trn")
    assert hw.read_json(world.root / "trn" / "run_manifest.json")["last_failure"] == {
        "reason": "first_access_requires_confirmation", "exit_code": 4, "stage": "run"}

    code, out, err = unlock(plan, "trn", capsys, "--confirm-unlock", fixture=False)
    assert code == 0, err
    assert out.strip().splitlines()[-1] == access_count_line(1) and lock_count(world) == 1
    metrics = hw.read_json(run_test_dir(world, "trn") / "metrics.json")
    assert metrics["honesty_level"] == "TRAINED-ON-REAL"
    assert metrics["label"] == (  # the held-out label, rendered from the counts (D-01)
        f"held-out estimate (site-disjoint test; {metrics['n_patients']} patients, {metrics['n_institutions']} institutions; "
        "test accessed 1 time(s))")
    record = hw.read_json(run_test_dir(world, "trn") / "test_access.json")
    assert record["is_new"] is True and record["test_access_count"] == 1


def test_gpu_busy_exit_5_never_cpu_fallback(heldout_world, capsys, monkeypatch):
    """--device cuda opens gpu_session first; a busy GPU is exit 5 gpu_busy with no predictions, no CPU scoring and the lock
    never created (D-12, D-40, XR-12)."""
    import contextlib

    import torch
    from wsi_ai.runtime.gpu_lease import GpuBusyError

    world = heldout_world
    plan = frozen_run(world, capsys, "gpu")
    seen, scored = {}, []

    @contextlib.contextmanager
    def busy(**kwargs):
        seen.update(kwargs)
        raise GpuBusyError("the lease is held", reason="lease_held")
        yield  # pragma: no cover

    def spy(*args, **kwargs):
        scored.append(args)
        raise AssertionError("nothing may be scored when the GPU is busy")

    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(evaluate_test, "gpu_session", busy)
    monkeypatch.setattr(evaluate_test, "predict_member", spy)
    payload = stage_refused(stage_args(plan, "run", "gpu", "--device", "cuda", "--lease-timeout", "7"), capsys, 5, "gpu_busy")
    assert payload["message"].startswith("The GPU cannot be used")
    assert seen["device"] == "cuda" and seen["wait_s"] == 7.0 and seen["purpose"] == "heldout_eval" and seen["mode"] == "on"
    assert scored == [] and lock_files(world) == [] and lock_count(world) == 0
    assert not (run_test_dir(world, "gpu") / "predictions.jsonl").exists() and no_test_outputs(world, "gpu")


def test_slide_set_mismatch_exit_6(heldout_world, capsys, monkeypatch):
    """A cache removed after the freeze exits 6 missing_test_features, and a member whose resolved slide set differs exits 6
    slide_set_mismatch; both before the lock exists and with nothing scored (D-11, D-40)."""
    import shutil

    from wsi_ai.inference import batch_predict
    from wsi_ai.models.checkpoint import read_contract

    world = heldout_world
    plan = frozen_run(world, capsys, "mis")
    scored = []

    def spy(*args, **kwargs):
        scored.append(args)
        raise AssertionError("nothing may be scored before every bag is resolved")

    monkeypatch.setattr(evaluate_test, "predict_member", spy)
    real_resolve = batch_predict.resolve_member_bags

    def drop_one(contract, slide_ids, **kwargs):
        bags = real_resolve(contract, slide_ids, **kwargs)
        return bags[:-1] if contract.model_id == model_id_of(world, "V3") else bags

    monkeypatch.setattr(evaluate_test, "resolve_member_bags", drop_one)
    payload = stage_refused(stage_args(plan, "run", "mis"), capsys, 6, "slide_set_mismatch")
    assert "frozen:V3" in payload["message"] and lock_files(world) == [] and lock_count(world) == 0 and scored == []
    monkeypatch.setattr(evaluate_test, "resolve_member_bags", real_resolve)

    encoder = read_contract(world.models_dir / model_id_of(world, "V0")).encoders[0]["encoder_id"]
    for directory in cache_dirs(world, min(world.test_ids), encoder):
        shutil.rmtree(directory)
    payload = stage_refused(stage_args(plan, "run", "mis"), capsys, 6, "missing_test_features")
    assert lock_files(world) == [] and lock_count(world) == 0 and scored == [] and no_test_outputs(world, "mis")
    assert hw.read_json(world.root / "mis" / "run_manifest.json")["last_failure"]["stage"] == "run"


def test_run_without_frozen_set_exit_2(heldout_world, capsys):
    """run before freeze exits 2 frozen_set_missing; a flag the stage does not take exits 2; the lock is never touched."""
    world = heldout_world
    plan = prepare(world, **NO_SEEDS)
    passed_preflight(plan, capsys, "early")
    payload = stage_refused(stage_args(plan, "run", "early"), capsys, 2, "frozen_set_missing")
    assert "freeze" in payload["message"] and lock_files(world) == [] and not (world.root / "early" / "test").exists()
    stage_refused(["--config", plan, "--stage", "run", "--allow-synthetic-fixture"], capsys, 2, "config_invalid")
    # 16-20: the run stage takes --rerun, --new-test-access and --reason; a lone --rerun or --reason is a usage error,
    # --new-test-access reaches the missing access set like a plain run
    for flag in (["--rerun"], ["--reason", "twelve chars!"]):
        assert flag[0] in stage_refused(stage_args(plan, "run", "early", *flag), capsys, 2, "config_invalid")["message"]
    stage_refused(stage_args(plan, "run", "early", "--new-test-access", "--reason", "twelve chars!"), capsys, 2, "frozen_set_missing")
    assert lock_files(world) == []


def test_run_outputs_exist_without_rerun_exit_2(heldout_world, capsys):
    """A second --stage run on a published run exits 2 outputs_exist_without_rerun; outputs and count are unchanged (D-02)."""
    world = heldout_world
    plan = frozen_run(world, capsys, "twice")
    assert unlock(plan, "twice", capsys)[0] == 0
    before = {p.name: p.read_bytes() for p in run_test_dir(world, "twice").iterdir()}
    payload = stage_refused(stage_args(plan, "run", "twice"), capsys, 2, "outputs_exist_without_rerun")
    assert "never overwritten" in payload["message"] and lock_count(world) == 1
    assert {p.name: p.read_bytes() for p in run_test_dir(world, "twice").iterdir()} == before


# ------------------------------------------------------------------------------------------------ 16-17: identical slides, labels, scan, restart
def test_all_members_scored_on_identical_test_slide_set(heldout_world, capsys):
    """Every member's predictions cover exactly the split's test ids, once each, and score_members takes explicit members
    and slide ids (so a rehearsal on other slides reuses it) (D-11, D-12)."""
    world = heldout_world
    plan = frozen_run(world, capsys, "same")
    assert unlock(plan, "same", capsys)[0] == 0
    split_test = sorted(split_doc(world)["test"]["slide_ids"])
    by_member: dict[str, list[str]] = {}
    for row in read_predictions(world, "same"):
        by_member.setdefault(row["member_id"], []).append(row["slide_id"])
    assert len(by_member) == len(access_set_of(world, "same")["members"])
    for member_id, slides in by_member.items():
        assert slides == split_test, member_id  # exactly the test ids, once each, in slide-id order
    assert evaluate_test.score_members.__code__.co_varnames[:4] == ("members", "slide_ids", "inputs", "device")

    # explicit members and slides: two members on three slides, the rows follow the members' order
    plan_doc, inputs = load_world_inputs(world, plan)
    members = evaluate_test.enumerate_members(inputs, plan_doc, world.root / "same")
    picked = [m for m in members if m.member_id in ("frozen:V4", "frozen:V0")]
    slides = sorted(world.test_ids)[:3]
    scored = evaluate_test.score_members(picked, slides, inputs, "cpu")
    assert [(r["member_id"], r["slide_id"]) for r in scored.rows] == [(m.member_id, s) for m in picked for s in slides]
    assert sorted(scored.predictions) == sorted(m.member_id for m in picked) and scored.device == "cpu"


def test_synthetic_run_labelled_never_held_out_estimate(heldout_world, capsys):
    """In fixture mode every JSON label is the SYNTHETIC banner and no test/ file contains the phrase held-out estimate (D-01)."""
    from wsi_ai.evaluation import wording

    world = heldout_world
    plan = frozen_run(world, capsys, "syn")
    code, out, err = unlock(plan, "syn", capsys)
    assert code == 0, err
    assert "held-out estimate" not in out.lower()
    tests = run_test_dir(world, "syn")
    for name in JSON_ARTIFACTS:
        payload = hw.read_json(tests / name)
        assert payload["label"] == wording.SYNTHETIC_FIXTURE_BANNER and payload["honesty_level"] == "SYNTHETIC-TESTED", name
    cv = hw.read_json(tests / "cv_vs_test.json")
    assert all(v["test"]["label"] == wording.SYNTHETIC_FIXTURE_BANNER for v in cv["variants"].values())
    for path in tests.iterdir():
        assert b"held-out estimate" not in path.read_bytes().lower(), path.name
    assert b"held-out estimate" not in (world.root / "syn" / "run_manifest.json").read_bytes().lower()


BARCODE = re.compile(rb"TCGA-[A-Z0-9]{2}-[A-Z0-9]{4}")


def test_run_outputs_pseudonymous_and_scanned_before_lock(heldout_world, capsys, monkeypatch):
    """No test/ file holds a barcode, a patient id or an absolute path; attention.h5 carries patient_key attrs; an artifact
    holding a barcode exits 3 sanitisation_failed and publishes nothing; the preflight already scanned the metadata of every
    record before the lock (D-14, R-27, R-28, T-16-55)."""
    import h5py

    world = heldout_world
    plan = frozen_run(world, capsys, "pse")
    pre = hw.read_json(world.root / "pse" / "preflight.json")
    dry = next(item for item in pre["items"] if item["name"] == "sanitisation_dry_run")
    assert dry["status"] == "pass" and dry["detail"]["n_findings"] == 0 and lock_files(world) == []

    real = evaluate_test.compute_artifacts

    def leaking(*args, **kwargs):
        artifacts = real(*args, **kwargs)
        artifacts["metrics.json"] = {**artifacts["metrics.json"], "note": "see TCGA-ZZ-ZZZZ"}
        return artifacts

    monkeypatch.setattr(evaluate_test, "compute_artifacts", leaking)
    payload = stage_refused(stage_args(plan, "run", "pse"), capsys, 3, "sanitisation_failed")
    assert "TCGA-ZZ-ZZZZ" not in json.dumps(payload) and "TCGA_BARCODE" in payload["message"]
    assert not (run_test_dir(world, "pse") / "metrics.json").exists() and not (run_test_dir(world, "pse") / ".run_tmp").exists()
    assert not [p for p in run_test_dir(world, "pse").iterdir() if p.name in D28_FILES[2:] and p.name != "test_access.json"]
    assert lock_count(world) == 0 and lock_files(world) == []  # CR-02: the dry run refused it BEFORE the access was spent
    monkeypatch.setattr(evaluate_test, "compute_artifacts", real)

    code, _out, err = unlock(plan, "pse", capsys)  # nothing was spent: the corrected run is the first access
    assert code == 0, err
    assert lock_count(world) == 1
    patient_ids = {s.patient_id.encode() for s in world.dataset.samples if s.patient_id}
    for path in (*run_test_dir(world, "pse").iterdir(), world.root / "pse" / "run_manifest.json"):
        data = path.read_bytes()
        assert not BARCODE.search(data), path.name
        assert str(world.root).encode() not in data, path.name
        assert not [pid for pid in patient_ids if pid in data], path.name
    with h5py.File(run_test_dir(world, "pse") / "attention.h5", "r") as handle:
        keys = {handle[m][s].attrs["patient_key"] for m in handle for s in handle[m]}
    assert keys and all(re.fullmatch(r"pat_[0-9a-f]{16}", k) for k in keys)
    assert {r["patient_key"] for r in read_predictions(world, "pse")} == keys
    from wsi_ai.evaluation.cv_analysis import scan_run_dir

    assert scan_run_dir(world.root / "pse", check_test_ids=False)["clean"] is True


def test_run_restart_after_crash_is_idempotent(heldout_world, capsys, monkeypatch):
    """A failure after the acquire and before the publish leaves no test/metrics.json but the raw scored rows; it exits 3
    ``post_unlock_failed`` (CR-02, never a bare traceback); the same --stage run restarts with is_new false and the count
    unchanged, and the restart is disclosed in the manifest (RESEARCH Pattern 3; T-16-54)."""
    world = heldout_world
    plan = frozen_run(world, capsys, "crash")
    real = evaluate_test.write_test_access_record

    def crash(*args, **kwargs):
        raise RuntimeError("injected crash after the acquire TCGA-ZZ-ZZZZ")

    monkeypatch.setattr(evaluate_test, "write_test_access_record", crash)
    code, out, err = unlock(plan, "crash", capsys)
    assert code == 3 and out.strip().splitlines()[-1] == access_count_line(1), (out, err)
    payload = stderr_json(err)
    assert payload["reason"] == "post_unlock_failed" and "RuntimeError" in payload["message"]
    assert "TCGA-ZZ-ZZZZ" not in err  # the exception text is never echoed
    assert lock_count(world) == 1 and not (run_test_dir(world, "crash") / "metrics.json").exists()
    interim = hw.read_json(world.root / "crash" / "run_manifest.json")
    assert interim["test_access_count"] == 1 and interim["status"] == "running"  # the ledger follows the lock
    assert interim["last_failure"] == {"reason": "post_unlock_failed", "exit_code": 3, "stage": "run"}
    lock_doc = hw.read_json(next(world.locks_dir.rglob("*.json")))
    assert lock_doc["access_count"] == 1 and len(lock_doc["accesses"][0]["evaluations"]) == 1
    document = access_set_of(world, "crash")
    scored_rows = [
        json.loads(line)
        for line in (run_test_dir(world, "crash") / ".scored.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert len(scored_rows) == len(document["members"]) * len(world.test_ids)  # the models' output survived the failure
    first_sha = hw.sha256_of(run_test_dir(world, "crash") / ".scored.jsonl")

    monkeypatch.setattr(evaluate_test, "write_test_access_record", real)
    code, out, err = unlock(plan, "crash", capsys)
    assert code == 0, err
    lines = out.strip().splitlines()
    summary = json.loads("\n".join(lines[:-1]))
    assert lines[-1] == access_count_line(1) and summary["is_new"] is False and summary["test_access_count"] == 1
    assert lock_count(world) == 1
    lock_doc = hw.read_json(next(world.locks_dir.rglob("*.json")))
    assert lock_doc["access_count"] == 1 and len(lock_doc["accesses"]) == 1 and lock_doc["refusals"] == []
    assert len(lock_doc["accesses"][0]["evaluations"]) == 2  # the restart is an evaluation of the same access
    assert sorted(p.name for p in run_test_dir(world, "crash").iterdir()) == sorted(D28_FILES)  # .scored.jsonl is gone
    manifest = hw.read_json(world.root / "crash" / "run_manifest.json")
    assert manifest["status"] == "completed" and manifest["test_access_count"] == 1 and manifest["run"]["is_new"] is False
    assert hw.read_json(run_test_dir(world, "crash") / "test_access.json")["is_new"] is False
    restarted = [d for d in manifest["deviations"] if d["kind"] == "unlock_restarted"]
    assert len(restarted) == 1 and restarted[0]["first_attempt_rows_sha256"] == first_sha  # the restart is disclosed


def test_run_dry_run_refuses_before_the_lock_when_an_artifact_input_is_unreadable(heldout_world, capsys):
    """CR-02: the QC CSV is first read when the artifacts are computed, after the access; the dry run before the lock reads
    it, so a missing file is a refusal (exit 2) that spends nothing."""
    world = heldout_world
    plan = frozen_run(world, capsys, "dry")
    world.qc_csv.unlink()
    code, out, err = unlock(plan, "dry", capsys)
    assert code == 2 and stderr_json(err)["reason"] == "config_invalid", err
    assert "FileNotFoundError" in stderr_json(err)["message"] and "nothing was accessed" in stderr_json(err)["message"]
    assert lock_count(world) == 0 and lock_files(world) == [] and no_test_outputs(world, "dry")
    assert hw.read_json(world.root / "dry" / "run_manifest.json")["status"] != "running"


def test_run_lock_busy_is_a_tabled_refusal_exit_4(heldout_world, capsys, monkeypatch):
    """CR-02: a lock held by another process (``LockBusyError`` after 30 s) leaves as exit 4 ``test_lock_busy``, not a traceback."""
    from wsi_ai.runtime.filelock import LockBusyError

    world = heldout_world
    plan = frozen_run(world, capsys, "busy_lock")

    def busy(self, *args, **kwargs):
        raise LockBusyError("held by another process")

    monkeypatch.setattr(TestLock, "acquire", busy)
    payload = stage_refused(stage_args(plan, "run", "busy_lock"), capsys, 4, "test_lock_busy")
    assert "nothing was accessed" in payload["message"] and lock_count(world) == 0 and no_test_outputs(world, "busy_lock")


def test_publish_outputs_orders_metrics_last_and_a_finding_publishes_nothing(tmp_path, monkeypatch):
    """publish_outputs stages every file, scans the staging directory and only then moves them, metrics.json last; an
    identifier or an absolute path in any payload publishes nothing; a member id cannot inject an HDF5 path (T-16-54..56)."""
    import os

    artifacts = {
        "metrics.json": {"k": 1},
        "predictions.jsonl": [{"slide_id": "slide_0123456789abcdef", "p": 0.5}],
        "attention.h5": lambda path: path.write_bytes(b"h5"),
        "calibration.json": {"k": 2},
    }
    moved: list[str] = []
    real_replace = os.replace

    def spy(src, dst):
        if Path(dst).parent.name == "test":
            moved.append(Path(dst).name)
        return real_replace(src, dst)

    monkeypatch.setattr(evaluate_test.os, "replace", spy)
    run_dir = tmp_path / "run"
    (run_dir / "test").mkdir(parents=True)
    published = evaluate_test.publish_outputs(run_dir, artifacts, target_rel="test")
    assert published == ["predictions.jsonl", "attention.h5", "calibration.json", "metrics.json"] == moved
    assert sorted(p.name for p in (run_dir / "test").iterdir()) == sorted(published)  # no .run_tmp left behind

    other = tmp_path / "other"
    (other / "test" / "rerun_1").mkdir(parents=True)
    leak = {"metrics.json": {"k": 1}, "calibration.json": {"note": "TCGA-ZZ-ZZZZ"}}
    with pytest.raises(CliError) as caught:
        evaluate_test.publish_outputs(other, leak, target_rel="test/rerun_1")
    assert caught.value.code == 3 and caught.value.stderr_payload()["reason"] == "sanitisation_failed"
    with pytest.raises(CliError) as caught:
        evaluate_test.publish_outputs(other, {"metrics.json": {"path": "/etc/passwd"}}, target_rel="test/rerun_1")
    assert caught.value.stderr_payload()["reason"] == "sanitisation_failed"
    assert list((other / "test" / "rerun_1").iterdir()) == []  # nothing published, no staging directory

    assert evaluate_test.member_key("fold:V4:r0f1") == "fold__V4__r0f1" and evaluate_test.member_key("seed:V4:3337") == "seed__V4__3337"
    for bad in ("frozen:../V0", "a/b", "..", "frozen:V0 x", "frozen:é"):
        with pytest.raises(CliError):
            evaluate_test.member_key(bad)


def test_run_against_a_lock_held_by_another_subject_is_refused_exit_4(heldout_world, capsys, monkeypatch):
    """A lock already holding a different subject refuses this run (exit 4 with the lock's reason_code); nothing is scored,
    the count stays 1 and no test output is published (D-07, T-16-52; the reasoned second access is 16-20)."""
    world = heldout_world
    plan = frozen_run(world, capsys, "other")
    plant_lock(world, 1)  # another subject, planted after the preflight (which needs count 0)

    def spy(*args, **kwargs):
        raise AssertionError("nothing may be scored when the access is refused")

    monkeypatch.setattr(evaluate_test, "predict_member", spy)
    payload = stage_refused(stage_args(plan, "run", "other"), capsys, 4, "new_test_access_requires_reason")
    assert payload["access_count"] == 1 and lock_count(world) == 1 and no_test_outputs(world, "other")
    lock_doc = hw.read_json(next(world.locks_dir.rglob("*.json")))
    assert [r["reason_code"] for r in lock_doc["refusals"]] == ["new_test_access_requires_reason"]  # logged by TestLock itself


# ------------------------------------------------------------------------------------------------ 16-20: reruns and new access
RERUN_FILES = tuple(name for name in D28_FILES if name != "test_access_set.json")
RERUN_KEYS = {"n", "stage", "reason", "code_commit", "files_changed", "created_at"}


def flat_shas(directory: Path) -> dict[str, str]:
    """``{name: sha256}`` of the files directly in ``directory`` (rerun subdirectories are not part of access-1)."""
    return {p.name: hw.sha256_of(p) for p in sorted(directory.iterdir()) if p.is_file()}


def tree_shas(directory: Path) -> dict[str, str]:
    return {p.relative_to(directory).as_posix(): hw.sha256_of(p) for p in sorted(directory.rglob("*")) if p.is_file()}


def commit_code_fix(world, relpath: str, text: str) -> str:
    """Commit one code-only change in the world repo (fixed argv, throwaway identity); returns the new HEAD."""
    path = world.root / relpath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    subprocess.run([*hw._GIT, "add", "--", relpath], cwd=world.root, check=True, capture_output=True)
    subprocess.run([*hw._GIT, "commit", "-q", "-m", "code fix"], cwd=world.root, check=True, capture_output=True)
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=world.root, check=True, capture_output=True, text=True
    ).stdout.strip()


def lock_document(world) -> dict:
    return hw.read_json(next(world.locks_dir.rglob("*.json")))


def run_manifest_of(world, run_name: str) -> dict:
    return hw.read_json(world.root / run_name / "run_manifest.json")


def test_unlock_single_access_and_rerun_versioned_same_access(heldout_world, capsys, monkeypatch):
    """Tracer: after the unlock, --rerun --reason recomputes a code-only fix into test/rerun_<n>/ under the SAME access:
    count 1, is_new false, one more evaluation, access-1 files byte-identical, the frozen set and the seed refits reused
    (never re-frozen or retrained), reruns[] with the commit and the files changed (D-02, D-07, T-16-64, T-16-67)."""
    world = heldout_world
    plan = frozen_run(world, capsys, "rr", seeds=True)
    code, _out, err = unlock(plan, "rr", capsys)
    assert code == 0, err
    tests = run_test_dir(world, "rr")
    first = flat_shas(tests)
    aux_before = tree_shas(world.root / "rr" / "aux")
    first_commit = lock_document(world)["accesses"][0]["git_commit"]
    assert first_commit and lock_count(world) == 1

    head = commit_code_fix(world, "experiments/fix_scoring.py", "# a code-only fix after the unlock\n")
    assert head != first_commit

    def never(*args, **kwargs):
        raise AssertionError("a rerun must never retrain a seed refit")

    monkeypatch.setattr(evaluate_test.run_ablation, "refit_variant_with_seed", never)
    code, out, err = unlock(plan, "rr", capsys, "--rerun", "--reason", "fix the ROC label wording")
    assert code == 0, err
    lines = out.strip().splitlines()
    summary = json.loads("\n".join(lines[:-1]))
    assert lines[-1] == access_count_line(1)
    assert summary["is_new"] is False and summary["test_access_count"] == 1 and summary["rerun_count"] == 1
    assert summary["rerun"] == 1 and summary["files_changed"] == ["experiments/fix_scoring.py"]

    document = lock_document(world)
    assert document["access_count"] == 1 and len(document["accesses"]) == 1 and document["refusals"] == []
    assert len(document["accesses"][0]["evaluations"]) == 2  # the rerun is an evaluation of the same access
    assert flat_shas(tests) == first  # access-1 outputs are never overwritten
    assert tree_shas(world.root / "rr" / "aux") == aux_before  # the seed refits were reused

    rerun_dir = tests / "rerun_1"
    assert sorted(p.name for p in rerun_dir.iterdir()) == sorted(RERUN_FILES)  # complete, nothing left in .run_tmp
    subject = canonical_sha({k: v for k, v in access_set_of(world, "rr").items() if k != "created_at"})
    for name in JSON_ARTIFACTS:
        payload = hw.read_json(rerun_dir / name)
        assert payload["rerun_count"] == 1 and payload["test_access_count"] == 1 and payload["subject_sha256"] == subject, name
    record = hw.read_json(rerun_dir / "test_access.json")
    assert record["is_new"] is False and record["access_index"] == 1 and record["test_access_count"] == 1
    assert record["task_id"] == world.task_id and record["test_set_sha256"] == split_doc(world)["test"]["slide_ids_sha256"]
    assert record["lock_file_sha256_after"] == hw.sha256_of(next(world.locks_dir.rglob("*.json")))
    assert hw.read_json(tests / "test_access.json")["lock_file_sha256_after"] != record["lock_file_sha256_after"]  # the old record stays

    before = read_predictions(world, "rr")
    after = [json.loads(line) for line in (rerun_dir / "predictions.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    assert [(r["member_id"], r["slide_id"]) for r in after] == [(r["member_id"], r["slide_id"]) for r in before]
    assert all(a["logits"] == pytest.approx(b["logits"]) for a, b in zip(after, before, strict=True))

    manifest = run_manifest_of(world, "rr")
    (entry,) = manifest["reruns"]
    assert set(entry) == RERUN_KEYS and entry["n"] == 1 and entry["stage"] == "run"
    assert entry["reason"] == "fix the ROC label wording" and entry["code_commit"] == head
    assert entry["files_changed"] == ["experiments/fix_scoring.py"] and entry["created_at"].endswith("Z")
    assert manifest["status"] == "completed" and manifest["test_access_count"] == 1
    assert manifest["run"]["is_new"] is True  # the access-1 record of the manifest is carried, not rewritten
    assert manifest["lock_file_sha256_after"] == record["lock_file_sha256_after"]

    # the second rerun is numbered 2 and lists the same change since the access
    code, out, err = unlock(plan, "rr", capsys, "--rerun", "--reason", "a second wording fix")
    assert code == 0, err
    assert out.strip().splitlines()[-1] == access_count_line(1) and lock_count(world) == 1
    assert sorted(p.name for p in (tests / "rerun_2").iterdir()) == sorted(RERUN_FILES)
    assert hw.read_json(tests / "rerun_2" / "metrics.json")["rerun_count"] == 2
    assert flat_shas(tests) == first and (tests / "rerun_1" / "metrics.json").is_file()
    manifest = run_manifest_of(world, "rr")
    assert [r["n"] for r in manifest["reruns"]] == [1, 2] and manifest["reruns"][1]["reason"] == "a second wording fix"
    assert len(lock_document(world)["accesses"][0]["evaluations"]) == 3 and lock_count(world) == 1


def test_rerun_reason_boundary_9_vs_10_chars(heldout_world, capsys):
    """A rerun reason of 9 non-space characters exits 4 reason_too_short (nothing recomputed, nothing logged); 10 is accepted,
    every rerun output carries rerun_count n and the access count stays 1 (D-07 MIN_REASON_CHARS; EVV-01 boundary edge)."""
    world = heldout_world
    plan = frozen_run(world, capsys, "bnd")
    code, _out, err = unlock(plan, "bnd", capsys)
    assert code == 0, err
    commit_code_fix(world, "experiments/fix_label.py", "# fix\n")
    lock_before = hw.sha256_of(next(world.locks_dir.rglob("*.json")))
    tests = run_test_dir(world, "bnd")
    for nine in ("a b c d e f g h i", "  abcdefghi  ", "abcd\tefgh\ni"):
        payload = stage_refused(stage_args(plan, "run", "bnd", "--rerun", "--reason", nine), capsys, 4, "reason_too_short")
        assert payload["exit_code"] == 4
    assert not (tests / "rerun_1").exists() and lock_count(world) == 1
    assert hw.sha256_of(next(world.locks_dir.rglob("*.json"))) == lock_before  # not even a refusal entry was logged
    assert "reruns" not in run_manifest_of(world, "bnd")

    code, out, err = unlock(plan, "bnd", capsys, "--rerun", "--reason", "a b c d e f g h i j")  # 10 non-space characters
    assert code == 0, err
    assert out.strip().splitlines()[-1] == access_count_line(1) and lock_count(world) == 1
    for name in JSON_ARTIFACTS:
        payload = hw.read_json(tests / "rerun_1" / name)
        assert payload["rerun_count"] == 1 and payload["test_access_count"] == 1, name
    assert [r["n"] for r in run_manifest_of(world, "bnd")["reruns"]] == [1]


def test_rerun_usage_and_state_refusals_before_the_lock(heldout_world, capsys):
    """--rerun needs --reason and the access-1 outputs, never combines with --new-test-access or --confirm-unlock, and a
    subject with no recorded access cannot be rerun: it is exit 4 no_recorded_access and nothing is logged (T-16-65)."""
    world = heldout_world
    plan = frozen_run(world, capsys, "usg")
    reason = ("--reason", "twelve chars!")
    assert "--reason" in stage_refused(stage_args(plan, "run", "usg", "--rerun"), capsys, 2, "config_invalid")["message"]
    for flags in (("--rerun", "--new-test-access", *reason), ("--rerun", "--confirm-unlock", *reason), reason):
        stage_refused(stage_args(plan, "run", "usg", *flags), capsys, 2, "config_invalid")
    payload = stage_refused(stage_args(plan, "run", "usg", "--rerun", *reason), capsys, 2, "config_invalid")
    assert "access-1" in payload["message"]
    assert lock_files(world) == [] and no_test_outputs(world, "usg")

    # a second frozen set (another plan, so another subject) that never had an access, next to a spent lock
    other = prepare(world, name="plan_other.yaml", inference={"instance_chunk_size": 8192}, **NO_SEEDS)
    passed_preflight(other, capsys, "oth")
    code, _out, err = run_main(stage_args(other, "freeze", "oth"), capsys)
    assert code == 0, err
    code, _out, err = unlock(plan, "usg", capsys)
    assert code == 0, err
    commit_code_fix(world, "experiments/fix_x.py", "# fix\n")
    (run_test_dir(world, "oth") / "metrics.json").write_text("{}\n", encoding="utf-8")  # looks published, was never accessed
    lock_before = hw.sha256_of(next(world.locks_dir.rglob("*.json")))
    payload = stage_refused(stage_args(other, "run", "oth", "--rerun", *reason), capsys, 4, "no_recorded_access")
    assert payload["access_count"] == 1 and lock_count(world) == 1
    assert hw.sha256_of(next(world.locks_dir.rglob("*.json"))) == lock_before and not (run_test_dir(world, "oth") / "rerun_1").exists()


def test_manifest_count_mirrors_lock_across_stages(heldout_world, capsys):
    """The manifest's test_access_count equals the lock after every stage: 0 after preflight and freeze, 1 after run and
    still 1 after a rerun, which adds reruns[0]; the truth source stays test/test_access.json and the lock (RESEARCH C6)."""
    world = heldout_world
    plan = prepare(world, **NO_SEEDS)
    passed_preflight(plan, capsys, "mir")
    manifest = run_manifest_of(world, "mir")
    assert manifest["test_access_count"] == lock_count(world) == 0 and "reruns" not in manifest
    code, _out, err = run_main(stage_args(plan, "freeze", "mir"), capsys)
    assert code == 0, err
    assert run_manifest_of(world, "mir")["test_access_count"] == lock_count(world) == 0
    code, _out, err = unlock(plan, "mir", capsys)
    assert code == 0, err
    manifest = run_manifest_of(world, "mir")
    record_path = run_test_dir(world, "mir") / "test_access.json"
    assert manifest["test_access_count"] == lock_count(world) == 1 == hw.read_json(record_path)["test_access_count"]
    assert "reruns" not in manifest
    record_sha = hw.sha256_of(record_path)

    commit_code_fix(world, "experiments/fix_mirror.py", "# fix\n")
    code, _out, err = unlock(plan, "mir", capsys, "--rerun", "--reason", "a code-only fix")
    assert code == 0, err
    manifest = run_manifest_of(world, "mir")
    assert manifest["test_access_count"] == manifest["test_access"]["test_access_count"] == lock_count(world) == 1
    assert [r["n"] for r in manifest["reruns"]] == [1] and manifest["status"] == "completed"
    assert hw.sha256_of(record_path) == record_sha  # the access-1 record is untouched
    assert hw.read_json(run_test_dir(world, "mir") / "rerun_1" / "test_access.json")["test_access_count"] == 1
    assert manifest["lock_file_sha256_after"] == hw.sha256_of(next(world.locks_dir.rglob("*.json")))


def fold_variants_plan(world, name: str, variants: list[str]) -> Path:
    """A committed plan whose fold-stability members are ``variants`` (a different member set means a different subject)."""
    return prepare(
        world, name=name, members={"seed_refits": {"enabled": False}, "fold_models": {"variants": variants}},
    )


def test_new_member_refused_then_second_access_with_reason(heldout_world, capsys):
    """XR-01 acceptance: after access 1 a new checkpoint set against the same test ids (here V4's fold models as one extra
    group of members, frozen in a run directory of its own) exits 4 new_test_access_requires_reason on --stage run with the
    count unchanged and the refusal logged; a short reason exits 4 reason_too_short; --new-test-access --reason grants
    access 2, records the reason in the lock and in that run's test_access.json, and every label renders 'test accessed
    2 time(s)'. --new-test-access is refused in a run directory that already has outputs and as a first access (D-02, D-07)."""
    world = heldout_world
    hw.make_trained_provenance(world)  # real mode in the tmp world, so the label is the held-out label (a fixture label)
    plan_a = fold_variants_plan(world, "plan_a.yaml", ["V0"])
    plan_b = fold_variants_plan(world, "plan_b.yaml", ["V0", "V4"])
    for plan, name in ((plan_a, "acc1"), (plan_b, "acc2")):
        code, _out, err = preflight(plan, capsys, run_name=name, fixture=False)
        assert code == 0, err
        code, _out, err = run_main(stage_args(plan, "freeze", name, fixture=False), capsys)
        assert code == 0, err
    subjects = {n: evaluate_test.subject_sha256(evaluate_test.access_subject(access_set_of(world, n))) for n in ("acc1", "acc2")}
    assert subjects["acc1"] != subjects["acc2"]
    assert len(access_set_of(world, "acc2")["members"]) > len(access_set_of(world, "acc1")["members"])

    reason = "retrained after the first test look"
    # the first access is never a new access: nothing is created in the lock
    payload = stage_refused(
        stage_args(plan_b, "run", "acc2", "--new-test-access", "--reason", reason, "--confirm-unlock", fixture=False),
        capsys, 2, "config_invalid",
    )
    assert "first access" in payload["message"] and lock_files(world) == []

    code, _out, err = unlock(plan_a, "acc1", capsys, "--confirm-unlock", fixture=False)
    assert code == 0, err
    first = flat_shas(run_test_dir(world, "acc1"))
    assert lock_count(world) == 1

    # access 2 without the flag, with a short reason, and without any reason: refused, counted, logged, never scored
    payload = stage_refused(stage_args(plan_b, "run", "acc2", fixture=False), capsys, 4, "new_test_access_requires_reason")
    assert payload["access_count"] == 1
    payload = stage_refused(
        stage_args(plan_b, "run", "acc2", "--new-test-access", "--reason", "too short", fixture=False), capsys, 4, "reason_too_short"
    )
    assert payload["access_count"] == 1
    stage_refused(stage_args(plan_b, "run", "acc2", "--new-test-access", fixture=False), capsys, 4, "reason_too_short")
    document = lock_document(world)
    assert document["access_count"] == 1 and no_test_outputs(world, "acc2")
    assert [r["reason_code"] for r in document["refusals"]] == [
        "new_test_access_requires_reason", "reason_too_short", "reason_too_short"]

    code, out, err = unlock(plan_b, "acc2", capsys, "--new-test-access", "--reason", reason, fixture=False)
    assert code == 0, err
    lines = out.strip().splitlines()
    summary = json.loads("\n".join(lines[:-1]))
    assert lines[-1] == access_count_line(2)
    assert summary["is_new"] is True and summary["test_access_count"] == 2 and summary["access_index"] == 2
    assert lock_count(world) == 2
    document = lock_document(world)
    assert [a["access_index"] for a in document["accesses"]] == [1, 2] and document["accesses"][1]["reason"] == reason
    assert document["accesses"][1]["new_access_flag"] is True and document["accesses"][1]["subject_sha256"] == subjects["acc2"]

    tests = run_test_dir(world, "acc2")
    record = hw.read_json(tests / "test_access.json")
    assert record["access_index"] == 2 and record["test_access_count"] == 2 and record["reason"] == reason and record["is_new"] is True
    assert record["test_set_sha256"] == split_doc(world)["test"]["slide_ids_sha256"]
    for name in JSON_ARTIFACTS:
        payload = hw.read_json(tests / name)
        assert payload["test_access_count"] == 2 and payload["rerun_count"] == 0, name
        assert payload["honesty_level"] == "TRAINED-ON-REAL" and "test accessed 2 time(s)" in payload["label"], name
    assert "test accessed 2 time(s)" in hw.read_json(tests / "cv_vs_test.json")["variants"]["V4"]["test"]["label"]
    manifest = run_manifest_of(world, "acc2")
    assert manifest["test_access_count"] == 2 and manifest["test_access"]["reason"] == reason and manifest["status"] == "completed"
    assert flat_shas(run_test_dir(world, "acc1")) == first  # access 1 is untouched
    assert hw.read_json(run_test_dir(world, "acc1") / "metrics.json")["label"].endswith("test accessed 1 time(s))")

    # a model change is never evaluated into a run directory that already has outputs
    payload = stage_refused(
        stage_args(plan_b, "run", "acc2", "--new-test-access", "--reason", reason, fixture=False), capsys, 2, "config_invalid"
    )
    assert "new run directory" in payload["message"] and lock_count(world) == 2


# ------------------------------------------------------------------------------------------------ 16-35: a prepared second access
NEW_ACCESS_REASON = "retrained after the first test look"


def new_access_flags(reason: str = NEW_ACCESS_REASON) -> list[str]:
    return ["--new-test-access", "--reason", reason]


def lock_path_of(world) -> Path:
    return next(world.locks_dir.rglob("*.json"))


def first_access_made(world, capsys, *, variants=("V0",), name: str = "acc1", before_unlock=None) -> Path:
    """Real-mode world (fixture label) with access 1 made by run ``name`` of a plan whose fold members are ``variants``;
    ``before_unlock()`` runs after the freeze and before the unlock (a run directory prepared at count 0)."""
    hw.make_trained_provenance(world)
    plan = fold_variants_plan(world, f"plan_{name}.yaml", list(variants))
    code, _out, err = preflight(plan, capsys, run_name=name, fixture=False)
    assert code == 0, err
    code, _out, err = run_main(stage_args(plan, "freeze", name, fixture=False), capsys)
    assert code == 0, err
    if before_unlock is not None:
        before_unlock()
    code, _out, err = unlock(plan, name, capsys, "--confirm-unlock", fixture=False)
    assert code == 0, err
    assert lock_count(world) == 1
    return plan


def prepared_run(plan, capsys, name: str, *flags: str, reason: str = NEW_ACCESS_REASON) -> None:
    """preflight and freeze of ``name`` with ``--new-test-access --reason`` (real mode); both must pass."""
    for stage in ("preflight", "freeze"):
        if stage == "preflight":
            code, _out, err = preflight(plan, capsys, *new_access_flags(reason), *flags, run_name=name, fixture=False)
        else:
            code, _out, err = run_main(stage_args(plan, stage, name, *new_access_flags(reason), *flags, fixture=False), capsys)
        assert code == 0, err


def test_second_access_prepared_after_the_first_with_reason(heldout_world, capsys, monkeypatch):
    """Tracer (16-35, D-02, D-07): after access 1 a NEW run directory is prepared (preflight, freeze) and run with
    --new-test-access --reason R and becomes access 2. Preflight and freeze never call TestLock.acquire and leave the lock
    bytes alone; the run stage makes the one acquire; every label reads 'test accessed 2 time(s)'; access 1 is untouched."""
    world = heldout_world
    first_access_made(world, capsys)
    plan_b = fold_variants_plan(world, "plan_b.yaml", ["V0", "V4"])
    first = flat_shas(run_test_dir(world, "acc1"))
    lock_file = lock_path_of(world)
    calls: list[str] = []
    real_acquire = TestLock.acquire

    def spy(self, *args, **kwargs):
        calls.append(kwargs.get("run_id"))
        return real_acquire(self, *args, **kwargs)

    monkeypatch.setattr(TestLock, "acquire", spy)
    before = lock_file.read_bytes()
    refusals = lock_document(world)["refusals"]

    code, out, err = preflight(plan_b, capsys, *new_access_flags(), run_name=None, fixture=False)
    assert code == 0, err
    lines = out.strip().splitlines()
    assert lines[-1] == access_count_line(1)
    summary = json.loads("\n".join(lines[:-1]))
    run_b = summary["run_id"]
    assert RUN_ID.fullmatch(run_b) and run_b.endswith("_heldout_" + hw.sha256_of(plan_b)[:8])
    assert summary["new_test_access"]["lock_access_count_at_preparation"] == 1 and summary["test_access_count"] == 1
    assert lock_file.read_bytes() == before and calls == []

    pre = preflight_json(world, run_b)
    prepared = pre["new_test_access"]
    assert set(prepared) == {"reason", "lock_access_count_at_preparation", "prepared_access_index", "prepared_at"}
    assert prepared["reason"] == NEW_ACCESS_REASON and prepared["lock_access_count_at_preparation"] == 1
    assert prepared["prepared_access_index"] == 2 and prepared["prepared_at"]
    assert pre["status"] == "pass" and pre["test_access_count"] == 1
    assert pre["label"] == evaluate_test.PREFLIGHT_NEW_ACCESS_LABEL.format(count=1)
    assert "the held-out test has been accessed 1 time(s)" in pre["label"]
    assert run_manifest_of(world, run_b)["new_test_access"] == prepared

    code, out, err = run_main(stage_args(plan_b, "freeze", run_b, *new_access_flags(), fixture=False), capsys)
    assert code == 0, err
    assert out.strip().splitlines()[-1] == access_count_line(1)
    assert lock_file.read_bytes() == before and lock_document(world)["refusals"] == refusals and calls == []
    assert run_manifest_of(world, run_b)["new_test_access"] == prepared  # carried across the stage rewrite

    code, out, err = unlock(plan_b, run_b, capsys, *new_access_flags(), fixture=False)
    assert code == 0, err
    lines = out.strip().splitlines()
    run_summary = json.loads("\n".join(lines[:-1]))
    assert lines[-1] == access_count_line(2) and calls == [run_b]  # the run stage makes the one acquire
    assert run_summary["is_new"] is True and run_summary["access_index"] == 2 and run_summary["test_access_count"] == 2

    document = lock_document(world)
    assert document["access_count"] == 2 and [a["access_index"] for a in document["accesses"]] == [1, 2]
    shas = [a["subject_sha256"] for a in document["accesses"]]  # the invariant: one access per distinct frozen subject
    assert len(set(shas)) == 2 == len(shas)
    assert shas[1] == evaluate_test.subject_sha256(evaluate_test.access_subject(access_set_of(world, run_b)))
    assert document["accesses"][1]["reason"] == NEW_ACCESS_REASON and document["accesses"][1]["new_access_flag"] is True
    assert document["accesses"][1]["first_run_id"] == run_b and document["refusals"] == refusals

    tests = run_test_dir(world, run_b)
    record = hw.read_json(tests / "test_access.json")
    assert record["access_index"] == 2 and record["test_access_count"] == 2 and record["reason"] == NEW_ACCESS_REASON
    for name in JSON_ARTIFACTS:
        payload = hw.read_json(tests / name)
        assert payload["test_access_count"] == 2 and "test accessed 2 time(s)" in payload["label"], name
    manifest = run_manifest_of(world, run_b)
    assert manifest["test_access_count"] == 2 and manifest["test_access"]["reason"] == NEW_ACCESS_REASON
    assert manifest["new_test_access"] == prepared and manifest["status"] == "completed"
    assert flat_shas(run_test_dir(world, "acc1")) == first  # access 1 is untouched


def prep_refused(plan, capsys, code: int, reason: str, name: str | None, *extra, lock_file: Path, count_line: bool = True) -> dict:
    """A preparation preflight that must be refused: the lock bytes and refusals are unchanged and, when the count is known,
    stdout ends with the count line."""
    before = lock_file.read_bytes()
    refusals = json.loads(before)["refusals"]
    got, out, err = preflight(plan, capsys, *extra, run_name=name, fixture=False)
    assert got == code, (got, out, err)
    payload = stderr_json(err)
    assert payload["error"] == payload["reason"] == reason and payload["exit_code"] == code, payload
    if count_line:
        assert out.strip().splitlines()[-1] == access_count_line(1)
    assert lock_file.read_bytes() == before and json.loads(lock_file.read_bytes())["refusals"] == refusals
    return payload


def test_prepare_new_access_refusals_leave_the_lock_untouched(heldout_world, capsys):
    """After access 1, a preparation preflight in a new run directory: without the flag exit 4 test_lock_count_nonzero; 9
    non-space reason characters exit 4 reason_too_short, 10 pass; the flag without --reason and a lone --reason exit 2
    config_invalid; a reason the privacy scanner flags exits 3 sanitisation_failed. The lock never changes (EVV-01)."""
    from wsi_ai import privacy

    world = heldout_world
    first_access_made(world, capsys)
    plan_b = fold_variants_plan(world, "plan_b.yaml", ["V0", "V4"])
    lock_file = lock_path_of(world)
    before = lock_file.read_bytes()

    prep_refused(plan_b, capsys, 4, "test_lock_count_nonzero", "p-none", lock_file=lock_file)
    nine, ten = "nine ch ars", "ten chars!!"
    assert len("".join(nine.split())) == 9 and len("".join(ten.split())) == 10
    prep_refused(plan_b, capsys, 4, "reason_too_short", "p-nine", *new_access_flags(nine), lock_file=lock_file)
    prep_refused(plan_b, capsys, 4, "reason_too_short", "p-blank", "--new-test-access", "--reason", "   ", lock_file=lock_file)
    payload = prep_refused(plan_b, capsys, 2, "config_invalid", "p-noreason", "--new-test-access", lock_file=lock_file, count_line=False)
    assert "--reason" in payload["message"]
    payload = prep_refused(plan_b, capsys, 2, "config_invalid", "p-lone", "--reason", NEW_ACCESS_REASON, lock_file=lock_file, count_line=False)
    assert "--new-test-access" in payload["message"]
    leaking = "retrained TCGA-05-4244-01Z-00-DX1 after the look"
    assert privacy.scan_public_payload({"reason": leaking})  # the scanner flags it
    payload = prep_refused(plan_b, capsys, 3, "sanitisation_failed", "p-leak", *new_access_flags(leaking), lock_file=lock_file)
    assert "05-4244" not in payload["message"] and "TCGA_BARCODE" in payload["message"]  # the kind, never the text
    assert not [p for p in world.root.iterdir() if p.name.startswith("p-") and p.name != "p-none"]  # no run dir for these
    assert lock_file.read_bytes() == before

    code, out, err = preflight(plan_b, capsys, *new_access_flags(ten), run_name="p-ten", fixture=False)
    assert code == 0, err
    assert out.strip().splitlines()[-1] == access_count_line(1) and lock_file.read_bytes() == before
    assert preflight_json(world, "p-ten")["new_test_access"]["reason"] == ten
    assert lock_document(world)["refusals"] == [] and lock_count(world) == 1


def test_prepare_new_access_needs_a_recorded_first_access(heldout_world, capsys):
    """The flag at lock count 0 is refused (exit 2 config_invalid): the first access is made with --confirm-unlock, so
    --new-test-access has no earlier access to be new against; the lock file is not created."""
    world = heldout_world
    plan = prepare(world)
    code, out, err = preflight(plan, capsys, *new_access_flags(), run_name="first")
    assert code == 2, err
    payload = stderr_json(err)
    assert payload["reason"] == "config_invalid" and "--confirm-unlock" in payload["message"]
    assert out.strip().splitlines()[-1] == access_count_line(0)
    assert lock_files(world) == []
    failed = preflight_json(world, "first")
    assert failed["status"] == "fail" and failed["failure"]["reason"] == "config_invalid" and "new_test_access" not in failed
    # the same preflight without the flag is the unchanged first-access path
    passed_preflight(plan, capsys, "second")
    assert "new_test_access" not in preflight_json(world, "second") and lock_files(world) == []


def test_new_access_flag_never_reopens_a_spent_run_dir(heldout_world, capsys):
    """--new-test-access --reason on the run directory that made access 1 is refused by _refuse_spent_run_dir (exit 2):
    its passing preflight.json stays byte-identical and no failure record is written beside it."""
    world = heldout_world
    plan_a = first_access_made(world, capsys)
    lock_file = lock_path_of(world)
    before_lock = lock_file.read_bytes()
    path = world.root / "acc1" / "preflight.json"
    before = path.read_bytes()
    code, _out, err = preflight(plan_a, capsys, *new_access_flags(), run_name="acc1", fixture=False)
    assert code == 2, err
    payload = stderr_json(err)
    assert payload["reason"] == "config_invalid" and "frozen access set" in payload["message"]
    assert path.read_bytes() == before and not list((world.root / "acc1").glob("preflight.failed.*.json"))
    assert lock_file.read_bytes() == before_lock


def test_subject_already_accessed_is_refused_at_freeze_and_run(heldout_world, capsys):
    """A frozen set that is already a recorded access never becomes a second access and is never evaluated from another run
    directory (exit 4 subject_already_accessed, nothing written, the lock unchanged): at --stage run for a directory frozen
    before the unlock, and at --stage freeze for a prepared directory. A rerun in the access's own run stays the code-only path."""
    world = heldout_world
    hw.make_trained_provenance(world)
    plan_a = fold_variants_plan(world, "plan_acc1.yaml", ["V0"])
    for name in ("acc1", "dup"):  # two run directories frozen from one plan before the unlock: one subject
        code, _out, err = preflight(plan_a, capsys, run_name=name, fixture=False)
        assert code == 0, err
        code, _out, err = run_main(stage_args(plan_a, "freeze", name, fixture=False), capsys)
        assert code == 0, err
    assert evaluate_test.subject_sha256(evaluate_test.access_subject(access_set_of(world, "acc1"))) == evaluate_test.subject_sha256(
        evaluate_test.access_subject(access_set_of(world, "dup"))
    )
    code, _out, err = unlock(plan_a, "acc1", capsys, "--confirm-unlock", fixture=False)
    assert code == 0, err
    lock_file = lock_path_of(world)
    before = lock_file.read_bytes()

    for flags in ((), tuple(new_access_flags())):  # the flag never turns the same subject into a second access
        payload = stage_refused(stage_args(plan_a, "run", "dup", *flags, fixture=False), capsys, 4, "subject_already_accessed")
        assert "acc1" in payload["message"] and "--rerun" in payload["message"]
        assert no_test_outputs(world, "dup") and lock_file.read_bytes() == before
    assert lock_document(world)["refusals"] == [] and lock_count(world) == 1

    prepared_c = preflight(plan_a, capsys, *new_access_flags(), run_name="cc", fixture=False)  # prepared from the same plan
    assert prepared_c[0] == 0, prepared_c[2]
    payload = stage_refused(
        stage_args(plan_a, "freeze", "cc", *new_access_flags(), fixture=False), capsys, 4, "subject_already_accessed"
    )
    assert payload["access_count"] == 1
    assert not (world.root / "cc" / "test" / "test_access_set.json").exists() and lock_file.read_bytes() == before


def test_prepared_reason_must_match_across_stages(heldout_world, capsys):
    """Run B prepared with reason R: freeze with another reason exits 2, freeze without the flag exits 4
    test_lock_count_nonzero, run without the flag and run with another reason exit 2; the lock is byte-identical."""
    world = heldout_world
    plans: dict[str, Path] = {}

    def legacy_preflight() -> None:  # a run directory preflighted at count 0, without the flag
        plans["b"] = fold_variants_plan(world, "plan_b.yaml", ["V0", "V4"])
        assert preflight(plans["b"], capsys, run_name="plain", fixture=False)[0] == 0

    first_access_made(world, capsys, before_unlock=legacy_preflight)
    plan_b = plans["b"]
    code, _out, err = preflight(plan_b, capsys, *new_access_flags(), run_name="bb", fixture=False)
    assert code == 0, err
    lock_file = lock_path_of(world)
    before = lock_file.read_bytes()
    other = "another valid reason"

    payload = stage_refused(stage_args(plan_b, "freeze", "bb", *new_access_flags(other), fixture=False), capsys, 2, "config_invalid")
    assert "reason differs" in payload["message"]
    stage_refused(stage_args(plan_b, "freeze", "bb", fixture=False), capsys, 4, "test_lock_count_nonzero")
    assert not (world.root / "bb" / "test" / "test_access_set.json").exists() and lock_file.read_bytes() == before
    code, _out, err = run_main(stage_args(plan_b, "freeze", "bb", *new_access_flags(), fixture=False), capsys)
    assert code == 0, err

    payload = stage_refused(stage_args(plan_b, "run", "bb", fixture=False), capsys, 2, "config_invalid")
    assert "prepared for a new test access" in payload["message"]
    payload = stage_refused(stage_args(plan_b, "run", "bb", *new_access_flags(other), fixture=False), capsys, 2, "config_invalid")
    assert "reason differs" in payload["message"]
    assert no_test_outputs(world, "bb") and lock_file.read_bytes() == before
    assert lock_document(world)["refusals"] == [] and lock_count(world) == 1

    # a run directory preflighted without the flag is refused at freeze with it (it was not prepared for a new access)
    payload = stage_refused(stage_args(plan_b, "freeze", "plain", *new_access_flags(), fixture=False), capsys, 2, "config_invalid")
    assert "was not prepared for a new test access" in payload["message"]
    stage_refused(stage_args(plan_b, "freeze", "plain", fixture=False), capsys, 4, "test_lock_count_nonzero")
    assert not (world.root / "plain" / "test" / "test_access_set.json").exists() and lock_file.read_bytes() == before


def test_prepared_count_drift_is_refused_before_the_lock(heldout_world, capsys, monkeypatch):
    """Two run directories prepared at count 1 would both record prepared_access_index 2. After B becomes access 2 (its
    run crashed after the acquire, then restarted: the CR-02 restart is no drift), C's --stage run exits 2 config_invalid
    naming both counts, before the lock: no outputs in C and the lock bytes unchanged."""
    world = heldout_world
    first_access_made(world, capsys)
    plan_b = fold_variants_plan(world, "plan_b.yaml", ["V0", "V4"])
    plan_c = fold_variants_plan(world, "plan_c.yaml", ["V4"])
    prepared_run(plan_b, capsys, "bb")
    prepared_run(plan_c, capsys, "cc")
    flags = new_access_flags()
    real = evaluate_test.write_test_access_record

    def crash(*args, **kwargs):
        raise RuntimeError("injected crash after the acquire")

    monkeypatch.setattr(evaluate_test, "write_test_access_record", crash)
    code, _out, err = unlock(plan_b, "bb", capsys, *flags, fixture=False)
    assert code == 3 and stderr_json(err)["reason"] == "post_unlock_failed", err
    assert lock_count(world) == 2  # B holds access 2, its publish is incomplete

    monkeypatch.setattr(evaluate_test, "write_test_access_record", real)
    code, out, err = unlock(plan_b, "bb", capsys, *flags, fixture=False)  # the restart of B's own incomplete publish
    assert code == 0, err
    lines = out.strip().splitlines()
    summary = json.loads("\n".join(lines[:-1]))
    assert lines[-1] == access_count_line(2) and summary["is_new"] is False and summary["test_access_count"] == 2
    assert summary["access_index"] == 2 and lock_count(world) == 2
    document = lock_document(world)
    assert len(document["accesses"]) == 2 and len(document["accesses"][1]["evaluations"]) == 2
    manifest = run_manifest_of(world, "bb")
    assert [d["kind"] for d in manifest["deviations"]].count("unlock_restarted") == 1
    assert manifest["new_test_access"]["prepared_access_index"] == 2

    lock_file = lock_path_of(world)
    before = lock_file.read_bytes()
    payload = stage_refused(stage_args(plan_c, "run", "cc", *flags, fixture=False), capsys, 2, "config_invalid")
    assert "1 time(s)" in payload["message"] and "2 time(s)" in payload["message"] and "new run directory" in payload["message"]
    assert no_test_outputs(world, "cc") and lock_file.read_bytes() == before and lock_document(world)["refusals"] == []
    # the freeze stage refuses the same drift before anything is written
    stage_refused(stage_args(plan_c, "freeze", "cc", *flags, fixture=False), capsys, 2, "config_invalid")
    assert lock_file.read_bytes() == before


def test_seed_refits_accept_a_spent_lock_only_for_a_prepared_new_access(heldout_world, capsys):
    """On a spent lock (count 1) the seed refits run only for a run prepared with --new-test-access --reason and the same
    reason: without the flag exit 4 test_lock_count_nonzero, with another reason exit 2 config_invalid; the accepted call
    completes both refits (split.refit only, D-08) and the lock is byte-identical afterwards."""
    world = heldout_world
    plan = prepare(world)
    lock = plant_lock(world)
    before = lock.path.read_bytes()
    code, _out, err = preflight(plan, capsys, *new_access_flags(), run_name="sr")
    assert code == 0, err
    assert lock.path.read_bytes() == before

    stage_refused_with(plan, "seed-refits", "sr", capsys, 4, "test_lock_count_nonzero")
    payload = stage_refused_with(plan, "seed-refits", "sr", capsys, 2, "config_invalid", *new_access_flags("another valid reason"))
    assert "reason differs" in payload["message"]
    stage_refused_with(plan, "seed-refits", "sr", capsys, 2, "config_invalid", "--new-test-access")
    assert not (world.root / "sr" / "aux").exists() and lock.path.read_bytes() == before

    code, out, err = run_main(stage_args(plan, "seed-refits", "sr", *new_access_flags()), capsys)
    assert code == 0, err
    lines = out.strip().splitlines()
    assert lines[-1] == access_count_line(1)
    summary = json.loads("\n".join(lines[:-1]))
    assert summary["stage"] == "seed-refits" and summary["status"] == "pass" and summary["test_access_count"] == 1
    assert [m["status"] for m in summary["seed_refits"]] == ["completed"] * len(SEEDS)
    for seed in SEEDS:
        assert hw.read_json(seed_dir_of(world, "sr", seed) / "seed_refit.json")["registered"] is False
    assert lock.path.read_bytes() == before and lock_document(world)["refusals"] == []
    manifest = run_manifest_of(world, "sr")
    assert manifest["stages_run"] == ["preflight", "seed-refits"] and manifest["test_access_count"] == 1
    assert manifest["new_test_access"]["reason"] == NEW_ACCESS_REASON


def test_lock_path_keyed_by_test_set_sha256_invariant_to_dev_folds(heldout_world, capsys):
    """XR-01 acceptance: after an unlock, a split file with the same test ids but other development folds, and a whitespace
    re-serialisation of the split, give the same TestLock path and count (still 1); the preflight on either exits 3
    split_sha_mismatch without writing the lock; no lock is named after a split-file sha; the access record carries
    test_set_sha256 equal to the split's test.slide_ids_sha256 (D-03, D-07, R-41)."""
    import copy

    world = heldout_world
    plan = frozen_run(world, capsys, "xr1")
    code, _out, err = unlock(plan, "xr1", capsys)
    assert code == 0, err
    original = split_doc(world)
    test_sha = original["test"]["slide_ids_sha256"]
    original_lock = TestLock.from_cv_split_dict(original)

    refolded = copy.deepcopy(original)
    refolded["repeats"][0]["folds"] = list(reversed(refolded["repeats"][0]["folds"]))
    assert refolded["repeats"][0]["folds"] != original["repeats"][0]["folds"]  # the development folds really differ
    assert refolded["test"] == original["test"]
    split_dir = world.split_path.parent
    alt_files = {
        "refolded": split_dir / "cv_split_refolded.json",
        "reserialised": split_dir / "cv_split_reserialised.json",
    }
    alt_files["refolded"].write_text(json.dumps(refolded, sort_keys=True), encoding="utf-8")
    alt_files["reserialised"].write_text(json.dumps(original, sort_keys=True, indent=4) + "\n", encoding="utf-8")
    shas = {"original": hw.sha256_of(world.split_path)}
    for name, path in alt_files.items():
        shas[name] = hw.sha256_of(path)
        path.with_name(path.name + ".sha256").write_text(f"{shas[name]}  {path.name}\n", encoding="utf-8")
    assert len(set(shas.values())) == 3  # three different split-file shas

    lock_sha = hw.sha256_of(next(world.locks_dir.rglob("*.json")))
    for name, path in alt_files.items():
        lock = TestLock.from_cv_split_dict(json.loads(path.read_text(encoding="utf-8")))
        assert lock.path == original_lock.path and lock.test_set_sha256 == test_sha, name
        assert lock.access_count() == 1, name  # the same counter under every split layout

        def rel(target: Path) -> str:
            return Path(os.path.relpath(target, world.root)).as_posix()

        pinned = prepare(world, name=f"plan_{name}.yaml", cv_split=rel(path))  # the pins still name the ORIGINAL split sha
        payload = refused(pinned, capsys, 3, "split_sha_mismatch", run_name=f"xr_{name}")
        assert payload["exit_code"] == 3 and hw.sha256_of(next(world.locks_dir.rglob("*.json"))) == lock_sha, name

    names = {p.name for p in lock_files(world)}
    assert f"{test_sha}.json" in names
    assert not [n for n in names if any(n == f"{sha}.json" or n.startswith(sha) for sha in shas.values())]
    assert original_lock.path.name == f"{test_sha}.json" and lock_count(world) == 1
    record = hw.read_json(run_test_dir(world, "xr1") / "test_access.json")
    assert record["test_set_sha256"] == test_sha == split_doc(world)["test"]["slide_ids_sha256"]
    assert hw.read_json(run_test_dir(world, "xr1") / "test_access_set.json")["test_set_sha256"] == test_sha
    assert run_manifest_of(world, "xr1")["test_lock"]["test_set_sha256"] == test_sha


# ------------------------------------------------------------------------------------------------ 16-21: attention (D-22..D-26, D-39)
ATTENTION_FILES = ("attention_checks.json", "attention_access.json")


def unlocked_run(world, capsys, run_name: str, *, seeds: bool = False, **overrides) -> Path:
    """preflight (+ seed refits) + freeze + the one unlock in ``run_name``; returns the committed plan."""
    plan = frozen_run(world, capsys, run_name, seeds=seeds, **overrides)
    code, _out, err = unlock(plan, run_name, capsys)
    assert code == 0, err
    return plan


def attention_stage(plan, run_name: str, capsys, *extra, fixture: bool = True):
    """``--stage attention`` in ``run_name``; ``(code, out, err)``."""
    return run_main(stage_args(plan, "attention", run_name, *extra, fixture=fixture), capsys)


def attention_summary(out: str) -> dict:
    lines = out.strip().splitlines()
    assert lines[-1] == access_count_line(1)
    return json.loads("\n".join(lines[:-1]))


def test_attention_stage_same_subject_no_new_access(heldout_world, capsys):
    """Tracer: after the unlock, --stage attention reuses the evaluation grant: the same subject, count still 1, one more
    evaluation on the same access, an access record from the one writer with is_new false (D-07, D-39)."""
    world = heldout_world
    plan = unlocked_run(world, capsys, "att")
    before = lock_document(world)
    assert before["access_count"] == 1 and len(before["accesses"][0]["evaluations"]) == 1
    tests = run_test_dir(world, "att")
    run_files = flat_shas(tests)

    code, out, err = attention_stage(plan, "att", capsys)
    assert code == 0, err
    summary = attention_summary(out)
    assert summary["stage"] == "attention" and summary["status"] == "pass" and summary["is_new"] is False
    assert summary["test_access_count"] == 1 and summary["rerun_count"] == 0 and summary["access_index"] == 1

    after = lock_document(world)
    assert after["access_count"] == 1 and len(after["accesses"]) == 1 and after["refusals"] == []
    assert after["accesses"][0]["subject_sha256"] == before["accesses"][0]["subject_sha256"]
    evaluations = after["accesses"][0]["evaluations"]
    assert len(evaluations) == 2 and evaluations[1]["run_id"] == "att"  # the attention stage is an evaluation of the same access
    assert lock_count(world) == 1 and len([p for p in lock_files(world) if p.suffix == ".json"]) == 1  # one lock document

    subject = canonical_sha({k: v for k, v in access_set_of(world, "att").items() if k != "created_at"})
    assert after["accesses"][0]["subject_sha256"] == subject
    record = hw.read_json(tests / "attention_access.json")  # written by the one writer, beside the run's own record
    assert record["schema"] == "test-access/1.0" and record["is_new"] is False and record["access_index"] == 1
    assert record["test_access_count"] == 1 and record["subject_sha256"] == subject
    assert record["task_id"] == world.task_id and record["test_set_sha256"] == split_doc(world)["test"]["slide_ids_sha256"]
    assert record["lock_file_sha256_after"] == hw.sha256_of(next(world.locks_dir.rglob("*.json")))
    assert str(world.root) not in (tests / "attention_access.json").read_text(encoding="utf-8")

    now = flat_shas(tests)
    assert {name: now[name] for name in run_files} == run_files  # the unlock outputs are untouched
    assert sorted(set(now) - set(run_files)) == sorted(ATTENTION_FILES)
    payload = hw.read_json(tests / "attention_checks.json")
    assert payload["schema"] == "heldout-attention-checks/1.0" and all(key in payload for key in TOP_LEVEL)
    assert payload["test_access_count"] == 1 and payload["rerun_count"] == 0 and payload["subject_sha256"] == subject
    assert payload["honesty_level"] == "SYNTHETIC-TESTED" and payload["label"].startswith("SYNTHETIC FIXTURE")

    manifest = run_manifest_of(world, "att")
    assert manifest["status"] == "completed" and manifest["stage"] == "attention" and manifest["test_access_count"] == 1
    assert "attention" in manifest["stages_run"] and manifest["run"]["is_new"] is True  # the run record is carried
    assert manifest["attention"]["is_new"] is False and manifest["attention"]["file"] == "test/attention_checks.json"
    assert manifest["lock_file_sha256_after"] == record["lock_file_sha256_after"]
    assert manifest["run"]["outputs"] == run_manifest_of(world, "att")["run"]["outputs"]
    assert "attention" in manifest["stage_seconds"]


def test_attention_stage_reuses_evaluation_grant_in_process(heldout_world, capsys, monkeypatch):
    """XR-15 acceptance (R-49): TestLock.acquire is called once, only with new_access=False and confirm_first_access=False;
    the Phase 10 library functions run in this process; no subprocess runs experiments/attention_checks.py and the module
    does not import that script (D-22, D-39)."""
    import ast
    import collections
    import subprocess as sp

    from wsi_ai.evaluation import attention_checks as attention_lib

    world = heldout_world
    plan = unlocked_run(world, capsys, "inproc")
    derived = access_set_of(world, "inproc")["derived"]

    acquires: list[dict] = []
    real_acquire = TestLock.acquire

    def acquire_spy(self, subject, **kwargs):
        acquires.append(kwargs)
        return real_acquire(self, subject, **kwargs)

    monkeypatch.setattr(TestLock, "acquire", acquire_spy)
    cascades: list[tuple[str, int]] = []
    real_cascade = evaluate_test.randomize_cascade
    monkeypatch.setattr(
        evaluate_test, "randomize_cascade", lambda model, stage, seed: (cascades.append((stage, seed)), real_cascade(model, stage, seed))[1]
    )
    summaries: list[int] = []
    real_summary = attention_lib.summarize_randomization_seeded
    monkeypatch.setattr(
        attention_lib, "summarize_randomization_seeded", lambda rows, **kw: (summaries.append(len(rows)), real_summary(rows, **kw))[1]
    )
    deletions: list[tuple] = []
    real_probe = evaluate_test.deletion_probe

    def probe_spy(model, bag, attention, target, *args, **kwargs):
        deletions.append((target, args, kwargs))
        return real_probe(model, bag, attention, target, *args, **kwargs)

    monkeypatch.setattr(evaluate_test, "deletion_probe", probe_spy)
    library_calls: collections.Counter = collections.Counter()
    for name in ("stability", "summarize_deletion", "summarize_stability_ci", "channel_gate_summary"):
        monkeypatch.setattr(
            attention_lib, name, (lambda real, label: lambda *a, **kw: (library_calls.update([label]), real(*a, **kw))[1])(getattr(attention_lib, name), name)
        )

    def guarded(real):
        def inner(argv, *args, **kwargs):
            assert "attention_checks.py" not in " ".join(map(str, argv if isinstance(argv, (list, tuple)) else [argv])), argv
            return real(argv, *args, **kwargs)

        return inner

    monkeypatch.setattr(sp, "run", guarded(sp.run))

    class GuardedPopen(sp.Popen):
        def __init__(self, argv, *args, **kwargs):
            assert "attention_checks.py" not in " ".join(map(str, argv if isinstance(argv, (list, tuple)) else [argv])), argv
            super().__init__(argv, *args, **kwargs)

    monkeypatch.setattr(sp, "Popen", GuardedPopen)

    code, out, err = attention_stage(plan, "inproc", capsys)
    assert code == 0, err
    assert len(acquires) == 1
    assert acquires[0]["new_access"] is False and acquires[0]["confirm_first_access"] is False
    assert acquires[0]["subject_kind"] == "heldout_access_set" and acquires[0].get("reason") is None
    assert lock_count(world) == 1 and attention_summary(out)["is_new"] is False

    wanted = collections.Counter((recipe["stage"], recipe["seed"]) for recipe in derived)
    variants = {recipe["parent_member_id"] for recipe in derived}
    assert len(derived) == 20 and len(variants) == 2
    assert collections.Counter(cascades) == wanted  # exactly the frozen recipes (both variants), each randomised once
    assert len(summaries) == len(variants) and all(n == 5 * 2 * len(world.test_ids) for n in summaries)  # recipes x slides per variant
    assert len(deletions) == len(variants) * len(world.test_ids)  # one deletion probe per variant and test slide, in process
    assert all(args[:3] == ((1, 5, 10, 20), 20, 1337) for _target, args, _kw in deletions)  # the plan's q, draws and seed
    assert library_calls["summarize_deletion"] == len(variants) and library_calls["stability"] > 0
    assert library_calls["summarize_stability_ci"] > 0 and library_calls["channel_gate_summary"] == len(world.test_ids)

    tree = ast.parse(Path(evaluate_test.__file__).read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
            if node.module in (None, "", "attention_checks"):
                imported |= {alias.name for alias in node.names}
    assert "attention_checks" not in imported and not any(name.endswith("attention_checks.py") for name in imported)
    assert "wsi_ai.evaluation" in imported and "wsi_ai.inference.attention_probes" in imported


SEED_NULL_REASON = "seed stability not run; fold stability only"
D26_CAVEATS = (
    "attention is not explanation (Jain & Wallace 2019)",
    "association, not localisation",
    "TCGA DX slides have no region annotations, so no localisation accuracy is claimed",
    "the top-k gallery is not pathologist-reviewed",
)
DELETION_WORDING = "a larger drop for top-attended patches is consistent with reliance on them; it does not validate localisation"


def read_attention_checks(world, run_name: str, *parts: str) -> dict:
    return hw.read_json(run_test_dir(world, run_name).joinpath(*parts, "attention_checks.json"))


def test_positive_class_must_be_the_last_task_class_exit_2(heldout_world, capsys):
    """IN-02: calibration and selective prediction score names[-1], so a plan whose positive_class_for_auc is another
    class exits 2 config_invalid at preflight, before the lock is read or written; the failing preflight.json says why."""
    world = heldout_world
    last = list(evaluate_test.load_task_config(world.task_path).class_names)[-1]
    other = next(name for name in evaluate_test.load_task_config(world.task_path).class_names if name != last)
    plan = prepare(world, name="wrong_positive.yaml", metrics={"positive_class_for_auc": other})
    payload = refused(plan, capsys, 2, "config_invalid", run_name="wrong_positive")
    assert last in payload["message"] and "positive_class_for_auc" in payload["message"]
    failed = preflight_json(world, "wrong_positive")
    assert failed["status"] == "fail" and failed["failure"]["reason"] == "config_invalid" and last in failed["failure"]["message"]
    assert lock_files(world) == []
    ok = prepare(world, name="right_positive.yaml", metrics={"positive_class_for_auc": last})
    code, _out, err = preflight(ok, capsys, run_name="right_positive")
    assert code == 0, err


def test_deletion_bootstrap_uses_the_protocol_bootstrap_seed(heldout_world, capsys, monkeypatch):
    """IN-03: summarize_deletion gets the protocol bootstrap seed (plan metrics.bootstrap.seed, D-24 'B = protocol B,
    seed = 1337'); deletion_probe keeps the plan's deletion seed as its RNG seed; both are recorded."""
    world = heldout_world
    bootstrap_seed = int(yaml.safe_load(world.protocol_path.read_text(encoding="utf-8"))["bootstrap"]["seed"])
    assert bootstrap_seed != 4242
    plan = unlocked_run(world, capsys, "dseed", attention={"deletion": {"seed": 4242}})
    summary_seeds: list[int] = []
    probe_seeds: list[int] = []
    real_summary, real_probe = evaluate_test.attention_lib.summarize_deletion, evaluate_test.deletion_probe

    def spy_summary(*args, **kwargs):
        summary_seeds.append(kwargs["seed"])
        return real_summary(*args, **kwargs)

    def spy_probe(model, bag, trained, target, qs, n_random, seed, **kwargs):
        probe_seeds.append(seed)
        return real_probe(model, bag, trained, target, qs, n_random, seed, **kwargs)

    monkeypatch.setattr(evaluate_test.attention_lib, "summarize_deletion", spy_summary)
    monkeypatch.setattr(evaluate_test, "deletion_probe", spy_probe)
    code, _out, err = attention_stage(plan, "dseed", capsys)
    assert code == 0, err
    assert summary_seeds and set(summary_seeds) == {bootstrap_seed}
    assert probe_seeds and set(probe_seeds) == {4242}
    deletion = hw.read_json(run_test_dir(world, "dseed") / "attention_checks.json")["deletion"]
    assert deletion["seed"] == 4242 and deletion["bootstrap_seed"] == bootstrap_seed


def test_branch_roles_tolerates_a_contract_without_model_config():
    """IN-04: a contract whose model_config is None has no branch roles (the channel-gate summary shows branches null)."""
    assert evaluate_test._branch_roles(SimpleNamespace(model_config=None)) is None
    assert evaluate_test._branch_roles(SimpleNamespace(model_config={})) is None
    assert evaluate_test._branch_roles(SimpleNamespace(model_config={"branch_roles": "cnn"})) is None
    assert evaluate_test._branch_roles(SimpleNamespace(model_config={"branch_roles": ["a", "b"]})) == ["a", "b"]


def test_attention_checks_json_schema_recipes_and_caveats(heldout_world, capsys):
    """attention_checks.json: schema and D-28 header, the 20 frozen recipes, deletion with CIs and flip rates, fold and seed
    stability pair counts, the V4-only channel-gate summary, the RNG note and the four D-26 caveats LAST (D-22..D-26)."""
    from wsi_ai.evaluation.cv_analysis import scan_run_dir

    world = heldout_world
    plan = unlocked_run(world, capsys, "sch", seeds=True)
    code, out, err = attention_stage(plan, "sch", capsys)
    assert code == 0, err
    assert attention_summary(out)["n_recipes"] == 20
    path = run_test_dir(world, "sch") / "attention_checks.json"
    payload = hw.read_json(path)
    document = access_set_of(world, "sch")
    n_slides = len(world.test_ids)
    assert payload["schema"] == "heldout-attention-checks/1.0" and all(key in payload for key in TOP_LEVEL)
    assert payload["variants"] == ["V0", "V4"] and payload["deployed_member_id"] == "frozen:V4"
    assert payload["n_slides"] == n_slides and payload["n_patients"] == n_slides
    assert list(payload)[-1] == "caveats" and list(payload)[-2] == "rng_scheme"  # the caveats end the file (D-26)

    # randomisation: exactly the frozen recipes, 2 stages x 5 seeds per variant, the flag reported as it came out
    rand = payload["randomisation"]
    assert rand["levels"] == {"attention_head": "attention_uv", "encoder_and_head": "instance_encoder"}
    assert sorted(rand["by_variant"]) == ["V0", "V4"]
    for variant, block in rand["by_variant"].items():
        mine = [r["recipe_id"] for r in document["derived"] if r["parent_member_id"] == f"frozen:{variant}"]
        assert block["recipes"] == mine and block["n_recipes"] == 10 and block["seeds"] == [1337, 1338, 1339, 1340, 1341]
        assert [s["stage"] for s in block["stages"]] == ["attention_uv", "instance_encoder"]
        for entry in block["stages"]:
            assert entry["n_slides"] == n_slides and entry["n_rows"] == 5 * n_slides and entry["ci_method"]
            assert entry["median"] is None or -1.0 <= entry["median"] <= 1.0
        assert block["flag"]["stage"] == "instance_encoder" and block["flag"]["threshold"] == 0.5
        assert block["flag"]["insensitive_to_parameters"] in (True, False, None) and block["caveat"]

    # deletion: 4 removal fractions, the CI of d and both flip rates, the D-24 wording
    deletion = payload["deletion"]
    assert deletion["q_percent"] == [1, 5, 10, 20] and deletion["n_random"] == 20 and deletion["seed"] == 1337
    assert deletion["score"] == "predicted_class_probability_raw" and deletion["wording"] == DELETION_WORDING
    for variant, block in deletion["by_variant"].items():
        assert [q["q"] for q in block["per_q"]] == [1, 5, 10, 20] and variant in ("V0", "V4")
        for q in block["per_q"]:
            assert q["n"] == n_slides and len(q["ci95"]) == 2 and q["ci95"][0] <= q["mean_diff"] <= q["ci95"][1] or q["ci95"] == [None, None]
            assert q["mean_diff"] == pytest.approx(q["mean_drop_top"] - q["mean_drop_random"])
            assert 0.0 <= q["flip_rate_top"] <= 1.0 and 0.0 <= q["flip_rate_random"] <= 1.0
        assert len(block["per_slide"]) == n_slides and block["n_slides"] == n_slides

    # stability: fold pairs within each repeat and frozen-vs-fold, the seed pairs, rho and Jaccard with CIs
    stab = payload["stability"]
    within = world.n_repeats * world.n_folds * (world.n_folds - 1) // 2
    versus = world.n_repeats * world.n_folds
    assert stab["topk_fraction"] == 0.10 and sorted(stab["fold"]) == ["V0", "V4"]
    for block in stab["fold"].values():
        assert block["within_repeat"]["pairs_per_slide"] == within and block["frozen_vs_fold"]["pairs_per_slide"] == versus
        for part in ("within_repeat", "frozen_vs_fold"):
            for metric in ("rho", "jaccard"):
                assert block[part][metric]["n_slides"] == n_slides and block[part][metric]["ci_method"]
            assert block[part]["rho"]["n_pairs"] == n_slides * block[part]["pairs_per_slide"]
    seed = stab["seed"]
    assert stab["seed_reason"] is None and seed["variant"] == "V4" and seed["pairs_per_slide"] == 3
    assert seed["members"] == ["frozen:V4", "seed:V4:3337", "seed:V4:3338"]
    assert seed["rho"]["n_pairs"] == 3 * n_slides and seed["jaccard"]["n_slides"] == n_slides

    # the channel gate summary exists for V4 only and is labelled
    gate = payload["channel_gate_summary"]
    assert gate["label"] == "channel-gate summary, not importance; association only" and list(gate["by_variant"]) == ["V4"]
    v4 = gate["by_variant"]["V4"]
    assert v4["n_slides"] == n_slides and v4["n_branches"] == 2 == len(v4["mean_gate"]) == len(v4["attention_weighted_gate"])
    assert all(0.0 <= v <= 1.0 for v in v4["mean_gate"]) and len(v4["per_slide"]) == n_slides

    # the RNG deviation and the four caveats are in the file
    assert "default_rng((seed, q))" in payload["rng_scheme"] and "seed + stage index" in payload["rng_scheme"]
    assert payload["rng_scheme"].count("2026-10-19") == 2
    assert payload["caveats"] == list(D26_CAVEATS)

    text = path.read_text(encoding="utf-8")
    assert str(world.root) not in text and not scan_run_dir(world.root / "sch", check_test_ids=False)["identifier_hits"]
    assert all(re.fullmatch(r"pat_[0-9a-f]{16}", s["patient_key"]) for s in deletion["by_variant"]["V4"]["per_slide"])


def test_attention_seed_stability_null_when_seed_refits_skipped(heldout_world, capsys):
    """A world frozen without seed members (the user's D-08 skip) has seed stability null with the reason; fold stability
    is still computed (D-25, D-08)."""
    world = heldout_world
    plan = unlocked_run(world, capsys, "noseed")
    assert run_manifest_of(world, "noseed")["evv02_partial"] is True
    assert not [m for m in access_set_of(world, "noseed")["members"] if m["role"] == "seed"]
    code, _out, err = attention_stage(plan, "noseed", capsys)
    assert code == 0, err
    stab = read_attention_checks(world, "noseed")["stability"]
    assert stab["seed"] is None and stab["seed_reason"] == SEED_NULL_REASON
    assert sorted(stab["fold"]) == ["V0", "V4"] and stab["fold"]["V4"]["within_repeat"]["rho"]["n_slides"] == len(world.test_ids)
    assert run_manifest_of(world, "noseed")["evv02_partial"] is True and lock_count(world) == 1


def test_attention_stage_cannot_add_a_recipe(heldout_world, capsys):
    """The recipes come from the access set's derived[] and nothing else: the run holds exactly the 20 frozen ones; a recipe
    added to the access set is another subject (exit 4 attention_before_unlock, no evaluation appended); a plan edited
    after the freeze to add a seed is refused before anything is read (D-23, D-39, T-16-70)."""
    world = heldout_world
    plan = unlocked_run(world, capsys, "norec")
    document = access_set_of(world, "norec")
    code, _out, err = attention_stage(plan, "norec", capsys)
    assert code == 0, err
    payload = read_attention_checks(world, "norec")
    ran = [r for block in payload["randomisation"]["by_variant"].values() for r in block["recipes"]]
    assert ran == [r["recipe_id"] for r in document["derived"]] and len(ran) == 20
    assert sorted({s for block in payload["randomisation"]["by_variant"].values() for s in block["seeds"]}) == [1337, 1338, 1339, 1340, 1341]
    lock_sha = hw.sha256_of(next(world.locks_dir.rglob("*.json")))
    assert len(lock_document(world)["accesses"][0]["evaluations"]) == 2
    first = flat_shas(run_test_dir(world, "norec"))

    set_path = run_test_dir(world, "norec") / "test_access_set.json"
    original = set_path.read_text(encoding="utf-8")
    tampered = json.loads(original)
    tampered["derived"].append({
        "recipe_id": "rand:frozen:V4:attention_uv:1342", "parent_member_id": "frozen:V4", "stage": "attention_uv", "seed": 1342,
    })
    set_path.write_text(json.dumps(tampered, indent=2) + "\n", encoding="utf-8")
    payload_err = stage_refused(stage_args(plan, "attention", "norec"), capsys, 4, "attention_before_unlock")
    assert payload_err["exit_code"] == 4
    assert hw.sha256_of(next(world.locks_dir.rglob("*.json"))) == lock_sha  # nothing logged, nothing appended
    assert flat_shas(run_test_dir(world, "norec")) == {**first, "test_access_set.json": hw.sha256_of(set_path)}
    set_path.write_text(original, encoding="utf-8")

    edited = prepare(world, **NO_SEEDS, attention={"randomisation": {"seeds": [1337, 1338, 1339, 1340, 1341, 1342]}})
    stage_refused(stage_args(edited, "attention", "norec"), capsys, 2, "config_invalid")
    assert hw.sha256_of(next(world.locks_dir.rglob("*.json"))) == lock_sha and lock_count(world) == 1
    assert flat_shas(run_test_dir(world, "norec")) == first


def test_attention_before_unlock_exit_4(heldout_world, capsys):
    """On a frozen run that has not been unlocked, --stage attention exits 4 attention_before_unlock, both for a
    SYNTHETIC-TESTED run (fixture mode: Phase 5 would grant it a first access without confirmation) and on the
    trained-provenance world, and the lock file is neither created nor changed; neither --confirm-unlock nor
    --new-test-access is accepted; a lock held by another subject is not touched either (D-39, T-16-68)."""
    world = heldout_world
    plan = frozen_run(world, capsys, "pre")
    code, out, err = run_main(stage_args(plan, "attention", "pre"), capsys)
    assert code == 4, (out, err)
    payload = stderr_json(err)
    assert payload["error"] == payload["reason"] == "attention_before_unlock" and payload["exit_code"] == 4
    assert out.strip().splitlines()[-1] == access_count_line(0)
    assert lock_files(world) == [] and lock_count(world) == 0  # the first access was NOT granted
    assert no_test_outputs(world, "pre")
    assert run_manifest_of(world, "pre")["last_failure"] == {"reason": "attention_before_unlock", "exit_code": 4, "stage": "attention"}
    for flag in ("--confirm-unlock", "--new-test-access"):
        assert flag in stage_refused(stage_args(plan, "attention", "pre", flag), capsys, 2, "config_invalid")["message"]
    assert lock_files(world) == []

    trained = trained_frozen_run(world, capsys, "trn")
    stage_refused(stage_args(trained, "attention", "trn", fixture=False), capsys, 4, "attention_before_unlock")
    assert lock_files(world) == [] and lock_count(world) == 0 and no_test_outputs(world, "trn")
    assert "--confirm-unlock" in stage_refused(
        stage_args(trained, "attention", "trn", "--confirm-unlock", fixture=False), capsys, 2, "config_invalid")["message"]
    assert lock_files(world) == []

    # a lock that holds only ANOTHER subject: refused read only, so nothing is logged and nothing is appended
    plant_lock(world)
    planted = lock_document(world)
    lock_sha = hw.sha256_of(next(world.locks_dir.rglob("*.json")))
    stage_refused(stage_args(trained, "attention", "trn", fixture=False), capsys, 4, "attention_before_unlock")
    assert hw.sha256_of(next(world.locks_dir.rglob("*.json"))) == lock_sha and lock_document(world) == planted
    assert planted["refusals"] == [] and no_test_outputs(world, "trn")


def test_attention_outputs_exist_without_rerun_exit_2_and_rerun_versioned(heldout_world, capsys):
    """A second attention stage without --rerun exits 2 outputs_exist_without_rerun; --rerun --reason recomputes into
    test/rerun_<n>/ under the same access (count 1), listed in reruns[] with stage attention; access-1 files never change
    (D-02, D-39)."""
    from wsi_ai.evaluation.cv_analysis import scan_run_dir

    world = heldout_world
    plan = unlocked_run(world, capsys, "again")
    tests = run_test_dir(world, "again")
    stage_refused(stage_args(plan, "attention", "again", "--rerun", "--reason", "a reason of enough characters"), capsys, 2, "config_invalid")  # nothing to rerun yet
    code, _out, err = attention_stage(plan, "again", capsys)
    assert code == 0, err
    first = flat_shas(tests)
    lock_sha = hw.sha256_of(next(world.locks_dir.rglob("*.json")))
    assert len(lock_document(world)["accesses"][0]["evaluations"]) == 2

    payload = stage_refused(stage_args(plan, "attention", "again"), capsys, 2, "outputs_exist_without_rerun")
    assert "--rerun" in payload["message"] and flat_shas(tests) == first
    assert hw.sha256_of(next(world.locks_dir.rglob("*.json"))) == lock_sha  # refused before the lock
    for extra, reason in ((["--rerun"], "config_invalid"), (["--reason", "a reason of enough characters"], "config_invalid")):
        stage_refused(stage_args(plan, "attention", "again", *extra), capsys, 2, reason)
    stage_refused(stage_args(plan, "attention", "again", "--rerun", "--reason", "too short"), capsys, 4, "reason_too_short")
    assert hw.sha256_of(next(world.locks_dir.rglob("*.json"))) == lock_sha and not (tests / "rerun_1").exists()

    reason = "recompute after a wording fix"
    code, out, err = attention_stage(plan, "again", capsys, "--rerun", "--reason", reason)
    assert code == 0, err
    summary = attention_summary(out)
    assert summary["rerun"] == 1 and summary["rerun_count"] == 1 and summary["is_new"] is False and summary["test_access_count"] == 1
    rerun_dir = tests / "rerun_1"
    assert sorted(p.name for p in rerun_dir.iterdir()) == sorted(ATTENTION_FILES)  # nothing left in .run_tmp
    assert flat_shas(tests) == first  # the access-1 attention output and every unlock file are untouched
    again = hw.read_json(rerun_dir / "attention_checks.json")
    assert again["rerun_count"] == 1 and again["test_access_count"] == 1 and list(again)[-1] == "caveats"
    assert again["caveats"] == list(D26_CAVEATS)
    record = hw.read_json(rerun_dir / "attention_access.json")
    assert record["is_new"] is False and record["access_index"] == 1 and record["test_access_count"] == 1
    assert record["lock_file_sha256_after"] == hw.sha256_of(next(world.locks_dir.rglob("*.json")))
    assert not scan_run_dir(world.root / "again", check_test_ids=False)["identifier_hits"]

    document = lock_document(world)
    assert document["access_count"] == 1 and len(document["accesses"]) == 1 and document["refusals"] == []
    assert len(document["accesses"][0]["evaluations"]) == 3
    manifest = run_manifest_of(world, "again")
    (entry,) = manifest["reruns"]
    assert set(entry) == RERUN_KEYS and entry["n"] == 1 and entry["stage"] == "attention" and entry["reason"] == reason
    assert entry["code_commit"] and entry["files_changed"] == [] and manifest["test_access_count"] == 1
    assert manifest["attention"]["file"] == "test/attention_checks.json" and manifest["lock_file_sha256_after"] == record["lock_file_sha256_after"]

    code, out, err = attention_stage(plan, "again", capsys, "--rerun", "--reason", "a second recompute")
    assert code == 0, err
    assert (tests / "rerun_2" / "attention_checks.json").is_file() and flat_shas(tests) == first and lock_count(world) == 1
    assert [r["n"] for r in run_manifest_of(world, "again")["reruns"]] == [1, 2]


# ------------------------------------------------------------------------------------------------ 16-24: the whole chain end to end
E2E_RUN = "20261021-1300_heldout_24e2e000"  # the real run-dir shape (the card block's test_run_id needs it)


def cli_json(main, argv, capsys, *, count: int = 1) -> tuple[int, dict | None, str]:
    """``main(argv)`` in-process; ``(exit code, the JSON summary printed before the access line, stderr)``.

    A successful call must end with the access line of ``count`` (the lock's count the caller expects after the stage)."""
    code = main([str(a) for a in argv])
    captured = capsys.readouterr()
    lines = captured.out.strip().splitlines()
    summary = json.loads("\n".join(lines[:-1])) if len(lines) > 1 else None
    if code == 0:
        assert lines[-1] == access_count_line(count), captured.out
    return code, summary, captured.err


def test_full_pipeline_synthetic_end_to_end(heldout_world, capsys):
    """Tracer of 16-24: every real CLI of Phase 16 in order on a trained-provenance copy of the synthetic world (the labels
    are a FIXTURE relabel in a tmp directory, RESEARCH Q5; no number here is performance): preflight, seed refits, freeze,
    ``run --confirm-unlock``, attention, ``heldout_report --publish`` into the tmp repository, ``update_model_card`` for V4
    and V0, then the backend projection. The lock holds 0 accesses until the run and exactly 1 after every later stage;
    nothing outside the tmp world changes (``real_dirs_unchanged``, RESEARCH dry-run strategy step 1)."""
    import heldout_report
    import update_model_card
    from app.services.analysis_service import _card_public_fields
    from test_heldout_report import install_paper_values
    from test_update_model_card import install_v0_card
    from wsi_ai.models.checkpoint import PROVENANCE_TRAINED
    from wsi_ai.models.model_card import load_model_card

    world = heldout_world
    hw.make_trained_provenance(world)
    plan = prepare(world)  # the seed refits are planned (the default): the chain runs the stage too
    install_paper_values(world)
    run_dir = world.root / E2E_RUN
    docs_report = world.root / heldout_report.PUBLISHED_REPORT_REL

    def stage(name: str, *extra, count: int = 1) -> dict:
        argv = stage_args(plan, name, E2E_RUN, *extra, fixture=False)
        code, summary, err = cli_json(evaluate_test.main, argv, capsys, count=count)
        assert code == 0, f"{name}: {err[-1500:]}"
        return summary

    # ---- before the unlock: the lock does not exist and no stage creates it
    stage("preflight", count=0)
    assert (run_dir / "preflight.json").is_file() and lock_count(world) == 0 and lock_files(world) == []
    stage("seed-refits", count=0)
    assert sorted(p.name for p in (run_dir / "aux" / "seed_refits").iterdir()) == ["V4_seed3337", "V4_seed3338"]
    assert lock_count(world) == 0 and lock_files(world) == []
    # The seed refits of a fixture world are trained on synthetic labels, so their checkpoints say "synthetic" and a real-mode
    # freeze refuses them; relabel them like make_trained_provenance relabels the registered members (FIXTURE LABEL ONLY).
    for contract_path in sorted((run_dir / "aux" / "seed_refits").glob("*/checkpoint/*/checkpoint.json")):
        contract = hw.read_json(contract_path)
        contract["provenance"] = PROVENANCE_TRAINED
        contract_path.write_text(json.dumps(contract, indent=2), encoding="utf-8")
    stage("freeze", count=0)
    access_set = access_set_of(world, E2E_RUN)
    assert sorted(p.name for p in run_test_dir(world, E2E_RUN).iterdir()) == ["test_access_set.json"]
    assert sum(m["role"] == "seed" for m in access_set["members"]) == 2
    assert lock_count(world) == 0 and lock_files(world) == []

    # ---- the one unlock
    refusal = stage_refused(stage_args(plan, "run", E2E_RUN, fixture=False), capsys, 4, "first_access_requires_confirmation")
    assert lock_count(world) == 0 and lock_files(world) == [] and refusal["exit_code"] == 4
    summary = stage("run", "--confirm-unlock")
    assert summary["is_new"] is True and summary["test_access_count"] == 1 and summary["rerun_count"] == 0
    assert lock_count(world) == 1
    tests = run_test_dir(world, E2E_RUN)
    assert sorted(p.name for p in tests.iterdir()) == sorted(D28_FILES)
    record = hw.read_json(tests / "test_access.json")
    assert record["test_access_count"] == 1 and record["is_new"] is True
    assert run_manifest_of(world, E2E_RUN)["honesty_level"] == "TRAINED-ON-REAL"  # the fixture relabel, never evidence

    # ---- attention: the same grant, no new access
    summary = stage("attention")
    assert summary["is_new"] is False and summary["test_access_count"] == 1 and lock_count(world) == 1
    assert (tests / "attention_checks.json").is_file() and (tests / "attention_access.json").is_file()

    # ---- the report and its one publish (into the tmp repository only)
    assert not docs_report.exists()
    code, report, err = cli_json(heldout_report.main, ["--run-dir", E2E_RUN, "--publish"], capsys)
    assert code == 0, err
    assert report["test_access_count"] == 1 and report["rerun_count"] == 0 and report["sections"] == 14
    assert (run_dir / "REPORT.md").is_file() and docs_report.is_file() and lock_count(world) == 1
    published = docs_report.read_text(encoding="utf-8")
    assert "held-out estimate" in published and "test accessed 1 time(s); recomputed 0 time(s)" in published
    assert not any(slide in published for slide in (*world.test_ids, *world.dev_ids)), "no slide id in the published copy"
    assert str(world.root) not in published

    # ---- the cards: V4 (1.1) and the V0-shaped 1.0 card both become 1.2 and read as evaluated
    env = SimpleNamespace(world=world, models=world.models_dir)
    v0, v4 = install_v0_card(env), model_id_of(world, "V4")
    assert lock_count(world) == 1
    for model, variant in ((v4, "V4"), (v0, "V0")):
        code, update, err = cli_json(update_model_card.main, ["--run-dir", E2E_RUN, "--model-id", model], capsys)
        assert code == 0, f"{variant}: {err[-1500:]}"
        assert update["member_id"] == f"frozen:{variant}" and update["schema"] == "model-card/1.2" and lock_count(world) == 1
        assert (run_dir / update_model_card.CARDS_DIR / f"{model}.after.json").is_file()
        card = load_model_card(world.models_dir / model)
        assert card["schema"] == "model-card/1.2" and card["held_out_test"]["member_id"] == f"frozen:{variant}"
        fields = _card_public_fields(card)
        assert fields["held_out_test_status"] == "evaluated" and fields["held_out_test_access_count"] == 1
        assert fields["held_out_rerun_count"] == 0
        roc = fields["held_out_roc_auc"]
        assert roc["value"] is not None and roc["label"] == card["held_out_test"]["label"]
        assert isinstance(roc["ci95"], list) and len(roc["ci95"]) == 2 and all(isinstance(v, float) for v in roc["ci95"])
        assert roc["ci95"][0] <= roc["ci95"][1] and roc["n_patients"] == len(world.test_ids)

    # ---- one access in total: the lock and the manifest agree, no refusal was recorded
    document = lock_document(world)
    assert document["access_count"] == 1 and len(document["accesses"]) == 1 and document["refusals"] == []
    assert run_manifest_of(world, E2E_RUN)["test_access_count"] == 1 and run_manifest_of(world, E2E_RUN)["reruns"] == []


def test_development_rehearsal_logic_on_the_synthetic_world(heldout_world, tmp_path):
    """The code of the opt-in real rehearsal (``test_heldout_real_dev_rehearsal.rehearse``, 16-24) runs here on the synthetic
    world, so the real run in 16-26 is not its first execution: every member is scored on the development slides only, the
    scored set is disjoint from the test ids, the parity, statistics, report, both scan profiles and the card validation
    pass, nothing but the tmp output directory is written, the lock is never touched and no metric value is emitted."""
    import test_heldout_real_dev_rehearsal as rehearsal
    from test_heldout_report import install_paper_values

    world = heldout_world
    plan = prepare(world)
    install_paper_values(world)
    lines: list[str] = []
    out_dir = tmp_path / "rehearsal"
    result = rehearsal.rehearse(plan, out_dir, allow_synthetic_fixture=True, card_members=("frozen:V4",), emit=lines.append)

    assert result["slide_ids"] == sorted(world.dev_ids) and set(result["slide_ids"]).isdisjoint(world.test_ids)
    assert result["n_members"] == 6 + 2 * world.n_repeats * world.n_folds and result["roles"] == {
        "frozen": 6, "fold": 2 * world.n_repeats * world.n_folds, "seed": 0,
    }
    assert result["n_rows"] == result["n_members"] * len(world.dev_ids)
    assert result["parity_slides"] >= 1 and result["parity_max_abs_logit_diff"] <= rehearsal.PARITY_TOLERANCE
    assert result["report_sections"] == 14 and result["card_members_validated"] == ["frozen:V4"]
    assert result["predict_seconds"] > 0 and result["artifact_seconds"] > 0 and result["peak_rss_mb"] > 0

    assert sorted(p.name for p in out_dir.iterdir()) == ["REHEARSAL_NOT_PERFORMANCE.txt", "REPORT.md", "published_copy.md"]
    assert (out_dir / "REHEARSAL_NOT_PERFORMANCE.txt").read_text(encoding="utf-8").strip() == rehearsal.LABEL
    assert lines[0] == f"[rehearsal] {rehearsal.LABEL}"
    emitted = "\n".join(lines)
    assert not re.search(r"auc|roc|accuracy|sensitivity|specificity|\bf1\b", emitted, flags=re.IGNORECASE), emitted
    assert lock_count(world) == 0 and lock_files(world) == [], "the rehearsal never touches the lock"
    assert not (world.root / "docs").exists(), "no published file was written"
