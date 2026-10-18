"""The Table-5 ablation CLI of Phase 9, first slice (09-18): config, materialisation, preflight and dry-run plan.

The synthetic cohort is the three-encoder sited world of ``site_cohort_fixtures.run_ablation_world``: 36 development
patients over 6 sites (+ 2 held-out sites), three synthetic caches per slide (resnet 12-d, ConvNeXtV2 8-d, Swin 8-d) on one
extraction, 3 folds x 2 repeats, 3 epochs, CPU. Nothing here is a performance claim.
"""

from __future__ import annotations

import copy
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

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

import cv_common
import run_ablation

REPO = Path(__file__).resolve().parents[2]
REAL_CONFIG = REPO / "experiments" / "configs" / "ablation_table5.yaml"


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
    assert cfg["sensitivity"]["patient_grouped"]["split_sha256"] is None  # filled by 09-23
    assert cfg["cv"]["split_sha256"] == "f3f3b5dd45e07e779da810e3d54a99971acddfdb7ffebaf7b1097ecb6a80fec5"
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
