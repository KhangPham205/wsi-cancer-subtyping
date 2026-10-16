"""The Phase 7 cross-validation CLIs on SYNTHETIC site cohorts (07-08 starts this file; 07-13 and 07-17 append).

The synthetic cohort has 8 sites x 6 patients (3 LUAD + 3 LUSC, one slide each): 2 whole sites are the held-out
test and 6 sites are development, two per fold of a reduced 3-fold CV. Nothing here is a performance claim.
"""

from __future__ import annotations

import copy
import dataclasses
import hashlib
import json
import re
import shutil
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar

import pytest
import yaml
from site_cohort_fixtures import (
    TEMPLATE_PROTOCOL,
    TRAIN_DEFAULTS,
    make_v2_protocol,
    make_v3_protocol,
    run_cv_world,
    run_freeze_cli,
    synthetic_refit_block,
    write_frozen_protocol,
    write_v0_config,
)
from wsi_ai.evaluation.refit_rule import canonical_refit_block, refit_epochs
from wsi_ai.evaluation.test_lock import TestLock
from wsi_ai.features.feature_store import features_root
from wsi_ai.runtime.device import ResolvedDevice
from wsi_ai.runtime.paths import eval_locks_dir, experiments_runs_dir, gpu_lock_path
from wsi_ai.tasks.labels import patient_key
from wsi_ai.tasks.splits import assert_partitions_disjoint, load_cv_split
from wsi_ai.training.runner import TrainingDivergedError

import cv_common
import run_cv


#: A reduced bootstrap / permutation count for the in-process analysis of a finished CV run (diagnostic only).
SMALL = ["--n-boot", "100", "--probe-permutations", "10"]


def frozen_world_v1(tmp_path):
    """The D-17 world with its split frozen under protocol v1 (no pilot-G amendment yet)."""
    world = run_cv_world(tmp_path)
    done = run_freeze_cli(world)
    assert done.returncode == 0, done.stderr
    return world


def frozen_cv_world(tmp_path, **config_kwargs):
    """The D-17 world, frozen, amended to protocol v2 and with a SYNTHETIC-TESTED V0 config (cpu, lease off)."""
    world = frozen_world_v1(tmp_path)
    v2 = make_v2_protocol(world)
    world.v2 = v2
    world.cfg_path = write_v0_config(world, v2, **config_kwargs)
    return world


def cv_run_dirs(tmp_path) -> list[Path]:
    return sorted(p for p in tmp_path.iterdir() if p.is_dir() and "_cv_v0_" in p.name)


def run_main(args, capsys):
    """``run_cv.main`` in-process; returns ``(exit code, stdout, stderr)``."""
    code = run_cv.main([str(a) for a in args])
    out = capsys.readouterr()
    return code, out.out, out.err


def test_freeze_split_disjoint_pins_extractions_refuses_overwrite(tmp_path):
    world = run_cv_world(tmp_path)
    out = world.out
    assert out.parent == tmp_path / "splits" / "synthetic_site_task"

    done = run_freeze_cli(world)
    assert done.returncode == 0, done.stderr
    summary = json.loads(done.stdout)
    assert summary["honesty_level"] == "SYNTHETIC-TESTED"
    assert summary["n_outer_folds"] == 6 and summary["n_repeats"] == 2  # reduced D-13 shape, SYNTHETIC-TESTED only

    # the file and its Phase 5 sidecar sit under the (test-isolated) splits dir
    sidecar = out.with_name("cv_split_v1.json.sha256")
    assert out.is_file() and sidecar.is_file()
    raw = out.read_bytes()
    assert b"created_at" not in raw and b"SYNPAT-" not in raw  # no timestamp, no raw patient id

    # train / inner_val / val / test are disjoint at patient AND site level in every outer fold
    dataset = world.dataset
    split = load_cv_split(out, dataset)
    assert len(split.folds) == 6
    by_id = dataset.by_slide_id()
    for fold in split.folds:
        assert_partitions_disjoint(
            {"train": fold.train, "inner_val": fold.inner_val, "val": fold.val, "test": split.test},
            dataset, check_sites=False,
        )
        assert_partitions_disjoint(
            {"train+inner_val": (*fold.train, *fold.inner_val), "val": fold.val, "test": split.test},
            dataset, check_sites=True,
        )
    assert {by_id[s].site_id for s in split.test} == {"T00", "T01"}
    assert list(split.test) == world.test_ids
    document = json.loads(raw)
    assert set(document["test"]["patient_keys"]) == {patient_key(world.task_id, by_id[s].patient_id) for s in world.test_ids}

    # every slide has the extraction pin of the registry (and the newer decoy caches are not what is pinned)
    pins = document["extra"]["extraction_ids"]
    registry_pins = {s["slide_id"]: s["extraction_id"] for s in world.registry["slides"]}
    assert set(pins) == set(world.ids) and pins == registry_pins == world.pins
    assert world.decoys and all(pins[sid] != decoy["extraction_id"] for sid, decoy in world.decoys.items())
    assert document["extra"]["cohort_extractions_sha256"] == world.registry_sha

    # the run manifest lies under the (test-isolated) runs dir; created_at lives there, not in the split file
    manifest_path = tmp_path / "tcga_nsclc_cv_split_v1" / "run_manifest.json"
    manifest = json.loads(manifest_path.read_text())
    assert manifest["kind"] == "freeze_split" and manifest["honesty_level"] == "SYNTHETIC-TESTED"
    assert manifest["created_at"] and manifest["split"]["sha256"] == summary["split_sha256"]
    assert manifest["split"]["test_set_sha256"] == split.test_set_sha256
    assert manifest["provenance"]["cohort_extractions_sha256"] == world.registry_sha

    # a second write is refused (exit 3) and leaves the frozen file untouched
    again = run_freeze_cli(world)
    assert again.returncode == 3, again.stderr
    assert json.loads(again.stderr)["error"] == "split_exists"
    assert out.read_bytes() == raw
    assert run_freeze_cli(world, "--verify").returncode == 0


def test_run_cv_cv_mode_writes_units_oof_manifest(tmp_path, capsys):
    world = frozen_cv_world(tmp_path)
    code, out, err = run_main(["--config", world.cfg_path, *SMALL], capsys)
    assert code == 0, err[-3000:]
    summary = json.loads(out)  # stdout stays ONE json object although the analysis ran in process
    assert summary["honesty_level"] == "SYNTHETIC-TESTED" and summary["n_units"] == 6
    assert "REPORT.md" in summary["analysis"]["files"]
    # the fixture's pilot summary carries no fold AUCs, so repeat 0 is listed but nothing is compared or flagged
    (run_dir_repro,) = cv_run_dirs(tmp_path)
    repro = json.loads((run_dir_repro / "cv" / "reproducibility.json").read_text())
    assert repro["comparable"] is False and repro["flagged"] is False and repro["pilot_run_id"] == world.v2.pilot_dir.name
    assert [f["cv_auc"] is not None and f["pilot_auc"] is None for f in repro["folds"]] == [True, True, True]

    (run_dir,) = cv_run_dirs(tmp_path)
    assert run_dir.name.endswith("_cv_v0_" + hashlib.sha256(world.cfg_path.read_bytes()).hexdigest()[:8])
    assert (run_dir / "config.yaml").read_bytes() == world.cfg_path.read_bytes()
    assert (run_dir / "eval_protocol.yaml").read_bytes() == world.protocol_path.read_bytes()
    assert not list(run_dir.rglob("cv_split_v1.json*"))  # the split is verified by sha, never copied

    # 3 folds x 2 repeats: a report, OOF rows and a 1.1 checkpoint per unit
    for repeat in range(2):
        for fold in range(3):
            unit = run_dir / "cv" / f"fold_{fold}_rep_{repeat}"
            report = json.loads((unit / "report.json").read_text())
            assert report["schema"] == "cv-unit-report/1.0" and report["test"] == {"status": "locked"}
            assert (unit / "oof.jsonl").is_file()
            assert (unit / "checkpoint" / f"synthetic_v0_abmil__r{repeat}f{fold}" / "checkpoint.json").is_file()

    oof = [json.loads(line) for line in (run_dir / "cv" / "oof_predictions.jsonl").read_text().splitlines()]
    assert len(oof) == len(world.dev_ids) * 2
    assert all("patient_key" in row and "patient_id" not in row for row in oof)
    for repeat in range(2):
        assert sorted(r["slide_id"] for r in oof if r["repeat"] == repeat) == world.dev_ids  # once per repeat
    assert [(r["repeat"], r["fold"], r["slide_id"]) for r in oof] == sorted(
        (r["repeat"], r["fold"], r["slide_id"]) for r in oof
    )

    manifest = json.loads((run_dir / "run_manifest.json").read_text())
    split_sha = hashlib.sha256(world.out.read_bytes()).hexdigest()
    assert manifest["kind"] == "cv_v0" and manifest["honesty_level"] == "SYNTHETIC-TESTED"
    assert manifest["inputs"]["cv_split"]["sha256"] == split_sha
    assert manifest["inputs"]["cohort_extractions"]["sha256"] == world.registry_sha
    assert manifest["inputs"]["eval_protocol"]["sha256"] == world.v2.v2_sha
    assert manifest["split"]["sha256"] == split_sha and manifest["data"]["source"] == "cohort"
    assert manifest["test_ids_absent"] is True
    assert manifest["test_access_count"] == 0 and manifest["test_lock"]["access_count_after"] == 0
    assert manifest["units"]["total"] == 6 and len(manifest["units"]["completed"]) == 6
    assert manifest["gpu_lease"]["mode"] == "not_required"

    # nothing in the run dir names a held-out slide or patient (D-03(e))
    text = "".join(p.read_text(errors="replace") for p in run_dir.rglob("*") if p.is_file() and p.suffix != ".pt")
    for sid in world.test_ids:
        assert sid not in text
    for sample in world.dataset.samples:
        if sample.split == "test":
            assert patient_key(world.task_id, sample.patient_id) not in text

    # the pinned extraction was used, not the newer decoy cache of two slides
    used: dict[str, str] = {}
    for report_path in run_dir.glob("cv/fold_*_rep_*/report.json"):
        used.update(json.loads(report_path.read_text())["feature_selection"]["feature_ids"])
    assert world.decoys and used
    for sid, feature_id in used.items():
        assert feature_id == world.features[sid]
        if sid in world.decoys:
            assert feature_id != world.decoys[sid]["feature_id"]


# ---------------------------------------------------------------- Task 2: pre-registration, lock key, exit codes
def stderr_json(text: str) -> dict:
    return json.loads(text.strip().splitlines()[-1])


def test_cv_refuses_v1_protocol_or_bad_amendment(tmp_path, capsys):
    world = frozen_world_v1(tmp_path)
    code, _, err = run_main(["--config", write_v0_config(world)], capsys)  # protocol still v1
    assert code == 2 and "v2" in err and not cv_run_dirs(tmp_path)

    v2 = make_v2_protocol(world)
    # a v2 whose cv.seed was edited is not the pilot run's v1 plus one amendment
    edited = yaml.safe_load(v2.path.read_text())
    edited["cv"]["seed"] = 1400
    edited_path = tmp_path / "edited_protocol.yaml"
    edited_path.write_text(yaml.safe_dump(edited, sort_keys=False))
    cfg = write_v0_config(world, SimpleNamespace(path=edited_path, shared_path=v2.shared_path), name="edited.yaml")
    code, _, err = run_main(["--config", cfg], capsys)
    assert code == 3 and "amendment" in err and not cv_run_dirs(tmp_path)

    # a shared-hparams file whose learning rate differs from v2
    shared = yaml.safe_load(v2.shared_path.read_text())
    shared["learning_rate"] = 5e-4
    other = tmp_path / "shared_other.yaml"
    other.write_text(yaml.safe_dump(shared, sort_keys=False))
    cfg = write_v0_config(world, SimpleNamespace(path=v2.path, shared_path=other), name="shared.yaml")
    code, _, err = run_main(["--config", cfg], capsys)
    assert code == 3 and "learning_rate" in err and not cv_run_dirs(tmp_path)

    # an edited copy of the training defaults no longer matches training_defaults_sha256
    defaults = tmp_path / "train_defaults_edited.yaml"
    defaults.write_text(TRAIN_DEFAULTS.read_text() + "\n# edited\n")
    cfg = write_v0_config(world, v2, name="defaults.yaml", training_defaults=str(defaults))
    code, _, err = run_main(["--config", cfg], capsys)
    assert code == 3 and "training_defaults_sha256" in err and not cv_run_dirs(tmp_path)

    # an amendment recorded for another frozen split is refused too
    record_edit = yaml.safe_load(v2.path.read_text())
    assert record_edit["amendments"][0]["cv_split_sha256"] == v2.split_sha


def test_run_cv_refuses_test_in_eval_sets(tmp_path, capsys, monkeypatch):
    world = frozen_cv_world(tmp_path)
    real_load = cv_common.load_cv_inputs

    def inject(cfg, cfg_path):
        inputs = real_load(cfg, cfg_path)
        first = inputs.split.folds[0]
        poisoned = dataclasses.replace(first, val=(*first.val, inputs.test_ids[0]))
        inputs.split = dataclasses.replace(inputs.split, folds=(poisoned, *inputs.split.folds[1:]))
        return inputs

    monkeypatch.setattr(cv_common, "load_cv_inputs", inject)
    code, _, err = run_main(["--config", world.cfg_path], capsys)
    assert code == 4, err[-2000:]
    payload = stderr_json(err)
    assert payload["error"] == "test_access_refused" and payload["reason_code"] == "test_id_in_training_sets"
    assert not list(tmp_path.rglob("report.json")) and not any(sid in err for sid in world.test_ids)


def test_missing_features_exit_6(tmp_path, capsys):
    world = frozen_cv_world(tmp_path)
    sid = min(world.decoys)  # this slide also has a NEWER cache of another extraction: the pin still decides
    shutil.rmtree(features_root(world.processed, sid) / world.features[sid])
    code, out, err = run_main(["--config", world.cfg_path], capsys)
    assert code == 6, err[-2000:]
    payload = stderr_json(err)
    assert payload["error"] == "missing_features" and payload["n_missing"] == 1
    assert sid not in err and not cv_run_dirs(tmp_path) and "Training" not in out


def test_lease_off_requires_cpu_device(tmp_path, capsys):
    world = frozen_cv_world(tmp_path, device="cuda", lease=False)
    code, _, err = run_main(["--config", world.cfg_path], capsys)
    assert code == 2 and "lease" in err.lower() and not cv_run_dirs(tmp_path)


def test_run_dir_outside_runs_root_refused(tmp_path, capsys):
    world = frozen_cv_world(tmp_path)
    elsewhere = tmp_path.parent / f"elsewhere_{tmp_path.name}"
    elsewhere.mkdir()
    try:
        for target in (elsewhere, tmp_path / "nested" / "run", "../escape"):
            code, _, err = run_main(["--config", world.cfg_path, "--resume", target], capsys)
            assert code == 2, err[-1000:]
            assert stderr_json(err)["error"] == "config"
    finally:
        elsewhere.rmdir()
    assert not cv_run_dirs(tmp_path)


def _lock_line(out: str) -> str:
    (line,) = [ln for ln in out.splitlines() if "test_lock:" in ln]
    return line.split("test_lock:", 1)[1].strip()


def test_preflight_lock_key_is_test_set_sha256(tmp_path, capsys):
    """XR-01: the held-out lock is keyed by test.slide_ids_sha256, never by the split file sha."""
    world = frozen_cv_world(tmp_path)
    doc = json.loads(world.out.read_text())
    test_sha = doc["test"]["slide_ids_sha256"]
    split_sha = hashlib.sha256(world.out.read_bytes()).hexdigest()
    expected = f"$WSI_EVAL_LOCKS_DIR/{world.task_id}/{test_sha}.json key=test_set_sha256 access_count=0"

    code, out, err = run_main(["--config", world.cfg_path, "--preflight"], capsys)
    assert code == 0, out + err
    assert all(line.startswith(("PASS", "FAIL")) for line in out.splitlines() if line.strip())
    assert _lock_line(out) == expected
    assert f"gpu_lock: {gpu_lock_path()}" in out and "gpu_holder: none" in out
    assert "no lock file named after the split sha" in out and not list(eval_locks_dir().rglob("*"))

    # (a) another split of the same dataset: a different repeat-1 seed changes the dev folds and the file sha
    def reseed(data):
        data["cv"]["seed"] = 1400
        data["cv"]["refit"]["seed"] = 1400

    alt_protocol = write_frozen_protocol(tmp_path / "alt_protocol.yaml", world.task_path, reduced=True, tweak=reseed)
    alt_world = copy.copy(world)
    alt_world.protocol_path = alt_protocol
    alt_out = world.out.with_name("cv_split_alt.json")
    done = run_freeze_cli(alt_world, "--out", str(alt_out))
    assert done.returncode == 0, done.stderr
    alt_doc = json.loads(alt_out.read_text())
    assert alt_doc["test"]["slide_ids_sha256"] == test_sha
    assert alt_doc["repeats"][1]["folds"] != doc["repeats"][1]["folds"]  # the dev folds really differ
    # (b) the same split re-serialised with another key order
    reorder_out = world.out.with_name("cv_split_reordered.json")
    reorder_out.write_text(json.dumps(doc, sort_keys=True, indent=1))
    assert reorder_out.read_bytes() != world.out.read_bytes()
    variants = {}
    for name, path in (("alt", alt_out), ("reordered", reorder_out)):
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        assert sha != split_sha
        cfg = write_v0_config(
            world, world.v2, name=f"{name}.yaml",
            tweak=lambda c, path=path, sha=sha: c["cv"].update(split_file=str(path), split_sha256=sha),
        )
        code, out, _ = run_main(["--config", cfg, "--preflight"], capsys)
        assert code == 3  # these splits are not the one the amendment recorded, but the lock line is unaffected
        assert _lock_line(out) == expected
        variants[name] = (cfg, sha)

    # a planted lock named after the split-FILE sha is a legacy key: preflight and CV mode exit 3
    lock = TestLock.from_cv_split_dict(doc)
    legacy = lock.path.with_name(f"{split_sha}.json")
    legacy.parent.mkdir(parents=True, exist_ok=True)
    legacy.write_text("{}")
    code, out, _ = run_main(["--config", world.cfg_path, "--preflight"], capsys)
    assert code == 3 and any(ln.startswith("FAIL legacy_lock") for ln in out.splitlines())
    code, _, err = run_main(["--config", world.cfg_path], capsys)
    assert code == 3 and "legacy" in err
    legacy.unlink()

    # after a Phase 5 access on that key, every variant reads count 1 on the same path, and CV mode refuses
    grant = lock.acquire(
        subject={"checkpoint_sha256s": ["0" * 64]}, subject_kind="checkpoint_set", run_id="xr01-test",
        honesty_level="SYNTHETIC-TESTED", confirm_first_access=True,
    )
    assert grant.test_access_count == 1
    expected_after = expected.replace("access_count=0", "access_count=1")
    code, out, _ = run_main(["--config", world.cfg_path, "--preflight"], capsys)
    assert code == 4 and _lock_line(out) == expected_after
    for cfg, _sha in variants.values():
        _, out, _ = run_main(["--config", cfg, "--preflight"], capsys)
        assert _lock_line(out) == expected_after
    code, _, err = run_main(["--config", world.cfg_path], capsys)
    assert code == 4 and stderr_json(err)["error"] == "test_access_refused" and not cv_run_dirs(tmp_path)

    # nothing under the lock directory is named after a split-file sha
    names = {p.name for p in (eval_locks_dir() / world.task_id).iterdir()}
    assert f"{test_sha}.json" in names
    shas = {split_sha, *(sha for _, sha in variants.values())}
    assert not any(name.startswith(sha) for name in names for sha in shas)


def test_run_cv_gpu_busy_exit_5_distinct_from_missing_features_exit_6(tmp_path, capsys):
    """XR-12: a busy GPU is exit 5 {gpu_busy} and never trains on the CPU; a missing pinned cache is exit 6."""
    from wsi_ai.runtime.gpu_lease import GpuLease

    world = frozen_cv_world(tmp_path, device="cuda", lease="auto")
    lease = GpuLease(gpu_lock_path(), holder_kind="cli", holder_id="test_holder", purpose="test")
    lease.acquire(0.0)
    try:
        code, out, err = run_main(["--config", world.cfg_path, "--lease-wait-s", "0.3"], capsys)
    finally:
        lease.release()
    assert code == 5, err[-2000:]
    payload = stderr_json(err)
    assert payload["error"] == "gpu_busy" and payload["reason"] == "lease_timeout" and payload["message"]
    assert not list(tmp_path.rglob("report.json")) and "Training" not in out and "Training" not in err

    sid = min(world.decoys)
    shutil.rmtree(features_root(world.processed, sid) / world.features[sid])
    code, _, err = run_main(["--config", world.cfg_path, "--lease-wait-s", "0.3"], capsys)
    assert code == 6
    payload = stderr_json(err)
    assert payload["error"] == "missing_features" and payload["n_missing"] == 1 and sid not in err


def test_check_protocol_reports_shas(tmp_path, capsys):
    world = frozen_cv_world(tmp_path)
    code, out, err = run_main(["--config", world.cfg_path, "--check-protocol"], capsys)
    assert code == 0, out + err
    assert f"protocol_sha256: {world.v2.v2_sha}" in out
    assert "PASS training_defaults" in out and "PASS cv_config: from_protocol_cv: 3 folds x 2 repeats" in out
    assert "PASS amendment" in out and "PASS shared_hparams" in out
    defaults = tmp_path / "defaults_copy.yaml"
    defaults.write_text(TRAIN_DEFAULTS.read_text() + "\n# edited\n")
    cfg = write_v0_config(world, world.v2, name="bad_defaults.yaml", training_defaults=str(defaults))
    code, out, _ = run_main(["--config", cfg, "--check-protocol"], capsys)
    assert code == 3 and "FAIL training_defaults" in out


def test_check_protocol_v1_is_pending_and_template_exits_2(tmp_path, capsys):
    world = frozen_world_v1(tmp_path)
    code, out, _ = run_main(["--config", write_v0_config(world), "--check-protocol"], capsys)
    assert code == 0 and "pilot-G amendment is still pending" in out
    # the preflight of the pilot-G state accepts v1 (pilot G needs the pin, the unamended protocol and a clean lock)
    code, out, _ = run_main(["--config", write_v0_config(world), "--preflight", "--pilot-g"], capsys)
    assert code == 0 and "PASS protocol[pilot_g]" in out
    # CV mode needs v2
    code, out, _ = run_main(["--config", write_v0_config(world), "--preflight"], capsys)
    assert code == 2 and "FAIL protocol[cv]" in out
    # a template protocol (the byte-copy fixture; the live file is frozen since 07-02) is not a frozen protocol: exit 2
    template = TEMPLATE_PROTOCOL
    cfg = write_v0_config(world, SimpleNamespace(path=template, shared_path=tmp_path / "none.yaml"), name="template.yaml")
    code, out, _ = run_main(["--config", cfg, "--check-protocol"], capsys)
    assert code == 2 and "FAIL protocol" in out


def test_real_cohort_requires_recipe_and_committed_files(tmp_path, monkeypatch):
    """T-07-47: a real cohort run needs the paper recipe unchanged and tracked, clean pre-registration files."""
    world = frozen_cv_world(tmp_path)
    cfg = cv_common.load_cv_config(world.cfg_path)
    inputs = dataclasses.replace(cv_common.load_cv_inputs(cfg, world.cfg_path), real=True)
    monkeypatch.setattr(cv_common, "verify_cv_mapping", lambda *a, **k: None)  # the reduced synthetic shape
    with pytest.raises(cv_common.CliError) as err:
        cv_common.check_preregistration("cv", inputs, cfg, world.cfg_path)
    assert err.value.code == 2 and "train_paper_defaults" in str(err.value)  # epochs, tiny model, ...
    monkeypatch.setattr(cv_common, "recipe_problems", lambda _inputs: [])
    monkeypatch.setattr(cv_common, "git_tracked_and_clean", lambda _path: False)
    with pytest.raises(cv_common.CliError) as err:
        cv_common.check_preregistration("cv", inputs, cfg, world.cfg_path)
    assert err.value.code == 2 and "tracked by git" in str(err.value)
    monkeypatch.setattr(cv_common, "git_tracked_and_clean", lambda _path: True)
    assert cv_common.check_preregistration("cv", inputs, cfg, world.cfg_path)["protocol_version"] == 2
    # the pilot-G mode needs the unamended v1: the v2 world refuses
    with pytest.raises(cv_common.CliError) as err:
        cv_common.check_preregistration("pilot_g", inputs, cfg, world.cfg_path)
    assert err.value.code == 2


def test_git_tracked_and_clean_uses_fixed_argv(tmp_path):
    assert cv_common.git_tracked_and_clean(TRAIN_DEFAULTS) is True
    assert cv_common.git_tracked_and_clean(tmp_path / "outside.yaml") is False
    assert cv_common.git_tracked_and_clean(TRAIN_DEFAULTS.parent / "no_such_file.yaml") is False


# ---------------------------------------------------------------- Task 3: lease, divergence, resume, recipe
class SpyLease:
    """A stand-in for the Phase 5 ``GpuLease`` that records the calls ``gpu_session`` and ``run_cv`` make."""

    events: ClassVar[list] = []

    def __init__(self, lock_path=None, *, holder_kind, holder_id, purpose, job_type=None):
        self.purpose = purpose
        self._held = False
        self.waited_s = 0.0

    @property
    def held(self) -> bool:
        return self._held

    def acquire(self, timeout_s=0.0, *, poll_s=0.5, on_wait=None):
        SpyLease.events.append(("acquire", self.purpose))
        self._held = True
        return self

    def update_holder(self, *, progress=None):
        SpyLease.events.append(("update_holder", progress))

    def release(self):
        SpyLease.events.append(("release",))
        self._held = False


def test_run_cv_holds_one_lease_per_invocation(tmp_path, capsys, monkeypatch):
    from wsi_ai.runtime import gpu_session as gpu_session_module

    SpyLease.events = []
    monkeypatch.setattr(gpu_session_module, "GpuLease", SpyLease)
    monkeypatch.setattr(
        gpu_session_module, "unload_ollama_models",
        lambda _host=None: SimpleNamespace(reachable=False, loaded_before=(), unloaded=(), foreign=()),
    )
    monkeypatch.setattr(
        gpu_session_module, "check_cuda_headroom",
        lambda min_free, device_index=0: SimpleNamespace(
            measured=False, free_bytes=None, required_bytes=min_free
        ),
    )
    monkeypatch.setattr(gpu_session_module, "release_cuda_memory", lambda: None)
    # the training device is "cuda" (so the lease is required) but no GPU exists here: train on the CPU
    monkeypatch.setattr(
        "wsi_ai.training.trainer.resolve_device",
        lambda preference="auto": ResolvedDevice(requested=preference, device="cpu", name="cpu", total_memory_bytes=None),
    )
    world = frozen_cv_world(tmp_path, device="cuda", lease="auto")
    code, _, err = run_main(["--config", world.cfg_path, "--folds", "0"], capsys)  # 2 units: fold 0 of 2 repeats
    assert code == 0, err[-3000:]
    assert SpyLease.events == [
        ("acquire", "cv_training"),
        ("update_holder", {"done": 1, "total": 2}),
        ("update_holder", {"done": 2, "total": 2}),
        ("release",),
    ]
    (run_dir,) = cv_run_dirs(tmp_path)
    manifest = json.loads((run_dir / "run_manifest.json").read_text())
    assert manifest["gpu_lease"]["mode"] == "per_invocation" and manifest["gpu_lease"]["hold_s"] >= 0
    assert manifest["units"]["total"] == 6 and len(manifest["units"]["completed"]) == 2


def test_run_cv_diverged_unit_exit_1(tmp_path, capsys, monkeypatch):
    world = frozen_cv_world(tmp_path)
    real_unit = run_cv.run_cv_unit

    def diverging(spec, ctx, **kwargs):
        if (spec.repeat, spec.fold) == (0, 1):
            raise TrainingDivergedError("training")
        return real_unit(spec, ctx, **kwargs)

    monkeypatch.setattr(run_cv, "run_cv_unit", diverging)
    code, out, err = run_main(["--config", world.cfg_path], capsys)
    assert code == 1, err[-3000:]
    payload = stderr_json(err)
    assert payload["error"] == "training_diverged" and payload["n_failed"] == 1
    assert payload["units"] == [{"repeat": 0, "fold": 1, "status": "diverged", "stage": "training"}]
    assert json.loads(out)["n_failed"] == 1  # the run summary is still printed

    (run_dir,) = cv_run_dirs(tmp_path)
    failure = json.loads((run_dir / "cv" / "fold_1_rep_0" / "failure.json").read_text())
    assert failure == {"status": "diverged", "stage": "training", "unit": {"repeat": 0, "fold": 1}}
    assert not (run_dir / "cv" / "fold_1_rep_0" / "report.json").exists()
    finished = sorted(p.parent.name for p in run_dir.glob("cv/fold_*_rep_*/report.json"))
    assert len(finished) == 5 and "fold_1_rep_0" not in finished  # the other units completed
    manifest = json.loads((run_dir / "run_manifest.json").read_text())
    assert manifest["status"] == "units_failed" and manifest["test_ids_absent"] is True
    assert manifest["units"]["failed"] == payload["units"] and len(manifest["units"]["completed"]) == 5

    # --resume retries the failed unit (and only it) and clears its failure record
    assert not (run_dir / "REPORT.md").exists() and not (run_dir / "cv" / "reproducibility.json").exists()  # incomplete
    monkeypatch.setattr(run_cv, "run_cv_unit", real_unit)
    before = {p: p.stat().st_mtime_ns for p in run_dir.glob("cv/fold_*_rep_*/report.json")}
    code, out, err = run_main(["--config", world.cfg_path, "--resume", run_dir, *SMALL], capsys)
    assert code == 0, err[-3000:]
    assert (run_dir / "cv" / "fold_1_rep_0" / "report.json").is_file()
    assert not (run_dir / "cv" / "fold_1_rep_0" / "failure.json").exists()
    assert all(p.stat().st_mtime_ns == t for p, t in before.items())
    manifest = json.loads((run_dir / "run_manifest.json").read_text())
    assert manifest["status"] == "completed" and manifest["units"]["failed"] == []
    assert len(manifest["units"]["completed"]) == 6 and len(manifest["units"]["resumed"]) == 5


def test_resume_skips_completed_units(tmp_path, capsys):
    world = frozen_cv_world(tmp_path)
    code, _, err = run_main(["--config", world.cfg_path, "--folds", "0"], capsys)
    assert code == 0, err[-2000:]
    (run_dir,) = cv_run_dirs(tmp_path)
    assert sorted(p.parent.name for p in run_dir.glob("cv/fold_*_rep_*/report.json")) == ["fold_0_rep_0", "fold_0_rep_1"]
    first = {p: p.stat().st_mtime_ns for p in run_dir.glob("cv/fold_0_rep_*/report.json")}
    assert len((run_dir / "cv" / "oof_predictions.jsonl").read_text().splitlines()) < 2 * len(world.dev_ids)
    assert not (run_dir / "REPORT.md").exists() and not (run_dir / "cv" / "summary.json").exists()  # incomplete: no analysis
    manifest = json.loads((run_dir / "run_manifest.json").read_text())
    assert manifest["units"]["total"] == 6 and len(manifest["units"]["completed"]) == 2

    code, out, err = run_main(["--config", world.cfg_path, "--resume", run_dir, *SMALL], capsys)
    assert code == 0, err[-2000:]
    assert json.loads(out)["n_resumed_skipped"] == 2
    assert (run_dir / "REPORT.md").is_file() and (run_dir / "cv" / "reproducibility.json").is_file()  # now complete
    assert all(p.stat().st_mtime_ns == t for p, t in first.items())  # fold 0 was not retrained
    assert len(list(run_dir.glob("cv/fold_*_rep_*/report.json"))) == 6
    oof = [json.loads(line) for line in (run_dir / "cv" / "oof_predictions.jsonl").read_text().splitlines()]
    for repeat in range(2):
        assert sorted(r["slide_id"] for r in oof if r["repeat"] == repeat) == world.dev_ids
    manifest = json.loads((run_dir / "run_manifest.json").read_text())
    assert len(manifest["units"]["completed"]) == 6 and len(manifest["units"]["resumed"]) == 2
    assert manifest["test_ids_absent"] is True
    assert len(cv_run_dirs(tmp_path)) == 1  # resumed in place, no second run directory

    # another config sha cannot continue this run directory
    other = write_v0_config(world, world.v2, name="other_epochs.yaml", epochs=5)
    code, _, err = run_main(["--config", other, "--resume", run_dir], capsys)
    assert code == 3 and "sha" in err


def test_v0_config_training_matches_paper_defaults():
    configs = Path(__file__).resolve().parents[1] / "configs"
    cfg = cv_common.load_cv_config(configs / "tcga_nsclc_v0_cv.yaml")
    defaults = yaml.safe_load((configs / "train_paper_defaults.yaml").read_text())
    training = dict(cfg["training"])
    assert training.pop("device") == "cuda"
    assert training == defaults["training"]
    assert cfg["model"] == defaults["model"]
    assert "learning_rate" not in cfg["training"] and "lr" not in cfg["training"]
    assert cfg["lease"] == {"enabled": "auto", "wait_s": 1800}
    # 07-02 pinned the frozen split's sha (the split file itself is git-ignored, so only the shape is asserted here)
    assert re.fullmatch(r"[0-9a-f]{64}", cfg["cv"]["split_sha256"]) and cfg["test_policy"] == "locked"
    assert (cfg["run_kind"], cfg["variant"], cfg["provenance"]) == ("cv", "V0", "trained_on_labeled_data")
    assert cfg["missing_features"] == "error"
    assert cfg["features"]["encoder_id"] == "resnet50_trunc_imagenet"
    # the protocol's training_defaults names the same file the config references
    assert cfg["training_defaults"] == "train_paper_defaults.yaml"
    assert yaml.safe_load((configs / "eval_protocol.yaml").read_text())["training_defaults"] == cfg["training_defaults"]


def test_learning_rate_key_and_skip_refused_exit_2(tmp_path, capsys):
    world = frozen_cv_world(tmp_path)
    for name, tweak, needle in (
        ("lr.yaml", lambda c: c["training"].update(learning_rate=1e-4), "learning_rate"),
        ("skip.yaml", lambda c: c.update(provenance="trained_on_labeled_data", missing_features="skip"), "skip"),
        ("policy.yaml", lambda c: c.update(test_policy="evaluate"), "locked"),
    ):
        cfg = write_v0_config(world, world.v2, name=name, tweak=tweak)
        code, _, err = run_main(["--config", cfg], capsys)
        assert code == 2 and needle in err
    code, _, err = run_main(["--config", world.cfg_path, "--folds", "7"], capsys)
    assert code == 2 and "--folds" in err
    code, _, err = run_main(["--config", world.cfg_path, "--repeats", "x"], capsys)
    assert code == 2 and "--repeats" in err
    assert not cv_run_dirs(tmp_path)


def test_real_run_with_null_split_pin_exits_2(tmp_path, capsys, monkeypatch):
    """A TRAINED-ON-REAL run needs the split sha pinned in the committed config (T-07-48)."""
    world = frozen_cv_world(tmp_path)
    monkeypatch.setattr(cv_common, "is_real_cohort", lambda _task: True)
    cfg = write_v0_config(
        world, world.v2, name="real.yaml", split_sha256=None, provenance="trained_on_labeled_data"
    )
    code, _, err = run_main(["--config", cfg], capsys)
    assert code == 2 and "split_sha256" in err and not cv_run_dirs(tmp_path)
    # a pin that does not match the file is an integrity failure
    cfg = write_v0_config(
        world, world.v2, name="wrongpin.yaml", split_sha256="0" * 64, provenance="trained_on_labeled_data"
    )
    code, _, err = run_main(["--config", cfg], capsys)
    assert code == 3 and "pin" in err


# ---------------------------------------------------------------- 07-17 Task 1: pilot G (D-12, D-18)
def pilot_run_dirs(tmp_path) -> list[Path]:
    return sorted(p for p in tmp_path.iterdir() if p.is_dir() and "_pilot_g_v0_" in p.name)


def run_pilot(tmp_path, capsys):
    """Freeze the synthetic world under protocol v1 and run pilot G on it; returns ``(world, cfg, code, out, err)``."""
    world = frozen_world_v1(tmp_path)
    cfg = write_v0_config(world)
    code, out, err = run_main(["--config", cfg, "--pilot-g"], capsys)
    return world, cfg, code, out, err


def test_pilot_g_rule_and_record_v2(tmp_path, capsys):
    from wsi_ai.evaluation.protocol import (
        check_amendment,
        check_shared_hparams,
        select_learning_rate,
    )

    world, cfg, code, out, err = run_pilot(tmp_path, capsys)
    assert code == 0, err[-3000:]
    summary = json.loads(out)
    assert summary["honesty_level"] == "SYNTHETIC-TESTED" and summary["n_units"] == 6 and summary["n_failed"] == 0
    (pilot,) = pilot_run_dirs(tmp_path)
    assert summary["run_id"] == pilot.name

    # pilot-g/1.0: both grid lrs, 3 fold AUCs each, the pre-registered choice and the honest label
    data = json.loads((pilot / "pilot_g.json").read_text())
    protocol = yaml.safe_load(world.protocol_path.read_text())
    lr_selection = protocol["lr_selection"]
    assert data["schema"] == "pilot-g/1.0" and data["run_id"] == pilot.name
    assert data["label"] == "lr-selection pilot (repeat 0) — not a performance estimate"
    assert sorted(float(k) for k in data["per_lr"]) == sorted(lr_selection["grid"])
    for entry in data["per_lr"].values():
        assert len(entry["fold_auc"]) == 3 and entry["n_undefined"] == 0 and entry["folds"] == [0, 1, 2]
        assert {"mean", "epoch_seconds", "load_share", "epochs_run", "best_epoch", "unit_seconds"} <= set(entry)
        assert set(entry["epoch_seconds"]) == {"median", "p90"} and len(entry["epochs_run"]) == 3
        assert len(entry["best_epoch"]) == 3 and len(entry["unit_seconds"]) == 3
        assert entry["load_share"] is not None and 0.0 <= entry["load_share"] <= 1.0
    expected = select_learning_rate(lr_selection, {float(k): v["fold_auc"] for k, v in data["per_lr"].items()})
    assert data["chosen_lr"] == expected["chosen_lr"] and data["tie"] == expected["tie"]
    assert data["delta"] == pytest.approx(expected["delta"]) and data["rule"] == expected["rule"]
    assert set(data["projection"]) >= {"v0_cv_hours", "refit_hours", "phase9_hours", "median_unit_seconds"}
    median_unit = data["projection"]["median_unit_seconds"]
    n_cv_units = 6  # the reduced synthetic split: 3 folds x 2 repeats (the real cohort: 15)
    assert data["projection"]["v0_cv_hours"] == pytest.approx(n_cv_units * median_unit / 3600)
    assert data["projection"]["phase9_hours"] == pytest.approx(126 * median_unit * 1.5 / 3600)
    split_bytes = world.out.read_bytes()
    assert data["cv_split_sha256"] == hashlib.sha256(split_bytes).hexdigest()
    assert data["test_set_sha256"] == json.loads(split_bytes)["test"]["slide_ids_sha256"]

    # the run: manifest kind pilot_g_v0, byte copies, 2 lrs x 3 folds of repeat 0 as units, no REPORT.md
    manifest = json.loads((pilot / "run_manifest.json").read_text())
    assert manifest["kind"] == "pilot_g_v0" and manifest["honesty_level"] == "SYNTHETIC-TESTED"
    assert manifest["test_ids_absent"] is True and manifest["test_access_count"] == 0
    assert manifest["units"]["total"] == 6 and len(manifest["units"]["completed"]) == 6
    assert manifest["learning_rate"] == data["chosen_lr"]
    assert (pilot / "config.yaml").read_bytes() == Path(cfg).read_bytes()
    assert (pilot / "eval_protocol.yaml").read_bytes() == world.protocol_path.read_bytes()
    assert not (pilot / "REPORT.md").exists() and not list(pilot.rglob("cv_split_v1.json*"))
    for i in range(2):
        for fold in range(3):
            unit = pilot / "pilot_g" / f"lr{i}" / f"fold_{fold}_rep_0"
            assert (unit / "report.json").is_file()
            assert (unit / "checkpoint" / f"synthetic_v0_abmil__pg{i}_r0f{fold}" / "checkpoint.json").is_file()
    assert not cv_run_dirs(tmp_path)  # a pilot is not a CV run

    # nothing in the pilot run names a held-out slide or patient
    text = "".join(p.read_text(errors="replace") for p in pilot.rglob("*") if p.is_file() and p.suffix != ".pt")
    assert not any(sid in text for sid in world.test_ids)

    # --- second half (07-17 Task 2): --record-pilot-g writes amendment v2 + the shared-hparams file
    code, out, err = run_main(["--config", cfg, "--record-pilot-g", pilot], capsys)
    assert code == 0, err[-3000:]
    recorded = json.loads(out)
    v2 = yaml.safe_load(world.protocol_path.read_text())
    assert v2["protocol_version"] == 2 and v2["shared_hparams"]["learning_rate"] == data["chosen_lr"]
    (amendment,) = v2["amendments"]
    assert amendment["cv_split_sha256"] == data["cv_split_sha256"] and amendment["test_set_sha256"] == data["test_set_sha256"]
    assert amendment["pilot_run_id"] == pilot.name and v2["shared_hparams"]["pilot_run_id"] == pilot.name
    shared_path = world.tmp / "shared_hparams.yaml"
    shared = yaml.safe_load(shared_path.read_text())
    v2_sha = hashlib.sha256(world.protocol_path.read_bytes()).hexdigest()
    assert shared["learning_rate"] == v2["shared_hparams"]["learning_rate"] and shared["eval_protocol_sha256"] == v2_sha
    assert recorded["check_amendment"] == [] and recorded["v2_sha256"] == v2_sha
    assert recorded["shared_hparams_sha256"] == hashlib.sha256(shared_path.read_bytes()).hexdigest()
    assert recorded["learning_rate"] == data["chosen_lr"] and "commit" in recorded["reminder"]
    assert check_amendment(yaml.safe_load((pilot / "eval_protocol.yaml").read_text()), v2) == []
    assert check_shared_hparams(v2, shared_path, protocol_sha256=v2_sha) == []
    assert "commit eval_protocol.yaml and the shared-hparams file together" in err

    # a second record is refused (the protocol is amended already); the files stay as they were
    before = (world.protocol_path.read_bytes(), shared_path.read_bytes())
    code, _, err = run_main(["--config", cfg, "--record-pilot-g", pilot], capsys)
    assert code == 2 and "amended" in err
    assert (world.protocol_path.read_bytes(), shared_path.read_bytes()) == before

    # a pilot run directory outside the runs root is refused (exit 2)
    elsewhere = tmp_path.parent / f"elsewhere_{tmp_path.name}"
    elsewhere.mkdir()
    try:
        for target in (elsewhere, "../escape"):
            code, _, err = run_main(["--config", cfg, "--record-pilot-g", target], capsys)
            assert code == 2 and stderr_json(err)["error"] == "config"
    finally:
        elsewhere.rmdir()


def test_pilot_g_requires_v1(tmp_path, capsys):
    world = frozen_cv_world(tmp_path)  # protocol v2 (its fake pilot run dir is the only pilot dir)
    before = pilot_run_dirs(tmp_path)
    code, _, err = run_main(["--config", world.cfg_path, "--pilot-g"], capsys)
    assert code == 2 and "v1" in err
    assert pilot_run_dirs(tmp_path) == before and not cv_run_dirs(tmp_path)
    assert not list(tmp_path.rglob("report.json"))


def test_pilot_g_refuses_resume_and_unit_subsets(tmp_path, capsys):
    world = frozen_world_v1(tmp_path)
    cfg = write_v0_config(world)
    for extra in (["--folds", "0"], ["--repeats", "0"], ["--resume", tmp_path / "20260101-0000_pilot_g_v0_aaaaaaaa"]):
        code, _, err = run_main(["--config", cfg, "--pilot-g", *extra], capsys)
        assert code == 2, err[-1000:]
    with pytest.raises(SystemExit) as usage:  # argparse: the two modes are mutually exclusive (usage error, exit 2)
        run_cv.main(["--config", str(cfg), "--pilot-g", "--record-pilot-g", str(tmp_path)])
    assert usage.value.code == 2
    capsys.readouterr()
    for extra in (["--preflight"], ["--check-protocol"], ["--folds", "0"], ["--repeats", "0"]):
        code, _, err = run_main(["--config", cfg, "--record-pilot-g", tmp_path, *extra], capsys)
        assert code == 2, err[-1000:]
    assert not pilot_run_dirs(tmp_path) and not list(tmp_path.rglob("report.json"))


def test_pilot_g_undefined_mean_exit_2(tmp_path, capsys, monkeypatch):
    world = frozen_world_v1(tmp_path)
    cfg = write_v0_config(world)
    real_unit = run_cv.run_cv_unit
    calls = {"n": 0}

    def diverging(spec, ctx, **kwargs):
        calls["n"] += 1
        if spec.learning_rate == 5e-4:  # every unit of the second grid lr diverges: its mean AUC is undefined
            raise TrainingDivergedError("training")
        return real_unit(spec, ctx, **kwargs)

    monkeypatch.setattr(run_cv, "run_cv_unit", diverging)
    code, _, err = run_main(["--config", cfg, "--pilot-g"], capsys)
    assert code == 2, err[-3000:]
    assert calls["n"] == 6  # the pilot keeps going after a diverged unit
    payload = stderr_json(err)
    assert payload["error"] == "lr_mean_undefined" and payload["learning_rates"] == [5e-4]
    (pilot,) = pilot_run_dirs(tmp_path)
    data = json.loads((pilot / "pilot_g.json").read_text())
    assert data["schema"] == "pilot-g/1.0" and "chosen_lr" not in data and data["status"] == "undefined_mean"
    arm = data["per_lr"]["0.0005"]
    assert arm["n_undefined"] == 3 and arm["fold_auc"] == [None, None, None] and arm["mean"] is None
    assert data["per_lr"]["0.0001"]["n_undefined"] == 0 and len(data["per_lr"]["0.0001"]["fold_auc"]) == 3
    assert "projection" not in data
    manifest = json.loads((pilot / "run_manifest.json").read_text())
    assert manifest["kind"] == "pilot_g_v0" and manifest["test_ids_absent"] is True
    assert len(manifest["units"]["failed"]) == 3 and manifest["learning_rate"] is None
    assert (pilot / "pilot_g" / "lr1" / "fold_0_rep_0" / "failure.json").is_file()

    # the pilot summary has no chosen learning rate, so nothing can be recorded from it
    monkeypatch.setattr(run_cv, "run_cv_unit", real_unit)
    code, _, err = run_main(["--config", cfg, "--record-pilot-g", pilot], capsys)
    assert code == 2
    assert yaml.safe_load(world.protocol_path.read_text())["protocol_version"] == 1


def test_record_pilot_g_refuses_a_cv_run_a_foreign_split_and_a_changed_protocol(tmp_path, capsys):
    world, cfg, code, _, err = run_pilot(tmp_path, capsys)
    assert code == 0, err[-2000:]
    (pilot,) = pilot_run_dirs(tmp_path)
    v1_bytes = world.protocol_path.read_bytes()

    # a pilot run that is not a pilot_g_v0 run (here: its manifest kind edited) is refused (exit 2)
    manifest_path = pilot / "run_manifest.json"
    original = manifest_path.read_text()
    manifest = json.loads(original)
    manifest["kind"] = "cv_v0"
    manifest_path.write_text(json.dumps(manifest))
    code, _, err = run_main(["--config", cfg, "--record-pilot-g", pilot], capsys)
    assert code == 2 and "pilot_g_v0" in err
    manifest_path.write_text(original)

    # a pilot summary recorded for another frozen split is an integrity failure (exit 3)
    summary_path = pilot / "pilot_g.json"
    summary_text = summary_path.read_text()
    summary = json.loads(summary_text)
    summary["cv_split_sha256"] = "0" * 64
    summary_path.write_text(json.dumps(summary))
    code, _, err = run_main(["--config", cfg, "--record-pilot-g", pilot], capsys)
    assert code == 3 and "split" in err
    summary_path.write_text(summary_text)

    # a pilot that ran under another protocol file than the one being amended: exit 3 and nothing is written
    (pilot / "eval_protocol.yaml").write_bytes(v1_bytes + b"# edited\n")
    code, _, err = run_main(["--config", cfg, "--record-pilot-g", pilot], capsys)
    assert code == 3, err[-1000:]
    assert world.protocol_path.read_bytes() == v1_bytes and not (world.tmp / "shared_hparams.yaml").exists()
    (pilot / "eval_protocol.yaml").write_bytes(v1_bytes)

    # a pilot summary whose chosen lr does not follow the pre-registered rule: exit 3, nothing written
    summary = json.loads(summary_text)
    other = next(lr for lr in (1e-4, 5e-4) if lr != summary["chosen_lr"])
    summary["chosen_lr"] = other
    summary_path.write_text(json.dumps(summary))
    code, _, err = run_main(["--config", cfg, "--record-pilot-g", pilot], capsys)
    assert code == 3 and "rule" in err
    assert world.protocol_path.read_bytes() == v1_bytes and not (world.tmp / "shared_hparams.yaml").exists()
    summary_path.write_text(summary_text)

    # a real cohort needs the v1 protocol committed and git-clean before it is amended (exit 2)
    real_cfg = write_v0_config(world, name="real_record.yaml")
    from unittest import mock

    with mock.patch.object(cv_common, "is_real_cohort", lambda _task: True), mock.patch.object(
        cv_common, "git_tracked_and_clean", lambda _path: False
    ):
        code, _, err = run_main(["--config", real_cfg, "--record-pilot-g", pilot], capsys)
    assert code == 2, err[-1000:]
    assert world.protocol_path.read_bytes() == v1_bytes


# ---------------------------------------------------------------- 07-17 Task 3: reproducibility, analysis, the full chain
def test_reproducibility_flag_threshold():
    pilot = {0: 0.80, 1: 0.70, 2: 0.60}
    exactly = run_cv.reproducibility_payload("20260101-0000_pilot_g_v0_aaaaaaaa", {0: 0.82, 1: 0.70, 2: 0.60}, pilot)
    assert exactly["max_abs_delta"] == pytest.approx(0.02) and exactly["flagged"] is False  # 0.02 is not "> 0.02"
    above = run_cv.reproducibility_payload("20260101-0000_pilot_g_v0_aaaaaaaa", {0: 0.8201, 1: 0.70, 2: 0.60}, pilot)
    assert above["flagged"] is True and above["max_abs_delta"] == pytest.approx(0.0201)
    assert [f["fold"] for f in above["folds"]] == [0, 1, 2] and above["folds"][1]["abs_delta"] == 0.0
    assert above["pilot_run_id"] == "20260101-0000_pilot_g_v0_aaaaaaaa" and above["threshold"] == 0.02
    assert "flag, not a gate" in above["note"] and above["comparable"] is True
    # an undefined fold AUC on either side is not compared; with nothing comparable nothing is flagged
    partial = run_cv.reproducibility_payload("p", {0: None, 1: 0.9, 2: 0.6}, {0: 0.8, 1: 0.9, 2: 0.6})
    assert partial["folds"][0] == {"fold": 0, "cv_auc": None, "pilot_auc": 0.8, "abs_delta": None}
    assert partial["max_abs_delta"] == 0.0 and partial["flagged"] is False
    nothing = run_cv.reproducibility_payload("p", {0: 0.8}, None)
    assert nothing["comparable"] is False and nothing["max_abs_delta"] is None and nothing["flagged"] is False


def test_run_cv_end_to_end_synthetic(tmp_path, capsys):
    """freeze -> v1 -> pilot G -> record v2 -> CV -> analysis on the synthetic world leaves every D-17 file."""
    world = frozen_world_v1(tmp_path)
    cfg = write_v0_config(world)
    code, _, err = run_main(["--config", cfg, "--pilot-g"], capsys)
    assert code == 0, err[-2000:]
    (pilot,) = pilot_run_dirs(tmp_path)
    pilot_summary = json.loads((pilot / "pilot_g.json").read_text())
    code, _, err = run_main(["--config", cfg, "--record-pilot-g", pilot], capsys)
    assert code == 0, err[-2000:]
    code, out, err = run_main(["--config", cfg, *SMALL], capsys)
    assert code == 0, err[-3000:]
    stdout = json.loads(out)
    assert stdout["honesty_level"] == "SYNTHETIC-TESTED" and stdout["n_units"] == 6 and stdout["test_ids_absent"] is True

    (run_dir,) = cv_run_dirs(tmp_path)
    expected = [
        "run_manifest.json", "config.yaml", "eval_protocol.yaml", "REPORT.md",
        "cv/oof_predictions.jsonl", "cv/summary.json", "cv/reproducibility.json",
        "calibration/temperature.json", "calibration/oof_reliability.json",
        "bias/site_probe.json", "bias/scanner_probe.json", "bias/confounder_baselines.json", "bias/strata.json",
        *(f"cv/fold_{k}_rep_{r}/report.json" for r in range(2) for k in range(3)),
    ]
    assert [name for name in expected if not (run_dir / name).is_file()] == []
    assert not list(run_dir.rglob("cv_split_v1.json*"))  # the split is verified by sha, never copied

    split_sha = hashlib.sha256(world.out.read_bytes()).hexdigest()
    manifest = json.loads((run_dir / "run_manifest.json").read_text())
    assert manifest["kind"] == "cv_v0" and manifest["honesty_level"] == "SYNTHETIC-TESTED"
    assert manifest["inputs"]["cv_split"]["sha256"] == split_sha and manifest["test_ids_absent"] is True
    assert manifest["inputs"]["eval_protocol"]["protocol_version"] == 2
    assert manifest["learning_rate"] == pilot_summary["chosen_lr"]  # the CV runs the lr the pilot chose

    oof = [json.loads(line) for line in (run_dir / "cv" / "oof_predictions.jsonl").read_text().splitlines()]
    assert len(oof) == len(world.dev_ids) * 2
    assert all("patient_key" in row and "patient_id" not in row for row in oof)

    temperature = json.loads((run_dir / "calibration" / "temperature.json").read_text())
    assert temperature["temperature"] > 0

    report = (run_dir / "REPORT.md").read_text()
    assert report.splitlines()[0].startswith("SYNTHETIC")  # the synthetic banner
    assert "lr chosen on V0 repeat 0; its CV score is slightly optimistic" in report
    assert "model-selection estimate" not in report

    # cv/reproducibility.json compares this run's repeat 0 with the pilot's chosen-lr arm (a flag, not a gate)
    repro = json.loads((run_dir / "cv" / "reproducibility.json").read_text())
    arm = next(v for k, v in pilot_summary["per_lr"].items() if float(k) == pilot_summary["chosen_lr"])
    assert repro["pilot_run_id"] == pilot.name and repro["comparable"] is True
    assert [f["fold"] for f in repro["folds"]] == [0, 1, 2]
    assert [f["pilot_auc"] for f in repro["folds"]] == arm["fold_auc"]
    assert repro["max_abs_delta"] == pytest.approx(max(f["abs_delta"] for f in repro["folds"]))
    assert repro["flagged"] is (repro["max_abs_delta"] > 0.02)

    # nothing in the run dir names a held-out slide or patient (D-03(e)); the pilot summary is untouched
    text = "".join(p.read_text(errors="replace") for p in run_dir.rglob("*") if p.is_file() and p.suffix != ".pt")
    assert not any(sid in text for sid in world.test_ids)
    for sample in world.dataset.samples:
        if sample.split == "test":
            assert patient_key(world.task_id, sample.patient_id) not in text
    assert json.loads((pilot / "pilot_g.json").read_text()) == pilot_summary


def test_run_cv_propagates_an_analysis_failure(tmp_path, capsys, monkeypatch):
    world = frozen_cv_world(tmp_path)

    def failing(argv):
        print(json.dumps({"error": "integrity", "message": "analysis refused"}), file=run_cv.sys.stderr)
        return 3

    monkeypatch.setattr(run_cv.analyze_cv, "main", failing)
    code, _, err = run_main(["--config", world.cfg_path, *SMALL], capsys)
    assert code == 3, err[-1000:]
    assert stderr_json(err) == {"error": "integrity", "message": "analysis refused"}
    (run_dir,) = cv_run_dirs(tmp_path)
    assert (run_dir / "cv" / "reproducibility.json").is_file() and not (run_dir / "REPORT.md").exists()


# ---------------------------------------------------------------- 07-27 Task 1: protocol v3 through the CLIs (GAP-1, ADR-38)
def complete_cv_run(world, tmp_path, capsys) -> Path:
    """One complete synthetic CV run (6 units, in-process analysis) of the v2 world; returns its directory."""
    code, _, err = run_main(["--config", world.cfg_path, *SMALL], capsys)
    assert code == 0, err[-3000:]
    (run_dir,) = cv_run_dirs(tmp_path)
    return run_dir


def fake_cv_run(world, name: str = "20260102-0000_cv_v0_aaaaaaaa") -> Path:
    """A run directory holding only the byte copy of the CURRENT protocol (enough for the v3 chain, not a complete run)."""
    run = experiments_runs_dir() / name
    run.mkdir(parents=True)
    (run / "eval_protocol.yaml").write_bytes(world.protocol_path.read_bytes())
    return run


def unit_best_epochs(run_dir: Path) -> list[int]:
    return [
        json.loads((run_dir / "cv" / f"fold_{k}_rep_{r}" / "report.json").read_text())["best_epoch"]
        for r in range(2)
        for k in range(3)
    ]


def prereg_error(world, mode: str = "cv") -> cv_common.CliError:
    """The CliError ``check_preregistration`` raises for the protocol file as it is NOW (inputs are re-read)."""
    cfg = cv_common.load_cv_config(world.cfg_path)
    inputs = cv_common.load_cv_inputs(cfg, world.cfg_path)
    with pytest.raises(cv_common.CliError) as err:
        cv_common.check_preregistration(mode, inputs, cfg, world.cfg_path)
    return err.value


def test_record_refit_rule_cli_writes_v3_and_check_protocol_passes(tmp_path, capsys):
    world = frozen_cv_world(tmp_path)
    run_dir = complete_cv_run(world, tmp_path, capsys)
    v2_bytes = world.protocol_path.read_bytes()
    v2 = yaml.safe_load(v2_bytes)
    shared_before = world.v2.shared_path.read_bytes()
    manifest_before = (run_dir / "run_manifest.json").read_bytes()
    summary_before = (run_dir / "cv" / "summary.json").read_bytes()

    code, out, err = run_main(["--config", world.cfg_path, "--record-refit-rule", run_dir], capsys)
    assert code == 0, err[-3000:]
    printed = json.loads(out)
    v3_bytes = world.protocol_path.read_bytes()
    v3 = yaml.safe_load(v3_bytes)
    assert v3["protocol_version"] == 3 and len(v3["amendments"]) == 2 and v3["amendments"][0] == v2["amendments"][0]
    assert v3["cv"]["refit"] == canonical_refit_block()
    assert {k: val for k, val in v3["cv"].items() if k != "refit"} == {k: val for k, val in v2["cv"].items() if k != "refit"}
    refit_amendment = v3["amendments"][1]
    assert refit_amendment["cv_run_id"] == run_dir.name and refit_amendment["changed_keys"] == ["cv.refit"]
    assert refit_amendment["from_sha256"] == hashlib.sha256(v2_bytes).hexdigest() and refit_amendment["decision"] == "ADR-38"

    assert printed["cv_run_id"] == run_dir.name and printed["protocol_version"] == 3
    assert printed["v3_sha256"] == hashlib.sha256(v3_bytes).hexdigest()
    assert printed["from_sha256"] == hashlib.sha256(v2_bytes).hexdigest()
    assert printed["refit"] == canonical_refit_block() and printed["check_protocol_chain"] == []
    assert printed["refit_epochs_preview"] == refit_epochs(unit_best_epochs(run_dir))
    assert printed["reminder"] == run_cv.RECORD_V3_REMINDER and run_cv.RECORD_V3_REMINDER in err
    assert "ADR-38" in err and "ONE commit" in err

    # nothing else moved: the shared hparams, the CV run and its analysis stay byte for byte, and it stays loadable
    assert world.v2.shared_path.read_bytes() == shared_before
    assert (run_dir / "run_manifest.json").read_bytes() == manifest_before
    assert (run_dir / "cv" / "summary.json").read_bytes() == summary_before
    assert (run_dir / "eval_protocol.yaml").read_bytes() == v2_bytes
    assert cv_common.load_completed_cv_run(run_dir).run_id == run_dir.name

    code, out, err = run_main(["--config", world.cfg_path, "--check-protocol"], capsys)
    assert code == 0, out + err
    assert "PASS amendment: protocol v3: chain v1 -> v2 -> v3 verified (pilot run copy, CV run copy)" in out
    (line,) = [ln for ln in out.splitlines() if ln.startswith("PASS refit_rule")]
    assert "fixed_epochs" in line and "lower" in line and "final_epoch" in line and "none" in line
    assert "train_nll_margin_below_ln_k 0.025" in line and "synthetic block allowed" in line
    assert "PASS shared_hparams" in out and "PASS cv_config" in out

    code, out, err = run_main(["--config", world.cfg_path, "--preflight"], capsys)
    assert code == 0, out + err
    assert "PASS protocol[cv]: protocol v3 sha256 " + printed["v3_sha256"] in out


def test_preregistration_accepts_v2_and_v3_and_reports_the_refit_rule(tmp_path, capsys):
    world = frozen_cv_world(tmp_path)
    cfg = cv_common.load_cv_config(world.cfg_path)
    inputs = cv_common.load_cv_inputs(cfg, world.cfg_path)
    for mode in ("cv", "refit"):
        facts = cv_common.check_preregistration(mode, inputs, cfg, world.cfg_path)
        assert facts["protocol_version"] == 2 and facts["refit_rule"] is None
    assert yaml.safe_load(world.protocol_path.read_text())["protocol_version"] == 2

    block = synthetic_refit_block()  # SYNTHETIC: every guard check disabled
    v3 = make_v3_protocol(world, fake_cv_run(world), refit_block=block)
    inputs3 = cv_common.load_cv_inputs(cfg, world.cfg_path)
    for mode in ("cv", "refit"):
        facts = cv_common.check_preregistration(mode, inputs3, cfg, world.cfg_path)
        assert facts["protocol_version"] == 3 and facts["refit_rule"] == block
        assert facts["protocol_sha256"] == v3.sha and facts["learning_rate"] == world.v2.summary["learning_rate"]
    assert prereg_error(world, "pilot_g").code == 2  # pilot G still needs the unamended v1

    code, out, err = run_main(["--config", world.cfg_path, "--check-protocol"], capsys)
    assert code == 0, out + err
    assert "chain v1 -> v2 -> v3 verified" in out and "synthetic block allowed" in out

    # the v2 CV tests above stay valid: a v3 world still resolves the learning rate from the protocol
    assert cv_common.protocol_learning_rate(inputs3) == world.v2.summary["learning_rate"]


def test_v3_chain_refuses_a_tampered_or_missing_cv_copy(tmp_path, capsys):
    world = frozen_cv_world(tmp_path)
    v2_bytes = world.protocol_path.read_bytes()
    cv_dir = fake_cv_run(world)
    make_v3_protocol(world, cv_dir, refit_block=synthetic_refit_block())
    v3_bytes = world.protocol_path.read_bytes()
    cfg = cv_common.load_cv_config(world.cfg_path)
    cv_common.check_preregistration("cv", cv_common.load_cv_inputs(cfg, world.cfg_path), cfg, world.cfg_path)

    # (a) the CV run's copy no longer has the sha the v3 amendment recorded: exit 3
    (cv_dir / "eval_protocol.yaml").write_bytes(v2_bytes + b"# edited\n")
    err = prereg_error(world)
    assert err.code == 3 and "CV run" in str(err)
    code, out, _ = run_main(["--config", world.cfg_path, "--check-protocol"], capsys)
    assert code == 3 and "FAIL amendment" in out
    (cv_dir / "eval_protocol.yaml").write_bytes(v2_bytes)

    # (b) the pilot run's copy is tampered: exit 3
    pilot_copy = world.v2.pilot_dir / "eval_protocol.yaml"
    pilot_bytes = pilot_copy.read_bytes()
    pilot_copy.write_bytes(pilot_bytes + b"# edited\n")
    err = prereg_error(world)
    assert err.code == 3 and "pilot run" in str(err)
    pilot_copy.write_bytes(pilot_bytes)

    # (c) the sha matches but the copy is not the v2 the chain needs (its cv.seed was edited): exit 3 from the chain check
    edited = yaml.safe_load(v2_bytes)
    edited["cv"]["seed"] = 1400
    edited_bytes = yaml.safe_dump(edited, sort_keys=False).encode()
    (cv_dir / "eval_protocol.yaml").write_bytes(edited_bytes)
    forged = yaml.safe_load(v3_bytes)
    forged["amendments"][1]["from_sha256"] = hashlib.sha256(edited_bytes).hexdigest()
    world.protocol_path.write_text(yaml.safe_dump(forged, sort_keys=False))
    err = prereg_error(world)
    assert err.code == 3 and "amendment check failed" in str(err)
    (cv_dir / "eval_protocol.yaml").write_bytes(v2_bytes)
    world.protocol_path.write_bytes(v3_bytes)

    # (d) the CV run directory is missing or the id leaves the runs dir: exit 2
    moved = tmp_path.parent / f"moved_{tmp_path.name}"
    shutil.move(str(cv_dir), str(moved))
    try:
        assert prereg_error(world).code == 2
        forged = yaml.safe_load(v3_bytes)
        forged["amendments"][1]["cv_run_id"] = "../escape"
        world.protocol_path.write_text(yaml.safe_dump(forged, sort_keys=False))
        assert prereg_error(world).code == 2
    finally:
        shutil.move(str(moved), str(cv_dir))
        world.protocol_path.write_bytes(v3_bytes)
    cv_common.check_preregistration("cv", cv_common.load_cv_inputs(cfg, world.cfg_path), cfg, world.cfg_path)


def test_record_refit_rule_refusals(tmp_path, capsys, monkeypatch):
    world = frozen_cv_world(tmp_path)
    v2_bytes = world.protocol_path.read_bytes()
    code, _, err = run_main(["--config", world.cfg_path, "--folds", "0"], capsys)  # 2 of 6 units: incomplete
    assert code == 0, err[-2000:]
    (run_dir,) = cv_run_dirs(tmp_path)

    # an incomplete subset run is refused (exit 2) and v2 stays
    code, _, err = run_main(["--config", world.cfg_path, "--record-refit-rule", run_dir], capsys)
    assert code == 2 and "incomplete" in err and world.protocol_path.read_bytes() == v2_bytes
    code, _, err = run_main(["--config", world.cfg_path, "--resume", run_dir, *SMALL], capsys)
    assert code == 0, err[-2000:]

    # usage: the flag takes only --config; the two record modes are exclusive
    for extra in (["--preflight"], ["--check-protocol"], ["--folds", "0"], ["--repeats", "0"], ["--resume", run_dir]):
        code, _, err = run_main(["--config", world.cfg_path, "--record-refit-rule", run_dir, *extra], capsys)
        assert code == 2, err[-1000:]
    with pytest.raises(SystemExit) as usage:
        run_cv.main(["--config", str(world.cfg_path), "--record-refit-rule", str(run_dir), "--pilot-g"])
    assert usage.value.code == 2
    capsys.readouterr()

    # a run outside the runs dir, a nested path and a traversal are refused (exit 2, R-25)
    elsewhere = tmp_path.parent / f"elsewhere_{tmp_path.name}"
    elsewhere.mkdir()
    try:
        for target in (elsewhere, tmp_path / "nested" / "run", "../escape"):
            code, _, err = run_main(["--config", world.cfg_path, "--record-refit-rule", target], capsys)
            assert code == 2 and stderr_json(err)["error"] == "config", err[-1000:]
    finally:
        elsewhere.rmdir()

    # a CV run made on another held-out set / split than the configured one: exit 3 and nothing is written
    manifest_path = run_dir / "run_manifest.json"
    original = manifest_path.read_text()
    for key_path in (("split", "test_set_sha256"), ("inputs", "cv_split", "sha256")):
        manifest = json.loads(original)
        node = manifest
        for key in key_path[:-1]:
            node = node[key]
        node[key_path[-1]] = "0" * 64
        manifest_path.write_text(json.dumps(manifest))
        code, _, err = run_main(["--config", world.cfg_path, "--record-refit-rule", run_dir], capsys)
        assert code == 3 and world.protocol_path.read_bytes() == v2_bytes, err[-1000:]
    manifest_path.write_text(original)

    # a CV run that ran under another protocol file than the committed one: exit 3, v2 stays
    (run_dir / "eval_protocol.yaml").write_bytes(v2_bytes + b"# edited\n")
    code, _, err = run_main(["--config", world.cfg_path, "--record-refit-rule", run_dir], capsys)
    assert code == 3 and world.protocol_path.read_bytes() == v2_bytes, err[-1000:]
    (run_dir / "eval_protocol.yaml").write_bytes(v2_bytes)

    # a real cohort needs a TRAINED-ON-REAL run and a tracked, clean v2 file (exit 2)
    real_load = cv_common.load_cv_inputs
    monkeypatch.setattr(
        cv_common, "load_cv_inputs", lambda cfg, path, **kw: dataclasses.replace(real_load(cfg, path, **kw), real=True)
    )
    code, _, err = run_main(["--config", world.cfg_path, "--record-refit-rule", run_dir], capsys)
    assert code == 2 and "TRAINED-ON-REAL" in err and world.protocol_path.read_bytes() == v2_bytes
    manifest = json.loads(original)
    manifest["honesty_level"] = "TRAINED-ON-REAL"
    manifest_path.write_text(json.dumps(manifest))
    monkeypatch.setattr(cv_common, "git_tracked_and_clean", lambda _path: False)
    code, _, err = run_main(["--config", world.cfg_path, "--record-refit-rule", run_dir], capsys)
    assert code == 2 and "tracked by git" in err and world.protocol_path.read_bytes() == v2_bytes
    monkeypatch.setattr(cv_common, "git_tracked_and_clean", lambda _path: True)
    code, out, err = run_main(["--config", world.cfg_path, "--record-refit-rule", run_dir], capsys)
    assert code == 0, err[-2000:]
    assert yaml.safe_load(world.protocol_path.read_text())["cv"]["refit"] == canonical_refit_block()
    assert json.loads(out)["protocol_version"] == 3

    # a second record on v3 is refused (exit 2) and leaves the file alone
    v3_bytes = world.protocol_path.read_bytes()
    code, _, err = run_main(["--config", world.cfg_path, "--record-refit-rule", run_dir], capsys)
    assert code == 2 and "v2" in err and world.protocol_path.read_bytes() == v3_bytes


def test_real_cohort_v3_requires_the_canonical_refit_block(tmp_path, monkeypatch):
    world = frozen_cv_world(tmp_path)
    v2_bytes = world.protocol_path.read_bytes()
    cfg = cv_common.load_cv_config(world.cfg_path)
    monkeypatch.setattr(cv_common, "verify_cv_mapping", lambda *a, **k: None)  # the reduced synthetic shape
    monkeypatch.setattr(cv_common, "recipe_problems", lambda _inputs: [])
    monkeypatch.setattr(cv_common, "git_tracked_and_clean", lambda _path: True)

    def real_check(mode="cv"):
        inputs = dataclasses.replace(cv_common.load_cv_inputs(cfg, world.cfg_path), real=True)
        return cv_common.check_preregistration(mode, inputs, cfg, world.cfg_path)

    cv_dir = fake_cv_run(world)
    for guard_variant in (synthetic_refit_block(), synthetic_refit_block({**canonical_refit_block()["guard"], "train_nll_margin_below_ln_k": 0.69})):
        make_v3_protocol(world, cv_dir, refit_block=guard_variant)  # structurally valid, not the canonical block
        with pytest.raises(cv_common.CliError) as err:
            real_check()
        assert err.value.code == 3 and "pre-registered" in str(err.value) and "guard" in str(err.value)
        world.protocol_path.write_bytes(v2_bytes)  # back to v2 for the next variant

    make_v3_protocol(world, cv_dir)  # the canonical block
    for mode in ("cv", "refit"):
        assert real_check(mode)["refit_rule"] == canonical_refit_block()


def test_cv_best_epochs_matches_the_unit_reports_and_the_summary(tmp_path, capsys):
    world = frozen_cv_world(tmp_path)
    run_dir = complete_cv_run(world, tmp_path, capsys)
    cv_run = cv_common.load_completed_cv_run(run_dir)
    epochs = cv_common.cv_best_epochs(cv_run)
    assert epochs == unit_best_epochs(run_dir)  # manifest order is (repeat, fold)
    assert len(epochs) == 6 and all(type(e) is int and e >= 1 for e in epochs)
    assert sorted(epochs) == sorted(int(v) for v in cv_run.summary["best_epoch_distribution"]["values"])
    assert refit_epochs(epochs) == sorted(epochs)[(len(epochs) - 1) // 2]

    # a summary that disagrees with the unit reports is refused (exit 3)
    bad = copy.deepcopy(cv_run.summary)
    bad["best_epoch_distribution"]["values"][0] += 1
    with pytest.raises(cv_common.CliError) as err:
        cv_common.cv_best_epochs(dataclasses.replace(cv_run, summary=bad))
    assert err.value.code == 3 and "summary" in str(err.value)

    # fewer completed units than units.total, a duplicated unit and a missing unit report are integrity failures
    short = copy.deepcopy(cv_run.manifest)
    short["units"]["completed"] = short["units"]["completed"][:-1]
    with pytest.raises(cv_common.CliError) as err:
        cv_common.cv_best_epochs(dataclasses.replace(cv_run, manifest=short))
    assert err.value.code == 3
    twice = copy.deepcopy(cv_run.manifest)
    twice["units"]["completed"][-1] = dict(twice["units"]["completed"][0])
    with pytest.raises(cv_common.CliError) as err:
        cv_common.cv_best_epochs(dataclasses.replace(cv_run, manifest=twice))
    assert err.value.code == 3
    report = run_dir / "cv" / "fold_0_rep_0" / "report.json"
    kept = report.read_bytes()
    report.unlink()
    with pytest.raises(cv_common.CliError) as err:
        cv_common.cv_best_epochs(cv_run)
    assert err.value.code == 3
    report.write_bytes(kept)

    # an empty list is never defaulted (exit 2)
    empty = copy.deepcopy(cv_run.manifest)
    empty["units"]["completed"], empty["units"]["total"] = [], 0
    with pytest.raises(cv_common.CliError) as err:
        cv_common.cv_best_epochs(dataclasses.replace(cv_run, manifest=empty))
    assert err.value.code == 2
    assert cv_common.cv_best_epochs(cv_run) == epochs  # the run itself was not touched


def test_cv_best_epochs_accepts_a_float_valued_summary_distribution(tmp_path, capsys):
    world = frozen_cv_world(tmp_path)
    run_dir = complete_cv_run(world, tmp_path, capsys)
    cv_run = cv_common.load_completed_cv_run(run_dir)
    epochs = cv_common.cv_best_epochs(cv_run)

    # the real run's summary stores the values as floats (40.0, 53.0, ...): same epochs, float type
    as_float = copy.deepcopy(cv_run.summary)
    as_float["best_epoch_distribution"]["values"] = [float(e) for e in epochs]
    assert all(type(v) is float for v in as_float["best_epoch_distribution"]["values"])
    assert cv_common.cv_best_epochs(dataclasses.replace(cv_run, summary=as_float)) == epochs
    as_int = copy.deepcopy(cv_run.summary)
    as_int["best_epoch_distribution"]["values"] = list(epochs)
    assert cv_common.cv_best_epochs(dataclasses.replace(cv_run, summary=as_int)) == epochs

    # a non-integral value, a bool and a non-finite value are refused (exit 3)
    for poison in (epochs[0] + 0.5, True, float("nan"), float("inf"), "3"):
        bad = copy.deepcopy(as_float)
        bad["best_epoch_distribution"]["values"][0] = poison
        with pytest.raises(cv_common.CliError) as err:
            cv_common.cv_best_epochs(dataclasses.replace(cv_run, summary=bad))
        assert err.value.code == 3, poison

    # a unit report whose best_epoch is a bool, a float or zero is refused (exit 3)
    report = run_dir / "cv" / "fold_0_rep_0" / "report.json"
    kept = report.read_text()
    for poison in (True, 3.0, 0):
        data = json.loads(kept)
        data["best_epoch"] = poison
        report.write_text(json.dumps(data))
        with pytest.raises(cv_common.CliError) as err:
            cv_common.cv_best_epochs(cv_run)
        assert err.value.code == 3, poison
    report.write_text(kept)
    assert cv_common.cv_best_epochs(cv_run) == epochs


# ---------------------------------------------------------------- 07-27 Task 2: CR-01 for CV runs (GAP-3, D-03(e)/(f))
def bump_lock_from_second_read(monkeypatch):
    """``cv_common.read_lock`` reports one more held-out access from its second call on (the 'after' read).

    Returns the genuine ``read_lock`` so a test can restore it (``monkeypatch.undo`` would also drop the runs-dir env).
    """
    real = cv_common.read_lock
    calls = {"n": 0}

    def bumped(inputs):
        status = real(inputs)
        calls["n"] += 1
        if calls["n"] >= 2:
            status = {**status, "access_count": status["access_count"] + 1}
        return status

    monkeypatch.setattr(cv_common, "read_lock", bumped)
    return real


def test_cv_lock_change_writes_refused_manifest_and_exits_4(tmp_path, capsys, monkeypatch):
    world = frozen_cv_world(tmp_path)
    real_read_lock = bump_lock_from_second_read(monkeypatch)
    code, _, err = run_main(["--config", world.cfg_path, *SMALL], capsys)
    assert code == 4, err[-3000:]
    payload = stderr_json(err)
    assert payload["error"] == "test_access_refused" and payload["reason_code"] == "test_lock_changed"
    (run_dir,) = cv_run_dirs(tmp_path)
    manifest = json.loads((run_dir / "run_manifest.json").read_text())
    assert manifest["status"] == "refused_test_lock"
    assert manifest["test_lock"]["access_count_before"] == 0 and manifest["test_lock"]["access_count_after"] == 1
    # no analysis, reproducibility or summary is written for a run whose lock count changed
    for name in ("REPORT.md", "cv/summary.json", "cv/reproducibility.json", "calibration/temperature.json"):
        assert not (run_dir / name).exists(), name
    monkeypatch.setattr(cv_common, "read_lock", real_read_lock)
    with pytest.raises(cv_common.CliError):
        cv_common.load_completed_cv_run(run_dir)


def test_dirty_scan_sets_refused_status(tmp_path, capsys, monkeypatch):
    world = frozen_cv_world(tmp_path)
    monkeypatch.setattr(
        run_cv, "scan_run_dir", lambda *a, **k: {"clean": False, "test_id_hits": ["x"], "identifier_hits": []}
    )
    code, _, err = run_main(["--config", world.cfg_path, *SMALL], capsys)
    assert code == 4, err[-3000:]
    payload = stderr_json(err)
    assert payload["error"] == "test_ids_in_run_dir" and payload["n_test_id_hits"] == 1
    (run_dir,) = cv_run_dirs(tmp_path)
    manifest = json.loads((run_dir / "run_manifest.json").read_text())
    assert manifest["status"] == "refused_test_ids" and manifest["test_ids_absent"] is False
    with pytest.raises(cv_common.CliError):
        cv_common.load_completed_cv_run(run_dir)


def test_pilot_g_lock_change_writes_refused_manifest_and_exits_4(tmp_path, capsys, monkeypatch):
    world = frozen_world_v1(tmp_path)
    cfg = write_v0_config(world)
    bump_lock_from_second_read(monkeypatch)
    code, out, err = run_main(["--config", cfg, "--pilot-g"], capsys)
    assert code == 4, err[-3000:]
    assert stderr_json(err)["reason_code"] == "test_lock_changed"
    (pilot,) = pilot_run_dirs(tmp_path)
    manifest = json.loads((pilot / "run_manifest.json").read_text())
    assert manifest["status"] == "refused_test_lock" and manifest["test_lock"]["access_count_after"] == 1
    assert not out.strip()  # the refused run prints no success summary


def test_load_completed_cv_run_refuses_a_recorded_access(tmp_path, capsys):
    world = frozen_cv_world(tmp_path)
    run_dir = complete_cv_run(world, tmp_path, capsys)
    assert cv_common.load_completed_cv_run(run_dir).manifest["test_access_count"] == 0  # control: loads
    manifest_path = run_dir / "run_manifest.json"
    kept = manifest_path.read_text()

    for edit in (
        lambda m: m.__setitem__("test_access_count", 1),
        lambda m: m["test_lock"].__setitem__("access_count_after", 1),
        lambda m: m.__setitem__("test_access_count", False),  # not the int 0
        lambda m: m.__setitem__("test_access_count", None),
    ):
        data = json.loads(kept)
        edit(data)
        manifest_path.write_text(json.dumps(data))
        with pytest.raises(cv_common.CliError) as err:
            cv_common.load_completed_cv_run(run_dir)
        assert err.value.code == 4 and "held-out test access" in str(err.value)
    manifest_path.write_text(kept)
    assert cv_common.load_completed_cv_run(run_dir).manifest["test_access_count"] == 0
