"""Preflight CLI tests of ``evaluate_test.py`` on the synthetic Phase 16 held-out world (16-11; D-03, D-07, D-10, D-27, D-40).

Every test that needs the world runs in a private copy under ``tmp_path`` (the ``heldout_world`` fixture, which also
activates ``real_dirs_unchanged``). Everything here is SYNTHETIC; nothing is a performance claim, and no test touches the
real ``data/eval_locks/``, ``experiments/runs/`` or a real test slide.
"""

from __future__ import annotations

import csv
import hashlib
import itertools
import json
import re
import shutil
from pathlib import Path

import evaluate_test
import heldout_world as hw
import pytest
import yaml
from site_cohort_fixtures import CSV_COLUMNS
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
    assert list(pre["real_data_gates"]) == ["frozen_set", "registrations_v1_v5", "deployed_v4", "split_and_v0"]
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
    }
    for case, overrides in cases.items():
        plan = prepare(world, name=f"{case}.yaml", **overrides)
        payload = refused(plan, capsys, 3, "plan_protocol_mismatch")
        assert payload["message"], case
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


def test_allow_synthetic_fixture_refuses_real_dirs(real_dirs_unchanged, tmp_path, monkeypatch, capsys):
    """Fixture mode never runs against the checkout's data/ or experiments/runs/; it exits before creating anything."""
    real_locks = REPO / "data" / "eval_locks"
    monkeypatch.setenv("WSI_EVAL_LOCKS_DIR", str(real_locks))
    code, out, err = run_main(["--config", tmp_path / "plan.yaml", "--stage", "preflight", "--allow-synthetic-fixture"], capsys)
    assert code == 2 and stderr_json(err)["error"] == "config_invalid" and "real checkout" in stderr_json(err)["message"]
    assert not real_locks.exists()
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
    assert plan["cv_split_sha256"] == split_sha == frozen["cv_split_sha256"]
    assert plan["test_set_sha256"] == split["test"]["slide_ids_sha256"] == frozen["test_set_sha256"]
    assert plan["ablation_frozen_set_sha256"] == frozen_sha
    assert plan["members"]["deployed_model_id"] == frozen["deployed_model_id"]
    assert plan["members"]["frozen_variants"] == list(frozen["variants"])
    assert plan["ablation_run_id"] == frozen["ablation_run_id"] == "20261018-1435_ablation_6369376e"
    assert plan["attention"]["randomisation"]["levels"] == {"attention_head": "attention_uv", "encoder_and_head": "instance_encoder"}
    assert evaluate_test.plan_protocol_problems(plan, protocol) == []
    assert evaluate_test.plan_ref(REAL_PLAN, plan["eval_protocol"]).resolve() == REAL_PROTOCOL.resolve()
    assert evaluate_test.plan_ref(REAL_PLAN, plan["cv_split"]).resolve() == REAL_SPLIT.resolve()
