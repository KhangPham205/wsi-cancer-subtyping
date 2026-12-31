"""Synthetic dev-subset proof tests (Phases 19-20, ``wsi_ai.datasets.dev_subset``).

Everything here is SYNTHETIC and lives in ``tmp_path``: a small parent cohort
(task yaml + labels CSV with dev and held-out rows + selection CSV + a
predefined-test CV split + an extraction registry), the dev-only handoff derived
from it (held-out rows dropped, the ``test`` block removed), and the dev-pinned
outputs of ``derive_dev_pins``. Nothing reads the real cohort, the frozen pins
or ``data/``; slide ids come from ``wsi_ai.slide_identity.compute_slide_id``
and patient/site ids are plain ``patient_NNNN`` / ``siteX`` strings.
"""

from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import sys
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
from typing import Any

import pytest
import yaml
from wsi_ai.datasets import dev_subset
from wsi_ai.datasets.dev_subset import (
    DEV_REGISTRY_NAME,
    DEV_TASK_CONFIG_NAME,
    HANDOFF_PATHS,
    PROOF_NAME,
    DevSubsetError,
    derive_dev_pins,
    sha256_file,
)
from wsi_ai.slide_identity import compute_slide_id
from wsi_ai.tasks.labels import load_labeled_dataset
from wsi_ai.tasks.splits import CVConfig, make_cv_split
from wsi_ai.tasks.task_config import load_task_config

REPO = Path(__file__).resolve().parents[3]
DERIVE_SCRIPT = REPO / "experiments" / "datasets" / "tcga_nsclc" / "derive_dev_pins.py"

TASK_ID = "syn_dev_subset"
COHORT_ID = "coh_synthetic_dev_subset"
CLASSES = ("LUAD", "LUSC")
DEV_SITES = tuple(f"site{chr(ord('A') + i)}" for i in range(6))  # siteA..siteF, dev only
TEST_SITES = ("siteT1", "siteT2")  # held-out only, disjoint from the dev sites
CV_KWARGS: dict[str, Any] = {
    "grouping": "site",
    "n_folds": 3,
    "n_repeats": 2,
    "test_strategy": "predefined",
    "seed": 1337,
}
HEADER = ("slide_id", "slide_ref", "class_label", "patient_id", "split", "site_id")


def _rows() -> list[dict[str, str]]:
    """24 dev rows (6 sites x 2 classes x 2 slides, split train/val) + 4 held-out rows."""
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


def _build_world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """Parent cohort + dev-only handoff under ``tmp_path``; pins re-pointed at the parent."""
    root = tmp_path / "world"
    parent_dir = root / "parent"
    handoff = root / "handoff"
    parent_dir.mkdir(parents=True)
    handoff.mkdir(parents=True)

    rows = _rows()
    dev_rows = [r for r in rows if r["split"] != "test"]
    parent_csv = parent_dir / "labels.csv"
    _write_csv(parent_csv, rows)
    parent_label_sha = sha256_file(parent_csv)

    selection_csv = parent_dir / "selection.csv"
    selection_csv.write_text(
        "selection_id,slide_ref,reason\n"
        + "".join(f"sel_{i:04d},{r['slide_ref']},synthetic-fixture\n" for i, r in enumerate(rows)),
        encoding="utf-8",
    )
    parent_selection_sha = sha256_file(selection_csv)

    task_config = parent_dir / "task.yaml"
    task_config.write_text(
        yaml.safe_dump(
            {
                "task_id": TASK_ID,
                "task_name": "Synthetic dev-subset fixture (no clinical meaning)",
                "label_mapping": {"LUAD": 0, "LUSC": 1},
                "prediction_unit": "slide",
                "grouping": "site",
                "dataset_manifest": "labels.csv",
                "label_source": "Synthetic fixture rows generated in tmp_path for unit tests.",
                "dataset": {
                    "cohort_id": COHORT_ID,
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
    assert len(dataset.samples) == len(rows)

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
    parent_registry_sha = _write_json(handoff / "registry.json", registry_doc)

    parent_split = make_cv_split(dataset, CVConfig(**CV_KWARGS)).to_dict(
        dataset,
        extra={
            "label_csv_sha256": parent_label_sha,
            "cohort_extractions_sha256": parent_registry_sha,
            "extraction_ids": dict(extraction_ids),
            "eval_protocol_sha256": "0" * 64,
        },
    )
    handoff_split_doc = {k: v for k, v in parent_split.items() if k != "test"}
    handoff_split_sha = _write_json(handoff / "split.json", handoff_split_doc)

    label_csv = handoff / "labels.csv"
    _write_csv(label_csv, dev_rows)
    handoff_selection = handoff / "selection.csv"
    handoff_selection.write_bytes(selection_csv.read_bytes())

    sums = handoff / "SHA256SUMS.txt"
    sums.write_text(
        "".join(
            f"{sha}  {rel}\n"
            for sha, rel in (
                (sha256_file(label_csv), HANDOFF_PATHS["label_csv"]),
                (sha256_file(handoff_selection), HANDOFF_PATHS["selection_csv"]),
                (handoff_split_sha, HANDOFF_PATHS["split"]),
                (parent_registry_sha, HANDOFF_PATHS["registry"]),
            )
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(dev_subset, "PARENT_LABEL_CSV_SHA256", parent_label_sha)
    monkeypatch.setattr(dev_subset, "PARENT_SELECTION_SHA256", parent_selection_sha)
    monkeypatch.setattr(dev_subset, "PARENT_REGISTRY_SHA256", parent_registry_sha)
    monkeypatch.setattr(dev_subset, "PARENT_SPLIT_SHA256", sha256_file(parent_csv.parent / "labels.csv"))

    return SimpleNamespace(
        root=root,
        task_config=task_config,
        parent_csv=parent_csv,
        label_csv=label_csv,
        selection_csv=handoff_selection,
        split=handoff / "split.json",
        parent_split_doc=parent_split,
        registry=handoff / "registry.json",
        sums=sums,
        out_dir=root / "pins",
        parent_label_sha=parent_label_sha,
        parent_selection_sha=parent_selection_sha,
        parent_registry_sha=parent_registry_sha,
        dev_rows=dev_rows,
        dev_slide_ids=[r["slide_id"] for r in dev_rows],
        test_slide_ids=[r["slide_id"] for r in rows if r["split"] == "test"],
        extraction_ids=extraction_ids,
    )


def _write_json(path: Path, doc: dict[str, Any]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(doc, indent=2, sort_keys=True) + "\n").encode("utf-8")
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def _derive(world: SimpleNamespace, out_dir: Path | None = None) -> dict[str, Any]:
    return derive_dev_pins(
        task_config=world.task_config,
        label_csv=world.label_csv,
        selection_csv=world.selection_csv,
        split=world.split,
        registry=world.registry,
        handoff_sums=world.sums,
        out_dir=world.out_dir if out_dir is None else out_dir,
    )


def _rewrite_sums(world: SimpleNamespace) -> None:
    world.sums.write_text(
        "".join(
            f"{sha256_file(p)}  {rel}\n"
            for p, rel in (
                (world.label_csv, HANDOFF_PATHS["label_csv"]),
                (world.selection_csv, HANDOFF_PATHS["selection_csv"]),
                (world.split, HANDOFF_PATHS["split"]),
                (world.registry, HANDOFF_PATHS["registry"]),
            )
        ),
        encoding="utf-8",
    )


# ---------------------------------------------------------------- happy path
def test_derive_passes_p1_p4_and_writes_dev_pins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = _build_world(tmp_path, monkeypatch)
    proof = _derive(world)

    task_path = world.out_dir / DEV_TASK_CONFIG_NAME
    reg_path = world.out_dir / DEV_REGISTRY_NAME
    proof_path = world.out_dir / PROOF_NAME
    sidecar = reg_path.with_name(reg_path.name + ".sha256")
    assert task_path.is_file() and reg_path.is_file() and proof_path.is_file() and sidecar.is_file()

    dev_csv_sha = sha256_file(world.label_csv)
    reg_doc = json.loads(reg_path.read_text(encoding="utf-8"))
    assert reg_doc["dataset_sha256"] == dev_csv_sha
    assert reg_doc["label_csv_sha256"] == dev_csv_sha
    assert sha256_file(reg_path) == sidecar.read_text(encoding="utf-8").split()[0]
    assert proof["derived"]["cohort_extractions_sha256"] == sha256_file(reg_path)

    task = load_task_config(task_path)
    dataset = load_labeled_dataset(task.dataset_manifest, task, data_dir=None, require_files=False)
    assert dataset.sha256 == dev_csv_sha
    assert len(dataset.samples) == len(world.dev_slide_ids)
    assert {s.slide_id for s in dataset.samples} == set(world.dev_slide_ids)

    assert proof["schema"] == "dev-subset-proof/1.0"
    assert proof["counts"]["slides"] == len(world.dev_slide_ids)
    assert proof["counts"]["held_out_rows"] == 0
    assert proof["counts"]["fold_units"] == CV_KWARGS["n_folds"] * CV_KWARGS["n_repeats"]
    assert len(proof["checks"]) == 4

    proof_text = proof_path.read_text(encoding="utf-8")
    for sid in (*world.dev_slide_ids, *world.test_slide_ids):
        assert sid not in proof_text


def test_two_derivations_are_byte_identical(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = _build_world(tmp_path, monkeypatch)
    out1 = world.root / "o1" / "pins"
    out2 = world.root / "o2" / "pins"
    _derive(world, out1)
    _derive(world, out2)
    names = (DEV_TASK_CONFIG_NAME, DEV_REGISTRY_NAME, PROOF_NAME, DEV_REGISTRY_NAME + ".sha256")
    for name in names:
        assert (out1 / name).read_bytes() == (out2 / name).read_bytes()


# ---------------------------------------------------------------- P1
def test_p1_fails_when_a_file_differs_from_the_sums(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = _build_world(tmp_path, monkeypatch)
    with open(world.selection_csv, "ab") as fh:
        fh.write(b"# tampered\n")
    with pytest.raises(DevSubsetError, match="P1"):
        _derive(world)


# ---------------------------------------------------------------- P2
def test_p2_fails_when_the_split_keeps_a_test_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = _build_world(tmp_path, monkeypatch)
    _write_json(world.split, world.parent_split_doc)  # the parent split: still has "test"
    _rewrite_sums(world)
    with pytest.raises(DevSubsetError, match="P2"):
        _derive(world)


def test_p2_fails_when_a_pin_names_another_parent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = _build_world(tmp_path, monkeypatch)
    reg_doc = json.loads(world.registry.read_text(encoding="utf-8"))
    reg_doc["dataset_sha256"] = "f" * 64
    _write_json(world.registry, reg_doc)
    _rewrite_sums(world)
    with pytest.raises(DevSubsetError, match="P2"):
        _derive(world)


# ---------------------------------------------------------------- P3
def test_p3_fails_when_the_csv_keeps_a_held_out_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = _build_world(tmp_path, monkeypatch)
    _write_csv(world.label_csv, _rows())  # the parent table, held-out rows included
    _rewrite_sums(world)
    with pytest.raises(DevSubsetError, match="P3"):
        _derive(world)


def test_p3_fails_when_registry_and_split_slide_sets_differ(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = _build_world(tmp_path, monkeypatch)
    reg_doc = json.loads(world.registry.read_text(encoding="utf-8"))
    reg_doc["slides"] = reg_doc["slides"][:-1]
    _write_json(world.registry, reg_doc)
    _rewrite_sums(world)
    with pytest.raises(DevSubsetError, match="P3"):
        _derive(world)


def test_p3_fails_when_extraction_ids_differ(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = _build_world(tmp_path, monkeypatch)
    reg_doc = json.loads(world.registry.read_text(encoding="utf-8"))
    reg_doc["slides"][0]["extraction_id"] = "ext_9999"
    _write_json(world.registry, reg_doc)
    _rewrite_sums(world)
    with pytest.raises(DevSubsetError, match="P3"):
        _derive(world)


# ---------------------------------------------------------------- P4
def test_p4_fails_when_a_dev_label_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = _build_world(tmp_path, monkeypatch)
    rows = [dict(r) for r in world.dev_rows]
    flipped = "LUSC" if rows[0]["class_label"] == "LUAD" else "LUAD"
    rows[0]["class_label"] = flipped
    _write_csv(world.label_csv, rows)
    _rewrite_sums(world)  # P1 passes; the recomputed folds must differ
    with pytest.raises(DevSubsetError, match="P4"):
        _derive(world)


def test_p4_fails_when_a_dev_site_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = _build_world(tmp_path, monkeypatch)
    rows = [dict(r) for r in world.dev_rows]
    rows[0]["site_id"] = "siteQ"  # a new site: the site-grouped folds must differ
    _write_csv(world.label_csv, rows)
    _rewrite_sums(world)
    with pytest.raises(DevSubsetError, match="P4"):
        _derive(world)


# ---------------------------------------------------------------- CLI
def _run_cli(world: SimpleNamespace, args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    code = (
        "import runpy, sys\n"
        f"sys.argv = ['derive_dev_pins.py', {', '.join(repr(a) for a in args)}]\n"
        "from wsi_ai.datasets import dev_subset as _ds\n"
        f"_ds.PARENT_LABEL_CSV_SHA256 = {world.parent_label_sha!r}\n"
        f"_ds.PARENT_SELECTION_SHA256 = {world.parent_selection_sha!r}\n"
        f"_ds.PARENT_REGISTRY_SHA256 = {world.parent_registry_sha!r}\n"
        f"_ds.PARENT_SPLIT_SHA256 = {sha256_file(world.parent_csv)!r}\n"
        f"_ns = runpy.run_path({str(DERIVE_SCRIPT)!r}, run_name='__dev_subset_cli__')\n"
        "sys.exit(_ns['main']())\n"
    )
    return subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, cwd=str(cwd), timeout=300
    )


def _derive_args(world: SimpleNamespace, out_dir: str) -> list[str]:
    return [
        "derive",
        "--task-config", str(world.task_config),
        "--label-csv", str(world.label_csv),
        "--selection-csv", str(world.selection_csv),
        "--split", str(world.split),
        "--registry", str(world.registry),
        "--handoff-sums", str(world.sums),
        "--out-dir", out_dir,
    ]


def test_cli_derive_exits_0_on_absolute_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = _build_world(tmp_path, monkeypatch)
    out = world.root / "cli-pins"
    proc = _run_cli(world, _derive_args(world, str(out)), tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["ok"] is True
    assert (out / PROOF_NAME).is_file()


def test_cli_derive_exits_3_on_a_failed_proof(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = _build_world(tmp_path, monkeypatch)
    with open(world.label_csv, "ab") as fh:
        fh.write(b"# tampered\n")
    proc = _run_cli(world, _derive_args(world, str(world.root / "cli-pins")), tmp_path)
    assert proc.returncode == 3
    assert json.loads(proc.stdout)["error"] == "dev_subset_proof_failed"


def test_cli_derive_refuses_a_relative_path_with_exit_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = _build_world(tmp_path, monkeypatch)
    proc = _run_cli(world, _derive_args(world, "relative/pins"), tmp_path)
    assert proc.returncode == 2


# --------------------------------------------------------------------------- #
# Re-hosted extraction (K-04 on Kaggle): grid equivalence and the id map (R1)
# --------------------------------------------------------------------------- #
def _grid_manifest(slide_id: str, ext: str, *, patch_count: int = 10, mtime: int = 1, inode: int = 7) -> dict:
    return {
        "slide_id": slide_id, "slide_version": f"12345:{mtime}:{inode}", "extraction_id": ext,
        "extraction_config": {"output_width": 256, "target_mpp_x": 0.5}, "resolution": {"effective_mpp_x": 0.5},
        "footprint": {"width": 507, "height": 507}, "stride": {"x": 507, "y": 507},
        "original_dimensions": {"width": 1000, "height": 900}, "native_level": 0, "native_level_downsample": 1.0,
        "roi": None, "coordinate_system": "level0_wsi_pixels", "extraction_algorithm": "patch_extraction_v1",
        "algorithm_version": "1.0.0", "patch_count": patch_count, "total_candidates": 20, "accepted_count": patch_count,
        "rejected_count": 20 - patch_count,
    }


def test_grid_equivalence_ignores_host_mtime_and_inode_only() -> None:
    from wsi_ai.datasets.dev_subset import grid_equivalence_problems

    pinned = _grid_manifest("slide_0000000000000001", "ext_aaaaaaaaaaaaaaaa")
    same = _grid_manifest("slide_0000000000000001", "ext_bbbbbbbbbbbbbbbb", mtime=99, inode=42)
    assert grid_equivalence_problems(pinned, same) == []
    other = dict(same, patch_count=11)
    assert "patch_count" in grid_equivalence_problems(pinned, other)
    resized = dict(same, slide_version="12346:99:42")
    assert grid_equivalence_problems(pinned, resized) == ["slide_version.size"]
    moved = dict(same, stride={"x": 506, "y": 507})
    assert grid_equivalence_problems(pinned, moved) == ["stride"]


def _write_rehost_tree(tmp_path: Path, n: int = 3, *, tamper: str | None = None):
    import json as _json

    pins = tmp_path / "pins"
    pins.mkdir()
    slides = [f"slide_{i:016x}" for i in range(1, n + 1)]
    rows = [{"slide_id": s, "extraction_id": f"ext_{i:016x}", "patch_count": 10} for i, s in enumerate(slides, 1)]
    (pins / "cohort_extractions_dev_v1.json").write_text(_json.dumps({"schema": "cohort-extractions/1.0", "slides": rows}))
    pinned_root, new_root = tmp_path / "pinned", tmp_path / "new"
    for i, row in enumerate(rows, 1):
        d = pinned_root / row["slide_id"] / row["extraction_id"]
        d.mkdir(parents=True)
        (d / "patch_manifest.json").write_text(_json.dumps(_grid_manifest(row["slide_id"], row["extraction_id"])))
        new_ext = f"ext_{i + 100:016x}"
        manifest = _grid_manifest(row["slide_id"], new_ext, mtime=5, inode=9)
        if tamper == "count" and i == 2:
            manifest["accepted_count"] = 9
        d = new_root / row["slide_id"] / new_ext
        d.mkdir(parents=True)
        (d / "patch_manifest.json").write_text(_json.dumps(manifest))
    return pins, pinned_root, new_root, slides


def test_build_extraction_map_writes_map_and_rehosted_registry(tmp_path: Path) -> None:
    import json as _json

    from wsi_ai.datasets.dev_subset import build_extraction_map

    pins, pinned_root, new_root, slides = _write_rehost_tree(tmp_path)
    record = build_extraction_map(pins_dir=pins, pinned_processed=pinned_root, new_processed=new_root)
    assert record["complete"] and record["n_slides"] == 3
    reg = _json.loads((pins / "cohort_extractions_dev_rehosted_v1.json").read_text())
    assert [r["extraction_id"] for r in reg["slides"]] == [f"ext_{i + 100:016x}" for i in range(1, 4)]
    side = (pins / "cohort_extractions_dev_rehosted_v1.json.sha256").read_text().split()[0]
    assert side == record["rehosted_registry_sha256"]
    partial = build_extraction_map(pins_dir=pins, pinned_processed=pinned_root, new_processed=new_root,
                                   slide_ids=slides[:1])
    assert not partial["complete"] and partial["n_slides"] == 1


def test_build_extraction_map_refuses_a_different_grid(tmp_path: Path) -> None:
    from wsi_ai.datasets.dev_subset import DevSubsetError, build_extraction_map

    pins, pinned_root, new_root, _ = _write_rehost_tree(tmp_path, tamper="count")
    with pytest.raises(DevSubsetError, match="R1: 1 recomputed grid"):
        build_extraction_map(pins_dir=pins, pinned_processed=pinned_root, new_processed=new_root)
    assert not (pins / "extraction_map_v1.json").exists()


# --------------------------------------------------------------------------------------------------------------------
# recorded grid deviations (user decision 2026-11-20: one borderline patch on one slide, +/-1, recorded, nothing else)
# --------------------------------------------------------------------------------------------------------------------
def _deviation_file(tmp_path: Path, slide_id: str, pinned: int, recomputed: int, *, limit: int = 1) -> Path:
    import json as _json

    p = tmp_path / "k04_grid_deviations_v1.json"
    p.write_text(_json.dumps({
        "schema": "k04-grid-deviations/1.0", "max_abs_count_delta": limit,
        "slides": [{"slide_id": slide_id,
                    "pinned": {"patch_count": pinned, "accepted_count": pinned, "rejected_count": 20 - pinned},
                    "recomputed": {"patch_count": recomputed, "accepted_count": recomputed,
                                   "rejected_count": 20 - recomputed}}]}))
    return p


def _flip_one_patch(new_root: Path, slide_id: str, count: int) -> None:
    import json as _json

    (path,) = list((new_root / slide_id).glob("ext_*/patch_manifest.json"))
    m = _json.loads(path.read_text())
    m.update(patch_count=count, accepted_count=count, rejected_count=20 - count)
    path.write_text(_json.dumps(m))


def test_recorded_deviation_is_accepted_and_the_rehosted_row_carries_the_new_count(tmp_path: Path) -> None:
    import json as _json

    from wsi_ai.datasets.dev_subset import build_extraction_map

    pins, pinned_root, new_root, slides = _write_rehost_tree(tmp_path)
    _flip_one_patch(new_root, slides[1], 9)
    dev = _deviation_file(tmp_path, slides[1], 10, 9)
    record = build_extraction_map(pins_dir=pins, pinned_processed=pinned_root, new_processed=new_root,
                                  grid_deviations=dev)
    assert [d["slide_id"] for d in record["grid_deviations"]] == [slides[1]]
    assert record["grid_deviations"][0]["fields"] == ["patch_count", "accepted_count", "rejected_count"]
    assert record["grid_deviations_sha256"] is not None
    reg = _json.loads((pins / "cohort_extractions_dev_rehosted_v1.json").read_text())
    assert [r["patch_count"] for r in reg["slides"]] == [10, 9, 10]


def test_deviation_needs_the_record(tmp_path: Path) -> None:
    from wsi_ai.datasets.dev_subset import DevSubsetError, build_extraction_map

    pins, pinned_root, new_root, slides = _write_rehost_tree(tmp_path)
    _flip_one_patch(new_root, slides[1], 9)
    with pytest.raises(DevSubsetError, match="R1: 1 recomputed grid"):
        build_extraction_map(pins_dir=pins, pinned_processed=pinned_root, new_processed=new_root)


@pytest.mark.parametrize("case", ["other_slide", "other_counts", "geometry_too", "delta_2"])
def test_deviation_is_narrow(tmp_path: Path, case: str) -> None:
    import json as _json

    from wsi_ai.datasets.dev_subset import DevSubsetError, build_extraction_map

    pins, pinned_root, new_root, slides = _write_rehost_tree(tmp_path)
    _flip_one_patch(new_root, slides[1], 8 if case == "delta_2" else 9)
    if case == "geometry_too":
        (path,) = list((new_root / slides[1]).glob("ext_*/patch_manifest.json"))
        m = _json.loads(path.read_text()); m["stride"] = {"x": 506, "y": 507}; path.write_text(_json.dumps(m))
    dev = {
        "other_slide": _deviation_file(tmp_path, slides[0], 10, 9),
        "other_counts": _deviation_file(tmp_path, slides[1], 10, 11),
        "geometry_too": _deviation_file(tmp_path, slides[1], 10, 9),
        "delta_2": _deviation_file(tmp_path, slides[1], 10, 8),   # recorded, but beyond max_abs_count_delta 1
    }[case]
    with pytest.raises(DevSubsetError, match="R1: 1 recomputed grid"):
        build_extraction_map(pins_dir=pins, pinned_processed=pinned_root, new_processed=new_root, grid_deviations=dev)


def test_malformed_deviation_record_fails(tmp_path: Path) -> None:
    from wsi_ai.datasets.dev_subset import DevSubsetError, load_grid_deviations

    bad = _deviation_file(tmp_path, "slide_0000000000000001", 10, 9, limit=0)
    with pytest.raises(DevSubsetError, match="R1"):
        load_grid_deviations(bad)
    assert load_grid_deviations(None) == {}


def test_committed_k04_deviation_record_is_the_single_recorded_slide() -> None:
    from wsi_ai.datasets.dev_subset import load_grid_deviations

    rec = load_grid_deviations(REPO / "experiments" / "datasets" / "tcga_nsclc" / "k04_grid_deviations_v1.json")
    assert list(rec) == ["slide_e85cdfdb20aa1bf1"]
    assert rec["slide_e85cdfdb20aa1bf1"]["pinned"]["patch_count"] == 2555
    assert rec["slide_e85cdfdb20aa1bf1"]["recomputed"]["patch_count"] == 2554
