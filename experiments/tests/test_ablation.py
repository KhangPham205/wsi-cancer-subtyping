"""The Table-5 ablation CLI of Phase 9: config, materialisation, preflight and dry-run plan (09-18), then the cv stage,
``--estimate`` and ``--resume`` (09-19), ``--stage analyze`` and ``stats_compare`` (09-20) and ``--stage sensitivity`` with
its descriptive ``site_effect.json`` (09-21), and ``--stage refit`` / ``--stage freeze`` with the frozen set of registered
checkpoints (09-22).

The synthetic cohort is the three-encoder sited world of ``site_cohort_fixtures.run_ablation_world``: 36 development
patients over 6 sites (+ 2 held-out sites), three synthetic caches per slide (resnet 12-d, ConvNeXtV2 8-d, Swin 8-d) on one
extraction, 3 folds x 2 repeats, 3 epochs, CPU. Nothing here is a performance claim.
"""

from __future__ import annotations

import ast
import contextlib
import copy
import dataclasses
import hashlib
import io
import json
import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import yaml
from site_cohort_fixtures import (
    ABLATION_VARIANTS,
    run_ablation_world,
    run_freeze_cli,
    write_frozen_protocol,
)
from test_training_runner import write_cache
from wsi_ai.datasets.cohort_batch import write_cohort_features
from wsi_ai.evaluation.test_lock import TestLock
from wsi_ai.features.feature_store import features_root
from wsi_ai.inference import results as inference_results
from wsi_ai.runtime.paths import eval_locks_dir, experiments_runs_dir
from wsi_ai.tasks.splits import load_cv_split

import analyze_cv
import cv_common
import run_ablation
from split_rederivation_staging import stage_real_split_rederivations

REPO = Path(__file__).resolve().parents[2]
REAL_CONFIG = REPO / "experiments" / "configs" / "ablation_table5.yaml"
# The CV split files were re-frozen after the 2026-10-26 re-acquisition (c5cb694, ADR-73): the committed config carries
# the re-derived shas, and each stands in for its original pin only through the recomputed proof
# (cv_common.rederived_original_split_sha).
REDERIVED_CV_SPLIT_SHA256 = "59a3ca3d31738fb9fcbcd6113fc658bf89cb727d809884eb4e8a7249ff0feb32"
REDERIVED_PATIENT_SPLIT_SHA256 = "bf709b0bb3dede3d19117b30be198f3dbb889b45886ab7dc41cbc286a41de484"
ORIGINAL_CV_SPLIT_SHA256 = "f3f3b5dd45e07e779da810e3d54a99971acddfdb7ffebaf7b1097ecb6a80fec5"
ORIGINAL_PATIENT_SPLIT_SHA256 = "8e5c5a44071757fa54f77d2c893adf1fdf676570664ecef7dc33b65d891b7020"


@pytest.fixture
def world(tmp_path):
    return run_ablation_world(tmp_path)


def run_main(args, capsys):
    """``run_ablation.main`` in-process; returns ``(exit code, stdout, stderr)``."""
    code = run_ablation.main([str(a) for a in args])
    out = capsys.readouterr()
    return code, out.out, out.err


def stderr_json(text: str) -> dict:
    return json.loads(text.strip().splitlines()[-1])


def refused(world, capsys, *extra, config=None):
    """Run ``--preflight`` and return ``(exit code, stderr payload)``; the run must have been refused."""
    code, out, err = run_main(["--config", config or world.ablation_cfg_path, "--preflight", *extra], capsys)
    assert code != 0 and not out.strip(), out
    return code, stderr_json(err)


def edit_config(world, name, tweak):
    """A copy of the world's ablation config with ``tweak(cfg)`` applied; returns its path."""
    cfg = yaml.safe_load(world.ablation_cfg_path.read_text())
    tweak(cfg)
    path = world.tmp / name
    path.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
    return path


def sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ------------------------------------------------------------------------------------------ the tracer (Task 1)
def test_preflight_passes_on_synthetic_world(world, capsys):
    code, out, err = run_main(["--config", world.ablation_cfg_path, "--preflight"], capsys)
    assert code == 0, err
    checklist = json.loads(out)  # stdout is ONE json object
    assert checklist["schema"] == "ablation-preflight/1.0" and checklist["result"] == "PASS"
    assert checklist["honesty_level"] == "SYNTHETIC-TESTED" and checklist["protocol_git_check"] == "skipped_synthetic"
    assert checklist["variants"] == ["V0", "V1", "V2", "V3", "V4", "V5"]
    assert {i["status"] for i in checklist["items"]} <= {"PASS", "skipped_synthetic", "not_applicable"}
    assert {i["id"] for i in checklist["items"]} >= set("abcdefghj")

    lock = checklist["test_lock"]
    assert lock["access_count"] == 0 and lock["task_id"] == world.task_id
    assert lock["test_set_sha256"] == json.loads(world.out.read_text())["test"]["slide_ids_sha256"]
    assert lock["lock_file_rel"].endswith(f"{lock['test_set_sha256']}.json")
    assert checklist["v0_reference"]["model_id"] == world.v0_model_id and checklist["v0_reference"]["weights_sha256"]

    paths = checklist["resolved_paths"]
    assert paths and all(Path(p).is_absolute() for p in paths.values())
    assert paths["config"] == str(world.ablation_cfg_path.resolve()) and paths["output_dir"] == str(experiments_runs_dir().resolve())
    assert paths["cohort_features"] == str(world.cohort_features_path.resolve())
    assert not list(eval_locks_dir().rglob("*"))  # the lock was only read, never created or written


# ------------------------------------------------------------------------------- the real config and the loader
def test_real_ablation_config_is_pinned_and_materialises():
    cfg = run_ablation.load_ablation_config(REAL_CONFIG)
    assert cfg["schema"] == "ablation-config/1.0" and cfg["run_kind"] == "ablation"
    assert cfg["provenance"] == "trained_on_labeled_data" and cfg["test_policy"] == "locked"
    assert cfg["variants"]["V6"] == {"enabled": False} and "learning_rate" not in cfg["training"] and "device" not in cfg["training"]
    assert cfg["sensitivity"]["patient_grouped"]["variants"] == ["V0", "V4"]
    # pinned by 09-23 (frozen patient-grouped sensitivity split), re-derived 2026-10-26 (c5cb694, ADR-73)
    assert cfg["sensitivity"]["patient_grouped"]["split_sha256"] == REDERIVED_PATIENT_SPLIT_SHA256
    assert cfg["cv"]["split_sha256"] == REDERIVED_CV_SPLIT_SHA256
    assert cfg["reference_runs"]["v0_cv"] == "../runs/20261015-2325_cv_v0_1d848a6d"
    assert cfg["v0_reference"]["model_id"] == "tcga_nsclc_v0_abmil_resnet50trunc_v1" and cfg["budget"]["max_projected_hours"] == 36
    # the pins name the committed protocol and shared-hparams files (a protocol v4 or an edit must update them)
    configs = REPO / "experiments" / "configs"
    assert cfg["eval_protocol_sha256"] == sha(configs / cfg["eval_protocol"])
    assert cfg["shared_hparams_sha256"] == sha(configs / cfg["shared_hparams"])
    # the training and model blocks are the paper recipe, so the Phase 7 recipe check passes for every variant (DR-01)
    defaults = yaml.safe_load((configs / cfg["training_defaults"]).read_text())
    assert cfg["training"] == defaults["training"] and cfg["model_common"] == defaults["model"]
    # the shared D-26 table of the fixtures is the real one
    assert {k: v for k, v in cfg["variants"].items() if k != "V6"} == {k: v for k, v in ABLATION_VARIANTS.items() if k != "V6"}
    for variant in run_ablation.enabled_variants(cfg):
        materialised = run_ablation.materialise_variant_config(cfg, variant, device="cuda")
        assert materialised["model"] == defaults["model"]
        assert {k: v for k, v in materialised["training"].items() if k != "device"} == defaults["training"]


def test_real_ablation_split_pins_are_proven_rederivations():
    """Each re-derived pin of the committed config stands in for its original only through the recomputed proof."""
    protocol = yaml.safe_load((REPO / "experiments" / "configs" / "eval_protocol.yaml").read_text(encoding="utf-8"))
    task_id = protocol["task_id"]
    if not stage_real_split_rederivations(task_id):
        pytest.skip(
            "the git-ignored split re-derivation record is absent (a fresh clone without the data tree); the config-literal "
            "pins are still checked by test_real_ablation_config_is_pinned_and_materialises"
        )
    cfg = run_ablation.load_ablation_config(REAL_CONFIG)
    assert cfg["cv"]["split_sha256"] == REDERIVED_CV_SPLIT_SHA256
    assert cfg["sensitivity"]["patient_grouped"]["split_sha256"] == REDERIVED_PATIENT_SPLIT_SHA256
    assert cv_common.rederived_original_split_sha(task_id, REDERIVED_CV_SPLIT_SHA256) == ORIGINAL_CV_SPLIT_SHA256
    assert cv_common.rederived_original_split_sha(task_id, REDERIVED_PATIENT_SPLIT_SHA256) == ORIGINAL_PATIENT_SPLIT_SHA256
    assert ORIGINAL_CV_SPLIT_SHA256 == protocol["amendments"][0]["cv_split_sha256"]
    assert cv_common.rederived_original_split_sha(task_id, "0" * 64) is None


def test_load_ablation_config_refuses_bad_files(world, capsys):
    cases = {
        "schema": lambda c: c.update(schema="ablation-config/9.9"),
        "run_kind": lambda c: c.update(run_kind="cv"),
        "learning_rate_key": lambda c: c["training"].update(learning_rate=1e-4),
        "device_key": lambda c: c["training"].update(device="cpu"),
        "missing_skip": lambda c: c.update(missing_features="skip"),
        "unlocked": lambda c: c.update(test_policy="evaluate"),
        "v6_enabled": lambda c: c["variants"]["V6"].update(enabled=True),
        "extra_variant_key": lambda c: c["variants"]["V4"].update(dropout=0.1),
        "dual_path_fusion_in_common": lambda c: c["dual_path_common"].update(fusion="concat"),
        "no_split_pin": lambda c: c["cv"].update(split_sha256=None),
        "bad_provenance": lambda c: c.update(provenance="real"),
    }
    for name, tweak in cases.items():
        path = edit_config(world, f"bad_{name}.yaml", tweak)
        code, out, err = run_main(["--config", path, "--preflight"], capsys)
        assert code == 2 and not out.strip(), name
        assert stderr_json(err)["error"] == "config_invalid", name
    missing = world.tmp / "missing.yaml"
    code, _, err = run_main(["--config", missing, "--preflight"], capsys)
    assert code == 2 and stderr_json(err)["error"] == "config_invalid"


# ------------------------------------------------------------------------- the preflight refusal matrix (Task 2)
def test_ablation_refuses_protocol_sha_mismatch(world, capsys):
    path = edit_config(world, "bad_protocol_pin.yaml", lambda c: c.update(eval_protocol_sha256="0" * 64))
    code, payload = refused(world, capsys, config=path)
    assert code == 3 and payload["error"] == payload["reason"] == "protocol_sha_mismatch"
    assert payload["message"] and payload["exit_code"] == 3


def test_ablation_refuses_split_sha_mismatch(world, capsys):
    path = edit_config(world, "bad_split_pin.yaml", lambda c: c["cv"].update(split_sha256="1" * 64))
    code, payload = refused(world, capsys, config=path)
    assert code == 3 and payload["error"] == "split_sha_mismatch"


def test_ablation_refuses_patient_split_sha_mismatch(world, capsys):
    path = edit_config(world, "bad_patient_pin.yaml", lambda c: c["sensitivity"]["patient_grouped"].update(split_sha256="2" * 64))
    code, payload = refused(world, capsys, config=path)
    assert code == 3 and payload["error"] == "split_sha_mismatch" and "patient" in payload["message"]
    # an unpinned patient sha exits 2 (09-23 fills it after the freeze); the primary checks pass first
    path = edit_config(world, "null_patient_pin.yaml", lambda c: c["sensitivity"]["patient_grouped"].update(split_sha256=None))
    code, payload = refused(world, capsys, config=path)
    assert code == 2 and payload["error"] == "config_invalid" and "09-23" in payload["message"]
    # the patient split must keep the protocol's cv.sensitivity.variants
    path = edit_config(world, "other_sens_variants.yaml", lambda c: c["sensitivity"]["patient_grouped"].update(variants=["V0", "V3"]))
    code, payload = refused(world, capsys, config=path)
    assert code == 3 and payload["error"] == "sensitivity_variants_mismatch"


def test_preflight_split_config_must_equal_r41(world, capsys):
    """XR-02: a split whose config differs from the protocol mapping (the R-41 config) exits 3 split_config_mismatch."""

    def other_fraction(data):
        data["cv"]["inner_split"]["fraction"] = 0.2
        data["cv"]["refit"]["inner_val_fraction"] = 0.2

    alt_protocol = write_frozen_protocol(world.tmp / "alt_protocol.yaml", world.task_path, reduced=True, tweak=other_fraction)
    alt_world = copy.copy(world)
    alt_world.protocol_path = alt_protocol
    alt_out = world.out.with_name("cv_split_inner02.json")
    done = run_freeze_cli(alt_world, "--out", str(alt_out))
    assert done.returncode == 0, done.stderr
    alt_doc = json.loads(alt_out.read_text())
    assert alt_doc["config"]["inner_val_fraction"] == 0.2 and sha(alt_out) != sha(world.out)

    def pin_alt(cfg):
        cfg["cv"] = {"split_file": alt_out.relative_to(world.tmp).as_posix(), "split_sha256": sha(alt_out)}

    code, payload = refused(world, capsys, config=edit_config(world, "alt_split.yaml", pin_alt))
    assert code == 3 and payload["error"] == "split_config_mismatch"


def planted_lock(world, doc, *, count: int = 1) -> TestLock:
    """A Phase 5 lock on the split's TestLock key with ``count`` recorded accesses."""
    lock = TestLock.from_cv_split_dict(doc)
    for i in range(count):
        lock.acquire(
            subject={"checkpoint_sha256s": [f"{i}" * 64]}, subject_kind="checkpoint_set", run_id=f"xr01-test-{i}",
            honesty_level="SYNTHETIC-TESTED", confirm_first_access=True,
        )
    assert lock.access_count() == count
    return lock


def test_preflight_reads_lock_by_test_set_sha256(world, capsys):
    """XR-01: the lock is keyed by test.slide_ids_sha256. A real lock with count 1 exits 4; a decoy named after the
    split-file sha is a legacy key that exits 3 and whose count is never read (DR-15: the implemented contract wins)."""
    doc = json.loads(world.out.read_text())
    test_sha, split_sha = doc["test"]["slide_ids_sha256"], sha(world.out)
    lock = planted_lock(world, doc)

    code, payload = refused(world, capsys)
    assert code == 4 and payload["error"] == payload["reason"] == "test_lock_count_nonzero"
    assert payload["lock_file_rel"] == f"$WSI_EVAL_LOCKS_DIR/{world.task_id}/{test_sha}.json" and payload["access_count"] == 1

    # a decoy under the split-file sha, the real lock removed: refused as a legacy key, its count never surfaces
    decoy = lock.path.with_name(f"{split_sha}.json")
    decoy.write_bytes(lock.path.read_bytes())
    lock.path.unlink()
    code, payload = refused(world, capsys)
    assert code == 3 and payload["error"] == "legacy_lock_key"
    assert "access_count" not in payload and "lock_file_rel" not in payload

    # no decoy and no real lock: a zero-count real lock passes
    decoy.unlink()
    code, out, err = run_main(["--config", world.ablation_cfg_path, "--preflight"], capsys)
    assert code == 0, err
    assert json.loads(out)["test_lock"]["access_count"] == 0
    names = {p.name for p in (eval_locks_dir() / world.task_id).glob("*")} if (eval_locks_dir() / world.task_id).exists() else set()
    assert not any(name.startswith(split_sha) for name in names)


def test_lock_key_invariant_to_dev_folds_and_serialisation(world):
    """XR-01 acceptance: other dev folds or another serialisation change the split-file sha, never the lock key."""
    doc = json.loads(world.out.read_text())
    split_sha = sha(world.out)

    def reseed(data):
        data["cv"]["seed"] = 1400
        data["cv"]["refit"]["seed"] = 1400

    alt_protocol = write_frozen_protocol(world.tmp / "reseed_protocol.yaml", world.task_path, reduced=True, tweak=reseed)
    alt_world = copy.copy(world)
    alt_world.protocol_path = alt_protocol
    alt_out = world.out.with_name("cv_split_reseed.json")
    done = run_freeze_cli(alt_world, "--out", str(alt_out))
    assert done.returncode == 0, done.stderr
    alt_doc = json.loads(alt_out.read_text())
    assert alt_doc["repeats"][1]["folds"] != doc["repeats"][1]["folds"]  # the dev folds really differ
    reordered = world.out.with_name("cv_split_reordered.json")
    reordered.write_text(json.dumps(doc, sort_keys=True, indent=1))
    assert reordered.read_bytes() != world.out.read_bytes()

    locks = {}
    for name, path in (("primary", world.out), ("reseeded", alt_out), ("reordered", reordered)):
        locks[name] = TestLock.from_cv_split_dict(json.loads(path.read_text()))
    assert len({sha(p) for p in (world.out, alt_out, reordered)}) == 3 and sha(world.out) == split_sha  # three file shas
    assert len({lock.test_set_sha256 for lock in locks.values()}) == 1
    assert len({lock.path for lock in locks.values()}) == 1
    planted_lock(world, doc)
    assert {lock.access_count() for lock in locks.values()} == {1}  # the same count under every split


def init_repo(world, *, commit: list[Path], extra_files: tuple[Path, ...] = ()):
    """Make ``world.tmp`` a git repo (with the dirs ``repo_root`` needs) and commit only ``commit``."""
    (world.tmp / "src" / "ai" / "wsi_ai").mkdir(parents=True)
    (world.tmp / "experiments").mkdir(exist_ok=True)
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
    subprocess.run([*git, "init", "-q"], cwd=world.tmp, check=True, capture_output=True)
    subprocess.run([*git, "add", "--", *[str(p.relative_to(world.tmp)) for p in commit]], cwd=world.tmp, check=True)
    subprocess.run([*git, "commit", "-q", "-m", "fixture"], cwd=world.tmp, check=True, capture_output=True)


def trained_config(world, name="trained.yaml"):
    return edit_config(world, name, lambda c: c.update(provenance="trained_on_labeled_data"))


def test_preflight_git_check_enforced_for_trained_provenance(world, capsys, monkeypatch):
    """T-09-63: a trained-provenance config needs the protocol, shared hparams and itself tracked and clean (no bypass)."""
    trained = trained_config(world)
    monkeypatch.setenv("WSI_REPO_ROOT", str(world.tmp))
    init_repo(world, commit=[world.shared_path, trained, world.ablation_cfg_path])  # the protocol is NOT committed
    code, payload = refused(world, capsys, config=trained)
    assert code == 2 and payload["error"] == payload["reason"] == "protocol_uncommitted"
    assert payload["files"] == ["protocol"]

    # committed, then modified: still refused
    subprocess.run(["git", "add", "--", world.protocol_path.name], cwd=world.tmp, check=True)
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", "commit", "-q", "-m", "protocol"],
        cwd=world.tmp, check=True, capture_output=True,
    )
    world.protocol_path.write_text(world.protocol_path.read_text() + "\n# dirty\n")
    code, payload = refused(world, capsys, config=trained)
    assert code == 2 and payload["error"] == "protocol_uncommitted" and payload["files"] == ["protocol"]

    # every file clean: the git check passes (the run then stops at a later item, here the unavailable encoder weights)
    subprocess.run(["git", "checkout", "-q", "--", world.protocol_path.name], cwd=world.tmp, check=True)
    code, payload = refused(world, capsys, config=trained)
    assert payload["error"] != "protocol_uncommitted"


def test_preflight_git_check_skipped_for_synthetic(world, capsys, monkeypatch):
    """The same uncommitted protocol with synthetic provenance passes and records skipped_synthetic (no bypass flag)."""
    monkeypatch.setenv("WSI_REPO_ROOT", str(world.tmp))
    init_repo(world, commit=[world.shared_path, world.ablation_cfg_path])  # the protocol is NOT committed
    assert cv_common.git_tracked_and_clean(world.protocol_path) is False
    code, out, err = run_main(["--config", world.ablation_cfg_path, "--preflight"], capsys)
    assert code == 0, err
    checklist = json.loads(out)
    assert checklist["protocol_git_check"] == "skipped_synthetic"
    assert any(i["name"] == "protocol_git_check" and i["status"] == "skipped_synthetic" for i in checklist["items"])


def rewrite_registry(world, mutate):
    registry = copy.deepcopy(world.cohort_features)
    mutate(registry)
    write_cohort_features(registry, world.cohort_features_path)


def swin_cache_dir(world, slide_id):
    swin = world.encoders[2][0]
    return features_root(world.processed, slide_id) / world.features_by_encoder[swin][slide_id]


def test_ablation_mixed_extraction_ids_rejected(world, capsys):
    """D-30/D-45: a branch cache on another extraction than the pin is misaligned (exit 6), never mixed silently."""
    sid = world.dev_ids[0]
    other = write_cache(
        world.processed, sid, world.dataset.by_slide_id()[sid].label_index, np.random.default_rng(5),
        encoder_id=world.encoders[2][0], dim=world.encoders[2][1], n=12, extraction_id="ext_" + "c" * 16,
        fingerprint=world.patch_fingerprint,
    )
    # on disk only: the registry still claims ok, but the swin cache exists only on another extraction
    shutil.rmtree(swin_cache_dir(world, sid))
    code, payload = refused(world, capsys)
    assert code == 6 and payload["error"] == payload["reason"] == "misaligned_features"
    assert payload["n_misaligned"] == 1 and sid not in json.dumps(payload)  # counts only, never a slide id

    # the registry flags it too (status misaligned, feature id of the other extraction)
    def flag(registry):
        row = next(r for r in registry["slides"] if r["slide_id"] == sid)
        row["status"], row["error_code"] = "misaligned", "misaligned_features"
        row["feature_ids"][world.encoders[2][0]] = other

    rewrite_registry(world, flag)
    code, payload = refused(world, capsys)
    assert code == 6 and payload["error"] == "misaligned_features"


def test_ablation_missing_branch_cache_exit_6(world, capsys):
    sid = world.dev_ids[1]
    shutil.rmtree(swin_cache_dir(world, sid))
    code, payload = refused(world, capsys)
    assert code == 6 and payload["error"] == payload["reason"] == "missing_features" and payload["n_missing"] == 1
    assert sid not in json.dumps(payload)

    # a registry that lists another slide as missing is the same refusal even when its caches are present
    other = world.dev_ids[2]
    assert swin_cache_dir(world, other).is_dir()

    def flag(registry):
        row = next(r for r in registry["slides"] if r["slide_id"] == other)
        row["status"], row["error_code"] = "missing", "missing_features"

    rewrite_registry(world, flag)
    code, payload = refused(world, capsys)
    assert code == 6 and payload["error"] == "missing_features" and payload["n_missing"] == 2


def test_preflight_refit_stage_requires_pipeline_1_1_0(world, capsys, monkeypatch):
    monkeypatch.setattr(inference_results, "INFERENCE_PIPELINE_VERSION", "1.0.0")
    for stage in ("refit", "freeze"):
        code, payload = refused(world, capsys, "--stage", stage)
        assert code == 2 and payload["error"] == "config_invalid" and "1.1.0" in payload["message"]
    code, out, err = run_main(["--config", world.ablation_cfg_path, "--preflight", "--stage", "cv"], capsys)
    assert code == 0, err  # the cv stage does not need the bump
    monkeypatch.setattr(inference_results, "INFERENCE_PIPELINE_VERSION", "1.1.0")
    code, out, err = run_main(["--config", world.ablation_cfg_path, "--preflight", "--stage", "refit"], capsys)
    assert code == 0, err
    assert next(i for i in json.loads(out)["items"] if i["id"] == "i") == {
        "id": "i", "name": "inference_pipeline_version", "status": "PASS", "detail": "1.1.0",
    }


def test_preflight_refuses_pin_and_amendment_tampering(world, capsys):
    """pin_sha_mismatch (shared hparams, extraction registry sidecar) and amendment_failed (an edited protocol)."""
    shared = world.shared_path.read_text()
    world.shared_path.write_text(shared + "# edited\n")
    code, payload = refused(world, capsys)
    assert code == 3 and payload["error"] == "pin_sha_mismatch" and "shared" in payload["message"]
    world.shared_path.write_text(shared)

    sidecar = world.registry_path.with_name(world.registry_path.name + ".sha256")
    original = sidecar.read_text()
    sidecar.write_text("0" * 64 + "  " + world.registry_path.name + "\n")
    code, payload = refused(world, capsys)
    assert code == 3 and payload["error"] == "pin_sha_mismatch"
    sidecar.write_text(original)

    protocol = yaml.safe_load(world.protocol_path.read_text())
    protocol["alpha"] = 0.01  # a pre-registered value edited after the amendments
    world.protocol_path.write_text(yaml.safe_dump(protocol, sort_keys=False))
    path = edit_config(world, "edited_protocol_pin.yaml", lambda c: c.update(eval_protocol_sha256=sha(world.protocol_path)))
    code, payload = refused(world, capsys, config=path)
    assert code == 3 and payload["error"] == "amendment_failed"


def test_preflight_paths_stay_inside_the_runs_dir(world, capsys):
    code, payload = refused(world, capsys, config=edit_config(world, "out_of_runs.yaml", lambda c: c.update(output_dir="..")))
    assert code == 2 and payload["error"] == "run_dir_outside_runs"
    code, out, err = run_main(["--config", world.ablation_cfg_path, "--preflight", "--resume", "../elsewhere"], capsys)
    assert code == 2 and stderr_json(err)["error"] == "run_dir_outside_runs" and not out.strip()
    cfg = edit_config(world, "ref_outside.yaml", lambda c: c["reference_runs"].update(v0_cv="../escaped_run"))
    code, payload = refused(world, capsys, config=cfg)
    assert code == 2 and payload["error"] == "run_dir_outside_runs"


# ------------------------------------------------- materialisation guards, dry-run plan, source guard (Task 3)
D26_REFIT_IDS = {
    "V0": "tcga_nsclc_v0_abmil_resnet50trunc_v1",
    "V1": "tcga_nsclc_v1_dual_path_abmil_convnextv2t_v1",
    "V2": "tcga_nsclc_v2_dual_path_abmil_swint_v1",
    "V3": "tcga_nsclc_v3_dual_path_abmil_convnextv2t_swint_v1",
    "V4": "tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1",
    "V5": "tcga_nsclc_v5_dual_path_abmil_convnextv2t_swint_v1",
}
D26_FUSION = {
    "V1": "concat", "V2": "concat", "V3": "concat", "V4": "concat_channel_attention", "V5": "concat_residual_mlp",
}
CNN, SWIN, RESNET = "convnextv2_tiny_in22k_imagenet", "swin_tiny_in22k_imagenet", "resnet50_trunc_imagenet"
VARIANT_IDS = ["V0", "V1", "V2", "V3", "V4", "V5"]


def test_ablation_materialised_variant_configs(world, tmp_path, capsys):
    abl = run_ablation.load_ablation_config(world.ablation_cfg_path)
    assert run_ablation.enabled_variants(abl) == VARIANT_IDS
    cfgs = {v: run_ablation.materialise_variant_config(abl, v, device="cpu") for v in VARIANT_IDS}
    for v, cfg in cfgs.items():
        assert cfg["run_kind"] == "cv" and cfg["variant"] == v and cfg["test_policy"] == "locked"
        assert cfg["provenance"] == "synthetic_test_fixture" and cfg["missing_features"] == "error"
        assert cfg["model"] == abl["model_common"]  # DR-01: the recipe block, never the dual-path knobs
        assert cfg["training"] == {**abl["training"], "device": "cpu"} and "learning_rate" not in cfg["training"]
        assert cfg["refit_model_id"] == D26_REFIT_IDS[v] and cfg["model_id_prefix"] == f"tcga_nsclc_ablation_{v.lower()}"
        assert cfg["cv"] == {"split_file": abl["cv"]["split_file"], "split_sha256": abl["cv"]["split_sha256"]}
        # every variant file loads through the Phase 7 loader that analyze_cv and refit use
        path = tmp_path / f"variant_{v}.yaml"
        path.write_bytes(run_ablation.variant_bytes(cfg))
        loaded = cv_common.load_cv_config(path)
        assert loaded["variant"] == v and loaded["architecture"] == cfg["architecture"]

    # D-30: the training block is byte-equal across variants, and so is everything but branches and fusion
    assert len({yaml.safe_dump(c["training"], sort_keys=True) for c in cfgs.values()}) == 1
    assert len({yaml.safe_dump(c["cv"], sort_keys=True) for c in cfgs.values()}) == 1
    varying = {"variant", "architecture", "model_id_prefix", "refit_model_id", "features", "dual_path"}
    for v in VARIANT_IDS[1:]:
        assert {k for k in cfgs[v] if cfgs[v].get(k) != cfgs["V0"].get(k)} <= varying

    # V0 keeps the legacy single-encoder form; V1/V2 one branch, V3-V5 two in role order
    assert cfgs["V0"]["architecture"] == "abmil" and "dual_path" not in cfgs["V0"]
    assert cfgs["V0"]["features"]["encoder_id"] == RESNET and "encoders" not in cfgs["V0"]["features"]
    roles = {v: [e["role"] for e in cfgs[v]["features"]["encoders"]] for v in VARIANT_IDS[1:]}
    assert roles == {"V1": ["cnn"], "V2": ["transformer"], "V3": ["cnn", "transformer"], "V4": ["cnn", "transformer"],
                     "V5": ["cnn", "transformer"]}
    assert [e["encoder_id"] for e in cfgs["V1"]["features"]["encoders"]] == [CNN]
    assert [e["encoder_id"] for e in cfgs["V2"]["features"]["encoders"]] == [SWIN]
    assert [e["encoder_id"] for e in cfgs["V4"]["features"]["encoders"]] == [CNN, SWIN]
    for v in VARIANT_IDS[1:]:
        dual = cfgs[v]["dual_path"]
        assert cfgs[v]["architecture"] == "dual_path_abmil" and dual["fusion"] == D26_FUSION[v]
        assert dual["branch_roles"] == roles[v] and dual["fusion_scope"] == "instance"  # 09-11: an explicit scope
        assert {k: dual[k] for k in abl["dual_path_common"]} == abl["dual_path_common"]
        assert not {"in_dim", "num_classes", "branch_dims"} & set(dual)  # derived from the pinned caches, never configured
        assert not {"in_dim", "num_classes", "branch_dims", "fusion"} & set(cfgs[v]["model"])

    # the device is a run-level override: it never changes the bytes (config sha, run id)
    assert run_ablation.variant_bytes(cfgs["V4"]) == run_ablation.variant_bytes(
        run_ablation.materialise_variant_config(abl, "V4", device="cuda")
    )

    # V6 is not materialised; a sensitivity scheme holds only the sensitivity variants on the patient split
    for call in (
        lambda: run_ablation.materialise_variant_config(abl, "V6", device="cpu"),
        lambda: run_ablation.materialise_variant_config(abl, "V3", device="cpu", scheme="sensitivity"),
        lambda: run_ablation.materialise_variant_config(abl, "V0", device="cpu", scheme="other"),
    ):
        with pytest.raises(cv_common.CliError) as err:
            call()
        assert err.value.code == 2
    sens = run_ablation.materialise_variant_config(abl, "V4", device="cpu", scheme="sensitivity")
    grouped = abl["sensitivity"]["patient_grouped"]
    assert sens["cv"] == {"split_file": grouped["split_file"], "split_sha256": grouped["split_sha256"],
                          "role": "sensitivity", "primary_split_sha256": abl["cv"]["split_sha256"]}
    assert sens["model_id_prefix"] == "tcga_nsclc_ablation_sens_v4" and "refit_model_id" not in sens
    assert sens["dual_path"] == cfgs["V4"]["dual_path"] and sens["training"] == cfgs["V4"]["training"]

    # sensitivity variants other than the protocol's cv.sensitivity.variants exit 3
    protocol = yaml.safe_load(world.protocol_path.read_text())
    run_ablation.check_sensitivity_variants(abl, protocol)
    other = copy.deepcopy(abl)
    other["sensitivity"]["patient_grouped"]["variants"] = ["V0", "V3"]
    with pytest.raises(cv_common.CliError) as err:
        run_ablation.check_sensitivity_variants(other, protocol)
    assert err.value.code == 3 and err.value.payload["error"] == "sensitivity_variants_mismatch"

    # through the loaders: one shared split, pin set and test ids; the variant contexts differ only in the branch set
    cfg_path = world.ablation_cfg_path
    inputs = {
        v: cv_common.load_cv_inputs(cfgs[v], cfg_path, cfg_bytes=run_ablation.variant_bytes(cfgs[v])) for v in VARIANT_IDS
    }
    lr = cv_common.protocol_learning_rate(inputs["V0"])
    contexts = {v: cv_common.build_cv_context(inputs[v], cfgs[v], learning_rate=lr) for v in VARIANT_IDS}
    assert len({i.split_sha256 for i in inputs.values()}) == 1 and len({tuple(i.dev_ids) for i in inputs.values()}) == 1
    assert len({tuple(sorted(i.pins.items())) for i in inputs.values()}) == 1
    assert len({i.config_sha256 for i in inputs.values()}) == len(VARIANT_IDS)  # each variant has its own config sha
    assert len({c.training_config for c in contexts.values()}) == 1
    assert len({c.test_ids for c in contexts.values()}) == 1 and all(c.test_policy == "locked" for c in contexts.values())
    assert {v: len(c.selectors) for v, c in contexts.items()} == {"V0": 1, "V1": 1, "V2": 1, "V3": 2, "V4": 2, "V5": 2}
    assert contexts["V3"].encoder_roles == ("cnn", "transformer") and contexts["V0"].encoder_roles == ("primary",)


def snapshot(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if "__pycache__" not in p.parts)


def test_ablation_dry_run_plan(world, capsys):
    before = snapshot(world.tmp)
    code, out, err = run_main(["--config", world.ablation_cfg_path, "--dry-run"], capsys)
    assert code == 0, err
    plan = json.loads(out)  # stdout is ONE json object
    assert plan["schema"] == "ablation-dry-run/1.0" and plan["preflight"] == "PASS" and plan["order"] == "repeat > fold > variant"
    units = plan["units"]
    assert plan["n_units"] == len(units) == 6 * 6  # 6 variants x (3 folds x 2 repeats)
    assert {u["scheme"] for u in units} == {"primary"}

    # repeat -> fold -> variant order, the same seed 1337 + 100 r + k for every variant of one (r, k)
    keys = [(u["repeat"], u["fold"], VARIANT_IDS.index(u["variant"])) for u in units]
    assert keys == sorted(keys) and len(set(keys)) == len(keys)
    split = load_cv_split(world.out, world.dataset)
    for u in units:
        fold = split.fold(u["repeat"], u["fold"])
        assert u["seed"] == 1337 + 100 * u["repeat"] + u["fold"] == fold.unit_seed
        assert (u["n_train"], u["n_inner"], u["n_val"]) == (len(fold.train), len(fold.inner_val), len(fold.val))
        assert u["model_id"] == f"tcga_nsclc_ablation_{u['variant'].lower()}__r{u['repeat']}f{u['fold']}"
    for repeat, fold in {(u["repeat"], u["fold"]) for u in units}:
        group = [u for u in units if (u["repeat"], u["fold"]) == (repeat, fold)]
        assert [u["variant"] for u in group] == VARIANT_IDS and len({u["seed"] for u in group}) == 1
        assert len({(u["n_train"], u["n_inner"], u["n_val"]) for u in group}) == 1
    assert all(Path(p).is_absolute() for p in plan["resolved_paths"].values())
    assert snapshot(world.tmp) == before  # nothing was written under the runs dir (or anywhere else)
    assert not list(eval_locks_dir().rglob("*"))

    # --variants filters, --stage sensitivity plans the patient split with its two variants
    code, out, err = run_main(["--config", world.ablation_cfg_path, "--dry-run", "--variants", "V4,V0"], capsys)
    assert code == 0, err
    assert [u["variant"] for u in json.loads(out)["units"][:2]] == ["V0", "V4"] and json.loads(out)["n_units"] == 12
    code, out, err = run_main(["--config", world.ablation_cfg_path, "--dry-run", "--stage", "sensitivity"], capsys)
    assert code == 0, err
    sens = json.loads(out)
    assert sens["n_units"] == 2 * 6 and {u["scheme"] for u in sens["units"]} == {"sensitivity"}
    assert {u["variant"] for u in sens["units"]} == {"V0", "V4"}
    assert all(u["model_id"].startswith("tcga_nsclc_ablation_sens_") for u in sens["units"])
    code, out, err = run_main(["--config", world.ablation_cfg_path, "--dry-run", "--variants", "V6"], capsys)
    assert code == 2 and stderr_json(err)["error"] == "config_invalid" and not out.strip()
    assert snapshot(world.tmp) == before


def test_later_stages_are_not_available_yet(world, capsys):
    """Without --resume (and, for ``all``, always) the later stages exit 2 and create nothing (cv: 09-19, analyze: 09-20,
    sensitivity: 09-21, refit and freeze: 09-22; ``all`` stays a preflight-only stage: the registrations sit between refit
    and freeze and are the user's)."""
    for args in (
        ["--stage", "analyze"], ["--stage", "sensitivity"], ["--stage", "refit"], ["--stage", "freeze"],
        ["--stage", "all"], ["--estimate", "--stage", "cv"], ["--estimate", "--variants", "V4"], [],
    ):
        code, out, err = run_main(["--config", world.ablation_cfg_path, *args], capsys)
        assert code == 2 and not out.strip() and stderr_json(err)["error"] == "config_invalid", args
    assert not [p for p in world.tmp.iterdir() if "_ablation_" in p.name]  # no run directory was created


def imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            names.add(module)
            names.update(f"{module}.{alias.name}" for alias in node.names)
    return names


def test_no_legacy_cvconfig_fields_or_second_runner():
    """XR-02/XR-03: Phase 9 sources use no non-existent CVConfig field and never grow a second training runner."""
    sources = [REPO / "experiments" / "run_ablation.py", REPO / "experiments" / "freeze_cv_split.py"]
    sources += [REPO / "experiments" / "stats_compare.py"]  # added by plan 09-20
    legacy = re.compile(r"\binner_fraction\b|\bfold_column\s*=|(?<![A-Za-z0-9_])strategy\s*=")
    for source in sources:
        hits = legacy.findall(source.read_text(encoding="utf-8"))
        assert hits == [], f"{source.name} uses a non-existent CVConfig field: {hits}"
    imports = imported_modules(REPO / "experiments" / "run_ablation.py")
    forbidden = [m for m in imports if m.split(".")[0] in {"train_mil", "run_cv", "torch"} or ".train_mil" in m]
    assert forbidden == [], f"run_ablation.py must reuse cv_common and the shared runner, found {forbidden}"
    assert "cv_common" in imports and "wsi_ai.training.runner.unit_seed" in imports
    # stats_compare.py only aggregates (R-36): no trainer, no second statistics implementation (scipy is wsi_ai.evaluation's)
    stats_imports = imported_modules(REPO / "experiments" / "stats_compare.py")
    own_stats = [m for m in stats_imports if m.split(".")[0] in {"train_mil", "run_cv", "torch", "scipy", "sklearn"}]
    assert own_stats == [], f"stats_compare.py must delegate to wsi_ai.evaluation, found {own_stats}"
    assert {"wsi_ai.evaluation.stats", "wsi_ai.evaluation.wording", "wsi_ai.evaluation.cv_analysis"} <= stats_imports


# ===================================================================================== the cv stage (09-19, Task 1)
def point_env(mp, tmp: Path) -> None:
    """The ``_isolate_wsi_env`` fixture of ``experiments/conftest.py`` for a module-scoped world living under ``tmp``."""
    mp.setenv("WSI_OLLAMA_HOST", "http://127.0.0.1:9")
    mp.setenv("WSI_JOBS_DIR", str(tmp / "jobs"))
    mp.setenv("WSI_EVAL_LOCKS_DIR", str(tmp / "eval_locks"))
    mp.setenv("WSI_SPLITS_DIR", str(tmp / "splits"))
    mp.setenv("WSI_EXPERIMENTS_RUNS_DIR", str(tmp))
    mp.setenv("WSI_PROCESSED_DIR", str(tmp / "processed"))
    mp.setenv("WSI_MODELS_DIR", str(tmp / "models"))


def run_quiet(argv) -> tuple[int, str, str]:
    """``run_ablation.main`` in-process with captured stdout/stderr (usable from module-scoped fixtures)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = run_ablation.main([str(a) for a in argv])
    return code, out.getvalue(), err.getvalue()


def ablation_run_dirs(root: Path) -> list[Path]:
    return sorted(p for p in root.iterdir() if p.is_dir() and "_ablation_" in p.name)


class UnitSpy:
    """A counting stand-in for ``run_ablation.run_cv_unit`` that records every spec and delegates to the real runner."""

    def __init__(self, real, *, unit_seconds: float | None = None):
        self.real, self.specs, self.unit_seconds = real, [], unit_seconds

    def __call__(self, spec, ctx, **kwargs):
        self.specs.append((spec, ctx))
        result = self.real(spec, ctx, **kwargs)
        if self.unit_seconds is not None:
            result.unit_seconds = self.unit_seconds
        return result


@pytest.fixture(scope="module")
def cv_stage_run(tmp_path_factory):
    """ONE full ``--stage cv`` run (6 variants x 6 units, CPU) shared by the read-only tests of this section."""
    tmp = tmp_path_factory.mktemp("ablation_cv_stage")
    with pytest.MonkeyPatch.context() as mp:
        point_env(mp, tmp)
        world = run_ablation_world(tmp)
        spy = UnitSpy(run_ablation.run_cv_unit)
        mp.setattr(run_ablation, "run_cv_unit", spy)
        code, out, err = run_quiet(["--config", world.ablation_cfg_path, "--stage", "cv", "--device", "cpu"])
    (run_dir,) = ablation_run_dirs(tmp)
    return SimpleNamespace(world=world, tmp=tmp, code=code, out=out, err=err, run_dir=run_dir, spy=spy)


@pytest.fixture
def cv_run(cv_stage_run, monkeypatch):
    """The shared run with the WSI_* directories pointed back at its world (the autouse fixture set the test's own)."""
    point_env(monkeypatch, cv_stage_run.tmp)
    return cv_stage_run


def read_json(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def test_ablation_cv_stage_trains_all_variants(cv_run):
    run = cv_run
    assert run.code == 0, run.err[-3000:]
    summary = json.loads(run.out)  # stdout is ONE json object
    assert summary["stage"] == "cv" and summary["device"] == "cpu" and summary["honesty_level"] == "SYNTHETIC-TESTED"
    assert (summary["n_units"], summary["n_completed"], summary["n_failed"], summary["n_resumed_skipped"]) == (36, 36, 0, 0)
    assert summary["test_ids_absent"] is True and set(summary["variants"]) == set(VARIANT_IDS)
    assert len(run.spy.specs) == 36  # every unit went through run_cv_unit, once

    # the run layout: the byte copies of the config and the protocol, never a split file
    abl_sha = sha(run.world.ablation_cfg_path)
    assert run.run_dir.name.endswith(f"_ablation_{abl_sha[:8]}")
    assert (run.run_dir / "config.yaml").read_bytes() == run.world.ablation_cfg_path.read_bytes()
    assert (run.run_dir / "eval_protocol.yaml").read_bytes() == run.world.protocol_path.read_bytes()
    assert not [p for p in run.run_dir.rglob("*") if p.name.startswith("cv_split") or p.name == "cohort_extractions.json"]

    top = read_json(run.run_dir / "run_manifest.json")
    assert top["kind"] == "ablation" and top["status"] == "completed" and top["config"]["sha256"] == abl_sha
    assert top["test_ids_absent"] is True and top["lease"] == {"mode": "not_required"}
    assert top["gpu_lease"]["mode"] == "not_required"
    assert top["overrides"] == {"device": "cpu"} and top["deviations"] == []
    assert top["test_lock"]["access_count_before"] == 0 == top["test_lock"]["access_count_after"]
    assert top["test_lock"]["test_set_sha256"] == json.loads(run.world.out.read_text())["test"]["slide_ids_sha256"]
    assert top["v0_reference"]["model_id"] == run.world.v0_model_id
    inputs = top["inputs"]
    assert inputs["cv_split"]["sha256"] == sha(run.world.out) and inputs["patient_split"]["sha256"] == sha(run.world.patient_out)
    assert inputs["cohort_extractions"]["sha256"] == run.world.registry_sha
    assert inputs["shared_hparams"]["sha256"] == sha(run.world.shared_path) and inputs["eval_protocol"]["sha256"]

    for variant in VARIANT_IDS:
        directory = run.run_dir / "variants" / variant
        manifest = read_json(directory / "run_manifest.json")
        assert manifest["kind"] == "cv_v0" and manifest["status"] == "completed" and manifest["variant"] == variant
        assert manifest["units"]["total"] == 6 and len(manifest["units"]["completed"]) == 6 and not manifest["units"]["failed"]
        assert manifest["test_ids_absent"] is True and manifest["test_access_count"] == 0
        assert manifest["config"]["sha256"] == sha(directory / "config.yaml")
        assert (directory / "cv" / "oof_predictions.jsonl").is_file()
        assert len(list((directory / "cv").glob("fold_*_rep_*/report.json"))) == 6

    # each variants/<V> is a Phase 7 CV run: analyze_cv accepts it and load_completed_cv_run then succeeds
    v4 = run.run_dir / "variants" / "V4"
    code = analyze_cv.main(["--run", str(v4), "--n-boot", "100", "--probe-permutations", "10"])
    assert code == 0
    completed = cv_common.load_completed_cv_run(v4)
    assert completed.manifest["variant"] == "V4" and completed.summary

    # V4 unit contracts: two encoders (cnn + transformer branches) and the D-16 ablation block
    unit = v4 / "cv" / "fold_0_rep_0" / "checkpoint" / "tcga_nsclc_ablation_v4__r0f0"
    contract = read_json(unit / "checkpoint.json")
    assert contract["architecture"] == "dual_path_abmil" and len(contract["encoders"]) == 2
    assert [e["encoder_id"] for e in contract["encoders"]] == [CNN, SWIN]
    ablation = contract["training"]["ablation"]
    assert ablation == {
        "variant_id": "V4", "table5_row": "dual + channel attention (deployed)", "ablation_run_id": run.run_dir.name,
        "eval_protocol_sha256": sha(run.world.protocol_path), "cv_split_sha256": sha(run.world.out),
        "test_set_sha256": top["test_lock"]["test_set_sha256"], "deployed_by_protocol": True,
    }
    assert contract["model_config"]["fusion"] == "concat_channel_attention"
    v0 = read_json(run.run_dir / "variants" / "V0" / "cv" / "fold_0_rep_0" / "checkpoint" / "tcga_nsclc_ablation_v0__r0f0" / "checkpoint.json")
    assert v0["architecture"] == "abmil" and len(v0["encoders"]) == 1 and v0["training"]["ablation"]["deployed_by_protocol"] is False


# ================================================================== --estimate, run-level overrides, V0 import (Task 2)
@pytest.fixture
def distinct_run_ids(monkeypatch):
    """Run ids carry a minute stamp, so two fresh runs of one test would collide; give every call its own minute."""
    from datetime import UTC, datetime, timedelta

    real, counter = run_ablation.make_run_id, iter(range(10_000))

    def make(kind, config_sha256, **kwargs):
        stamp = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=next(counter))
        return real(kind, config_sha256, now=stamp, **kwargs)

    monkeypatch.setattr(run_ablation, "make_run_id", make)


def spy_units(monkeypatch, *, unit_seconds: float | None = None) -> UnitSpy:
    spy = UnitSpy(run_ablation.run_cv_unit, unit_seconds=unit_seconds)
    monkeypatch.setattr(run_ablation, "run_cv_unit", spy)
    return spy


def new_run_dir(world) -> Path:
    (run_dir,) = ablation_run_dirs(world.tmp)
    return run_dir


def test_ablation_dry_run_and_estimate_plan(world, capsys, monkeypatch, distinct_run_ids):
    # --dry-run is the 09-18 plan: it still prints 6 variants x 6 units and writes nothing
    before = snapshot(world.tmp)
    code, out, err = run_main(["--config", world.ablation_cfg_path, "--dry-run"], capsys)
    assert code == 0, err
    assert json.loads(out)["n_units"] == 36 and snapshot(world.tmp) == before

    spy = spy_units(monkeypatch)
    code, out, err = run_main(["--config", world.ablation_cfg_path, "--estimate", "--device", "cpu"], capsys)
    assert code == 0, err[-3000:]
    summary = json.loads(out)  # stdout is ONE json object
    assert summary["stage"] == "estimate" and summary["estimate"]["device"] == "cpu"
    run_dir = new_run_dir(world)
    estimate = read_json(run_dir / "estimate.json")
    assert estimate["schema"] == "ablation-estimate/1.0" and estimate["device"] == "cpu"
    assert estimate["cuda_epoch_s"] is None and estimate["cpu_epoch_s"] > 0 and estimate["unit_seconds"] > 0
    # 6 variants x 6 CV units + 2 sensitivity variants x 6 units + 5 dual-path refits (125 = 90 + 30 + 5 on the real split)
    assert estimate["units"] == {"cv": 36, "sensitivity": 12, "refit": 5} and estimate["units_total"] == 53
    assert estimate["projected_hours"] == pytest.approx(53 * estimate["unit_seconds"] / 3600.0)
    assert estimate["result"] == "within_budget" and estimate["overrides"] == {}
    assert estimate["projected_hours"] < estimate["max_projected_hours"] == 36

    # one device probe (a throw-away 3-epoch run, never kept) and ONE real unit: V4 repeat 0 fold 0
    assert len(spy.specs) == 2
    probe_spec, real_spec = spy.specs[0][0], spy.specs[1][0]
    assert "estimate_probe" in str(probe_spec.unit_dir) and not (run_dir / "estimate_probe").exists()
    assert (real_spec.variant, real_spec.repeat, real_spec.fold) == ("V4", 0, 0)
    kept = run_dir / "variants" / "V4" / "cv" / "fold_0_rep_0"
    assert kept.is_dir() and (kept / "report.json").is_file() and (kept / "oof.jsonl").is_file()
    assert (kept / "checkpoint" / "tcga_nsclc_ablation_v4__r0f0" / "checkpoint.json").is_file()
    manifest = read_json(run_dir / "run_manifest.json")
    assert manifest["status"] == "estimated" and manifest["overrides"]["device"] == "cpu" and manifest["test_ids_absent"] is True
    assert manifest["overrides"]["cpu_epoch_s"] == estimate["cpu_epoch_s"] and manifest["overrides"]["cuda_epoch_s"] is None

    # --stage cv --resume of the estimate run reads the device back and skips the kept unit
    kept_bytes = (kept / "report.json").read_bytes()
    spy.specs.clear()
    code, out, err = run_main(["--config", world.ablation_cfg_path, "--stage", "cv", "--resume", run_dir.name, "--variants", "V4"], capsys)
    assert code == 0, err[-3000:]
    resumed = json.loads(out)
    assert resumed["device"] == "cpu" and resumed["n_units"] == 6 and resumed["n_resumed_skipped"] == 1
    assert sorted((s.repeat, s.fold) for s, _ in spy.specs) == [(0, 1), (0, 2), (1, 0), (1, 1), (1, 2)]
    assert (kept / "report.json").read_bytes() == kept_bytes
    assert read_json(run_dir / "variants" / "V4" / "run_manifest.json")["units"]["resumed"] == [{"repeat": 0, "fold": 0}]


def test_ablation_estimate_busy_gpu_leaves_no_orphan_run_dir(world, capsys, monkeypatch):
    """WR-04: --estimate creates its run directory before the session; a GPU that cannot be opened removes it again."""
    from wsi_ai.runtime import gpu_session as gpu_session_module
    from wsi_ai.runtime.gpu_lease import GpuBusyError

    def no_headroom(min_free, device_index=0):
        raise GpuBusyError("not enough free VRAM", reason="insufficient_vram", free_bytes=0, required_bytes=min_free)

    spy = spy_units(monkeypatch)
    monkeypatch.setattr(run_ablation, "_cuda_available", lambda: True)
    monkeypatch.setattr(gpu_session_module, "release_cuda_memory", lambda: None)
    monkeypatch.setattr(gpu_session_module, "check_cuda_headroom", no_headroom)
    code, out, err = run_main(["--config", world.ablation_cfg_path, "--estimate", "--gpu-lease", "on"], capsys)
    assert code == 5 and stderr_json(err)["error"] == "gpu_busy", err[-2000:]
    assert not ablation_run_dirs(world.tmp) and not spy.specs


def test_ablation_estimate_decides_device_once(world, capsys, monkeypatch, distinct_run_ids):
    """cpu wins at <= 1.5 x the cuda epoch time; cuda wins above; without a usable cuda it is cpu with cuda_epoch_s null."""
    from wsi_ai.runtime import gpu_session as gpu_session_module

    cuda_calls = []
    times = {"cpu": 3.0, "cuda": 2.0}
    real = run_ablation.run_cv_unit

    def timed(spec, ctx, **kwargs):
        device = ctx.training_config.device
        cuda_calls.append(device)
        result = real(spec, _as_cpu(ctx), **kwargs)  # no GPU here: every unit really trains on the CPU
        result.epoch_seconds = times[device]
        return result

    def _as_cpu(ctx):
        import dataclasses

        return dataclasses.replace(ctx, training_config=dataclasses.replace(ctx.training_config, device="cpu"))

    monkeypatch.setattr(run_ablation, "run_cv_unit", timed)
    monkeypatch.setattr(run_ablation, "_cuda_available", lambda: True)
    monkeypatch.setattr(gpu_session_module, "release_cuda_memory", lambda: None)
    monkeypatch.setattr(
        gpu_session_module, "check_cuda_headroom",
        lambda min_free, device_index=0: SimpleNamespace(measured=False, free_bytes=None, required_bytes=min_free),
    )
    lease_on = ["--gpu-lease", "on"]
    # 3.0 <= 1.5 * 2.0 -> cpu (the lease is held for the whole invocation because the cuda probe needed it)
    code, out, err = run_main(["--config", world.ablation_cfg_path, "--estimate", *lease_on], capsys)
    assert code == 0, err[-3000:]
    first = read_json(new_run_dir(world) / "estimate.json")
    assert (first["device"], first["cpu_epoch_s"], first["cuda_epoch_s"]) == ("cpu", 3.0, 2.0)
    assert cuda_calls == ["cpu", "cuda", "cpu"]  # cpu probe, cuda probe, the real unit on the decided device
    manifest = read_json(new_run_dir(world) / "run_manifest.json")
    assert manifest["lease"]["mode"] == "per_invocation" and manifest["overrides"]["device"] == "cpu"

    # 4.0 > 1.5 * 2.0 -> cuda
    times["cpu"] = 4.0
    cuda_calls.clear()
    code, out, err = run_main(["--config", world.ablation_cfg_path, "--estimate", *lease_on], capsys)
    assert code == 0, err[-3000:]
    second = [read_json(d / "estimate.json") for d in ablation_run_dirs(world.tmp)][-1]
    assert (second["device"], second["cpu_epoch_s"], second["cuda_epoch_s"]) == ("cuda", 4.0, 2.0)
    assert cuda_calls == ["cpu", "cuda", "cuda"]

    # a config with the lease disabled never touches cuda: cpu, cuda_epoch_s null
    cuda_calls.clear()
    code, out, err = run_main(["--config", world.ablation_cfg_path, "--estimate"], capsys)
    assert code == 0, err[-3000:]
    third = [read_json(d / "estimate.json") for d in ablation_run_dirs(world.tmp)][-1]
    assert third["device"] == "cpu" and third["cuda_epoch_s"] is None and cuda_calls == ["cpu", "cpu"]


def over_budget_estimate(world, capsys, monkeypatch, *, unit_seconds: float):
    """``--estimate`` with the measured unit time forced to ``unit_seconds``; returns ``(code, out, err)``."""
    spy_units(monkeypatch, unit_seconds=unit_seconds)
    return run_main(["--config", world.ablation_cfg_path, "--estimate", "--device", "cpu"], capsys)


def test_ablation_overrides_not_in_config_sha(world, capsys, monkeypatch, distinct_run_ids):
    # 3000 s per unit: 53 units = 44.2 h > 36 h -> the D-40 reductions apply; 41 units = 34.2 h <= 72 h -> the run goes on
    code, out, err = over_budget_estimate(world, capsys, monkeypatch, unit_seconds=3000.0)
    assert code == 0, err[-3000:]
    run_dir = new_run_dir(world)
    estimate = read_json(run_dir / "estimate.json")
    assert estimate["result"] == "overrides_applied" and estimate["units_total"] == 53
    assert estimate["overrides"] == {"v0_source": "import", "sensitivity_repeats": 1}
    assert estimate["units_total_after_overrides"] == 41 and estimate["projected_hours"] == pytest.approx(53 * 3000 / 3600)
    manifest = read_json(run_dir / "run_manifest.json")
    assert manifest["overrides"]["v0_source"] == "import" and manifest["overrides"]["sensitivity_repeats"] == 1
    assert manifest["overrides"]["device"] == "cpu"
    reductions = [d for d in manifest["deviations"] if d["kind"] == "budget_override"]
    assert {(d["override"], d["value"]) for d in reductions} == {("v0_source", "import"), ("sensitivity_repeats", 1)}

    # the overrides are run-level only: the config sha, the run id and every variant config are unchanged
    abl_sha = sha(world.ablation_cfg_path)
    assert manifest["config"]["sha256"] == abl_sha and run_dir.name.endswith(f"_ablation_{abl_sha[:8]}")
    assert (run_dir / "config.yaml").read_bytes() == world.ablation_cfg_path.read_bytes()
    abl = run_ablation.load_ablation_config(world.ablation_cfg_path)
    for device in ("cpu", "cuda"):
        expected = run_ablation.variant_bytes(run_ablation.materialise_variant_config(abl, "V4", device=device))
        assert (run_dir / "variants" / "V4" / "config.yaml").read_bytes() == expected
    text = (run_dir / "variants" / "V4" / "config.yaml").read_text() + (run_dir / "config.yaml").read_text()
    assert "v0_source" not in text and "sensitivity_repeats" not in text and "cpu_epoch_s" not in text

    # a later --resume re-applies them from run_manifest: V0 is imported (no V0 unit trains) and the overrides persist
    spy = spy_units(monkeypatch)
    code, out, err = run_main(["--config", world.ablation_cfg_path, "--stage", "cv", "--resume", run_dir.name, "--variants", "V0"], capsys)
    assert code == 0, err[-3000:]
    resumed = json.loads(out)
    assert resumed["overrides"]["v0_source"] == "import" and resumed["variants"]["V0"]["n_imported"] == 6 and not spy.specs
    after = read_json(run_dir / "run_manifest.json")
    assert after["overrides"] == manifest["overrides"] and after["config"]["sha256"] == abl_sha
    assert {d["kind"] for d in after["deviations"]} >= {"budget_override", "v0_source_import"}
    assert run_dir.name == manifest["run_id"] == after["run_id"]


def test_ablation_estimate_above_72_hours_stops(world, capsys, monkeypatch, distinct_run_ids):
    spy = spy_units(monkeypatch, unit_seconds=1_000_000.0)
    code, out, err = run_main(["--config", world.ablation_cfg_path, "--estimate", "--device", "cpu"], capsys)
    assert code == 2 and not out.strip(), err[-2000:]
    payload = stderr_json(err)
    assert payload["error"] == payload["reason"] == "budget_exceeded" and payload["exit_code"] == 2
    assert payload["projected_hours"] > 72 and payload["hard_stop_hours"] == 72
    assert len(spy.specs) == 2  # the device probe and the one real estimate unit; no further unit
    run_dir = new_run_dir(world)
    assert read_json(run_dir / "estimate.json")["result"] == "budget_exceeded"
    manifest = read_json(run_dir / "run_manifest.json")
    assert manifest["status"] == "budget_exceeded" and manifest["overrides"]["v0_source"] == "import"
    assert len(list((run_dir / "variants").rglob("report.json"))) == 1


def reference_report_paths(world):
    return sorted((world.cv_run_dir / "cv").glob("fold_*_rep_*/report.json"))


def test_ablation_v0_import_override_copies_units(world, capsys, monkeypatch, distinct_run_ids):
    code, out, err = over_budget_estimate(world, capsys, monkeypatch, unit_seconds=3000.0)
    assert code == 0, err[-3000:]
    run_dir = new_run_dir(world)
    spy = spy_units(monkeypatch)
    resume = ["--config", world.ablation_cfg_path, "--stage", "cv", "--resume", run_dir.name, "--variants", "V0"]

    # a reference unit whose training block differs from this run's V0: exit 3, nothing is copied, nothing trains
    victim = reference_report_paths(world)[0]
    original = victim.read_text()
    report = json.loads(original)
    report["training_config"]["epochs"] = 99
    victim.write_text(json.dumps(report))
    code, out, err = run_main(resume, capsys)
    assert code == 3 and not out.strip() and stderr_json(err)["error"] == "reference_run_mismatch", err[-2000:]
    assert not spy.specs and not list((run_dir / "variants" / "V0" / "cv").glob("fold_*"))

    # a reference trained on another device is imported and the difference is recorded in deviations[]
    report = json.loads(original)
    report["device"]["device"] = "cuda:0"
    victim.write_text(json.dumps(report))
    code, out, err = run_main(resume, capsys)
    assert code == 0, err[-3000:]
    assert not spy.specs
    manifest = read_json(run_dir / "run_manifest.json")
    kinds = {d["kind"]: d for d in manifest["deviations"]}
    assert kinds["v0_source_import"]["reference_run"] == world.cv_run_dir.name and kinds["v0_source_import"]["n_units"] == 6
    assert kinds["v0_import_device_difference"]["reference_devices"] == ["cpu", "cuda"]
    assert kinds["v0_import_device_difference"]["ablation_device"] == "cpu"

    # the Phase 7 V0 units were copied byte-for-byte under their reference model ids
    for ref_report in reference_report_paths(world):
        unit = ref_report.parent
        copied = run_dir / "variants" / "V0" / "cv" / unit.name
        assert (copied / "report.json").read_bytes() == ref_report.read_bytes()
        assert (copied / "oof.jsonl").read_bytes() == (unit / "oof.jsonl").read_bytes()
        _, fold, _, repeat = unit.name.split("_")  # fold_{k}_rep_{r}
        ref_id = f"synthetic_v0_abmil__r{repeat}f{fold}"
        assert [p.name for p in (unit / "checkpoint").iterdir()] == [ref_id]
        assert [p.name for p in (copied / "checkpoint").iterdir()] == [ref_id]
    v0 = read_json(run_dir / "variants" / "V0" / "run_manifest.json")
    assert v0["status"] == "completed" and v0["units"]["total"] == 6 and len(v0["units"]["completed"]) == 6
    assert {u["source"] for u in v0["units"]["completed"]} == {"imported"} and not v0["units"]["resumed"]

    # the imported V0 is a valid Phase 7 CV run for the analysis, and a second resume skips (never recopies) it
    assert analyze_cv.main(["--run", str(run_dir / "variants" / "V0"), "--n-boot", "100", "--probe-permutations", "10"]) == 0
    capsys.readouterr()  # drop the analysis summary from the captured stdout
    code, out, err = run_main(resume, capsys)
    assert code == 0, err[-3000:]
    assert not spy.specs and json.loads(out)["variants"]["V0"]["n_imported"] == 6


# ============================================ identical folds, test isolation, resume and gpu_busy (Task 3)
TCGA_BARCODE = re.compile(rb"TCGA-[A-Z0-9]{2}-[A-Z0-9]{4}")
GDC_UUID = re.compile(rb"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def test_ablation_all_variants_identical_folds_and_seeds(cv_run):
    run = cv_run
    assert run.code == 0, run.err[-3000:]
    split = load_cv_split(run.world.out, run.world.dataset)
    protocol_lr = yaml.safe_load(run.world.protocol_path.read_text())["shared_hparams"]["learning_rate"]
    test_set_sha = json.loads(run.world.out.read_text())["test"]["slide_ids_sha256"]
    assert len(split.folds) == 6
    for fold in split.folds:
        r, k = fold.repeat, fold.fold
        reports, contracts = {}, {}
        for variant in VARIANT_IDS:
            unit = run.run_dir / "variants" / variant / "cv" / f"fold_{k}_rep_{r}"
            reports[variant] = read_json(unit / "report.json")
            contracts[variant] = read_json(unit / "checkpoint" / f"tcga_nsclc_ablation_{variant.lower()}__r{r}f{k}" / "checkpoint.json")
        assert {rep["unit"]["seed"] for rep in reports.values()} == {1337 + 100 * r + k} == {fold.unit_seed}
        assert {rep["unit"]["lr"] for rep in reports.values()} == {protocol_lr}
        assert {rep["unit"]["variant"] for rep in reports.values()} == set(VARIANT_IDS)
        cv_blocks = {v: c["training"]["cv"] for v, c in contracts.items()}
        assert {b["cv_split_sha256"] for b in cv_blocks.values()} == {sha(run.world.out)}
        assert {b["test_set_sha256"] for b in cv_blocks.values()} == {test_set_sha}
        assert {b["unit_seed"] for b in cv_blocks.values()} == {fold.unit_seed}
        assert {(b["repeat"], b["fold"]) for b in cv_blocks.values()} == {(r, k)}
        # the same recipe in every unit (D-30): the effective training config differs by nothing but the seed it records
        assert len({json.dumps(rep["training_config"], sort_keys=True) for rep in reports.values()}) == 1
        # the held-out OOF slides of one (r, k) are the same for every variant: that is what pairs the units
        val = {v: sorted(row["slide_id"] for row in cv_common.read_jsonl(run.run_dir / "variants" / v / "cv" / f"fold_{k}_rep_{r}" / "oof.jsonl")) for v in VARIANT_IDS}
        assert all(ids == sorted(fold.val) for ids in val.values())

    # the specs the runner received: identical train / inner / val slide lists per (r, k), straight from the frozen split
    by_unit: dict[tuple[int, int], list] = {}
    for spec, ctx in run.spy.specs:
        by_unit.setdefault((spec.repeat, spec.fold), []).append((spec, ctx))
        assert ctx.test_policy == "locked" and ctx.test_ids  # a variant never trains through an unguarded context
    assert len(by_unit) == 6
    for (r, k), items in by_unit.items():
        fold = split.fold(r, k)
        assert [spec.variant for spec, _ in items] == VARIANT_IDS  # repeat -> fold -> variant
        for spec, ctx in items:
            assert (list(spec.train_ids), list(spec.inner_val_ids), list(spec.outer_val_ids)) == (
                list(fold.train), list(fold.inner_val), list(fold.val)
            )
            assert spec.seed == fold.unit_seed and spec.learning_rate == protocol_lr
            assert ctx.test_ids == frozenset(split.test) and ctx.cfg["cv_provenance"]["cv_split_sha256"] == sha(run.world.out)
    order = [(spec.repeat, spec.fold, VARIANT_IDS.index(spec.variant)) for spec, _ in run.spy.specs]
    assert order == sorted(order)


def run_files(root: Path):
    return [p for p in sorted(root.rglob("*")) if p.is_file() and "__pycache__" not in p.parts]


def test_ablation_never_touches_test_slides(cv_run):
    run = cv_run
    assert run.code == 0, run.err[-3000:]
    split = load_cv_split(run.world.out, run.world.dataset)
    by_id = run.world.dataset.by_slide_id()
    test_ids = sorted(split.test)
    test_keys = sorted({run.world.dataset.patient_key(by_id[s]) for s in test_ids})
    assert test_ids and test_keys
    needles = [t.encode() for t in (*test_ids, *test_keys)]
    files = run_files(run.run_dir)
    assert len(files) > 100
    for path in files:
        data = path.read_bytes()
        hits = [n for n in needles if n in data] + TCGA_BARCODE.findall(data) + GDC_UUID.findall(data)
        assert not hits, f"{path.relative_to(run.run_dir)} carries a test id, a TCGA barcode or a GDC UUID"

    # no unit was ever given a held-out slide, and the lock was only read (count 0 before and after, nothing created)
    for spec, _ in run.spy.specs:
        assert not set(test_ids) & {*spec.train_ids, *spec.inner_val_ids, *spec.outer_val_ids}
    top = read_json(run.run_dir / "run_manifest.json")
    assert top["test_lock"]["access_count_before"] == top["test_lock"]["access_count_after"] == 0
    assert top["test_access_count"] == 0 and top["test_access"]["status"] == "locked" and top["test_ids_absent"] is True
    assert TestLock.from_cv_split_dict(json.loads(run.world.out.read_text())).access_count() == 0
    assert not list(eval_locks_dir().rglob("*"))
    for variant in VARIANT_IDS:
        manifest = read_json(run.run_dir / "variants" / variant / "run_manifest.json")
        assert manifest["test_lock"]["access_count_after"] == 0 and manifest["test_ids_absent"] is True

    # the OOF rows identify patients by patient_key only, and only development slides appear
    dev = set(run.world.dev_ids)
    for variant in VARIANT_IDS:
        rows = cv_common.read_jsonl(run.run_dir / "variants" / variant / "cv" / "oof_predictions.jsonl")
        assert len(rows) == 2 * len(dev)  # every development slide once per repeat
        assert all("patient_key" in row and "patient_id" not in row for row in rows)
        assert {row["slide_id"] for row in rows} == dev


def test_ablation_run_end_scan_refuses_a_leaked_test_id(world, capsys):
    """T-09-69: a test slide id found in the run directory at the end of an invocation exits 4 and the run never loads as complete."""
    cfg = world.ablation_cfg_path
    code, out, err = run_main(["--config", cfg, "--stage", "cv", "--device", "cpu", "--variants", "V0"], capsys)
    assert code == 0, err[-3000:]
    run_dir = new_run_dir(world)
    leak = sorted(load_cv_split(world.out, world.dataset).test)[0]
    (run_dir / "notes.txt").write_text(f"left behind: {leak}\n")
    code, out, err = run_main(["--config", cfg, "--stage", "cv", "--device", "cpu", "--variants", "V0", "--resume", run_dir.name], capsys)
    assert code == 4 and stderr_json(err)["error"] == "test_ids_in_run_dir" and leak not in err
    assert read_json(run_dir / "run_manifest.json")["status"] == "refused_test_ids"
    assert read_json(run_dir / "run_manifest.json")["test_ids_absent"] is False


def test_ablation_lock_count_change_during_a_run_exits_4(world, capsys, monkeypatch):
    """D-03/D-42: a held-out lock count other than 0 after the run exits 4 and the manifests read refused_test_lock."""
    doc = json.loads(world.out.read_text())
    real = run_ablation.run_cv_unit

    def touching(spec, ctx, **kwargs):  # something else reads the held-out set while the run is going
        result = real(spec, ctx, **kwargs)
        if not list(eval_locks_dir().rglob("*.json")):
            planted_lock(world, doc)
        return result

    monkeypatch.setattr(run_ablation, "run_cv_unit", touching)
    code, out, err = run_main(["--config", world.ablation_cfg_path, "--stage", "cv", "--device", "cpu", "--variants", "V0"], capsys)
    assert code == 4 and stderr_json(err)["reason_code"] == "test_lock_changed", err[-2000:]
    run_dir = new_run_dir(world)
    top = read_json(run_dir / "run_manifest.json")
    assert top["status"] == "refused_test_lock" and top["test_lock"]["access_count_before"] == 0
    assert top["test_lock"]["access_count_after"] == 1
    assert read_json(run_dir / "variants" / "V0" / "run_manifest.json")["status"] == "refused_test_lock"


def test_ablation_resume_skips_completed_units(world, capsys, monkeypatch):
    cfg = world.ablation_cfg_path
    code, out, err = run_main(["--config", cfg, "--stage", "cv", "--device", "cpu", "--variants", "V3"], capsys)
    assert code == 0, err[-3000:]
    run_dir = new_run_dir(world)
    units = {p.parent.name: p.read_bytes() for p in (run_dir / "variants" / "V3" / "cv").glob("fold_*_rep_*/report.json")}
    assert len(units) == 6
    resume = ["--config", cfg, "--stage", "cv", "--device", "cpu", "--variants", "V3", "--resume", run_dir.name]

    # nothing missing: nothing trains
    spy = spy_units(monkeypatch)
    code, out, err = run_main(resume, capsys)
    assert code == 0 and not spy.specs and json.loads(out)["n_resumed_skipped"] == 6

    # one deleted V3 unit is retrained, the other five reports are byte-unchanged
    shutil.rmtree(run_dir / "variants" / "V3" / "cv" / "fold_1_rep_0")
    code, out, err = run_main(resume, capsys)
    assert code == 0, err[-3000:]
    assert [(s.variant, s.repeat, s.fold) for s, _ in spy.specs] == [("V3", 0, 1)]
    after = {p.parent.name: p.read_bytes() for p in (run_dir / "variants" / "V3" / "cv").glob("fold_*_rep_*/report.json")}
    assert set(after) == set(units)
    assert {n for n in units if after[n] == units[n]} == set(units) - {"fold_1_rep_0"}
    manifest = read_json(run_dir / "variants" / "V3" / "run_manifest.json")
    assert manifest["status"] == "completed" and len(manifest["units"]["completed"]) == 6 and len(manifest["units"]["resumed"]) == 5

    # T-09-71: a unit whose report was made by another variant config is never reused
    path = run_dir / "variants" / "V3" / "cv" / "fold_2_rep_1" / "report.json"
    tampered = json.loads(path.read_text())
    tampered["config_sha256"] = "0" * 64
    path.write_text(json.dumps(tampered))
    spy.specs.clear()
    code, out, err = run_main(resume, capsys)
    assert code == 0, err[-3000:]
    assert [(s.repeat, s.fold) for s, _ in spy.specs] == [(1, 2)]
    assert read_json(path)["config_sha256"] == sha(run_dir / "variants" / "V3" / "config.yaml")

    # a run directory is resumed only by the config and the protocol it was created from (exit 3)
    original = (run_dir / "config.yaml").read_bytes()
    (run_dir / "config.yaml").write_bytes(original + b"# edited\n")
    spy.specs.clear()
    code, out, err = run_main(resume, capsys)
    assert code == 3 and stderr_json(err)["error"] == "resume_mismatch" and not spy.specs
    (run_dir / "config.yaml").write_bytes(original)
    (run_dir / "eval_protocol.yaml").write_bytes((run_dir / "eval_protocol.yaml").read_bytes() + b"# edited\n")
    code, out, err = run_main(resume, capsys)
    assert code == 3 and stderr_json(err)["error"] == "resume_mismatch" and not spy.specs


def hold_gpu_lease(lock: Path) -> subprocess.Popen:
    """A helper PROCESS that holds the GPU lease (the Phase 5 test pattern); the caller kills it."""
    import os
    import sys
    import textwrap

    import wsi_ai

    code = textwrap.dedent(
        """
        import sys, time
        from pathlib import Path
        from wsi_ai.runtime.gpu_lease import GpuLease
        lease = GpuLease(Path(sys.argv[1]), holder_kind="job", holder_id="helper", purpose="helper-job")
        lease.acquire()
        print("ready", flush=True)
        time.sleep(60)
        """
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(Path(wsi_ai.__file__).resolve().parents[1]), env.get("PYTHONPATH", "")]))
    child = subprocess.Popen([sys.executable, "-c", code, str(lock)], env=env, stdout=subprocess.PIPE, text=True)
    assert child.stdout.readline().strip() == "ready"
    return child


def test_ablation_gpu_busy_exit_5_no_cpu_fallback(world, capsys, monkeypatch):
    """XR-12: a busy GPU is exit 5 {gpu_busy}; the stage never trains on the CPU instead."""
    import torch
    from wsi_ai.runtime import gpu_session as gpu_session_module
    from wsi_ai.runtime.gpu_lease import GpuBusyError
    from wsi_ai.runtime.paths import gpu_lock_path

    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)  # the lease is required for cuda; no CUDA is ever touched
    monkeypatch.setattr(gpu_session_module, "release_cuda_memory", lambda: None)
    spy = spy_units(monkeypatch)
    argv = ["--config", world.ablation_cfg_path, "--stage", "cv", "--device", "cuda", "--gpu-lease", "on", "--lease-wait-s", "0.3"]

    holder = hold_gpu_lease(gpu_lock_path())
    try:
        code, out, err = run_main(argv, capsys)
    finally:
        holder.kill()
        holder.wait()
    assert code == 5 and not out.strip(), err[-2000:]
    payload = stderr_json(err)
    assert payload["error"] == "gpu_busy" and payload["reason"] == "lease_timeout" and payload["message"]
    # WR-04: a busy GPU on a FRESH run leaves no orphan run directory (each retry would add another)
    assert not ablation_run_dirs(world.tmp)
    assert not spy.specs and "Training" not in out and "Training" not in err  # nothing trained, on any device

    # a headroom failure is the same exit and the same clean state; with the lease free the stub raises before any CUDA call
    def no_headroom(min_free, device_index=0):
        raise GpuBusyError("not enough free VRAM", reason="insufficient_vram", free_bytes=0, required_bytes=min_free)

    monkeypatch.setattr(gpu_session_module, "check_cuda_headroom", no_headroom)
    code, out, err = run_main(argv, capsys)
    assert code == 5 and stderr_json(err)["error"] == "gpu_busy" and stderr_json(err)["reason"] == "insufficient_vram"
    assert not spy.specs and not ablation_run_dirs(world.tmp)

    # a RESUMED directory is kept as evidence when its session cannot be opened; the missing unit is not trained
    code, out, err = run_main(["--config", world.ablation_cfg_path, "--stage", "cv", "--device", "cpu", "--variants", "V3"], capsys)
    assert code == 0, err[-2000:]
    kept = new_run_dir(world)
    shutil.rmtree(kept / "variants" / "V3" / "cv" / "fold_1_rep_0")
    spy.specs.clear()
    code, out, err = run_main([*argv, "--variants", "V3", "--resume", kept.name], capsys)
    assert code == 5 and stderr_json(err)["reason"] == "insufficient_vram", err[-2000:]
    assert kept.is_dir() and (kept / "run_manifest.json").is_file() and not spy.specs
    assert not (kept / "variants" / "V3" / "cv" / "fold_1_rep_0").exists()

    # a lease disabled by the config can never carry cuda (exit 2, not a CPU fallback)
    code, out, err = run_main(["--config", world.ablation_cfg_path, "--stage", "cv", "--device", "cuda", "--resume", kept.name], capsys)
    assert code == 2 and stderr_json(err)["error"] == "config_invalid" and not spy.specs


def test_ablation_resume_without_work_opens_no_gpu_session(world, capsys, monkeypatch):
    """WR-04: a resume in which every unit is complete never waits for the GPU lease, unloads Ollama or inits CUDA."""
    cfg = world.ablation_cfg_path
    code, out, err = run_main(["--config", cfg, "--stage", "cv", "--device", "cpu", "--variants", "V3"], capsys)
    assert code == 0, err[-3000:]
    run_dir = new_run_dir(world)
    resume = ["--config", cfg, "--stage", "cv", "--device", "cpu", "--variants", "V3", "--resume", run_dir.name]

    opened = []
    real_open = run_ablation._open_session

    def counting_open(*args, **kwargs):
        opened.append(args[2])
        return real_open(*args, **kwargs)

    monkeypatch.setattr(run_ablation, "_open_session", counting_open)
    code, out, err = run_main(resume, capsys)
    assert code == 0, err[-2000:]
    assert json.loads(out)["n_resumed_skipped"] == 6 and not opened  # nothing to train: no session at all
    assert read_json(run_dir / "run_manifest.json")["gpu_lease"]["mode"] == "not_required"

    shutil.rmtree(run_dir / "variants" / "V3" / "cv" / "fold_1_rep_0")  # one unit to retrain: now the session opens, once
    code, out, err = run_main(resume, capsys)
    assert code == 0, err[-2000:]
    assert opened == ["ablation_cv"] and json.loads(out)["n_resumed_skipped"] == 5


def test_ablation_refuses_unpaired_variants_and_unpinned_features(world, capsys, monkeypatch):
    """T-09-73: variants on different folds, or resolving another extraction than the pin, are refused before any lease."""
    real_specs, real_bags = cv_common.unit_specs, run_ablation.resolve_bags
    spy = spy_units(monkeypatch)

    def skewed(split, **kwargs):
        specs = real_specs(split, **kwargs)
        if kwargs["variant"] == "V3":  # one variant sees its inner-validation slides in another order
            specs = [dataclasses.replace(s, inner_val_ids=tuple(reversed(s.inner_val_ids))) for s in specs]
        return specs

    monkeypatch.setattr(cv_common, "unit_specs", skewed)
    code, out, err = run_main(["--config", world.ablation_cfg_path, "--stage", "cv", "--device", "cpu"], capsys)
    assert code == 3 and not out.strip() and stderr_json(err)["error"] == "split_config_mismatch", err[-2000:]
    assert not ablation_run_dirs(world.tmp) and not spy.specs  # refused before a run directory exists
    monkeypatch.setattr(cv_common, "unit_specs", real_specs)

    def other_extraction(*args, **kwargs):
        bags, missing, notes = real_bags(*args, **kwargs)
        return [dataclasses.replace(bags[0], extraction_id="ext_" + "e" * 16), *bags[1:]], missing, notes

    monkeypatch.setattr(run_ablation, "resolve_bags", other_extraction)
    code, out, err = run_main(["--config", world.ablation_cfg_path, "--stage", "cv", "--device", "cpu"], capsys)
    payload = stderr_json(err)
    assert code == 6 and payload["error"] == payload["reason"] == "misaligned_features", err[-2000:]
    assert not ablation_run_dirs(world.tmp) and not spy.specs and world.dev_ids[0] not in err


# ====================================================================== --stage analyze and stats_compare (09-20)
import stats_compare  # noqa: E402  (experiments/ is on sys.path for this suite)


@pytest.fixture(scope="module")
def analyzed_run(cv_stage_run):
    """A copy of the shared cv run, analysed ONCE by ``--stage analyze`` (the shared run itself stays untouched)."""
    tmp = cv_stage_run.tmp
    run_dir = tmp / "analysed_run"
    shutil.copytree(cv_stage_run.run_dir, run_dir)
    with pytest.MonkeyPatch.context() as mp:
        point_env(mp, tmp)
        code, out, err = run_quiet([
            "--config", cv_stage_run.world.ablation_cfg_path, "--stage", "analyze", "--resume", run_dir.name,
            "--device", "cpu", "--n-boot", "100", "--probe-permutations", "10",
        ])
    return SimpleNamespace(world=cv_stage_run.world, tmp=tmp, code=code, out=out, err=err, run_dir=run_dir)


@pytest.fixture
def an_run(analyzed_run, monkeypatch):
    point_env(monkeypatch, analyzed_run.tmp)
    return analyzed_run


def test_ablation_analyze_stage_writes_stats_and_report(an_run):
    """Tracer: --stage analyze analyses every variant, writes the three stats files and a REPORT.md generated from them."""
    run = an_run
    assert run.code == 0, run.err[-3000:]
    summary = json.loads(run.out)
    assert summary["stage"] == "analyze" and summary["test_ids_absent"] is True
    assert summary["stats_compare"]["complete"] is True
    stats_dir = run.run_dir / "stats"
    for name in ("comparisons.json", "table5.json", "v0_reproducibility.json"):
        assert (stats_dir / name).is_file(), name
    comparisons = read_json(stats_dir / "comparisons.json")
    assert comparisons["schema"] == "ablation-comparisons/1.0" and comparisons["complete"] is True
    assert [c["id"] for c in comparisons["comparisons"]] == ["H1", "H2", "H3", "X1", "X2"]
    assert (run.run_dir / "REPORT.md").is_file()
    assert read_json(run.run_dir / "run_manifest.json")["test_ids_absent"] is True


def stats_copy(an_run, name: str) -> Path:
    """A private copy of the analysed run (a direct child of the runs dir) that a test may edit freely."""
    target = an_run.tmp / name
    shutil.copytree(an_run.run_dir, target)
    return target


def run_stats(run_dir: Path, *flags: str) -> tuple[int, str, str]:
    """``stats_compare.main`` in process with captured stdout / stderr."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = stats_compare.main(["--run-dir", str(run_dir), *flags])
    return code, out.getvalue(), err.getvalue()


def comparison(doc: dict, cid: str) -> dict:
    (entry,) = [c for c in doc["comparisons"] if c["id"] == cid]
    return entry


def unit_auroc_values(run_dir: Path, variant: str) -> list[float]:
    """The unit AUROCs of a variant as the Phase 7 analysis recorded them (sorted (repeat, fold) order)."""
    return read_json(run_dir / "variants" / variant / "cv" / "summary.json")["metrics"]["roc_auc"]["unit_values"]


def holm_by_hand(raw: list[float]) -> list[float]:
    """Textbook Holm step-down: sort ascending, multiply by (m - rank), enforce monotonicity, cap at 1."""
    order = sorted(range(len(raw)), key=lambda i: raw[i])
    adjusted, running = [0.0] * len(raw), 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (len(raw) - rank) * raw[i]))
        adjusted[i] = running
    return adjusted


D32_TOP_LEVEL = {
    "run_id", "protocol_sha256", "cv_split_sha256", "honesty_level", "estimate_label", "test_access_count", "alpha", "J",
    "n_ratio", "h2_comparator", "complete", "comparisons", "detectable_delta_note",
}
D32_COMPARISON = {
    "id", "family", "a", "b", "metric", "J", "mean_delta", "sd_delta", "ci95", "t", "df", "p_raw", "p_holm", "d_z", "wins",
    "ties", "losses", "conclusion_code", "wording", "co_reported", "paper_style",
}


def test_stats_compare_required_fields_and_holm(an_run):
    """Every D-32 field is present, Holm only raises p, the statistics follow the corrected formulas and the labels hold."""
    from scipy import stats as scipy_stats

    doc = read_json(an_run.run_dir / "stats" / "comparisons.json")
    assert D32_TOP_LEVEL <= set(doc) and doc["schema"] == "ablation-comparisons/1.0"
    assert doc["run_id"] == an_run.run_dir.name and doc["complete"] is True and doc["test_access_count"] == 0
    assert doc["protocol_sha256"] == sha(an_run.run_dir / "eval_protocol.yaml")
    assert doc["cv_split_sha256"] == sha(an_run.world.out) and doc["alpha"] == 0.05 and doc["J"] == 6
    # a synthetic run is never labelled a model-selection estimate: its label is the D-01 banner (Phase 7 convention)
    assert doc["estimate_label"] == "SYNTHETIC FIXTURE — pipeline check only, not performance"
    assert "model-selection estimate" not in doc["estimate_label"]
    assert set(doc["h2_comparator"]) == {"variant", "rule"} and doc["h2_comparator"]["variant"] in ("V1", "V2")
    assert "observed" in doc["detectable_delta_note"]  # the observed H1 corrected-CI half-width

    entries = doc["comparisons"]
    assert [c["id"] for c in entries] == ["H1", "H2", "H3", "X1", "X2"]
    for c in entries:
        assert D32_COMPARISON <= set(c), c["id"]
        assert set(c["co_reported"]) == {"balanced_accuracy", "accuracy", "brier"}
        ps = c["paper_style"]
        assert ps["repeat"] == 0 and ps["label"] == stats_compare.stats.PAPER_STYLE_LABEL
        assert {"welch_t", "welch_p", "holm_p", "cohen_d"} <= set(ps)
    assert [(c["a"], c["b"]) for c in entries[:3]] == [("V4", "V3"), ("V3", doc["h2_comparator"]["variant"]), ("V4", "V0")]
    assert [(c["a"], c["b"]) for c in entries[3:]] == [("V1", "V2"), ("V5", "V4")]

    confirmatory = entries[:3]
    assert all(c["family"] == "confirmatory" for c in confirmatory)
    for c in confirmatory:
        assert c["p_raw"] is not None and c["p_holm"] >= c["p_raw"]
    assert [c["p_holm"] for c in confirmatory] == pytest.approx(holm_by_hand([c["p_raw"] for c in confirmatory]))
    assert [c["paper_style"]["holm_p"] for c in confirmatory] == pytest.approx(
        holm_by_hand([c["paper_style"]["welch_p"] for c in confirmatory])
    )
    for c in entries[3:]:  # descriptive: never worded better or worse, outside the Holm family
        assert c["family"] == "descriptive" and c["conclusion_code"] == "descriptive" and c["p_holm"] is None
        assert c["wording"].startswith("Descriptive only")

    # the statistics follow t = mean / sqrt((1/J + n_te/n_tr) s^2), df = J - 1 on the Phase 7 unit values
    h1 = comparison(doc, "H1")
    diffs = np.array(unit_auroc_values(an_run.run_dir, "V4")) - np.array(unit_auroc_values(an_run.run_dir, "V3"))
    se = np.sqrt((1 / len(diffs) + doc["n_ratio"]) * diffs.var(ddof=1))
    assert h1["mean_delta"] == pytest.approx(diffs.mean()) and h1["t"] == pytest.approx(diffs.mean() / se)
    assert h1["df"] == len(diffs) - 1 and h1["p_raw"] == pytest.approx(2 * scipy_stats.t.sf(abs(h1["t"]), h1["df"]))
    half = scipy_stats.t.ppf(0.975, len(diffs) - 1) * se
    assert h1["ci95"] == pytest.approx([diffs.mean() - half, diffs.mean() + half])
    assert h1["sd_delta"] == pytest.approx(diffs.std(ddof=1)) and h1["d_z"] == pytest.approx(diffs.mean() / diffs.std(ddof=1))
    assert (h1["wins"], h1["ties"], h1["losses"]) == (int((diffs > 0).sum()), int((diffs == 0).sum()), int((diffs < 0).sum()))
    assert h1["J"] == 6 and "(R-24)" in comparison(doc, "H3")["wording"]

    # 09-17 consumes this file: register_model builds the card's ablation block from it without a problem
    import register_model

    block, problems = register_model._ablation_block(SimpleNamespace(training={}), doc, doc["run_id"], trained_real=True)
    assert problems == [] and [h["id"] for h in block["hypotheses"]] == ["H1", "H2", "H3"]
    assert block["estimate_label"] == doc["estimate_label"] and block["detectable_delta_note"] == doc["detectable_delta_note"]

    # a TRAINED-ON-REAL manifest (fixture variant) carries the D-01 label
    trained = stats_copy(an_run, "trained_manifest_copy")
    manifest_path = trained / "run_manifest.json"
    manifest = read_json(manifest_path)
    manifest["honesty_level"] = "TRAINED-ON-REAL"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    code, _, err = run_stats(trained)
    assert code == 0, err
    label = read_json(trained / "stats" / "comparisons.json")["estimate_label"]
    assert label == stats_compare.cv_analysis.MODEL_SELECTION_LABEL and "model-selection estimate" in label


def test_holm_family_stays_three_when_one_p_is_undefined():
    """WR-01: an undefined confirmatory p must not shrink the pre-registered family of 3 (anti-conservative otherwise)."""
    from wsi_ai.evaluation import stats as wsi_stats
    from wsi_ai.evaluation import wording

    # the raw helper drops None from m (the defect this guards against) ...
    shrunk = wsi_stats.holm_adjust({"H1": 0.02, "H2": None, "H3": 0.04})
    assert shrunk["H1"] == pytest.approx(0.04) and shrunk["H3"] == pytest.approx(0.04)
    # ... the stats_compare wrapper keeps m = 3 and leaves the undefined entry undefined
    fixed = stats_compare._holm_fixed_family({"H1": 0.02, "H2": None, "H3": 0.04})
    assert fixed["H2"] is None
    assert fixed["H1"] == pytest.approx(0.06) and fixed["H3"] == pytest.approx(0.08)
    assert fixed == {
        k: (None if k == "H2" else v)
        for k, v in stats_compare._holm_fixed_family({"H1": 0.02, "H2": 1.0, "H3": 0.04}).items()
    }
    # no undefined entry: identical to the plain Holm adjustment
    plain = {"H1": 0.01, "H2": 0.2, "H3": 0.03}
    assert stats_compare._holm_fixed_family(plain) == pytest.approx(wsi_stats.holm_adjust(plain))
    assert stats_compare._holm_fixed_family({"H1": None, "H2": None, "H3": None}) == {"H1": None, "H2": None, "H3": None}

    # the wording gate: H1 raw p = 0.02 with an undefined H2 and H3 = 0.04 stays "no detectable difference"
    text = wording.comparison_wording(
        a="V4", b="V3", metric="ROC-AUC", delta=0.05, ci95=[-0.02, 0.12], p_adj=fixed["H1"], alpha=0.05, family="confirmatory",
    )
    assert text["code"] == wording.CODE_NO_DETECTABLE_DIFFERENCE


def test_stats_compare_tie_tolerance_from_protocol(an_run):
    """Ties use the protocol's tie tolerance (0.0 in v3); a zero-variance difference is undefined with its reason."""
    protocol = yaml.safe_load((an_run.run_dir / "eval_protocol.yaml").read_text(encoding="utf-8"))
    assert protocol["stats"]["tie_tolerance"] == 0.0
    plan = stats_compare._protocol_plan(protocol)
    assert plan["tie_tolerance"] == 0.0
    plan_wide = stats_compare._protocol_plan({**protocol, "stats": {"tie_tolerance": 0.01}})
    assert plan_wide["tie_tolerance"] == 0.01  # read from the protocol, never a constant of this module
    units = {
        "a": {(0, 0): {"roc_auc": 0.800}, (0, 1): {"roc_auc": 0.700}, (1, 0): {"roc_auc": 0.900}},
        "b": {(0, 0): {"roc_auc": 0.805}, (0, 1): {"roc_auc": 0.700}, (1, 0): {"roc_auc": 0.700}},
    }
    for variant in units:
        for unit in units[variant].values():
            unit.update({"balanced_accuracy": 0.5, "accuracy": 0.5, "brier": 0.25})
    strict = stats_compare._compare("H1", "confirmatory", "a", "b", units, 0.25, 0.0)
    wide = stats_compare._compare("H1", "confirmatory", "a", "b", units, 0.25, 0.01)
    assert (strict["wins"], strict["ties"], strict["losses"]) == (1, 1, 1)
    assert (wide["wins"], wide["ties"], wide["losses"]) == (1, 2, 0)

    # two variants with identical unit AUROCs on the real run: every unit ties, t and p are null with a reason
    run_dir = stats_copy(an_run, "tie_copy")
    shutil.rmtree(run_dir / "variants" / "V4" / "cv")
    shutil.copytree(run_dir / "variants" / "V3" / "cv", run_dir / "variants" / "V4" / "cv")
    code, _, err = run_stats(run_dir)
    assert code == 0, err
    h1 = comparison(read_json(run_dir / "stats" / "comparisons.json"), "H1")
    assert (h1["wins"], h1["ties"], h1["losses"]) == (0, 6, 0) and h1["mean_delta"] == 0.0
    assert h1["sd_delta"] == 0.0 and h1["t"] is None and h1["p_raw"] is None and h1["p_holm"] is None
    assert "zero variance" in h1["reason"] and h1["conclusion_code"] == "undefined" and h1["wording"].startswith("Undefined")
    assert h1["d_z"] is None


def test_h2_tie_uses_v1_labelled_fallback(an_run):
    """H2 compares V3 with the higher-mean of V1/V2; an exact tie uses V1 and says so (edge probe FUS-04 adjacency)."""
    doc = read_json(an_run.run_dir / "stats" / "comparisons.json")
    m1, m2 = (float(np.mean(unit_auroc_values(an_run.run_dir, v))) for v in ("V1", "V2"))
    assert m1 != m2
    expected = "V1" if m1 > m2 else "V2"
    assert doc["h2_comparator"]["variant"] == expected and comparison(doc, "H2")["b"] == expected
    assert "tie" not in doc["h2_comparator"]["rule"] and "higher mean" in doc["h2_comparator"]["rule"]

    tied = stats_copy(an_run, "h2_tie_copy")
    shutil.rmtree(tied / "variants" / "V2" / "cv")
    shutil.copytree(tied / "variants" / "V1" / "cv", tied / "variants" / "V2" / "cv")
    code, _, err = run_stats(tied)
    assert code == 0, err
    tdoc = read_json(tied / "stats" / "comparisons.json")
    assert tdoc["h2_comparator"]["variant"] == "V1" and "tie" in tdoc["h2_comparator"]["rule"]
    assert comparison(tdoc, "H2")["b"] == "V1"
    # the descriptive X1 (V1 vs V2) of the tied run is an exact zero difference
    assert comparison(tdoc, "X1")["mean_delta"] == 0.0


def test_stats_compare_partial_exit_2_or_allow_partial(an_run):
    """A missing unit exits 2 and writes nothing; --allow-partial writes complete false and a PARTIAL banner."""
    run_dir = stats_copy(an_run, "partial_copy")
    oof = run_dir / "variants" / "V3" / "cv" / "oof_predictions.jsonl"
    rows = [json.loads(line) for line in oof.read_text(encoding="utf-8").splitlines() if line.strip()]
    kept = [r for r in rows if (r["repeat"], r["fold"]) != (1, 2)]
    assert len(kept) < len(rows)
    oof.write_text("".join(json.dumps(r) + "\n" for r in kept), encoding="utf-8")
    before = {name: (run_dir / name).read_bytes() for name in ("stats/comparisons.json", "stats/table5.json", "REPORT.md")}

    code, out, err = run_stats(run_dir, "--render-report")
    assert code == 2 and not out.strip()
    payload = stderr_json(err)
    assert payload["error"] == "incomplete_run" and any(p.startswith("V3: 5 of 6 units") for p in payload["problems"])
    assert {name: (run_dir / name).read_bytes() for name in before} == before

    code, out, err = run_stats(run_dir, "--render-report", "--allow-partial")
    assert code == 0, err
    assert json.loads(out)["complete"] is False
    doc = read_json(run_dir / "stats" / "comparisons.json")
    assert doc["complete"] is False and doc["problems"]
    assert comparison(doc, "H1")["J"] == 5 and comparison(doc, "H3")["J"] == 6  # pairs only on shared (repeat, fold) keys
    table5 = read_json(run_dir / "stats" / "table5.json")
    assert table5["complete"] is False and table5["banner"].startswith("PARTIAL")
    assert (run_dir / "REPORT.md").read_text(encoding="utf-8").splitlines()[0].startswith("PARTIAL")


def test_stats_compare_auroc_crosscheck_mismatch_exit_3(an_run):
    """An edited unit report.json no longer matches the AUROC recomputed from the OOF rows (T-09-75)."""
    run_dir = stats_copy(an_run, "tamper_copy")
    report_path = run_dir / "variants" / "V4" / "cv" / "fold_1_rep_0" / "report.json"
    report = read_json(report_path)
    report["metrics"]["outer_val"]["per_class"][1]["auroc"] += 0.01
    report_path.write_text(json.dumps(report), encoding="utf-8")
    before = (run_dir / "stats" / "comparisons.json").read_bytes()

    code, out, err = run_stats(run_dir, "--render-report")
    assert code == 3 and not out.strip()
    payload = stderr_json(err)
    assert payload["error"] == "auroc_crosscheck_mismatch" and "V4" in payload["message"]
    assert (run_dir / "stats" / "comparisons.json").read_bytes() == before

    # a change below the 1e-9 tolerance is float noise, not tampering
    report["metrics"]["outer_val"]["per_class"][1]["auroc"] -= 0.01 - 1e-12
    report_path.write_text(json.dumps(report), encoding="utf-8")
    code, _, err = run_stats(run_dir)
    assert code == 0, err


def test_stats_compare_pairs_on_repeat_fold_keys(an_run):
    """Units are paired on their (repeat, fold) key, never on the row order of the OOF files."""
    import random

    reference = stats_copy(an_run, "order_reference_copy")
    shuffled = stats_copy(an_run, "order_shuffled_copy")
    for variant in ("V0", "V3", "V4"):
        oof = shuffled / "variants" / variant / "cv" / "oof_predictions.jsonl"
        lines = [line for line in oof.read_text(encoding="utf-8").splitlines() if line.strip()]
        random.Random(7).shuffle(lines)
        assert lines != oof.read_text(encoding="utf-8").splitlines()
        oof.write_text("\n".join(lines) + "\n", encoding="utf-8")
    for run_dir in (reference, shuffled):
        code, _, err = run_stats(run_dir)
        assert code == 0, err

    def body(run_dir: Path, name: str) -> dict:
        doc = read_json(run_dir / "stats" / name)
        doc.pop("run_id")
        return doc

    for name in ("comparisons.json", "table5.json"):
        assert body(shuffled, name) == body(reference, name), name


# ============================================================================= REPORT.md and the probes (09-20, Task 3)
def report_text(run_dir: Path) -> str:
    return (run_dir / "REPORT.md").read_text(encoding="utf-8")


def test_report_synthetic_banner_and_no_paper_comparison(an_run):
    """T-09-76: a synthetic run starts with the D-01 banner, has no paper table and no model-selection wording."""
    text = report_text(an_run.run_dir)
    assert text.splitlines()[0] == "SYNTHETIC FIXTURE — pipeline check only, not performance"
    assert text.splitlines()[0] == stats_compare.cv_analysis.SYNTHETIC_BANNER == stats_compare.SYNTHETIC_BANNER
    lowered = text.lower()
    assert "model-selection estimate" not in lowered
    assert "not comparable" not in lowered and "96.85" not in text and "paper reference" not in lowered
    assert "test accessed 0 times" in text
    # the JSON agrees: the label of a synthetic run is the banner, never the model-selection wording
    doc = read_json(an_run.run_dir / "stats" / "comparisons.json")
    assert doc["estimate_label"] == text.splitlines()[0] and "model-selection" not in doc["estimate_label"]
    # the labelled paper-style column is still outside the family and never called the primary test
    assert "anti-conservative" in text and "not the primary test" in text


def site_effect_fixture() -> dict:
    """A ``site-effect/1.0`` document in the layout ``run_ablation.write_site_effect`` writes (09-21)."""

    def scheme(mean: float, sd: float, repeats: tuple[float, ...]) -> dict:
        return {
            "n_units": 3 * len(repeats), "n_units_defined": 3 * len(repeats), "n_repeats": len(repeats),
            "unit_auroc_mean": mean, "unit_auroc_sd": sd,
            "pooled_oof": {
                f"rep_{r}": {
                    "auroc": v, "ci95": [v - 0.05, v + 0.05], "n_clusters": 36, "n_samples": 36, "undefined_resamples": 0,
                }
                for r, v in enumerate(repeats)
            },
            "bootstrap": {"cluster_key": "patient_key", "stratified_by_label": True, "method": "percentile", "n_boot": 100, "seed": 1337},
        }

    block = {
        "interpretation_code": "no_material_gap",
        "gap": {"unit_mean": 0.012, "pooled": {"rep_0": 0.015, "rep_1": 0.011}},
        "site_preserved": scheme(0.70, 0.05, (0.71, 0.70)),
        "patient_grouped": scheme(0.712, 0.04, (0.725, 0.711)),
    }
    return {
        "schema": "site-effect/1.0",
        "label": SENS_LABEL,
        "split_sha256s": {"site_preserved": "a" * 64, "patient_grouped": "b" * 64},
        "gap_definition": "patient_grouped minus site_preserved",
        "interpretation_rule": {"basis": "gap.unit_mean", "threshold": 0.02, "float_guard": 1e-12, "codes": []},
        "protocol_bootstrap_B": 10000,
        "overrides": {},
        "variants": {"V0": block, "V4": block},
    }


def test_report_trained_labels_and_sections(an_run):
    """A TRAINED-ON-REAL manifest gets the model-selection label and every D-34 section, from the JSON only."""
    run_dir = stats_copy(an_run, "trained_report_copy")
    manifest_path = run_dir / "run_manifest.json"
    manifest = read_json(manifest_path)
    manifest["honesty_level"] = "TRAINED-ON-REAL"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    (run_dir / "sensitivity").mkdir()
    (run_dir / "sensitivity" / "site_effect.json").write_text(json.dumps(site_effect_fixture()), encoding="utf-8")
    code, _, err = run_stats(run_dir, "--render-report")
    assert code == 0, err
    text = report_text(run_dir)
    doc, table5 = read_json(run_dir / "stats" / "comparisons.json"), read_json(run_dir / "stats" / "table5.json")

    assert not text.startswith("SYNTHETIC") and "SYNTHETIC FIXTURE" not in text
    assert "model-selection estimate" in text
    assert "Table 5 (cross-validation)" in text and all(f"| {v} |" in text for v in VARIANT_IDS)
    for hid in ("H1", "H2", "H3"):  # H1-H3 with the wording stored in the JSON
        assert comparison(doc, hid)["wording"] in text
    assert "Paper-style column (comparability only)" in text and stats_compare.stats.PAPER_STYLE_LABEL in text
    assert "CT, 4 classes — not comparable" in text and "96.85" in text  # the paper reference, labelled
    assert "V0 reproducibility check" in text and "flag, not a gate" in text
    assert "## Calibration" in text and "cross-fitted" in text
    assert "## Site-effect sensitivity" in text and site_effect_fixture()["label"] in text and "No p-value is reported" in text
    assert "## Detectable difference" in text and doc["detectable_delta_note"] in text and "half-width" in text
    licence_line = next(line for line in text.splitlines() if line.startswith("Variants whose encoders carry CC-BY-NC"))
    assert licence_line.endswith("V1, V3, V4, V5.")
    for ident in ("P1", "P2", "P3", "P4", "P5", "P6"):
        assert f"- {ident}: " in text
    assert text.count("- R-24: ") == 4
    limits = text.split("## Limitations")[1]
    assert "noisy best-epoch rule" in limits and "WR-11" in limits and "not a clinical screening population" in limits
    assert "Held-out test accessed 0 times." in text and "test accessed 0 times" in text
    assert "Shortcut review required" not in text  # no variant mean AUROC above 0.95

    # the shortcut section appears exactly when a variant's mean CV AUROC is above the protocol trigger
    hot = copy.deepcopy(table5)
    hot["rows"][4]["roc_auc"]["mean"] = 0.97
    extras = stats_compare._load_extras(
        run_dir, VARIANT_IDS, read_json(run_dir / "run_manifest.json"),
        stats_compare._protocol_plan(yaml.safe_load((run_dir / "eval_protocol.yaml").read_text(encoding="utf-8"))),
    )
    hot_text = stats_compare.render_report(doc, hot, extras)
    assert "## Shortcut review required" in hot_text and "V4 is above 0.95" in hot_text.replace("The mean CV ROC-AUC of ", "")
    assert "## Shortcut review required" not in stats_compare.render_report(doc, table5, extras)

    # the report is generated from the JSON documents alone: it is a pure function of them
    assert stats_compare.render_report(doc, table5, extras) == text


def test_report_text_has_no_banned_phrases(an_run):
    """No generated report text contains a phrase of wording.BANNED_PHRASES (T-09-74)."""
    from wsi_ai.evaluation.wording import BANNED_PHRASES

    texts = [report_text(an_run.run_dir), (an_run.run_dir / "stats" / "comparisons.json").read_text(encoding="utf-8")]
    trained = stats_copy(an_run, "banned_phrase_copy")
    manifest_path = trained / "run_manifest.json"
    manifest = read_json(manifest_path)
    manifest["honesty_level"] = "TRAINED-ON-REAL"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    assert run_stats(trained, "--render-report")[0] == 0
    texts.append(report_text(trained))
    for text in texts:
        lowered = text.lower()
        assert [p for p in BANNED_PHRASES if p in lowered] == []
    # better / worse never appear for a result that is not confirmatory, Holm-significant and CI-excluding-zero
    doc = read_json(an_run.run_dir / "stats" / "comparisons.json")
    for c in doc["comparisons"]:
        if c["conclusion_code"] in ("better", "worse"):
            assert c["family"] == "confirmatory" and c["p_holm"] < doc["alpha"] and (c["ci95"][0] > 0 or c["ci95"][1] < 0)


def test_ablation_analyze_stage_probes_only_v0_v4(an_run):
    """D-31: the site and scanner probes exist for the protocol's baseline and deployed variants only."""
    protocol = yaml.safe_load((an_run.run_dir / "eval_protocol.yaml").read_text(encoding="utf-8"))
    assert (protocol["baseline_variant"], protocol["deployed_variant"]) == ("V0", "V4")
    for variant in VARIANT_IDS:
        directory = an_run.run_dir / "variants" / variant
        probed = variant in ("V0", "V4")
        assert (directory / "bias" / "site_probe.json").is_file() is probed, variant
        assert (directory / "bias" / "scanner_probe.json").is_file() is probed, variant
        assert (directory / "bias" / "confounder_baselines.json").is_file() and (directory / "cv" / "summary.json").is_file()
        analysis = read_json(directory / "run_manifest.json")["analysis"]
        assert ("probes" not in analysis) is probed, variant  # only a skip is recorded
        assert analysis.get("probes", "ran") == ("ran" if probed else "skipped")
    summary = json.loads(an_run.out)
    assert {v: info["probes"] for v, info in summary["variants"].items()} == {
        v: ("ran" if v in ("V0", "V4") else "skipped") for v in VARIANT_IDS
    }
    top = read_json(an_run.run_dir / "run_manifest.json")
    assert top["analysis"]["stage"] == "analyze" and top["analysis"]["n_boot"] == 100 and top["test_ids_absent"] is True


def test_analyze_stage_refuses_missing_resume_and_incomplete_runs(world, capsys):
    """--stage analyze needs a completed cv run; without --resume (or with --variants) it exits 2 and creates nothing."""
    for extra in ([], ["--resume", "no_such_run"], ["--variants", "V4"]):
        code, out, err = run_main(["--config", world.ablation_cfg_path, "--stage", "analyze", *extra], capsys)
        assert code == 2 and not out.strip() and stderr_json(err)["error"] in ("config_invalid", "run_dir_outside_runs"), extra
    assert not [p for p in world.tmp.iterdir() if "_ablation_" in p.name]


# ============================================================== --stage sensitivity and site_effect.json (09-21)
SENS_LABEL = "descriptive sensitivity analysis; partitions differ; no paired test"
SENS_ARGS = ["--device", "cpu", "--n-boot", "100", "--probe-permutations", "10"]


def sens_copy(analyzed_run, name: str) -> Path:
    """A private copy of the analysed cv run (a direct child of the runs dir) a sensitivity test may train into."""
    target = analyzed_run.tmp / name
    shutil.copytree(analyzed_run.run_dir, target)
    return target


@pytest.fixture(scope="module")
def sensitivity_stage_run(analyzed_run):
    """ONE full ``--stage sensitivity`` run (V0 + V4 x 6 units, CPU) on a copy of the analysed run, shared read-only."""
    tmp = analyzed_run.tmp
    run_dir = sens_copy(analyzed_run, "sensitivity_run")
    with pytest.MonkeyPatch.context() as mp:
        point_env(mp, tmp)
        spy = UnitSpy(run_ablation.run_cv_unit)
        mp.setattr(run_ablation, "run_cv_unit", spy)
        code, out, err = run_quiet([
            "--config", analyzed_run.world.ablation_cfg_path, "--stage", "sensitivity", "--resume", run_dir.name, *SENS_ARGS,
        ])
    return SimpleNamespace(world=analyzed_run.world, tmp=tmp, code=code, out=out, err=err, run_dir=run_dir, spy=spy)


@pytest.fixture
def sens_run(sensitivity_stage_run, monkeypatch):
    point_env(monkeypatch, sensitivity_stage_run.tmp)
    return sensitivity_stage_run


def test_sensitivity_site_effect_written(sens_run):
    """Tracer: --stage sensitivity trains V0 and V4 on the patient-grouped split, analyses both and writes site_effect.json."""
    run = sens_run
    assert run.code == 0, run.err[-3000:]
    summary = json.loads(run.out)  # stdout is ONE json object
    assert summary["stage"] == "sensitivity" and summary["device"] == "cpu" and summary["honesty_level"] == "SYNTHETIC-TESTED"
    assert (summary["n_units"], summary["n_completed"], summary["n_failed"], summary["n_resumed_skipped"]) == (12, 12, 0, 0)
    assert summary["test_ids_absent"] is True and set(summary["variants"]) == {"V0", "V4"}
    assert len(run.spy.specs) == 12  # every unit went through the shared run_cv_unit, once

    primary_sha, patient_sha = sha(run.world.out), sha(run.world.patient_out)
    for variant in ("V0", "V4"):
        directory = run.run_dir / "sensitivity" / variant
        manifest = read_json(directory / "run_manifest.json")
        assert manifest["kind"] == "cv_v0" and manifest["status"] == "completed" and manifest["variant"] == variant
        assert manifest["units"]["total"] == 6 and len(manifest["units"]["completed"]) == 6 and not manifest["units"]["failed"]
        assert manifest["test_ids_absent"] is True and manifest["test_access_count"] == 0
        assert manifest["inputs"]["cv_split"]["sha256"] == patient_sha and manifest["ablation"]["scheme"] == "sensitivity"
        assert manifest["config"]["sha256"] == sha(directory / "config.yaml")
        config = yaml.safe_load((directory / "config.yaml").read_text(encoding="utf-8"))
        assert config["cv"] == {
            "split_file": config["cv"]["split_file"], "split_sha256": patient_sha, "role": "sensitivity",
            "primary_split_sha256": primary_sha,
        }
        assert config["model_id_prefix"] == f"tcga_nsclc_ablation_sens_{variant.lower()}" and "refit_model_id" not in config
        assert len(list((directory / "cv").glob("fold_*_rep_*/report.json"))) == 6
        # analysed through the Phase 7 path: the site baseline is reported (not refused) and V0/V4 carry the probes
        assert (directory / "cv" / "summary.json").is_file() and (directory / "bias" / "confounder_baselines.json").is_file()
        assert (directory / "bias" / "site_probe.json").is_file() and (directory / "bias" / "scanner_probe.json").is_file()
    assert not (run.run_dir / "sensitivity" / "V1").exists()

    doc = read_json(run.run_dir / "sensitivity" / "site_effect.json")
    assert doc["schema"] == "site-effect/1.0" and doc["label"] == SENS_LABEL
    assert doc["split_sha256s"] == {"site_preserved": primary_sha, "patient_grouped": patient_sha}
    assert set(doc["variants"]) == {"V0", "V4"} and doc["overrides"] == {}
    for variant, block in doc["variants"].items():
        site = read_json(run.run_dir / "variants" / variant / "cv" / "summary.json")
        patient = read_json(run.run_dir / "sensitivity" / variant / "cv" / "summary.json")
        for scheme, source in (("site_preserved", site), ("patient_grouped", patient)):
            effect = block[scheme]
            assert effect["unit_auroc_mean"] == source["metrics"]["roc_auc"]["mean"]
            assert effect["unit_auroc_sd"] == source["metrics"]["roc_auc"]["sd"]
            assert effect["n_units"] == 6 and effect["n_repeats"] == 2
            assert set(effect["pooled_oof"]) == {"rep_0", "rep_1"}
            for key, pooled in effect["pooled_oof"].items():
                assert pooled["auroc"] == source["pooled_oof"][key]["roc_auc"]["value"]
                assert pooled["ci95"] == source["pooled_oof"][key]["roc_auc"]["ci95"] and len(pooled["ci95"]) == 2
            assert effect["bootstrap"] == {
                "cluster_key": "patient_key", "stratified_by_label": True, "method": "percentile", "n_boot": 100, "seed": 1337,
            }
        want = block["patient_grouped"]["unit_auroc_mean"] - block["site_preserved"]["unit_auroc_mean"]
        assert block["gap"]["unit_mean"] == pytest.approx(want, abs=1e-12)
        assert set(block["gap"]["pooled"]) == {"rep_0", "rep_1"}
        for key, gap in block["gap"]["pooled"].items():
            assert gap == pytest.approx(
                block["patient_grouped"]["pooled_oof"][key]["auroc"] - block["site_preserved"]["pooled_oof"][key]["auroc"], abs=1e-12
            )
        assert block["interpretation_code"] == run_ablation.classify_gap(block["gap"]["unit_mean"])
    assert summary["site_effect"] == {
        v: {"gap_unit_mean": b["gap"]["unit_mean"], "interpretation_code": b["interpretation_code"]}
        for v, b in doc["variants"].items()
    }

    # the descriptive file has no test statistic anywhere
    assert "p_value" not in json.dumps(doc) and "p_holm" not in json.dumps(doc) and "p-value" not in json.dumps(doc)

    # the shared lock: both splits resolve to ONE key, read at 0 before and after, never created
    top = read_json(run.run_dir / "run_manifest.json")
    block = top["sensitivity"]
    assert block["status"] == "completed" and block["test_lock"]["access_count_before"] == 0 == block["test_lock"]["access_count_after"]
    assert block["test_lock"]["test_set_sha256"] == top["test_lock"]["test_set_sha256"]
    assert block["test_lock"]["lock_file_rel"] == top["test_lock"]["lock_file_rel"]
    assert top["status"] == "completed" and top["analysis"]["stage"] == "analyze"  # the cv-stage record is untouched
    assert top["test_ids_absent"] is True and top["variants"] and top["overrides"] == {"device": "cpu"}
    assert block["site_effect"]["file"] == "sensitivity/site_effect.json"
    assert not list(eval_locks_dir().rglob("*.json"))


# ------------------------------------------------------------------ Task 2: refusals, boundaries, repeats, report
def test_sensitivity_variants_must_equal_protocol(an_run, capsys, monkeypatch):
    """T-09-81: the config's sensitivity variants must equal the protocol's cv.sensitivity.variants (exit 3), before any unit."""
    protocol = yaml.safe_load((an_run.run_dir / "eval_protocol.yaml").read_text(encoding="utf-8"))
    assert protocol["cv"]["sensitivity"]["variants"] == ["V0", "V4"]
    spy = spy_units(monkeypatch)
    for index, variants in enumerate((["V0", "V3"], ["V0"], ["V4", "V0"])):
        run_dir = sens_copy(an_run, f"sens_variants_{index}")
        cfg = edit_config(
            an_run.world, f"sens_variants_{index}.yaml",
            lambda data, v=variants: data["sensitivity"]["patient_grouped"].update({"variants": v}),
        )
        code, out, err = run_main(["--config", cfg, "--stage", "sensitivity", "--resume", run_dir.name, *SENS_ARGS], capsys)
        payload = stderr_json(err)
        assert code == 3 and not out.strip(), (variants, err[-1500:])
        assert payload["error"] == payload["reason"] == "sensitivity_variants_mismatch", variants
        assert not spy.specs and not (run_dir / "sensitivity").exists(), variants


def test_sensitivity_uses_same_test_lock_key(sens_run, an_run, capsys, monkeypatch):
    """T-09-79 / D-42: both splits resolve to ONE held-out lock key (count 0 before and after); a count of 1 exits 4 first."""
    world = sens_run.world
    primary, patient = (json.loads(path.read_text()) for path in (world.out, world.patient_out))
    assert primary["test"]["slide_ids_sha256"] == patient["test"]["slide_ids_sha256"]
    key = TestLock.from_cv_split_dict(primary).path
    assert key == TestLock.from_cv_split_dict(patient).path and key.name == f"{primary['test']['slide_ids_sha256']}.json"
    top = read_json(sens_run.run_dir / "run_manifest.json")
    for variant in ("V0", "V4"):
        primary_manifest = read_json(sens_run.run_dir / "variants" / variant / "run_manifest.json")
        manifest = read_json(sens_run.run_dir / "sensitivity" / variant / "run_manifest.json")
        for field in ("test_set_sha256", "lock_file_rel", "task_id"):
            assert manifest["test_lock"][field] == primary_manifest["test_lock"][field] == top["test_lock"][field], field
        assert manifest["test_lock"]["lock_file_rel"].endswith(f"{primary['test']['slide_ids_sha256']}.json")
        assert manifest["test_lock"]["access_count_before"] == 0 == manifest["test_lock"]["access_count_after"]
        assert manifest["test_access"]["test_access_count"] == 0 and manifest["test_ids_absent"] is True
    assert not key.exists()  # the lock was only read, never created

    # a lock count of 1 on the shared key: refused (exit 4) before any unit trains and before a sensitivity directory exists
    spy = spy_units(monkeypatch)
    run_dir = sens_copy(an_run, "sens_locked")
    lock = planted_lock(world, patient)
    try:
        code, out, err = run_main(
            ["--config", world.ablation_cfg_path, "--stage", "sensitivity", "--resume", run_dir.name, *SENS_ARGS], capsys
        )
    finally:
        lock.path.unlink(missing_ok=True)
    assert code == 4 and not out.strip() and stderr_json(err)["reason"] == "test_lock_count_nonzero", err[-1500:]
    assert not spy.specs and not (run_dir / "sensitivity").exists()


def test_site_effect_interpretation_boundaries(sens_run):
    """D-39: |gap| = 0.02 is no_material_gap (with a 1e-12 float guard); anything beyond it is higher / lower."""
    classify = run_ablation.classify_gap
    assert classify(0.02) == classify(-0.02) == classify(0.0) == "no_material_gap"
    assert classify(0.82 - 0.80) == classify(0.80 - 0.82) == "no_material_gap"  # 0.020000000000000018 is not "> 0.02"
    assert classify(0.0200001) == "patient_grouped_higher" and classify(0.5) == "patient_grouped_higher"
    assert classify(-0.0200001) == "patient_grouped_lower" and classify(-0.5) == "patient_grouped_lower"
    assert classify(None) == classify(float("nan")) == classify(float("inf")) == "undefined"
    assert set(run_ablation.SITE_EFFECT_CODES) == {"no_material_gap", "patient_grouped_higher", "patient_grouped_lower", "undefined"}

    # through the file: summaries doctored to sit exactly on and just beyond the boundary
    run_dir = sens_run.tmp / "boundary_copy"
    shutil.copytree(sens_run.run_dir, run_dir)

    def set_mean(scheme_dir: str, variant: str, mean) -> None:
        path = run_dir / scheme_dir / variant / "cv" / "summary.json"
        doc = read_json(path)
        doc["metrics"]["roc_auc"]["mean"] = mean
        path.write_text(json.dumps(doc), encoding="utf-8")

    protocol = yaml.safe_load((run_dir / "eval_protocol.yaml").read_text(encoding="utf-8"))
    for site, patient, want in (
        (0.80, 0.82, ("no_material_gap", "no_material_gap")),
        (0.80, 0.8200001, ("no_material_gap", "patient_grouped_higher")),
        (0.80, 0.7799999, ("no_material_gap", "patient_grouped_lower")),
        (None, 0.80, ("no_material_gap", "undefined")),
    ):
        set_mean("variants", "V0", 0.70)
        set_mean("sensitivity", "V0", 0.72)  # V0 stays on the boundary
        set_mean("variants", "V4", site)
        set_mean("sensitivity", "V4", patient)
        doc = run_ablation.write_site_effect(run_dir, protocol)
        assert (doc["variants"]["V0"]["interpretation_code"], doc["variants"]["V4"]["interpretation_code"]) == want, (site, patient)
        assert read_json(run_dir / "sensitivity" / "site_effect.json") == doc
        gap = doc["variants"]["V4"]["gap"]["unit_mean"]
        assert gap == (None if site is None else pytest.approx(patient - site, abs=1e-12))

    # a summary of a split the run manifest does not pin is refused (exit 3), the file is not rewritten
    manifest_path = run_dir / "sensitivity" / "V0" / "run_manifest.json"
    manifest = read_json(manifest_path)
    manifest["inputs"]["cv_split"]["sha256"] = "0" * 64
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    before = (run_dir / "sensitivity" / "site_effect.json").read_bytes()
    with pytest.raises(run_ablation.CliError) as raised:
        run_ablation.write_site_effect(run_dir, protocol)
    assert raised.value.code == 3 and raised.value.payload["error"] == "split_sha_mismatch"
    assert (run_dir / "sensitivity" / "site_effect.json").read_bytes() == before


def test_sensitivity_repeats_override(an_run, capsys, monkeypatch):
    """D-40: with the run-level override sensitivity_repeats 1 only repeat-0 units train; site_effect.json records it."""
    run_dir = sens_copy(an_run, "sens_repeats_copy")
    manifest_path = run_dir / "run_manifest.json"
    manifest = read_json(manifest_path)
    manifest["overrides"] = {**manifest["overrides"], "sensitivity_repeats": 1}
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    spy = spy_units(monkeypatch)
    args = ["--config", an_run.world.ablation_cfg_path, "--stage", "sensitivity", "--resume", run_dir.name, *SENS_ARGS]
    code, out, err = run_main(args, capsys)
    assert code == 0, err[-3000:]
    summary = json.loads(out)
    assert (summary["n_units"], summary["n_completed"], summary["sensitivity_repeats"]) == (6, 6, 1)
    assert sorted((s.variant, s.repeat, s.fold) for s, _ in spy.specs) == [(v, 0, k) for v in ("V0", "V4") for k in range(3)]
    for variant in ("V0", "V4"):
        manifest = read_json(run_dir / "sensitivity" / variant / "run_manifest.json")
        assert manifest["status"] == "completed" and manifest["units"]["total"] == 3 and len(manifest["units"]["completed"]) == 3
        assert {u["repeat"] for u in manifest["units"]["completed"]} == {0}
        assert sorted(p.name for p in (run_dir / "sensitivity" / variant / "cv").glob("fold_*_rep_*")) == [
            f"fold_{k}_rep_0" for k in range(3)
        ]

    doc = read_json(run_dir / "sensitivity" / "site_effect.json")
    assert doc["overrides"] == {"sensitivity_repeats": 1}
    for block in doc["variants"].values():
        assert (block["patient_grouped"]["n_units"], block["patient_grouped"]["n_repeats"]) == (3, 1)
        assert (block["site_preserved"]["n_units"], block["site_preserved"]["n_repeats"]) == (6, 2)
        assert set(block["patient_grouped"]["pooled_oof"]) == {"rep_0"} and set(block["gap"]["pooled"]) == {"rep_0"}
    top = read_json(manifest_path)["sensitivity"]
    assert top["sensitivity_repeats_override"] == 1 and top["repeats"] == 1 and top["units"]["planned"] == 6
    assert top["status"] == "completed"
    text = report_text(run_dir)
    assert "sensitivity_repeats = 1" in text and "only the first 1 repeat(s)" in text  # the report states the override

    # --resume re-applies it and skips what is done: nothing trains twice, nothing more than repeat 0 appears
    spy.specs.clear()
    code, out, err = run_main(args, capsys)
    assert code == 0 and not spy.specs and json.loads(out)["n_resumed_skipped"] == 6, err[-2000:]
    assert read_json(run_dir / "sensitivity" / "site_effect.json") == doc
    assert not list((run_dir / "sensitivity").glob("*/cv/fold_*_rep_1"))


def sensitivity_section(text: str) -> str:
    """The sensitivity section of a REPORT.md (from its heading to the next ``## `` heading)."""
    head = "## Site-effect sensitivity (patient-grouped folds)"
    assert head in text
    body = text.split(head, 1)[1]
    return head + body.split("\n## ", 1)[0]


def test_report_sensitivity_section_descriptive_label(sens_run, an_run):
    """D-34, T-09-80: REPORT.md renders the sensitivity section from site_effect.json: descriptive label, no p-value."""
    from wsi_ai.evaluation.wording import BANNED_PHRASES, DESCRIPTIVE_PREFIX

    run_dir = sens_run.run_dir
    text = report_text(run_dir)
    section = sensitivity_section(text)
    doc = read_json(run_dir / "sensitivity" / "site_effect.json")
    assert doc["label"] in section and "No p-value is reported" in section
    assert section.count("p-value") == 1  # only that sentence
    lowered = section.lower()
    for word in ("better", "worse", "significan", "p =", "p<", "p <", "t-test", "welch", "holm", *BANNED_PHRASES):
        assert word not in lowered, word
    assert DESCRIPTIVE_PREFIX in section and "says nothing about generalisation" in section
    for variant, block in doc["variants"].items():
        assert f"\n{variant}:\n" in section
        assert f"interpretation code {block['interpretation_code']}" in section
        assert f"unit mean {block['gap']['unit_mean']:+.3f}" in section
        for scheme in ("site_preserved", "patient_grouped"):
            assert f"{block[scheme]['unit_auroc_mean']:.3f}" in section and f"{block[scheme]['unit_auroc_sd']:.3f}" in section
    assert "rep_0" in section and "rep_1" in section and "[" in section  # pooled AUROC per repeat with its CI
    assert text.splitlines()[0] == "SYNTHETIC FIXTURE — pipeline check only, not performance"  # the banner still leads

    # a pure function of the JSON documents: re-rendering them gives the report byte for byte
    manifest = read_json(run_dir / "run_manifest.json")
    plan = stats_compare._protocol_plan(yaml.safe_load((run_dir / "eval_protocol.yaml").read_text(encoding="utf-8")))
    extras = stats_compare._load_extras(run_dir, VARIANT_IDS, manifest, plan)
    assert extras["site_effect"] == doc
    rendered = stats_compare.render_report(
        read_json(run_dir / "stats" / "comparisons.json"), read_json(run_dir / "stats" / "table5.json"), extras
    )
    assert rendered == text

    # every interpretation code reads descriptively; an unknown schema renders no numbers at all
    for code in ("no_material_gap", "patient_grouped_higher", "patient_grouped_lower", "undefined"):
        fixture = site_effect_fixture()
        fixture["variants"]["V0"]["interpretation_code"] = code
        lines = "\n".join(stats_compare._sensitivity_lines(fixture))
        assert f"interpretation code {code}" in lines and DESCRIPTIVE_PREFIX in lines
        assert [p for p in BANNED_PHRASES if p in lines.lower()] == [] and "better" not in lines.lower()
    other = site_effect_fixture()
    other["schema"] = "site-effect/9.9"
    lines = "\n".join(stats_compare._sensitivity_lines(other))
    assert "0.712" not in lines and "another schema" in lines and SENS_LABEL in lines

    # a run analysed but not yet sensitivity-analysed has no such section
    assert "Site-effect sensitivity" not in report_text(an_run.run_dir)


def test_sensitivity_stage_refuses_unusable_runs(cv_run, an_run, capsys, monkeypatch):
    """Without --resume, with --variants, on an unanalysed or never-trained run: exit 2, nothing trains, nothing is created."""
    spy = spy_units(monkeypatch)
    cfg = an_run.world.ablation_cfg_path
    code, out, err = run_main(["--config", cfg, "--stage", "sensitivity"], capsys)
    assert code == 2 and not out.strip() and stderr_json(err)["error"] == "config_invalid"
    code, out, err = run_main(["--config", cfg, "--stage", "sensitivity", "--resume", an_run.run_dir.name, "--variants", "V0"], capsys)
    assert code == 2 and not out.strip() and stderr_json(err)["error"] == "config_invalid"

    unanalysed = an_run.tmp / "sens_unanalysed"  # a completed cv run whose variants were never analysed
    shutil.copytree(cv_run.run_dir, unanalysed)
    code, out, err = run_main(["--config", cfg, "--stage", "sensitivity", "--resume", unanalysed.name, *SENS_ARGS], capsys)
    assert code == 2 and not out.strip() and stderr_json(err)["error"] == "incomplete_run", err[-1500:]
    assert not (unanalysed / "sensitivity").exists() and not spy.specs

    estimated = an_run.tmp / "sens_incomplete"  # a manifest that is not 'completed' (the cv stage did not finish)
    shutil.copytree(an_run.run_dir, estimated)
    manifest = read_json(estimated / "run_manifest.json")
    manifest["status"] = "units_failed"
    (estimated / "run_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    code, out, err = run_main(["--config", cfg, "--stage", "sensitivity", "--resume", estimated.name, *SENS_ARGS], capsys)
    assert code == 2 and stderr_json(err)["error"] == "incomplete_run" and not (estimated / "sensitivity").exists()
    assert not spy.specs


def test_sensitivity_diverged_unit_is_recorded_and_blocks_the_site_effect(an_run, capsys, monkeypatch):
    """A diverging sensitivity unit exits 1 like the cv stage: recorded, the rest trains, no site_effect.json is written."""
    run_dir = sens_copy(an_run, "sens_diverged_copy")
    real = run_ablation.run_cv_unit

    def diverging(spec, ctx, **kwargs):
        if (spec.variant, spec.repeat, spec.fold) == ("V4", 0, 1):
            raise run_ablation.TrainingDivergedError("training")
        return real(spec, ctx, **kwargs)

    monkeypatch.setattr(run_ablation, "run_cv_unit", diverging)
    code, out, err = run_main(
        ["--config", an_run.world.ablation_cfg_path, "--stage", "sensitivity", "--resume", run_dir.name, *SENS_ARGS], capsys
    )
    assert code == 1 and stderr_json(err)["reason"] == "training_diverged", err[-1500:]
    summary = json.loads(out)
    assert summary["n_units"] == 12 and summary["n_failed"] == 1 and summary["n_completed"] == 11 and summary["analysis"] == {}
    assert not (run_dir / "sensitivity" / "site_effect.json").exists()
    block = read_json(run_dir / "run_manifest.json")["sensitivity"]
    assert block["status"] == "units_failed" and block["variants"]["V4"]["n_failed"] == 1
    assert read_json(run_dir / "run_manifest.json")["status"] == "completed"  # the cv-stage record stays usable
    assert read_json(run_dir / "sensitivity" / "V4" / "run_manifest.json")["status"] == "units_failed"
    assert read_json(run_dir / "sensitivity" / "V0" / "run_manifest.json")["status"] == "completed"


# ============================================================== --stage refit and --stage freeze (09-22)
import refit_model
import register_model
from wsi_ai.evaluation.refit_rule import refit_epochs
from wsi_ai.runtime.paths import models_dir

REFIT_ARGS = ["--device", "cpu"]
SET_SCHEMA = "refit-set/1.0"


def refit_copy(analyzed_run, name: str) -> Path:
    """A private copy of the analysed cv run (a direct child of the runs dir) a refit test may refit into."""
    target = analyzed_run.tmp / name
    shutil.copytree(analyzed_run.run_dir, target)
    return target


def refit_args(world, run_dir: Path, *extra) -> list:
    return ["--config", world.ablation_cfg_path, "--stage", "refit", "--resume", run_dir.name, *REFIT_ARGS, *extra]


def unbound_temperature(run_dir: Path, *variants: str, value: float = 1.25) -> None:
    """Doctor ``variants/<V>/calibration/temperature.json`` of a COPY so the pooled T is not at its fitting bound.

    The 3-epoch synthetic OOF logits carry no signal, so the real pooled fit of V0-V4 runs into its upper bound (T = e^3) and
    the pre-registered refit refuses it (tested on its own below). A plumbing test of the refit and freeze stages needs a
    usable T, exactly as the Phase 7 refit tests doctor ``cv/summary.json``; the refit copies this value into its contract
    and registration re-binds the two, so everything downstream stays consistent.
    """
    for variant in variants:
        path = run_dir / "variants" / variant / "calibration" / "temperature.json"
        doc = read_json(path)
        doc["temperature"], doc["at_bound"] = value, False
        path.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def best_epochs_of(run_dir: Path, variant: str) -> list[int]:
    return cv_common.cv_best_epochs(cv_common.load_completed_cv_run(run_dir / "variants" / variant))


def test_refit_stage_v4_through_shared_core(an_run, capsys, monkeypatch):
    """Tracer: --stage refit trains V4 through refit_model.refit_from_cv_run with its own variant context: a contract 1.1 with
    two encoders, the calibration of variants/V4, training.ablation of V4 and E = the lower median of V4's CV best epochs."""
    run_dir = refit_copy(an_run, "refit_tracer")
    unbound_temperature(run_dir, "V4")
    spy = []
    real = refit_model.run_refit
    monkeypatch.setattr(refit_model, "run_refit", lambda *a, **k: (spy.append((a, k)), real(*a, **k))[1])
    code, out, err = run_main(refit_args(an_run.world, run_dir, "--variants", "V4"), capsys)
    assert code == 0, err[-3000:]
    summary = json.loads(out)  # stdout is ONE json object
    assert summary["stage"] == "refit" and summary["honesty_level"] == "SYNTHETIC-TESTED" and summary["test_ids_absent"] is True
    model_id = ABLATION_VARIANTS["V4"]["refit_model_id"]
    assert set(summary["variants"]) == {"V4"} and summary["variants"]["V4"]["model_id"] == model_id
    assert len(spy) == 1  # the one shared refit core ran once, through the shared runner entry point

    refit_dir = run_dir / "refit" / "V4"
    manifest = read_json(refit_dir / "run_manifest.json")
    assert manifest["kind"] == "refit_v0" and manifest["status"] == "completed" and manifest["variant"] == "V4"
    assert manifest["test_ids_absent"] is True and manifest["test_access_count"] == 0
    assert manifest["run_id"] == f"{run_dir.name}__refit_V4"
    assert manifest["gpu_lease"]["mode"] == "not_required"
    contract = read_json(refit_dir / "checkpoint" / model_id / "checkpoint.json")
    assert contract["architecture"] == "dual_path_abmil"
    assert len(contract["encoders"]) == 2  # V4: ConvNeXtV2 and Swin
    temperature = read_json(run_dir / "variants" / "V4" / "calibration" / "temperature.json")
    assert contract["calibration"]["temperature"] == temperature["temperature"] == 1.25
    cv_run_id = read_json(run_dir / "variants" / "V4" / "run_manifest.json")["run_id"]
    assert contract["calibration"]["source_run_id"] == cv_run_id == manifest["cv_run_id"]
    assert contract["training"]["cv"]["cv_run_id"] == cv_run_id
    ablation = contract["training"]["ablation"]
    assert ablation["variant_id"] == "V4" and ablation["ablation_run_id"] == run_dir.name
    assert ablation["eval_protocol_sha256"] == sha(run_dir / "eval_protocol.yaml") and ablation["deployed_by_protocol"] is True
    epochs = refit_epochs(best_epochs_of(run_dir, "V4"))
    assert contract["training"]["refit"]["epochs"] == epochs == summary["variants"]["V4"]["epochs"]
    assert contract["training"]["refit"]["epochs_source"]["best_epochs_sorted"] == sorted(best_epochs_of(run_dir, "V4"))
    report = read_json(refit_dir / "report.json")
    assert report["refit_guard"]["passed"] is True and report["stopped_early"] is False and len(report["history"]) == epochs

    top = read_json(run_dir / "run_manifest.json")
    assert top["refit"]["status"] == "partial" and top["refit"]["variants"]["V4"]["status"] == "completed"
    assert top["status"] == "completed" and top["analysis"]["stage"] == "analyze"  # the earlier records are untouched

    # a variant that completed is not refit again, and WR-04: a resume with nothing to refit opens no GPU session
    monkeypatch.setattr(
        run_ablation, "_open_session", lambda *a, **k: pytest.fail("a no-op refit resume must not open a GPU session")
    )
    code, out, err = run_main(refit_args(an_run.world, run_dir, "--variants", "V4"), capsys)
    assert code == 0, err[-2000:]
    assert json.loads(out)["variants"]["V4"]["status"] == "resumed"
    assert read_json(run_dir / "run_manifest.json")["refit"]["lease"]["mode"] == "not_required"


def test_refit_variant_with_seed_produces_aux_checkpoint(an_run, capsys):
    """16-07 (D-08, C9): the public one-variant helper refits V4 with another seed through the one refit core into a run
    directory of the caller's choosing: seed 3337 in the contract, other weights than refit/V4 (seed 1337), the calibration
    temperature of variants/V4 and the same pre-registered E. V0 is refused and no test slide is read."""
    run_dir = refit_copy(an_run, "refit_seed_base")
    unbound_temperature(run_dir, "V4")
    code, out, err = run_main(refit_args(an_run.world, run_dir, "--variants", "V4"), capsys)
    assert code == 0, err[-3000:]
    default_member = json.loads(out)["variants"]["V4"]
    default_contract = read_json(run_dir / "refit" / "V4" / "checkpoint" / default_member["model_id"] / "checkpoint.json")
    assert default_contract["training"]["refit"]["seed"] == 1337

    abl_cfg = run_ablation.load_ablation_config(an_run.world.ablation_cfg_path)
    aux_dir = an_run.tmp / "aux_V4_seed3337"
    aux_id = "tcga_nsclc_aux_v4_seed3337"
    lease_cfg = ("auto", 30.0, None, 0.0)
    with pytest.raises(ValueError):
        run_ablation.refit_variant_with_seed(
            abl_cfg, an_run.world.ablation_cfg_path, run_dir, variant="V0", seed=3337, model_id=aux_id,
            run_dir=an_run.tmp / "aux_V0", run_id="aux_v0", lease_cfg=lease_cfg,
        )
    assert not (an_run.tmp / "aux_V0").exists()

    summary = run_ablation.refit_variant_with_seed(
        abl_cfg, an_run.world.ablation_cfg_path, run_dir, variant="V4", seed=3337, model_id=aux_id,
        run_dir=aux_dir, run_id="aux_v4_seed3337", lease_cfg=lease_cfg,
    )
    capsys.readouterr()
    manifest = read_json(aux_dir / "run_manifest.json")
    assert manifest["status"] == "completed" and manifest["kind"] == "refit_v0" and manifest["variant"] == "V4"
    assert manifest["test_ids_absent"] is True and manifest["test_access_count"] == 0
    assert manifest["seeds"]["refit"] == 3337
    contract = read_json(aux_dir / "checkpoint" / aux_id / "checkpoint.json")
    assert contract["training"]["refit"]["seed"] == 3337
    assert contract["architecture"] == "dual_path_abmil" and len(contract["encoders"]) == 2
    assert summary["weights_sha256"] != default_member["weights_sha256"]
    temperature = read_json(run_dir / "variants" / "V4" / "calibration" / "temperature.json")["temperature"]
    assert contract["calibration"]["temperature"] == temperature == default_contract["calibration"]["temperature"]
    assert contract["training"]["refit"]["epochs"] == default_contract["training"]["refit"]["epochs"]
    # the ablation run itself is untouched: its refit/V4 keeps the default seed and weights
    assert read_json(run_dir / "refit" / "V4" / "run_manifest.json")["seeds"]["refit"] == 1337


# ------------------------------------------------------------------ Task 2: registered members and the frozen set
ANALYSIS_ARGS = ["--n-boot", "100", "--probe-permutations", "10"]
REFIT_SET = ["V1", "V2", "V3", "V4", "V5"]


def trained_copy(checkpoint_dir: Path, dest: Path) -> Path:
    """A COPY of a synthetic-provenance refit checkpoint whose contract says trained provenance (weights untouched): the
    registration of an ablation member refuses a synthetic fixture, and a synthetic cohort cannot make a trained one."""
    shutil.copytree(checkpoint_dir, dest)
    path = dest / "checkpoint.json"
    contract = json.loads(path.read_text(encoding="utf-8"))
    contract["provenance"] = "trained_on_labeled_data"
    path.write_text(json.dumps(contract, indent=2), encoding="utf-8")
    return dest


def document_task(world) -> None:
    """The ``_document_task`` of test_refit_register: the public dataset block a model card is built from."""
    from test_refit_register import _document_task

    _document_task(world)


def register_args(run_dir: Path, variant: str, trained: Path, models: Path, *extra) -> list:
    return [
        "--checkpoint", trained, "--models-dir", models, "--cv-run", run_dir / "variants" / variant,
        "--refit-run", run_dir / "refit" / variant, "--ablation-run", run_dir, "--allow-synthetic", *extra,
    ]


@pytest.fixture(scope="module")
def registered_run(tmp_path_factory):
    """The whole chain on a world whose protocol pre-registers V3 as the deployed variant: cv -> analyze -> refit V1-V5 ->
    register V1-V5 (V3 with --deployed) into the world's registry. ``--stage freeze`` is left to the tests."""
    tmp = tmp_path_factory.mktemp("ablation_registered")
    with pytest.MonkeyPatch.context() as mp:
        point_env(mp, tmp)
        world = run_ablation_world(tmp, deployed_variant="V3")
        document_task(world)  # a model card needs the task's public dataset block (still SYNTHETIC)
        cfg = world.ablation_cfg_path
        code, out, err = run_quiet(["--config", cfg, "--stage", "cv", "--device", "cpu"])
        assert code == 0, err[-3000:]
        (run_dir,) = ablation_run_dirs(tmp)
        code, out, err = run_quiet(["--config", cfg, "--stage", "analyze", "--resume", run_dir.name, "--device", "cpu", *ANALYSIS_ARGS])
        assert code == 0, err[-3000:]
        unbound_temperature(run_dir, *REFIT_SET)
        code, refit_out, err = run_quiet(["--config", cfg, "--stage", "refit", "--resume", run_dir.name, "--device", "cpu"])
        assert code == 0, err[-3000:]
        registrations = {}
        for variant in REFIT_SET:
            model_id = ABLATION_VARIANTS[variant]["refit_model_id"]
            trained = trained_copy(run_dir / "refit" / variant / "checkpoint" / model_id, tmp / f"trained_{variant}")
            extra = ["--deployed"] if variant == "V3" else []
            code, out, err = run_quiet_register(register_args(run_dir, variant, trained, models_dir(), *extra))
            registrations[variant] = (code, err)
    return SimpleNamespace(
        world=world, tmp=tmp, run_dir=run_dir, refit_out=refit_out, registrations=registrations, trained_copies=tmp,
    )


def run_quiet_register(argv) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = register_model.main([str(a) for a in argv])
    return code, out.getvalue(), err.getvalue()


@pytest.fixture
def reg_run(registered_run, monkeypatch):
    """The shared registered run with the WSI_* directories pointed at its world; any frozen set a test wrote is removed."""
    point_env(monkeypatch, registered_run.tmp)
    unfreeze(registered_run.run_dir)
    yield registered_run
    unfreeze(registered_run.run_dir)


def unfreeze(run_dir: Path) -> None:
    for name in ("frozen_set.json", "frozen_set.json.sha256"):
        (run_dir / "refit" / name).unlink(missing_ok=True)


def freeze_args(run: SimpleNamespace, *extra) -> list:
    return ["--config", run.world.ablation_cfg_path, "--stage", "freeze", "--resume", run.run_dir.name, "--device", "cpu", *extra]


def freeze_ok(run, capsys):
    code, out, err = run_main(freeze_args(run), capsys)
    assert code == 0, err[-3000:]
    return json.loads(out)


def test_refit_register_freeze_from_protocol(reg_run, capsys):
    """V1-V5 are refit and registered (--allow-synthetic), --deployed is accepted for the protocol's V3 and refused for V4, and
    the frozen set says V3 and lists V0-V5 as registry: refs with matching weights_sha256."""
    run = reg_run
    refit = json.loads(run.refit_out)
    assert refit["stage"] == "refit" and refit["status"] == "completed" and set(refit["variants"]) == set(REFIT_SET)
    assert not (run.run_dir / "refit" / "V0").exists()  # V0 is the registered Phase 7 model; it is never refit (R-29)
    assert {v: code for v, (code, _) in run.registrations.items()} == {v: 0 for v in REFIT_SET}, run.registrations

    # --deployed is the protocol's variant only: V4 is refused with exit 2 and writes nothing
    scratch = run.tmp / "scratch_models"
    v4 = trained_copy(run.run_dir / "refit" / "V4" / "checkpoint" / ABLATION_VARIANTS["V4"]["refit_model_id"], run.tmp / "trained_v4_again")
    code, out, err = run_quiet_register(register_args(run.run_dir, "V4", v4, scratch, "--deployed"))
    assert code == 2 and "deployed_variant" in err and "V3" in err and not scratch.exists()

    # the registered V3 contract: two encoders, a calibration and the ablation provenance of V3 (deployed by the protocol)
    v3_id = ABLATION_VARIANTS["V3"]["refit_model_id"]
    v3 = read_json(models_dir() / v3_id / "checkpoint.json")
    assert len(v3["encoders"]) == 2 and v3["calibration"]["method"] == "temperature"
    assert v3["training"]["ablation"]["variant_id"] == "V3" and v3["training"]["ablation"]["deployed_by_protocol"] is True
    card = read_json(models_dir() / v3_id / "model_card.json")
    assert card["deployment"]["status"] == "deployed" and card["deployment"]["variant_id"] == "V3"
    assert read_json(models_dir() / ABLATION_VARIANTS["V4"]["refit_model_id"] / "model_card.json")["deployment"]["status"] == "ablation_member"

    summary = freeze_ok(run, capsys)
    assert summary["stage"] == "freeze" and summary["deployed_variant"] == "V3" and summary["deployed_model_id"] == v3_id
    assert summary["test_ids_absent"] is True and summary["written"] is True
    path = run.run_dir / "refit" / "frozen_set.json"
    doc = read_json(path)
    assert set(doc) == {
        "schema", "task_id", "cv_split_sha256", "test_set_sha256", "eval_protocol_sha256", "ablation_run_id", "created_at",
        "deployed_variant", "deployed_model_id", "frozen", "variants",
    }
    assert doc["schema"] == SET_SCHEMA and doc["frozen"] is True and doc["task_id"] == run.world.task_id
    assert doc["deployed_variant"] == "V3" and doc["deployed_model_id"] == v3_id
    assert doc["ablation_run_id"] == run.run_dir.name and doc["eval_protocol_sha256"] == sha(run.run_dir / "eval_protocol.yaml")
    assert doc["cv_split_sha256"] == sha(run.world.out)
    assert list(doc["variants"]) == ["V0", "V1", "V2", "V3", "V4", "V5"]
    v0_ref = read_json(run.run_dir / "run_manifest.json")["v0_reference"]
    for variant, member in doc["variants"].items():
        model_id = v0_ref["model_id"] if variant == "V0" else ABLATION_VARIANTS[variant]["refit_model_id"]
        registered = read_json(models_dir() / model_id / "checkpoint.json")
        assert member["model_id"] == model_id and member["checkpoint_ref"] == f"registry:{model_id}"
        assert member["weights_sha256"] == registered["weights_sha256"] and len(member["weights_sha256"]) == 64
        assert member["contract_sha256"] == sha(models_dir() / model_id / "checkpoint.json")
        assert member["temperature"] == (registered.get("calibration") or {}).get("temperature")
        if variant == "V0":
            assert member["source"] == "registered_phase7" and "refit_run_ref" not in member
            assert member["weights_sha256"] == v0_ref["weights_sha256"]
        else:
            assert member["source"] == "registered_phase9" and member["refit_run_ref"] == f"run:refit/{variant}"
            refit_sha = read_json(run.run_dir / "refit" / variant / "report.json")["checkpoint"]["weights_sha256"]
            assert member["weights_sha256"] == refit_sha  # the registered weights ARE the refit weights
    # no absolute path anywhere, and the sidecar names the file with its sha (D-36, T-09-86)
    text = path.read_text(encoding="utf-8")
    assert str(run.tmp) not in text and not re.search(r'"/[A-Za-z]', text)
    assert (run.run_dir / "refit" / "frozen_set.json.sha256").read_text() == f"{sha(path)}  frozen_set.json\n"
    block = read_json(run.run_dir / "run_manifest.json")["freeze"]
    assert block["sha256"] == sha(path) and block["file"] == "refit/frozen_set.json" and block["n_members"] == 6


def test_freeze_refuses_unregistered_member_or_sha_mismatch(reg_run, capsys):
    """A missing V2 registry entry, a V5 entry with another weights_sha256 and a V0 that differs from run_manifest.v0_reference
    each exit 3 frozen_set_mismatch; nothing is written."""
    run = reg_run
    target = run.run_dir / "refit" / "frozen_set.json"
    v2_dir = models_dir() / ABLATION_VARIANTS["V2"]["refit_model_id"]
    aside = v2_dir.with_name("aside_" + v2_dir.name)
    v2_dir.rename(aside)
    try:
        code, out, err = run_main(freeze_args(run), capsys)
        payload = stderr_json(err)
        assert code == 3 and payload["error"] == payload["reason"] == "frozen_set_mismatch" and not out.strip()
        assert "V2" in payload["message"] and not target.exists()
    finally:
        aside.rename(v2_dir)

    v5_json = models_dir() / ABLATION_VARIANTS["V5"]["refit_model_id"] / "checkpoint.json"
    original = v5_json.read_bytes()
    doc = json.loads(original)
    doc["weights_sha256"] = ("0" if doc["weights_sha256"][0] != "0" else "1") + doc["weights_sha256"][1:]
    v5_json.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    try:
        code, out, err = run_main(freeze_args(run), capsys)
        payload = stderr_json(err)
        assert code == 3 and payload["reason"] == "frozen_set_mismatch" and "V5" in payload["message"] and not target.exists()
    finally:
        v5_json.write_bytes(original)

    manifest_path = run.run_dir / "run_manifest.json"
    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes)
    ref = manifest["v0_reference"]
    ref["weights_sha256"] = ("0" if ref["weights_sha256"][0] != "0" else "1") + ref["weights_sha256"][1:]
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    try:
        code, out, err = run_main(freeze_args(run), capsys)
        payload = stderr_json(err)
        assert code == 3 and payload["reason"] == "frozen_set_mismatch" and "V0" in payload["message"] and not target.exists()
    finally:
        manifest_path.write_bytes(manifest_bytes)
    assert not list((run.run_dir / "refit").glob("frozen_set*"))
    freeze_ok(run, capsys)  # everything restored: the very same registry freezes


def test_freeze_records_test_set_sha256_and_rechecks_lock(reg_run, capsys):
    """frozen_set.json.test_set_sha256 is the split's test.slide_ids_sha256 (the key Phase 16 locks under); a lock count of 1 at
    freeze time exits 4 and nothing is written."""
    run = reg_run
    split = json.loads(run.world.out.read_text())
    freeze_ok(run, capsys)
    doc = read_json(run.run_dir / "refit" / "frozen_set.json")
    assert doc["test_set_sha256"] == split["test"]["slide_ids_sha256"] != doc["cv_split_sha256"]
    assert read_json(run.run_dir / "run_manifest.json")["freeze"]["test_set_sha256"] == doc["test_set_sha256"]
    assert not list(eval_locks_dir().rglob("*.json"))  # the lock was read, never created

    unfreeze(run.run_dir)
    lock = planted_lock(run.world, split)
    try:
        code, out, err = run_main(freeze_args(run), capsys)
        payload = stderr_json(err)
        assert code == 4 and payload["reason"] == "test_lock_count_nonzero" and payload["access_count"] == 1
        assert not (run.run_dir / "refit" / "frozen_set.json").exists()
    finally:
        lock.path.unlink()


def test_frozen_set_bytes_stable(reg_run, capsys):
    """The same inputs give the same bytes (a rewrite after deleting the file, a second run is a no-op) and the sidecar
    verifies; a frozen set with other contents is never overwritten (exit 3)."""
    run = reg_run
    path = run.run_dir / "refit" / "frozen_set.json"
    sidecar = run.run_dir / "refit" / "frozen_set.json.sha256"
    freeze_ok(run, capsys)
    first, first_sidecar = path.read_bytes(), sidecar.read_bytes()
    assert hashlib.sha256(first).hexdigest() == first_sidecar.decode().split()[0]
    assert first == (json.dumps(json.loads(first), indent=2, sort_keys=True) + "\n").encode()  # canonical form

    again = freeze_ok(run, capsys)  # an identical rewrite is a no-op
    assert again["written"] is False and path.read_bytes() == first

    unfreeze(run.run_dir)
    freeze_ok(run, capsys)  # recomputed from nothing
    assert path.read_bytes() == first and sidecar.read_bytes() == first_sidecar

    path.write_bytes(first.replace(b'"frozen": true', b'"frozen": false'))
    code, out, err = run_main(freeze_args(run), capsys)
    assert code == 3 and stderr_json(err)["reason"] == "frozen_set_mismatch" and "overwritten" in stderr_json(err)["message"]
    assert path.read_bytes() != first  # untouched by the refused run


def test_freeze_stage_refusals(reg_run, capsys):
    """--variants and a missing --resume exit 2 and write nothing."""
    run = reg_run
    code, out, err = run_main(freeze_args(run, "--variants", "V1"), capsys)
    assert code == 2 and stderr_json(err)["error"] == "config_invalid" and not out.strip()
    code, out, err = run_main(["--config", run.world.ablation_cfg_path, "--stage", "freeze"], capsys)
    assert code == 2 and stderr_json(err)["error"] == "config_invalid" and not out.strip()
    assert not list((run.run_dir / "refit").glob("frozen_set*"))


def test_freeze_needs_the_refit_runs(an_run, capsys):
    """An analysed run that was never refit cannot be frozen: exit 2 incomplete_run, nothing is written."""
    code, out, err = run_main(
        ["--config", an_run.world.ablation_cfg_path, "--stage", "freeze", "--resume", an_run.run_dir.name, "--device", "cpu"], capsys
    )
    payload = stderr_json(err)
    assert code == 2 and payload["reason"] == "incomplete_run" and "refit/V1" in payload["message"] and not out.strip()
    assert not (an_run.run_dir / "refit").exists()


# ------------------------------------------------------------------ Task 3: refit stage refusals and the E preview
def forbid_gpu_and_training(monkeypatch) -> list:
    """Fail the test if a GPU session is opened or a refit trains; returns the (empty) list of calls."""
    calls: list = []

    def boom(*args, **kwargs):
        calls.append(args)
        raise AssertionError("no lease and no training may happen here")

    monkeypatch.setattr(run_ablation, "_open_session", boom)
    monkeypatch.setattr(refit_model, "_open_session", boom)
    monkeypatch.setattr(refit_model, "run_refit", boom)
    return calls


def test_refit_stage_refuses_v0(an_run, capsys, monkeypatch):
    """V0 is never refit (R-29): --variants V0 (alone or listed) exits 2, no lease is taken and nothing is created."""
    calls = forbid_gpu_and_training(monkeypatch)
    run_dir = refit_copy(an_run, "refit_v0_refused")
    for variants in ("V0", "V0,V4"):
        code, out, err = run_main(refit_args(an_run.world, run_dir, "--variants", variants), capsys)
        payload = stderr_json(err)
        assert code == 2 and payload["error"] == "config_invalid" and "V0" in payload["message"] and not out.strip(), variants
    assert not (run_dir / "refit").exists() and not calls


def test_refit_stage_refuses_pipeline_1_0_0(an_run, capsys, monkeypatch):
    """D-02(i): the refit stage needs INFERENCE_PIPELINE_VERSION 1.1.0; a 1.0.0 build exits 2 before any lease."""
    monkeypatch.setattr(inference_results, "INFERENCE_PIPELINE_VERSION", "1.0.0")
    calls = forbid_gpu_and_training(monkeypatch)
    run_dir = refit_copy(an_run, "refit_pipeline_refused")
    code, out, err = run_main(refit_args(an_run.world, run_dir, "--variants", "V4"), capsys)
    payload = stderr_json(err)
    assert code == 2 and payload["error"] == "config_invalid" and "1.1.0" in payload["message"] and not out.strip()
    code, out, err = run_main(refit_args(an_run.world, run_dir, "--variants", "V4", "--dry-run"), capsys)
    assert code == 2 and "1.1.0" in stderr_json(err)["message"]
    assert not (run_dir / "refit").exists() and not calls


def test_refit_stage_refuses_an_at_bound_temperature(an_run, capsys, monkeypatch):
    """The synthetic V4 pooled temperature really is at its fitting bound: the pre-registered calibration is not applied, so
    the stage exits 2 before any lease or refit directory, and records where it stopped."""
    calls = forbid_gpu_and_training(monkeypatch)
    run_dir = refit_copy(an_run, "refit_at_bound")
    assert read_json(run_dir / "variants" / "V4" / "calibration" / "temperature.json")["at_bound"] is True
    code, out, err = run_main(refit_args(an_run.world, run_dir, "--variants", "V4"), capsys)
    assert code == 2 and "fitting bound" in stderr_json(err)["message"] and not out.strip()
    assert not (run_dir / "refit" / "V4").exists() and not calls
    block = read_json(run_dir / "run_manifest.json")["refit"]
    assert block["status"] == "stopped" and block["stopped_at"] == "V4" and block["exit_code"] == 2


def test_refit_guard_refusal_stops_stage_exit_9(an_run, capsys, monkeypatch):
    """A refused chance-level guard exits 9 refit_uninformative: the first variant's run dir is kept as evidence, it is not
    registrable and no later variant is refit (a designed stop; no retry, no threshold change)."""
    from site_cohort_fixtures import IMPOSSIBLE_GUARD

    run_dir = refit_copy(an_run, "refit_guard_refused")
    unbound_temperature(run_dir, *REFIT_SET)
    real = refit_model.evaluate_refit_guard
    monkeypatch.setattr(
        refit_model, "evaluate_refit_guard", lambda train, inner, guard, **kw: real(train, inner, IMPOSSIBLE_GUARD, **kw)
    )
    code, out, err = run_main(refit_args(an_run.world, run_dir), capsys)  # every variant: stops at the first
    payload = stderr_json(err)
    assert code == 9 and payload["error"] == payload["reason"] == "refit_uninformative" and payload["failed_checks"], err[-1500:]
    assert not out.strip()  # a designed stop prints no success summary
    assert sorted(p.name for p in (run_dir / "refit").iterdir()) == ["V1"]  # V2-V5 were never started
    manifest = read_json(run_dir / "refit" / "V1" / "run_manifest.json")
    assert manifest["status"] == "refused_uninformative" and manifest["refit_guard"]["passed"] is False
    assert (run_dir / "refit" / "V1" / "checkpoint" / ABLATION_VARIANTS["V1"]["refit_model_id"] / "checkpoint.json").is_file()
    top = read_json(run_dir / "run_manifest.json")["refit"]
    assert top["status"] == "stopped" and top["stopped_at"] == "V1" and top["exit_code"] == 9 and top["reason"] == "refit_uninformative"
    assert top["variants"] == {}

    # the kept evidence is not registrable (exit 7) and a rerun never overwrites it (exit 3)
    trained = trained_copy(run_dir / "refit" / "V1" / "checkpoint" / ABLATION_VARIANTS["V1"]["refit_model_id"], an_run.tmp / "trained_guard_v1")
    code, _, err = run_quiet_register(register_args(run_dir, "V1", trained, an_run.tmp / "guard_models"))
    assert code == 7 and not (an_run.tmp / "guard_models").exists(), err
    monkeypatch.setattr(refit_model, "evaluate_refit_guard", real)
    code, out, err = run_main(refit_args(an_run.world, run_dir, "--variants", "V1"), capsys)
    assert code == 3 and "refusing to overwrite" in stderr_json(err)["message"]
    assert read_json(run_dir / "refit" / "V1" / "run_manifest.json")["status"] == "refused_uninformative"


def test_refit_dry_run_prints_e_preview(an_run, capsys, monkeypatch):
    """--stage refit --dry-run prints E, the sorted best epochs and the guard thresholds for V1-V5 and takes no lease."""
    calls = forbid_gpu_and_training(monkeypatch)
    manifest_before = (an_run.run_dir / "run_manifest.json").read_bytes()
    code, out, err = run_main(refit_args(an_run.world, an_run.run_dir, "--dry-run"), capsys)
    assert code == 0, err[-2000:]
    preview = json.loads(out)  # stdout is ONE json object
    assert preview["schema"] == "ablation-refit-preview/1.0" and preview["dry_run"] is True and preview["stage"] == "refit"
    assert list(preview["variants"]) == REFIT_SET
    guard = yaml.safe_load((an_run.run_dir / "eval_protocol.yaml").read_text(encoding="utf-8"))["cv"]["refit"]["guard"]
    for variant, entry in preview["variants"].items():
        epochs = best_epochs_of(an_run.run_dir, variant)
        assert entry["best_epochs_sorted"] == sorted(epochs) and entry["E"] == refit_epochs(epochs)
        assert entry["n_units"] == 6 and entry["statistic"] == "lower_median" and entry["guard"] == guard
        assert entry["model_id"] == ABLATION_VARIANTS[variant]["refit_model_id"]
        assert entry["temperature_at_bound"] is read_json(an_run.run_dir / "variants" / variant / "calibration" / "temperature.json")["at_bound"]
    assert not calls and not (an_run.run_dir / "refit").exists()
    assert (an_run.run_dir / "run_manifest.json").read_bytes() == manifest_before  # nothing was written

    code, out, err = run_main(refit_args(an_run.world, an_run.run_dir, "--dry-run", "--variants", "V4,V2"), capsys)
    assert code == 0 and list(json.loads(out)["variants"]) == ["V2", "V4"]
    code, out, err = run_main(
        ["--config", an_run.world.ablation_cfg_path, "--stage", "refit", "--dry-run"], capsys
    )
    assert code == 2 and stderr_json(err)["error"] == "config_invalid"  # the preview reads a CV run: --resume is needed
