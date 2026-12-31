"""Dev-subset proof and dev-pinned inputs for the TV2 development-only handoff (Phases 19-20).

Why: the frozen Phase 7 pins (task config, eval protocol, ``cv_split_v1.json``, ``cohort_extractions_v1.json``) bind to the
150-slide label table (sha256 ``753356f0…``). The handoff of thành viên 2 (``handoff_tv2_dev_only_20261104``) removes the 30
held-out slides from every file, so its label table (120 rows), selection manifest, split (no ``test`` block) and
extraction registry no longer match those pins; its README says the pins must be relaxed when re-running. No held-out row
may be re-introduced (plan Q4, §6.4), so the pins are not "fixed" by restoring the 150-row table. Instead this module
**proves** that the dev-only files are the development part of the pinned originals and writes dev-pinned copies bound to
the 120-row table (user decision 2026-11-14, "Re-pin with a dev-subset proof"; recorded as a protocol deviation).

The proof (every check must pass, else :class:`DevSubsetError`):

- **P1 provenance** – the label table, selection manifest, split and registry match their lines in the handoff
  ``SHA256SUMS.txt`` (TV2's own record of the files).
- **P2 parent pins** – the frozen task config, the split and the registry all name the same parent label table
  (``PARENT_LABEL_CSV_SHA256``) and the split names the parent registry (``PARENT_REGISTRY_SHA256``); the task config
  names the parent selection manifest; one ``task_id`` throughout.
- **P3 dev rows only** – the label table loads under the task's rules, has no ``split == test`` row, and its slides are
  exactly the registry's slides and the split's ``extraction_ids``, with the same extraction ids.
- **P4 the folds recompute** – ``make_cv_split`` on the 120-row table with the split's own config (only
  ``test_strategy`` set to ``none``, because no held-out row exists) reproduces every repeat, fold and the refit block of
  the handoff split exactly. The folds depend on the labels, patients, sites and seeds, so a changed row would change them.

Outputs (``derive_dev_pins``): ``tcga_nsclc_luad_lusc_dev.yaml`` (the task config bound to the dev table),
``cohort_extractions_dev_v1.json`` with its ``.sha256`` sidecar (the registry bound to the dev table) and
``dev_subset_proof.json`` (hashes, counts and check names only, privacy-scanned). Nothing frozen is edited (ADR-72).

Torch-free; never prints or writes an identifier (only ``slide_id`` counts and sha256 values).
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

from wsi_ai import privacy
from wsi_ai.tasks.labels import load_labeled_dataset
from wsi_ai.tasks.splits import CVConfig, make_cv_split
from wsi_ai.tasks.task_config import load_task_config

PROOF_SCHEMA = "dev-subset-proof/1.0"
PARENT_LABEL_CSV_SHA256 = "753356f030c51ef166d9717aa19bf9a68f78f22337479260d4aa4c898cd7a264"
PARENT_SELECTION_SHA256 = "d5779dedaed6f251d8263abda4bd8d9fb0bf722662a870c26d8793eaf211161b"
PARENT_REGISTRY_SHA256 = "2b202b8fb7e2481bb0b510e34278899bd0dc580674438c8675616083fc70abbf"
PARENT_SPLIT_SHA256 = "59a3ca3d31738fb9fcbcd6113fc658bf89cb727d809884eb4e8a7249ff0feb32"  # on disk, re-derived (ADR-73)

DEV_TASK_CONFIG_NAME = "tcga_nsclc_luad_lusc_dev.yaml"
DEV_REGISTRY_NAME = "cohort_extractions_dev_v1.json"
PROOF_NAME = "dev_subset_proof.json"

# handoff-relative paths of the four inputs, as listed in the handoff SHA256SUMS.txt
HANDOFF_PATHS = {
    "label_csv": "data/raw/tcga_nsclc/labels/tcga_nsclc_luad_lusc_v1.csv",
    "selection_csv": "data/raw/tcga_nsclc/manifest/selection_v1.csv",
    "split": "data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json",
    "registry": "data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json",
}
_FOLD_FIELDS_COMPARED = ("repeats", "refit", "n_folds", "n_repeats", "grouping", "task_id")


class DevSubsetError(ValueError):
    """A dev-subset proof check failed; the message names the check (P1-P4) and never an identifier."""


def sha256_file(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_handoff_sums(path: str | Path) -> dict[str, str]:
    """``{relative path: sha256}`` of a ``sha256sum``-style file (``./`` prefixes dropped)."""
    out: dict[str, str] = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        digest, _, rel = line.partition(" ")
        out[rel.strip().lstrip("*").removeprefix("./")] = digest.strip()
    return out


def _fail(check: str, message: str) -> None:
    raise DevSubsetError(f"{check}: {message}")


def _load_json(path: Path, what: str) -> dict[str, Any]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        _fail("P1", f"the {what} cannot be read as JSON")
    if not isinstance(doc, dict):
        _fail("P1", f"the {what} is not a JSON object")
    return doc


def _dev_task_document(task_yaml: Mapping[str, Any], *, out_dir: Path, label_csv: Path, label_sha: str,
                       selection_sha: str) -> dict[str, Any]:
    doc = copy.deepcopy(dict(task_yaml))
    doc["dataset_manifest"] = os.path.relpath(Path(label_csv).resolve(), Path(out_dir).resolve())
    dataset = doc.get("dataset")
    if not isinstance(dataset, dict):
        _fail("P2", "the task config has no dataset block")
    dataset["label_csv_sha256"] = label_sha
    dataset["selection_manifest_sha256"] = selection_sha
    dataset["dev_subset"] = {
        "proof_schema": PROOF_SCHEMA,
        "parent_label_csv_sha256": PARENT_LABEL_CSV_SHA256,
        "parent_selection_manifest_sha256": PARENT_SELECTION_SHA256,
        "note": "development rows only (the held-out rows were removed by the TV2 handoff); see dev_subset_proof.json",
    }
    return doc


def derive_dev_pins(
    *,
    task_config: str | Path,
    label_csv: str | Path,
    selection_csv: str | Path,
    split: str | Path,
    registry: str | Path,
    handoff_sums: str | Path,
    out_dir: str | Path,
) -> dict[str, Any]:
    """Run P1-P4 and write the dev-pinned task config, registry (+ sidecar) and proof into ``out_dir``; return the proof."""
    task_config, label_csv, selection_csv = Path(task_config), Path(label_csv), Path(selection_csv)
    split, registry, out_dir = Path(split), Path(registry), Path(out_dir)
    files = {"label_csv": label_csv, "selection_csv": selection_csv, "split": split, "registry": registry}
    checks: list[str] = []

    # P1 provenance: every input is the file TV2 recorded.
    sums = read_handoff_sums(handoff_sums)
    shas = {}
    for key, path in files.items():
        if not path.is_file():
            _fail("P1", f"the {key} file is missing")
        want = sums.get(HANDOFF_PATHS[key])
        if want is None:
            _fail("P1", f"{HANDOFF_PATHS[key]} has no line in the handoff sums")
        shas[key] = sha256_file(path)
        if shas[key] != want:
            _fail("P1", f"the {key} file differs from the handoff sums")
    checks.append("P1 provenance: 4/4 inputs match the handoff SHA256SUMS")

    # P2 the frozen pins and the handoff files name the same parents.
    task_yaml = yaml.safe_load(task_config.read_text(encoding="utf-8"))
    split_doc, reg_doc = _load_json(split, "split"), _load_json(registry, "registry")
    dataset_block = task_yaml.get("dataset") if isinstance(task_yaml, dict) else None
    if not isinstance(dataset_block, dict):
        _fail("P2", "the task config has no dataset block")
    named = {
        "task label_csv_sha256": dataset_block.get("label_csv_sha256"),
        "split dataset_sha256": split_doc.get("dataset_sha256"),
        "split extra.label_csv_sha256": (split_doc.get("extra") or {}).get("label_csv_sha256"),
        "registry dataset_sha256": reg_doc.get("dataset_sha256"),
        "registry label_csv_sha256": reg_doc.get("label_csv_sha256"),
    }
    wrong = sorted(k for k, v in named.items() if v != PARENT_LABEL_CSV_SHA256)
    if wrong:
        _fail("P2", f"these pins do not name the parent label table: {wrong}")
    if (split_doc.get("extra") or {}).get("cohort_extractions_sha256") != PARENT_REGISTRY_SHA256:
        _fail("P2", "the split does not name the parent extraction registry")
    if dataset_block.get("selection_manifest_sha256") != PARENT_SELECTION_SHA256:
        _fail("P2", "the task config does not name the parent selection manifest")
    task_id = task_yaml.get("task_id")
    if not (task_id and split_doc.get("task_id") == task_id == reg_doc.get("task_id")):
        _fail("P2", "the task config, split and registry disagree on task_id")
    if "test" in split_doc:
        _fail("P2", "the split still holds a test block: this is not the dev-only handoff split")
    checks.append("P2 parent pins: task config, split and registry name label table 753356f0, registry 2b202b8f")

    # P3 dev rows only, the same slides and extraction ids everywhere.
    out_dir.mkdir(parents=True, exist_ok=True)
    dev_doc = _dev_task_document(task_yaml, out_dir=out_dir, label_csv=label_csv, label_sha=shas["label_csv"],
                                 selection_sha=shas["selection_csv"])
    dev_task_path = out_dir / DEV_TASK_CONFIG_NAME
    tmp = dev_task_path.with_suffix(".yaml.tmp")
    tmp.write_text("# GENERATED by wsi_ai.datasets.dev_subset - development rows only, do not edit\n"
                   + yaml.safe_dump(dev_doc, sort_keys=False, allow_unicode=True), encoding="utf-8")
    os.replace(tmp, dev_task_path)
    task = load_task_config(dev_task_path)
    dataset = load_labeled_dataset(task.dataset_manifest, task, data_dir=None, require_files=False)
    if dataset.sha256 != shas["label_csv"]:
        _fail("P3", "the loaded label table is not the handoff file")
    n_test = sum(1 for s in dataset.samples if s.split == "test")
    if n_test:
        _fail("P3", f"{n_test} held-out row(s) in the label table")
    dev_ids = {s.slide_id for s in dataset.samples}
    rows = reg_doc.get("slides")
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        _fail("P3", "the registry has no slide rows")
    reg_ext = {r.get("slide_id"): r.get("extraction_id") for r in rows}
    split_ext = (split_doc.get("extra") or {}).get("extraction_ids") or {}
    if set(reg_ext) != dev_ids or set(split_ext) != dev_ids:
        _fail("P3", "the label table, registry and split do not hold the same slides")
    if any(reg_ext[s] != split_ext[s] for s in dev_ids):
        _fail("P3", "the registry and the split pin different extraction ids")
    labels = {}
    for s in dataset.samples:
        labels[s.class_label] = labels.get(s.class_label, 0) + 1
    checks.append(f"P3 dev rows only: {len(dev_ids)} slides, 0 held-out rows, registry and split agree")

    # P4 the frozen folds are recomputed exactly from the dev table.
    config = dict(split_doc.get("config") or {})
    config["test_strategy"] = "none"
    try:
        recomputed = make_cv_split(dataset, CVConfig.from_dict(config)).to_dict(dataset)
    except Exception as exc:  # noqa: BLE001 - any failure to recompute is a failed proof
        _fail("P4", f"the folds cannot be recomputed from the dev table ({type(exc).__name__})")
    differing = [k for k in _FOLD_FIELDS_COMPARED if recomputed.get(k) != split_doc.get(k)]
    if differing:
        _fail("P4", f"the recomputed split differs from the handoff split in {differing}")
    n_units = sum(len(r.get("folds") or []) for r in split_doc.get("repeats") or [])
    checks.append(f"P4 folds recompute: {n_units} fold units and the refit block equal the handoff split")

    # Outputs: the dev-bound registry (+ sidecar) and the proof.
    dev_reg = copy.deepcopy(reg_doc)
    dev_reg["dataset_sha256"] = shas["label_csv"]
    dev_reg["label_csv_sha256"] = shas["label_csv"]
    dev_reg["dev_subset"] = {"proof_schema": PROOF_SCHEMA, "parent_registry_sha256": PARENT_REGISTRY_SHA256,
                             "parent_label_csv_sha256": PARENT_LABEL_CSV_SHA256,
                             "handoff_registry_sha256": shas["registry"]}
    privacy.assert_public_payload_clean(json.loads(json.dumps(dev_reg)))
    reg_bytes = (json.dumps(dev_reg, indent=2, sort_keys=True) + "\n").encode("utf-8")
    reg_path = out_dir / DEV_REGISTRY_NAME
    _atomic_write(reg_path, reg_bytes)
    reg_sha = hashlib.sha256(reg_bytes).hexdigest()
    _atomic_write(reg_path.with_name(reg_path.name + ".sha256"), f"{reg_sha}  {reg_path.name}\n".encode())
    proof = {
        "schema": PROOF_SCHEMA,
        "task_id": task_id,
        "decision": "user 2026-11-14: re-pin with a dev-subset proof (protocol deviation; no held-out row re-introduced)",
        "parents": {"label_csv_sha256": PARENT_LABEL_CSV_SHA256, "selection_manifest_sha256": PARENT_SELECTION_SHA256,
                    "cohort_extractions_sha256": PARENT_REGISTRY_SHA256, "cv_split_sha256": PARENT_SPLIT_SHA256},
        "handoff": {k: shas[k] for k in ("label_csv", "selection_csv", "split", "registry")},
        "derived": {"task_config_sha256": sha256_file(dev_task_path), "cohort_extractions_sha256": reg_sha},
        "counts": {"slides": len(dev_ids), "held_out_rows": 0, "fold_units": n_units,
                   "labels": {str(k): v for k, v in sorted(labels.items())}},
        "checks": checks,
    }
    privacy.assert_public_payload_clean(json.loads(json.dumps(proof)))
    _atomic_write(out_dir / PROOF_NAME, (json.dumps(proof, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    return proof


# --------------------------------------------------------------------------------------------------------------------
# Re-extraction on another host: the pinned extraction ids cannot be reproduced there
# --------------------------------------------------------------------------------------------------------------------
# An extraction id hashes the tissue-mask id, which hashes ``slide_file_version`` = ``size:mtime_ns:inode``. A slide
# downloaded again (Kaggle, K-04) is byte-identical (MD5-verified) but has another mtime and inode, so the Phase 7
# ``--extractions-in`` path refuses it (``manifest_mismatch``). The grid is therefore recomputed with the same code and
# configuration and proven equal to the pinned one field by field; ``extraction_map_v1.json`` records old -> new ids.
EXTRACTION_MAP_SCHEMA = "dev-extraction-map/1.0"
EXTRACTION_MAP_NAME = "extraction_map_v1.json"
KAGGLE_REGISTRY_NAME = "cohort_extractions_dev_rehosted_v1.json"
GRID_FIELDS = (
    "slide_id", "extraction_config", "resolution", "footprint", "stride", "original_dimensions", "native_level",
    "native_level_downsample", "roi", "coordinate_system", "extraction_algorithm", "algorithm_version",
    "patch_count", "total_candidates", "accepted_count", "rejected_count",
)


def grid_equivalence_problems(pinned: Mapping[str, Any], new: Mapping[str, Any]) -> list[str]:
    """The fields in which a recomputed patch manifest differs from the pinned one (empty list = the same grid).

    Every geometry and count field of :data:`GRID_FIELDS` must be equal, and the slide file size (the first field of
    ``slide_version``) must match; ``mtime_ns`` and ``inode`` are host facts and are not compared. Field names only.
    """
    problems = [k for k in GRID_FIELDS if pinned.get(k) != new.get(k)]
    size = lambda m: str(m.get("slide_version") or "").split(":")[0]  # noqa: E731
    if not size(pinned) or size(pinned) != size(new):
        problems.append("slide_version.size")
    return problems


GRID_COUNT_FIELDS = ("patch_count", "accepted_count", "rejected_count")
GRID_DEVIATIONS_SCHEMA = "k04-grid-deviations/1.0"


def load_grid_deviations(path: str | Path | None) -> dict[str, dict[str, Any]]:
    """The recorded per-slide grid deviations (``k04_grid_deviations_v1.json``), keyed by ``slide_id``; ``{}`` for None.

    Each entry keeps the record's ``max_abs_count_delta``. A malformed record fails (R1): a tolerance is never implied.
    """
    if path is None:
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    limit = data.get("max_abs_count_delta")
    if data.get("schema") != GRID_DEVIATIONS_SCHEMA or not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        _fail("R1", "the grid-deviation record is not a valid k04-grid-deviations/1.0 file")
    out: dict[str, dict[str, Any]] = {}
    for row in data.get("slides") or []:
        if not all(isinstance(row.get(k), dict) and set(row[k]) == set(GRID_COUNT_FIELDS) for k in ("pinned", "recomputed")):
            _fail("R1", "a grid-deviation entry must give pinned and recomputed values for exactly the count fields")
        out[str(row["slide_id"])] = {**row, "max_abs_count_delta": limit}
    return out


def accepted_grid_deviation(slide_id: str, pinned: Mapping[str, Any], new: Mapping[str, Any], problems: list[str],
                            deviations: Mapping[str, Mapping[str, Any]]) -> bool:
    """True iff the only differences are a recorded count deviation of this slide (user decision 2026-11-20).

    Narrow by design: the slide must be listed, only :data:`GRID_COUNT_FIELDS` may differ, the pinned and recomputed
    counts must be exactly the recorded ones and every difference must be within ``max_abs_count_delta``.
    """
    entry = deviations.get(slide_id)
    if entry is None or not problems or not set(problems) <= set(GRID_COUNT_FIELDS):
        return False
    for field in GRID_COUNT_FIELDS:
        if pinned.get(field) != entry["pinned"][field] or new.get(field) != entry["recomputed"][field]:
            return False
        if abs(int(new[field]) - int(pinned[field])) > entry["max_abs_count_delta"]:
            return False
    return True


def _single_manifest(processed: Path, slide_id: str) -> tuple[str, dict[str, Any]]:
    dirs = sorted(p for p in (processed / slide_id).glob("ext_*") if (p / "patch_manifest.json").is_file())
    if len(dirs) != 1:
        _fail("R1", f"expected exactly one recomputed patch manifest per slide, found {len(dirs)}")
    return dirs[0].name, json.loads((dirs[0] / "patch_manifest.json").read_text(encoding="utf-8"))


def build_extraction_map(*, pins_dir: str | Path, pinned_processed: str | Path, new_processed: str | Path,
                         slide_ids: list[str] | None = None,
                         grid_deviations: str | Path | None = None) -> dict[str, Any]:
    """Prove every recomputed grid equals its pinned Phase 7 grid (R1) and write the old -> new extraction-id map.

    Writes ``extraction_map_v1.json`` and the re-hosted registry ``cohort_extractions_dev_rehosted_v1.json`` (+ sidecar,
    the dev registry with each row's ``extraction_id`` replaced) into ``pins_dir``. ``slide_ids`` restricts the map
    (a smoke run); by default every registry slide must be present. ``grid_deviations`` is the recorded deviation file
    (:func:`load_grid_deviations`): a listed slide whose only differences are its exact recorded counts passes, its
    re-hosted row carries the recomputed ``patch_count`` and the map names it under ``grid_deviations``.
    """
    deviations = load_grid_deviations(grid_deviations)
    accepted: list[dict[str, Any]] = []
    pins_dir, pinned_processed, new_processed = Path(pins_dir), Path(pinned_processed), Path(new_processed)
    reg_path = pins_dir / DEV_REGISTRY_NAME
    reg = json.loads(reg_path.read_text(encoding="utf-8"))
    rows = {r["slide_id"]: r for r in reg["slides"]}
    wanted = sorted(rows) if slide_ids is None else sorted(slide_ids)
    if not set(wanted) <= set(rows):
        _fail("R1", "a requested slide is not in the dev registry")
    entries, mismatched = [], 0
    for sid in wanted:
        pinned_ext = rows[sid]["extraction_id"]
        pinned = json.loads((pinned_processed / sid / pinned_ext / "patch_manifest.json").read_text(encoding="utf-8"))
        new_ext, new = _single_manifest(new_processed, sid)
        problems = grid_equivalence_problems(pinned, new)
        if accepted_grid_deviation(sid, pinned, new, problems, deviations):
            accepted.append({"slide_id": sid, "fields": problems,
                             "pinned": {k: pinned.get(k) for k in GRID_COUNT_FIELDS},
                             "recomputed": {k: new.get(k) for k in GRID_COUNT_FIELDS}})
            problems = []
        if pinned.get("patch_count") != rows[sid]["patch_count"]:
            problems.append("registry.patch_count")
        mismatched += bool(problems)
        entries.append({"slide_id": sid, "pinned_extraction_id": pinned_ext, "extraction_id": new_ext,
                        "patch_count": new.get("patch_count"), "problems": problems})
    if mismatched:
        fields = sorted({p for e in entries for p in e["problems"]})
        _fail("R1", f"{mismatched} recomputed grid(s) differ from the pinned grid in {fields}")
    rehosted = copy.deepcopy(reg)
    new_ids = {e["slide_id"]: e["extraction_id"] for e in entries}
    new_counts = {e["slide_id"]: e["patch_count"] for e in entries}   # equal to the pinned count except a recorded deviation
    rehosted["slides"] = [dict(r, extraction_id=new_ids[r["slide_id"]], patch_count=new_counts[r["slide_id"]])
                          for r in reg["slides"] if r["slide_id"] in new_ids]
    rehosted["dev_subset"] = dict(reg.get("dev_subset") or {}, rehosted_from_sha256=sha256_file(reg_path),
                                  note="extraction ids recomputed on another host; grids proven equal (R1)")
    privacy.assert_public_payload_clean(json.loads(json.dumps(rehosted)))
    data = (json.dumps(rehosted, indent=2, sort_keys=True) + "\n").encode("utf-8")
    out_reg = pins_dir / KAGGLE_REGISTRY_NAME
    _atomic_write(out_reg, data)
    reg_sha = hashlib.sha256(data).hexdigest()
    _atomic_write(out_reg.with_name(out_reg.name + ".sha256"), f"{reg_sha}  {out_reg.name}\n".encode())
    record = {"schema": EXTRACTION_MAP_SCHEMA, "dev_registry_sha256": sha256_file(reg_path),
              "rehosted_registry_sha256": reg_sha, "n_slides": len(entries), "complete": slide_ids is None,
              "grid_fields_compared": list(GRID_FIELDS) + ["slide_version.size"],
              "grid_deviations": accepted,
              "grid_deviations_sha256": sha256_file(Path(grid_deviations)) if grid_deviations is not None else None,
              "slides": [{k: e[k] for k in ("slide_id", "pinned_extraction_id", "extraction_id", "patch_count")}
                         for e in entries]}
    privacy.assert_public_payload_clean(json.loads(json.dumps(record)))
    _atomic_write(pins_dir / EXTRACTION_MAP_NAME, (json.dumps(record, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    return record


def _atomic_write(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)
