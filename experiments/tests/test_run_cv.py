"""The Phase 7 cross-validation CLIs on SYNTHETIC site cohorts (07-08 starts this file; 07-13 and 07-17 append).

The synthetic cohort has 8 sites x 6 patients (3 LUAD + 3 LUSC, one slide each): 2 whole sites are the held-out
test and 6 sites are development, two per fold of a reduced 3-fold CV. Nothing here is a performance claim.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import run_cv
from site_cohort_fixtures import make_v2_protocol, run_cv_world, run_freeze_cli, write_v0_config
from wsi_ai.tasks.labels import patient_key
from wsi_ai.tasks.splits import assert_partitions_disjoint, load_cv_split


def frozen_cv_world(tmp_path, **config_kwargs):
    """The D-17 world, frozen, amended to protocol v2 and with a SYNTHETIC-TESTED V0 config (cpu, lease off)."""
    world = run_cv_world(tmp_path)
    done = run_freeze_cli(world)
    assert done.returncode == 0, done.stderr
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
    code, out, err = run_main(["--config", world.cfg_path], capsys)
    assert code == 0, err[-3000:]
    summary = json.loads(out)
    assert summary["honesty_level"] == "SYNTHETIC-TESTED" and summary["n_units"] == 6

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
