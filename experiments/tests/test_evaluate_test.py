"""Preflight CLI tests of ``evaluate_test.py`` on the synthetic Phase 16 held-out world (16-11; D-03, D-07, D-10, D-27, D-40).

Every test that needs the world runs in a private copy under ``tmp_path`` (the ``heldout_world`` fixture, which also
activates ``real_dirs_unchanged``). Everything here is SYNTHETIC; nothing is a performance claim, and no test touches the
real ``data/eval_locks/``, ``experiments/runs/`` or a real test slide.
"""

from __future__ import annotations

import itertools
import json
import re
import shutil
from pathlib import Path

import evaluate_test
import heldout_world as hw
import yaml
from wsi_ai.evaluation.test_lock import access_count_line

REPO = Path(__file__).resolve().parents[2]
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


def prepare(world, *, name: str = hw.PLAN_NAME, commit: bool = True, **overrides) -> Path:
    """Write the world's plan (``qc_csv`` relative to the raw data dir), commit it into the tmp repo and install the protocol.

    ``write_run_manifest`` reads the protocol at ``<repo root>/experiments/configs/eval_protocol.yaml``; the tmp repo gets a
    byte copy of the world's protocol there (untracked, only the plan is committed).
    """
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
    assert "test_lock" in names and {i["status"] for i in pre["items"]} == {"pass"}

    manifest = hw.read_json(run_dir / "run_manifest.json")
    assert manifest["kind"] == "heldout" and manifest["status"] == "completed" and manifest["run_id"] == summary["run_id"]
    assert manifest["test_access_count"] == 0 and manifest["test_access"]["status"] == "locked"
    assert manifest["test_access"]["test_set_sha256"] == split_doc(world)["test"]["slide_ids_sha256"]
    assert manifest["config"]["sha256"] == hw.sha256_of(plan)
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
