"""The split re-derivation proof after the 2026-10-26 re-acquisition (``cv_common.rederived_original_split_sha``).

A re-frozen split may stand in for the pinned one only when putting the recorded provenance (extraction ids, registry
sha, primary sha) back reproduces the pinned sha byte for byte; anything else is refused or ignored. Synthetic
documents only: ``WSI_SPLITS_DIR`` is tmp (the autouse ``_isolate_wsi_env``).
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path

import pytest

import cv_common

TASK = "synthetic_task"
OLD_IDS = {"slide_aaaaaaaaaaaaaaaa": "ext_1111111111111111", "slide_bbbbbbbbbbbbbbbb": "ext_2222222222222222"}
NEW_IDS = {"slide_aaaaaaaaaaaaaaaa": "ext_3333333333333333", "slide_bbbbbbbbbbbbbbbb": "ext_4444444444444444"}
OLD_REG, NEW_REG = "a" * 64, "b" * 64


def _doc(ids: dict[str, str], reg: str, *, primary: str | None = None) -> dict:
    extra = {"cohort_extractions_sha256": reg, "extraction_ids": dict(ids), "purpose": "primary"}
    if primary is not None:
        extra["primary_split_sha256"] = primary
    return {"config": {"seed": 1337}, "extra": extra, "folds": [["slide_aaaaaaaaaaaaaaaa"], ["slide_bbbbbbbbbbbbbbbb"]]}


def _sha(doc: dict) -> str:
    return hashlib.sha256(cv_common._cv_split_bytes(doc)).hexdigest()


def _setup(tmp_path: Path, *, primary: dict | None = None, mutate=None) -> tuple[str, str, Path]:
    root = Path(os.environ["WSI_SPLITS_DIR"]) / TASK
    root.mkdir(parents=True, exist_ok=True)
    original = _doc(OLD_IDS, OLD_REG, primary=primary and primary["original"])
    rederived = _doc(NEW_IDS, NEW_REG, primary=primary and primary["rederived"])
    if mutate is not None:
        mutate(rederived)
    (root / "split.json").write_bytes(cv_common._cv_split_bytes(rederived))
    record = {
        "original_split_sha256": _sha(original),
        "rederived_split_file": "split.json",
        "rederived_split_sha256": _sha(rederived),
        "original_cohort_extractions_sha256": OLD_REG,
        "rederived_cohort_extractions_sha256": NEW_REG,
        "original_extraction_ids": OLD_IDS,
    }
    if primary is not None:
        record["primary_split_sha256"] = primary
    path = root / cv_common.SPLIT_REDERIVATIONS_FILE
    path.write_text(json.dumps({"schema": cv_common.SPLIT_REDERIVATION_SCHEMA, "records": [record]}), encoding="utf-8")
    return _sha(original), _sha(rederived), path


def test_the_proof_returns_the_original_sha(tmp_path: Path) -> None:
    original, rederived, _ = _setup(tmp_path)
    assert cv_common.rederived_original_split_sha(TASK, rederived) == original


def test_a_sensitivity_split_restores_its_primary_sha(tmp_path: Path) -> None:
    original, rederived, _ = _setup(tmp_path, primary={"original": "c" * 64, "rederived": "d" * 64})
    assert cv_common.rederived_original_split_sha(TASK, rederived) == original


def test_no_record_or_another_sha_is_none(tmp_path: Path) -> None:
    assert cv_common.rederived_original_split_sha(TASK, "e" * 64) is None
    _setup(tmp_path)
    assert cv_common.rederived_original_split_sha(TASK, "e" * 64) is None


def test_a_changed_membership_never_passes(tmp_path: Path) -> None:
    """The fold layout differs from the original, so restoring the provenance cannot reproduce its sha."""
    original_doc = _doc(OLD_IDS, OLD_REG)
    _, rederived, path = _setup(tmp_path, mutate=lambda d: d["folds"].reverse())
    record = json.loads(path.read_text(encoding="utf-8"))
    record["records"][0]["original_split_sha256"] = _sha(original_doc)
    path.write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(cv_common.CliError, match="does not reproduce"):
        cv_common.rederived_original_split_sha(TASK, rederived)


def test_an_edited_split_file_is_refused(tmp_path: Path) -> None:
    _, rederived, path = _setup(tmp_path)
    split = path.parent / "split.json"
    tampered = copy.deepcopy(json.loads(split.read_text(encoding="utf-8")))
    tampered["config"]["seed"] = 7
    split.write_bytes(cv_common._cv_split_bytes(tampered))
    with pytest.raises(cv_common.CliError, match="recorded sha"):
        cv_common.rederived_original_split_sha(TASK, rederived)


def test_a_path_in_the_file_name_is_refused(tmp_path: Path) -> None:
    _, rederived, path = _setup(tmp_path)
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["records"][0]["rederived_split_file"] = "../split.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(cv_common.CliError, match="bare file name"):
        cv_common.rederived_original_split_sha(TASK, rederived)


def test_verify_amendment_accepts_only_a_proven_rederivation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    original, rederived, _ = _setup(tmp_path)
    record = {"cv_split_sha256": original, "test_set_sha256": "f" * 64}
    copies = cv_common.ChainCopies(record=record, v1={}, v2=None)
    monkeypatch.setattr(cv_common, "load_chain_copies", lambda protocol: copies)
    monkeypatch.setattr(cv_common, "check_protocol_chain", lambda protocol, v1, v2: [])
    protocol = {"task_id": TASK}
    assert cv_common.verify_amendment(protocol, split_sha256=rederived)["cv_split_sha256"] == original
    with pytest.raises(cv_common.CliError, match="another frozen split"):
        cv_common.verify_amendment(protocol, split_sha256="e" * 64)
