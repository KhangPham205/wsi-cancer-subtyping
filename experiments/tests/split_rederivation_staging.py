"""Test helpers for the CV split re-derivation proof (18-35, ADR-73); a helper module, not collected by pytest.

The real record ``split_rederivations.json`` and the re-derived split files live in the git-ignored data tree, but the
autouse ``_isolate_wsi_env`` fixture points ``WSI_SPLITS_DIR`` at a tmp directory, so ``cv_common`` cannot see them
inside a test. :func:`stage_real_split_rederivations` copies them (read-only on the source) into that tmp directory, and
:func:`resolve_split_pin` accepts a split sha that differs from a pin only through the recomputed proof.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import cv_common

REPO_ROOT = Path(__file__).resolve().parents[2]


def resolve_split_pin(task_id: str, on_disk_sha256: str, pinned_sha256: str) -> str | None:
    """The pinned sha the on-disk split stands for: the pin itself when equal, else the proven original or None.

    A differing split without a record resolves to None (the caller's equality then fails); a record whose proof
    fails raises ``cv_common.CliError``.
    """
    if on_disk_sha256 == pinned_sha256:
        return pinned_sha256
    return cv_common.rederived_original_split_sha(task_id, on_disk_sha256)


def stage_real_split_rederivations(task_id: str, source: Path | None = None) -> bool:
    """Copy the re-derivation record and the split files it names into ``$WSI_SPLITS_DIR/<task_id>``.

    ``source`` defaults to ``<repo>/data/splits/<task_id>`` and is only read. Returns False (nothing staged) when the
    source holds no record. Refuses, before copying anything, a destination inside ``<repo>/data``.
    """
    source_dir = source if source is not None else REPO_ROOT / "data" / "splits" / task_id
    record_path = source_dir / cv_common.SPLIT_REDERIVATIONS_FILE
    if not record_path.is_file():
        return False
    destination = (Path(os.environ["WSI_SPLITS_DIR"]) / task_id).resolve()
    data_tree = (REPO_ROOT / "data").resolve()
    if destination == data_tree or data_tree in destination.parents:
        raise RuntimeError("refusing to stage split re-derivations into the repository data tree")
    document = json.loads(record_path.read_bytes().decode("utf-8"))
    names = [cv_common.SPLIT_REDERIVATIONS_FILE]
    for record in document.get("records") or []:
        name = record.get("rederived_split_file") if isinstance(record, dict) else None
        if not isinstance(name, str) or Path(name).name != name:
            raise RuntimeError("a split re-derivation names a file that is not a bare file name")
        names.append(name)
    destination.mkdir(parents=True, exist_ok=True)
    for name in dict.fromkeys(names):
        shutil.copyfile(source_dir / name, destination / name)
    return True
