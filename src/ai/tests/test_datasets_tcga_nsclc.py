"""TCGA-NSCLC constants, safe identity path, annotation classifier, summary and canonical writers (06-07).

Every identifier below is synthetic: ids are fixed-pattern UUIDs, barcodes use the unissued ``TCGA-Z*``
tissue-source codes.  Nothing is read from the real cohort.
"""

from __future__ import annotations

import os

import pytest
from wsi_ai.datasets import cohort_io, tcga_nsclc
from wsi_ai.datasets.errors import SelectionError, UnsafePathError
from wsi_ai.slide_identity import compute_slide_id, is_valid_slide_id

GOOD_ID = "0f1e2d3c-4b5a-4968-8778-695a4b3c2d1e"
GOOD_NAME = "TCGA-Z9-A001-01Z-00-DX1.0F1E2D3C-4B5A-4968-8778-695A4B3C2D1E.svs"


# ------------------------------------------------------------------ Task 1: identity
def test_validate_file_identity_accepts_real_shape() -> None:
    tcga_nsclc.validate_file_identity(GOOD_ID, GOOD_NAME)
    assert tcga_nsclc.is_safe_file_identity(GOOD_ID, GOOD_NAME) is True


UNSAFE = [
    pytest.param(GOOD_ID, "../x.svs", id="parent-traversal"),
    pytest.param(GOOD_ID, "a/b.svs", id="slash"),
    pytest.param(GOOD_ID, "a\\b.svs", id="backslash"),
    pytest.param(GOOD_ID, "x..svs", id="double-dot-inside"),
    pytest.param(GOOD_ID, ".x.svs", id="leading-dot"),
    pytest.param(GOOD_ID, "x.SVS", id="uppercase-extension"),
    pytest.param(GOOD_ID, ".SVS", id="bare-uppercase-extension"),
    pytest.param(GOOD_ID, "xé.svs", id="non-ascii-letter"),
    pytest.param(GOOD_ID, "x\x00.svs", id="nul"),
    pytest.param(GOOD_ID, "x.svs\n", id="trailing-newline"),
    # the pattern bounds the stem (before ".svs") at 1 + 199 = 200 characters; 201 is refused
    pytest.param(GOOD_ID, "a" * 201 + ".svs", id="201-char-name"),
    pytest.param(GOOD_ID, "x.tif", id="wrong-extension"),
    pytest.param("../../etc", GOOD_NAME, id="traversal-id"),
    pytest.param(GOOD_ID.upper(), GOOD_NAME, id="uppercase-uuid"),
    pytest.param(GOOD_ID + "\n", GOOD_NAME, id="uuid-trailing-newline"),
    pytest.param(GOOD_ID[:-1], GOOD_NAME, id="short-uuid"),
    pytest.param("", GOOD_NAME, id="empty-id"),
]


@pytest.mark.parametrize(("gdc_file_id", "file_name"), UNSAFE)
def test_unsafe_identities_rejected_E_UNSAFE_NAME(gdc_file_id: str, file_name: str) -> None:
    with pytest.raises(SelectionError) as info:
        tcga_nsclc.validate_file_identity(gdc_file_id, file_name)
    assert info.value.code == "E_UNSAFE_NAME"
    text = str(info.value)
    assert (gdc_file_id == "" or gdc_file_id not in text) and file_name not in text
    assert tcga_nsclc.is_safe_file_identity(gdc_file_id, file_name) is False
    with pytest.raises(SelectionError):
        tcga_nsclc.slide_ref_for(gdc_file_id, file_name)


def test_name_length_boundary_and_non_strings() -> None:
    tcga_nsclc.validate_file_identity(GOOD_ID, "a" * 200 + ".svs")  # longest accepted stem
    for bad in (None, 3, b"x.svs"):
        assert tcga_nsclc.is_safe_file_identity(GOOD_ID, bad) is False
        assert tcga_nsclc.is_safe_file_identity(bad, GOOD_NAME) is False
        with pytest.raises(SelectionError):
            tcga_nsclc.validate_file_identity(GOOD_ID, bad)  # type: ignore[arg-type]


def test_slide_ref_for_rejects_traversal() -> None:
    assert tcga_nsclc.slide_ref_for(GOOD_ID, GOOD_NAME) == f"tcga_nsclc/slides/{GOOD_ID}/{GOOD_NAME}"
    for name in ("../x.svs", "a/b.svs", "x..svs"):
        with pytest.raises(SelectionError) as info:
            tcga_nsclc.slide_ref_for(GOOD_ID, name)
        assert info.value.code == "E_UNSAFE_NAME"


def test_slide_ref_round_trips_through_compute_slide_id() -> None:
    ref = tcga_nsclc.slide_ref_for(GOOD_ID, GOOD_NAME)
    slide_id = compute_slide_id(ref)
    assert is_valid_slide_id(slide_id)
    assert slide_id == compute_slide_id(f"tcga_nsclc/slides/{GOOD_ID}/{GOOD_NAME}")
    other = compute_slide_id(tcga_nsclc.slide_ref_for(GOOD_ID, "TCGA-Z9-A001-01Z-00-DX2.svs"))
    assert other != slide_id


# ------------------------------------------------------------------ Task 1: ensure_within
def test_ensure_within_rejects_escape_and_symlink(tmp_path) -> None:
    root = tmp_path / "slides"
    (root / "real").mkdir(parents=True)
    (root / "real" / "f.svs").write_bytes(b"x")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "f.svs").write_bytes(b"y")

    plain = root / "real" / "f.svs"
    assert cohort_io.ensure_within(root, plain) == plain.resolve()
    assert cohort_io.ensure_within(root, root) == root.resolve()
    assert cohort_io.ensure_within(root, root / "not" / "yet" / "there.svs") == (root / "not/yet/there.svs").resolve()
    assert cohort_io.ensure_within(root, root / "real" / ".." / "real" / "f.svs") == plain.resolve()

    for escaping in (root / "real" / ".." / ".." / "x", root / ".." / "outside" / "f.svs", tmp_path, outside / "f.svs"):
        with pytest.raises(UnsafePathError) as info:
            cohort_io.ensure_within(root, escaping)
        assert info.value.code == "E_UNSAFE_PATH"

    os.symlink(outside, root / "linked_dir")  # symlinked slide directory pointing out
    with pytest.raises(UnsafePathError):
        cohort_io.ensure_within(root, root / "linked_dir" / "f.svs")
    os.symlink(root / "real", root / "alias_inside")  # symlink that stays inside is still refused
    with pytest.raises(UnsafePathError):
        cohort_io.ensure_within(root, root / "alias_inside" / "f.svs")
    os.symlink(outside / "f.svs", root / "real" / "link.svs")  # symlinked file
    with pytest.raises(UnsafePathError):
        cohort_io.ensure_within(root, root / "real" / "link.svs")
    os.symlink(tmp_path / "missing", root / "real" / "dangling.svs")  # dangling link
    with pytest.raises(UnsafePathError):
        cohort_io.ensure_within(root, root / "real" / "dangling.svs")
    # a dot-dot step that would hop through a symlink is refused, not normalised away
    with pytest.raises(UnsafePathError):
        cohort_io.ensure_within(root, root / "linked_dir" / ".." / "real" / "f.svs")


def test_ensure_within_accepts_a_symlinked_root_but_not_a_symlink_below_it(tmp_path) -> None:
    real_root = tmp_path / "real_root"
    (real_root / "d").mkdir(parents=True)
    link_root = tmp_path / "link_root"
    os.symlink(real_root, link_root)
    assert cohort_io.ensure_within(link_root, link_root / "d" / "f.svs") == (real_root / "d" / "f.svs").resolve()
    assert cohort_io.ensure_within(link_root, real_root / "d" / "f.svs") == (real_root / "d" / "f.svs").resolve()
    os.symlink(real_root / "d", real_root / "e")
    with pytest.raises(UnsafePathError):
        cohort_io.ensure_within(link_root, link_root / "e" / "f.svs")


def test_ensure_within_message_carries_no_path_text(tmp_path) -> None:
    secret_dir = "TCGA-Z9-A001-secret"
    with pytest.raises(UnsafePathError) as info:
        cohort_io.ensure_within(tmp_path / "root", tmp_path / secret_dir / "f.svs")
    assert secret_dir not in str(info.value) and str(tmp_path) not in str(info.value)


def test_atomic_write_bytes_replaces_and_leaves_no_tmp(tmp_path) -> None:
    target = tmp_path / "sub" / "out.csv"
    cohort_io.atomic_write_bytes(target, b"first\n")
    assert target.read_bytes() == b"first\n"
    cohort_io.atomic_write_bytes(target, b"second\n")
    assert target.read_bytes() == b"second\n"
    assert sorted(p.name for p in target.parent.iterdir()) == ["out.csv"]


def test_atomic_write_bytes_failure_keeps_previous_content(tmp_path, monkeypatch) -> None:
    target = tmp_path / "out.bin"
    cohort_io.atomic_write_bytes(target, b"old")

    def boom(src, dst):
        raise OSError("replace failed")

    monkeypatch.setattr(cohort_io.os, "replace", boom)
    with pytest.raises(OSError):
        cohort_io.atomic_write_bytes(target, b"new")
    monkeypatch.undo()
    assert target.read_bytes() == b"old"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["out.bin"]
