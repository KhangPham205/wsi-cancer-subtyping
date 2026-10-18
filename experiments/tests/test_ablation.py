"""The Table-5 ablation CLI of Phase 9, first slice (09-18): config, materialisation, preflight and dry-run plan.

The synthetic cohort is the three-encoder sited world of ``site_cohort_fixtures.run_ablation_world``: 36 development
patients over 6 sites (+ 2 held-out sites), three synthetic caches per slide (resnet 12-d, ConvNeXtV2 8-d, Swin 8-d) on one
extraction, 3 folds x 2 repeats, 3 epochs, CPU. Nothing here is a performance claim.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
import run_ablation
import yaml
from site_cohort_fixtures import (
    ABLATION_VARIANTS,
    run_ablation_world,
)
from wsi_ai.runtime.paths import eval_locks_dir, experiments_runs_dir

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
