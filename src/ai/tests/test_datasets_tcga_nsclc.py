"""TCGA-NSCLC constants, safe identity path, annotation classifier, summary and canonical writers (06-07).

Every identifier below is synthetic: ids are fixed-pattern UUIDs, barcodes use the unissued ``TCGA-Z*``
tissue-source codes.  Nothing is read from the real cohort.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from wsi_ai.datasets import cohort_io, tcga_nsclc
from wsi_ai.datasets.errors import SelectionError, UnsafePathError
from wsi_ai.imaging.patch_extraction import DEFAULT_MPP_TOLERANCE
from wsi_ai.imaging.tissue_detection import TissueDetectionConfig
from wsi_ai.privacy import PrivacyLeakError, scan_public_payload
from wsi_ai.slide_identity import compute_slide_id, is_valid_slide_id
from wsi_ai.tasks.task_config import TaskConfig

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


# ------------------------------------------------------------------ Task 2: constants
D10_ORDER = [
    "X_UNSAFE_NAME", "X_META_INCOMPLETE", "X_SAMPLE_TYPE", "X_NOT_DX", "X_MORPH", "X_METASTASIS_MIMIC",
    "X_ANNOT", "X_EXTRA_SLIDE", "X_QC_HEADER", "X_QC_NO_MPP", "X_QC_MPP_RANGE", "X_MAG20",
    "X_SITE_SINGLE_CLASS", "X_QC_UNAVAILABLE", "X_QC_MD5", "X_QC_OPEN", "X_QC_MAG_MISMATCH",
    "X_QC_TISSUE", "X_QC_GRID_CAP", "X_QC_MANUAL", "X_BALANCE_DROP",
]


def test_reason_codes_in_table_order() -> None:
    assert [r.value for r in tcga_nsclc.Reason] == D10_ORDER
    assert len(set(D10_ORDER)) == 21
    assert tcga_nsclc.STAGE_ORDER == ("metadata", "header", "frame", "qc", "balance")
    stages = tcga_nsclc.REASON_STAGES
    assert set(stages) == set(tcga_nsclc.Reason)
    assert stages[tcga_nsclc.Reason.X_QC_NO_MPP] == ("header", "qc")
    assert stages[tcga_nsclc.Reason.X_QC_MPP_RANGE] == ("header", "qc")
    assert stages[tcga_nsclc.Reason.X_UNSAFE_NAME] == ("metadata",)
    assert stages[tcga_nsclc.Reason.X_MAG20] == ("header",)
    assert stages[tcga_nsclc.Reason.X_SITE_SINGLE_CLASS] == ("frame",)
    assert stages[tcga_nsclc.Reason.X_QC_MANUAL] == ("qc",)
    assert stages[tcga_nsclc.Reason.X_BALANCE_DROP] == ("balance",)
    assert all(st in tcga_nsclc.STAGE_ORDER for sts in stages.values() for st in sts)
    assert [r.value for r in tcga_nsclc.METADATA_RULE_ORDER] == [
        "X_UNSAFE_NAME", "X_META_INCOMPLETE", "X_SAMPLE_TYPE", "X_NOT_DX", "X_MORPH",
        "X_METASTASIS_MIMIC", "X_ANNOT", "X_EXTRA_SLIDE",
    ]
    assert tcga_nsclc.Reason("X_MORPH") is tcga_nsclc.Reason.X_MORPH
    assert tcga_nsclc.Reason.X_MORPH == "X_MORPH"  # str enum: usable as a CSV/JSON value


def test_vocabularies() -> None:
    assert tcga_nsclc.TASK_ID == "tcga_nsclc_luad_lusc"
    assert tcga_nsclc.DATASET_NAME == "tcga_nsclc_luad_lusc_v1"
    assert tcga_nsclc.PROJECTS == ("TCGA-LUAD", "TCGA-LUSC")
    assert tcga_nsclc.CLASSES == ("LUAD", "LUSC")
    assert tcga_nsclc.PROJECT_TO_CLASS == {"TCGA-LUAD": "LUAD", "TCGA-LUSC": "LUSC"}
    allow = tcga_nsclc.MORPHOLOGY_ALLOWLIST
    assert set(allow) == {"LUAD", "LUSC"}
    assert set(allow["LUAD"]) == {
        "8140/3", "8255/3", "8550/3", "8260/3", "8252/3", "8250/3", "8253/3", "8480/3", "8230/3", "8507/3",
    }
    assert set(allow["LUSC"]) == {"8070/3", "8071/3", "8072/3", "8083/3", "8052/3"}
    assert tcga_nsclc.METASTASIS_MIMIC_MORPHOLOGIES == frozenset({"8490/3", "8310/3"})
    assert tcga_nsclc.MIXED_MORPHOLOGIES == frozenset({"8560/3", "8045/3"})
    assert not (set(allow["LUAD"]) | set(allow["LUSC"])) & (
        tcga_nsclc.METASTASIS_MIMIC_MORPHOLOGIES | tcga_nsclc.MIXED_MORPHOLOGIES
    )
    assert tcga_nsclc.CLASS_DISPLAY_NAMES["vi_review"] == "UNVERIFIED"
    assert tcga_nsclc.CLASS_DISPLAY_NAMES["LUAD"]["en"] == "Lung adenocarcinoma (LUAD)"
    assert tcga_nsclc.CLASS_DISPLAY_NAMES["LUSC"]["en"] == "Lung squamous cell carcinoma (LUSC)"
    assert set(tcga_nsclc.CLASS_DISPLAY_NAMES["LUAD"]) == {"en", "vi"}


def test_patch_definition_equals_phase2_defaults() -> None:
    pd = tcga_nsclc.PATCH_DEFINITION
    assert pd == tcga_nsclc.PatchDefinition(
        target_mpp=0.5, patch_px=256, mpp_tolerance=0.05, min_tissue_fraction=0.1,
        max_patch_count=100_000, thumbnail_max_dimension=1024,
    )
    assert pd.mpp_tolerance == DEFAULT_MPP_TOLERANCE
    assert pd.thumbnail_max_dimension == TissueDetectionConfig().thumbnail_max_dimension
    assert [f.name for f in dataclasses.fields(pd)] == [
        "target_mpp", "patch_px", "mpp_tolerance", "min_tissue_fraction", "max_patch_count", "thumbnail_max_dimension",
    ]
    with pytest.raises(dataclasses.FrozenInstanceError):
        pd.patch_px = 224  # type: ignore[misc]
    # prepare_features.py CLI defaults (--output-size, --min-tissue-fraction, --max-patches) match too
    text = (Path(__file__).resolve().parents[3] / "experiments" / "prepare_features.py").read_text()
    for flag, value in (("--output-size", pd.patch_px), ("--min-tissue-fraction", pd.min_tissue_fraction), ("--max-patches", pd.max_patch_count)):
        match = re.search(rf'"{flag}".*?default=([0-9_.]+)', text)
        assert match is not None and float(match.group(1).replace("_", "")) == value, flag
    assert tcga_nsclc.MPP_40X == (0.20, 0.30)
    assert tcga_nsclc.MPP_20X == (0.45, 0.55)
    assert tcga_nsclc.MIN_TISSUE_PATCHES == 50


def test_selection_config_defaults_and_fingerprint() -> None:
    cfg = tcga_nsclc.SelectionConfig()
    assert (cfg.selection_version, cfg.seed, cfg.target_per_class, cfg.per_site_cap) == ("v1", 1337, 75, 3)
    assert (cfg.reserve_per_stratum, cfg.n_folds, cfg.mag_policy, cfg.exclude_metastasis_mimic) == (2, 5, "auto", True)
    assert (cfg.mpp_40x, cfg.mpp_20x, cfg.min_tissue_patches) == (
        tcga_nsclc.MPP_40X, tcga_nsclc.MPP_20X, tcga_nsclc.MIN_TISSUE_PATCHES,
    )
    names = [f.name for f in dataclasses.fields(tcga_nsclc.SelectionConfig)]
    assert names == [
        "selection_version", "seed", "target_per_class", "per_site_cap", "reserve_per_stratum", "n_folds",
        "mag_policy", "exclude_metastasis_mimic", "mpp_40x", "mpp_20x", "min_tissue_patches",
    ]
    assert "min_balance_pairs_20x" not in names and "test_per_class" not in names
    assert tcga_nsclc.MAG_POLICIES == ("auto", "balance", "40x_only")
    assert cfg.test_per_class == 15

    fp = cfg.fingerprint()
    assert re.fullmatch(r"[0-9a-f]{16}", fp)
    canonical = json.dumps(cfg.to_dict(), sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n"
    assert fp == hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
    assert dataclasses.replace(cfg, seed=1338).fingerprint() != fp
    assert tcga_nsclc.SelectionConfig().fingerprint() == fp

    assert tcga_nsclc.SelectionConfig.from_dict(cfg.to_dict()) == cfg
    assert tcga_nsclc.SelectionConfig.from_dict(json.loads(json.dumps(cfg.to_dict()))) == cfg  # lists back to tuples
    assert tcga_nsclc.SelectionConfig.from_dict({"seed": 7}).seed == 7  # partial dicts keep the defaults
    with pytest.raises(dataclasses.FrozenInstanceError):
        cfg.seed = 1  # type: ignore[misc]


@pytest.mark.parametrize(
    "bad",
    [
        {"bogus": 1},
        {"min_balance_pairs_20x": 3},
        {"test_per_class": 15},
        {"mag_policy": "x"},
        {"seed": 1.5},
        {"seed": True},
        {"target_per_class": 0},
        {"per_site_cap": -1},
        {"n_folds": 0},
        {"min_tissue_patches": 0},
        {"reserve_per_stratum": -1},
        {"exclude_metastasis_mimic": "yes"},
        {"mpp_40x": (0.3, 0.2)},
        {"mpp_20x": (0.45,)},
        {"selection_version": ""},
    ],
)
def test_selection_config_rejects_bad_values(bad) -> None:
    with pytest.raises(ValueError):
        tcga_nsclc.SelectionConfig.from_dict(bad)


def test_cohort_size_presets() -> None:
    assert tcga_nsclc.COHORT_SIZES == {150: (75, 3), 100: (50, 2)}
    big = tcga_nsclc.SelectionConfig.for_cohort_size(150)
    assert (big.target_per_class, big.per_site_cap, big.test_per_class) == (75, 3, 15)
    small = tcga_nsclc.SelectionConfig.for_cohort_size(100)
    assert (small.target_per_class, small.per_site_cap, small.test_per_class) == (50, 2, 10)
    over = tcga_nsclc.SelectionConfig.for_cohort_size(150, seed=5, mag_policy="40x_only")
    assert (over.seed, over.mag_policy, over.target_per_class) == (5, "40x_only", 75)
    with pytest.raises(ValueError):
        tcga_nsclc.SelectionConfig.for_cohort_size(120)
    with pytest.raises(ValueError):
        tcga_nsclc.SelectionConfig.for_cohort_size(150, nope=1)


def test_prepare_failure_reasons_mapping() -> None:
    assert dict(tcga_nsclc.PREPARE_FAILURE_REASONS) == {
        "slide_unreadable": "X_QC_OPEN",
        "no_mpp": "X_QC_NO_MPP",
        "mpp_out_of_tolerance": "X_QC_MPP_RANGE",
        "candidate_cap_reached": "X_QC_GRID_CAP",
        "too_few_patches": "X_QC_TISSUE",
    }
    assert all(isinstance(v, tcga_nsclc.Reason) for v in tcga_nsclc.PREPARE_FAILURE_REASONS.values())
    assert tcga_nsclc.NOT_REPLACEABLE_PREPARE_CODES == frozenset({
        "slide_id_mismatch", "cuda_out_of_memory", "feature_cache_error", "internal_error", "manifest_error",
        "slide_missing",
    })
    assert not set(tcga_nsclc.PREPARE_FAILURE_REASONS) & tcga_nsclc.NOT_REPLACEABLE_PREPARE_CODES
    with pytest.raises(TypeError):
        tcga_nsclc.PREPARE_FAILURE_REASONS["x"] = tcga_nsclc.Reason.X_QC_OPEN  # type: ignore[index]


# ------------------------------------------------------------------ Task 2: annotations
#: (category, classification, expected action) for the 17 categories verified on DR46 (RESEARCH C2).
DR46_ANNOTATIONS = [
    ("Item is noncanonical", "Notification", "keep"),
    ("Prior malignancy", None, "keep"),
    ("Synchronous malignancy", None, "exclude"),
    ("History of unacceptable prior treatment related to a prior/other malignancy", None, "exclude"),
    ("History of acceptable prior treatment related to a prior/other malignancy", None, "keep"),
    ("Neoadjuvant therapy", None, "exclude"),
    ("Genotype mismatch", "Redaction", "exclude"),
    ("BCR Notification", "Notification", "keep"),
    ("Qualification metrics changed", None, "keep"),
    ("Sample compromised", None, "exclude"),
    ("General", "Observation", "keep"),
    ("Item may not meet study protocol", "Observation", "exclude"),
    ("Case submitted is found to be a recurrence after submission", None, "exclude"),
    ("Molecular analysis outside specification", None, "keep"),
    ("Tumor tissue origin incorrect", "Redaction", "exclude"),
    ("Item does not meet study protocol", None, "exclude"),
    ("Duplicate case", "Redaction", "exclude"),
]


def test_real_dr46_annotation_spellings_classified() -> None:
    assert len(DR46_ANNOTATIONS) == 17
    for category, classification, expected in DR46_ANNOTATIONS:
        decision = tcga_nsclc.classify_annotation(category, classification)
        assert decision.action == expected, category
        assert decision.rule, category
    # the two D-11 names that do not occur in DR46 stay classified for future releases
    assert tcga_nsclc.classify_annotation("Item flagged DNU", None).action == "exclude"
    assert tcga_nsclc.classify_annotation("Biospecimen identity unknown", None).action == "exclude"
    assert tcga_nsclc.classify_annotation("Recurrence after submission", None).action == "exclude"


def test_unacceptable_is_not_acceptable() -> None:
    bad = tcga_nsclc.classify_annotation("History of unacceptable prior treatment related to a prior/other malignancy", None)
    good = tcga_nsclc.classify_annotation("History of acceptable prior treatment related to a prior/other malignancy", None)
    assert (bad.action, good.action) == ("exclude", "keep")
    assert bad.rule != good.rule
    # the short D-11 names, with and without trailing text, never cross over
    assert tcga_nsclc.classify_annotation("History of unacceptable prior treatment", None).action == "exclude"
    assert tcga_nsclc.classify_annotation("History of acceptable prior treatment", None).action == "keep"
    assert tcga_nsclc.classify_annotation("History of acceptable prior treatment (verified)", None).action == "keep"
    # a substring of an excluded name is not a match: "acceptable" alone must not be keep or exclude
    assert tcga_nsclc.classify_annotation("acceptable", None).action == "unknown"
    assert tcga_nsclc.classify_annotation("Prior treatment history", None).action == "unknown"


def test_annotation_rule_terms_and_unknown() -> None:
    consent = tcga_nsclc.classify_annotation("Subject withdrew consent", None)
    assert (consent.action, consent.rule) == ("exclude", "annotation_rule:consent")
    qc = tcga_nsclc.classify_annotation("Center QC failed", None)
    assert (qc.action, qc.rule) == ("exclude", "annotation_rule:qc failed")
    for text, term in (
        ("Patient identity mismatch", "identity"),
        ("Pathology outside specification", "pathology outside specification"),
        ("Wrong tissue origin reported", "tissue origin"),
        ("Tumor type changed", "tumor type"),
        ("Tumor class but appears normal", "appears normal"),
    ):
        got = tcga_nsclc.classify_annotation(text, None)
        assert (got.action, got.rule) == ("exclude", f"annotation_rule:{term}"), text
    novel = tcga_nsclc.classify_annotation("Synthetic novel category", None)
    assert novel.action == "unknown"
    assert tcga_nsclc.classify_annotation("", None).action == "unknown"
    assert set(tcga_nsclc.ANNOTATION_EXCLUDE_TERMS) == {
        "consent", "identity", "pathology outside specification", "tissue origin", "tumor type",
        "appears normal", "qc failed",
    }
    # rule terms are checked only for categories in neither set: a KEEP name is never overridden by a term
    assert tcga_nsclc.classify_annotation("Molecular analysis outside specification", None).action == "keep"


def test_redaction_classification_excludes_even_a_keep_name() -> None:
    got = tcga_nsclc.classify_annotation("General", "Redaction")
    assert (got.action, got.rule) == ("exclude", "classification:redaction")
    assert tcga_nsclc.classify_annotation("Something new", " redaction ").action == "exclude"
    assert tcga_nsclc.classify_annotation("General", "Observation").action == "keep"
    assert tcga_nsclc.classify_annotation("General", None).action == "keep"


def test_annotation_exclude_and_keep_sets_are_disjoint_and_normalised() -> None:
    exclude, keep = tcga_nsclc.ANNOTATION_EXCLUDE, tcga_nsclc.ANNOTATION_KEEP
    assert isinstance(exclude, frozenset) and isinstance(keep, frozenset)
    assert not {tcga_nsclc.normalize_category(c) for c in exclude} & {tcga_nsclc.normalize_category(c) for c in keep}
    for name in (
        "Neoadjuvant therapy", "History of unacceptable prior treatment", "Synchronous malignancy",
        "Recurrence after submission", "Item does not meet study protocol", "Item may not meet study protocol",
        "Item flagged DNU", "Biospecimen identity unknown", "Tumor tissue origin incorrect",
        "Sample compromised", "Duplicate case", "Genotype mismatch",
        "History of unacceptable prior treatment related to a prior/other malignancy",
        "Case submitted is found to be a recurrence after submission",
    ):
        assert name in exclude, name
    for name in (
        "Prior malignancy", "History of acceptable prior treatment", "Item is noncanonical",
        "Qualification metrics changed", "Molecular analysis outside specification", "General",
        "BCR notification", "History of acceptable prior treatment related to a prior/other malignancy",
    ):
        assert name in keep, name


def test_normalize_category_and_slug() -> None:
    assert tcga_nsclc.normalize_category("  Item\t may   NOT\nmeet  study protocol ") == "item may not meet study protocol"
    assert tcga_nsclc.annotation_slug("BCR Notification") == "bcr_notification"
    assert tcga_nsclc.annotation_slug("  Item is noncanonical!! ") == "item_is_noncanonical"
    assert tcga_nsclc.annotation_slug("History of acceptable prior treatment related to a prior/other malignancy") == (
        "history_of_acceptable_prior_treatment_related_to_a_prior_other_malignancy"
    )
    assert re.fullmatch(r"[a-z0-9]+(_[a-z0-9]+)*", tcga_nsclc.annotation_slug("Q&A / x"))


def test_identity_and_category_equality_rules() -> None:
    # edge DATA-01 encoding: identifiers are exact, case-sensitive ASCII ...
    assert tcga_nsclc.is_safe_file_identity(GOOD_ID, GOOD_NAME) is True
    assert tcga_nsclc.is_safe_file_identity(GOOD_ID, GOOD_NAME.replace(".svs", ".SVS")) is False
    assert tcga_nsclc.is_safe_file_identity(GOOD_ID.upper(), GOOD_NAME) is False
    assert tcga_nsclc.is_safe_file_identity(GOOD_ID.replace("a", "\u0430"), GOOD_NAME) is False  # Cyrillic a
    assert tcga_nsclc.is_safe_file_identity(GOOD_ID, GOOD_NAME.replace("T", "\u0422", 1)) is False  # Cyrillic Te
    assert tcga_nsclc.is_safe_file_identity(GOOD_ID, "\uff21.svs") is False  # full-width A is not normalised in
    # ... while annotation categories compare after whitespace collapse + casefold
    base = tcga_nsclc.classify_annotation("Neoadjuvant therapy", None)
    for variant in ("NEOADJUVANT THERAPY", "  neoadjuvant   therapy  ", "Neoadjuvant\u00a0therapy", "Neoadjuvant\ttherapy"):
        assert tcga_nsclc.classify_annotation(variant, None) == base, repr(variant)
    assert tcga_nsclc.classify_annotation("Neoadjuvant therapy given", None).action == "exclude"  # startswith(name + " ")
    assert tcga_nsclc.classify_annotation("Neoadjuvanttherapy", None).action == "unknown"  # no whitespace invented
    assert tcga_nsclc.classify_annotation("Generalised finding", None).action == "unknown"  # "General" needs a word break


def test_annotation_decision_is_frozen() -> None:
    decision = tcga_nsclc.classify_annotation("General", None)
    assert isinstance(decision, tcga_nsclc.AnnotationDecision)
    with pytest.raises(dataclasses.FrozenInstanceError):
        decision.action = "exclude"  # type: ignore[misc]


# ------------------------------------------------------------------ Task 3: public_dataset_summary
D32_KEYS = [
    "name", "source", "gdc_data_release", "dbgap_accession", "counts", "cohort_id", "label_source",
    "label_csv_sha256", "selection_manifest_sha256", "selection_config_fingerprint", "synthetic",
    "acknowledgement", "attribution", "gdc_citation", "class_display_names",
]
LABEL_SOURCE = "GDC cases metadata, allowlist wsi_ai.datasets.tcga_nsclc.MORPHOLOGY_ALLOWLIST (Data Release 0.0)"


def _task(dataset_overrides: dict | None = None, **extra) -> TaskConfig:
    dataset = {
        "name": "tcga_nsclc_luad_lusc_v1",
        "source": "NCI Genomic Data Commons",
        "gdc_data_release": "0.0",
        "dbgap_accession": "phs000000",
        "counts": {"patients": 150, "per_class": {"LUAD": 75, "LUSC": 75}, "institutions": 20},
        "cohort_id": "cohort_" + "0" * 16,
        "label_csv_sha256": "a" * 64,
        "selection_manifest_sha256": "b" * 64,
        "selection_config_fingerprint": "c" * 16,
        "synthetic": True,
        "selection_manifest": "../../data/raw/x.csv",
        "gdc_filters": {"project": "x"},
        **(dataset_overrides or {}),
    }
    data = {
        "task_id": tcga_nsclc.TASK_ID,
        "task_name": "NSCLC histological subtype: LUAD vs LUSC",
        "label_mapping": {"LUAD": 0, "LUSC": 1},
        "label_source": LABEL_SOURCE,
        "dataset": dataset,
        "acknowledgement": "tampered text",
        "gdc_citation": "tampered citation",
        "class_display_names": tcga_nsclc.CLASS_DISPLAY_NAMES,
        "label_provenance": {"files_sha256": "d" * 64},
        "stray": "TCGA-Z9-A001",
        **extra,
    }
    return TaskConfig.from_dict(data)


def test_public_dataset_summary_allowlist_constants_and_scan() -> None:
    out = tcga_nsclc.public_dataset_summary(_task())
    assert list(out) == D32_KEYS == list(tcga_nsclc.PUBLIC_SUMMARY_KEYS)
    assert out["acknowledgement"] == tcga_nsclc.TCGA_ACKNOWLEDGEMENT
    assert out["gdc_citation"] == tcga_nsclc.GDC_CITATION
    assert out["attribution"] == tcga_nsclc.attribution_text("0.0", "phs000000")
    assert out["label_source"] == LABEL_SOURCE
    assert out["name"] == "tcga_nsclc_luad_lusc_v1" and out["synthetic"] is True
    assert out["counts"]["per_class"] == {"LUAD": 75, "LUSC": 75}
    assert out["class_display_names"] == tcga_nsclc.CLASS_DISPLAY_NAMES
    for dropped in ("selection_manifest", "stray", "label_provenance", "gdc_filters", "dataset", "task_id"):
        assert dropped not in out
    assert scan_public_payload(out, url_fields=tcga_nsclc.PUBLIC_TEXT_FIELDS) == []
    json.dumps(out)  # JSON-ready


def test_public_dataset_summary_returns_copies() -> None:
    task = _task()
    out = tcga_nsclc.public_dataset_summary(task)
    out["counts"]["patients"] = -1
    out["class_display_names"]["LUAD"]["en"] = "changed"
    assert task.extra["dataset"]["counts"]["patients"] == 150
    assert tcga_nsclc.CLASS_DISPLAY_NAMES["LUAD"]["en"] == "Lung adenocarcinoma (LUAD)"


def test_public_dataset_summary_raises_on_leak() -> None:
    with pytest.raises(PrivacyLeakError):
        tcga_nsclc.public_dataset_summary(_task({"name": "TCGA-Z9-A001-leak"}))
    with pytest.raises(PrivacyLeakError):
        tcga_nsclc.public_dataset_summary(_task({"cohort_id": "data/raw/x.csv"}))
    leaky_counts = {"counts": {"by_site": {"/home/user/data/raw/x.svs": 1}}}
    with pytest.raises(PrivacyLeakError):
        tcga_nsclc.public_dataset_summary(_task(leaky_counts))


def test_public_dataset_summary_requires_release_and_dbgap() -> None:
    for key in ("gdc_data_release", "dbgap_accession"):
        task = _task()
        del task.extra["dataset"][key]
        with pytest.raises(ValueError, match=key):
            tcga_nsclc.public_dataset_summary(task)
    bare = TaskConfig.from_dict({"task_id": "x_task", "task_name": "x", "label_mapping": {"A": 0, "B": 1}})
    with pytest.raises(ValueError):
        tcga_nsclc.public_dataset_summary(bare)


# ------------------------------------------------------------------ Task 3: canonical writers
def test_canonical_json_bytes_sorted_compact_newline() -> None:
    out = cohort_io.canonical_json_bytes({"b": [1, 2], "a": {"z": 1, "y": None}, "é": "ü"})
    assert out == '{"a":{"y":null,"z":1},"b":[1,2],"é":"ü"}\n'.encode()
    assert out.endswith(b"\n") and not out.endswith(b"\n\n")
    assert cohort_io.canonical_json_bytes({"x": 1, "y": 2}) == cohort_io.canonical_json_bytes({"y": 2, "x": 1})
    with pytest.raises(ValueError):
        cohort_io.canonical_json_bytes({"x": float("nan")})


def test_fmt_float_round6_and_negative_zero() -> None:
    assert cohort_io.fmt_float(-1e-17) == "0.0"
    assert cohort_io.fmt_float(-0.0) == "0.0"
    assert cohort_io.fmt_float(0.1234567) == "0.123457"
    assert cohort_io.fmt_float(1.0) == "1.0"
    assert cohort_io.fmt_float(0.25) == "0.25"
    assert cohort_io.fmt_float(1234567.0000004) == "1234567.0"
    assert "-0.0" not in cohort_io.fmt_float(-4e-7)
    for bad in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError):
            cohort_io.fmt_float(bad)


def test_csv_bytes_lf_no_bom_minimal_quoting() -> None:
    out = cohort_io.csv_bytes(
        ["id", "name", "ratio", "ok", "n", "note"],
        [["a", "plain", 0.5, True, 3, None], ["b", 'has,comma "q"', -1e-17, False, 0, "line\nbreak"]],
    )
    assert not out.startswith(b"\xef\xbb\xbf") and b"\r" not in out
    assert out == (
        b'id,name,ratio,ok,n,note\n'
        b'a,plain,0.5,true,3,\n'
        b'b,"has,comma ""q""",0.0,false,0,"line\nbreak"\n'
    )
    assert cohort_io.csv_bytes(["h"], []) == b"h\n"
    assert cohort_io.csv_bytes(["name"], [["Ung thư"]]) == "name\nUng thư\n".encode()
    with pytest.raises(ValueError):
        cohort_io.csv_bytes(["a", "b"], [["only-one"]])
    with pytest.raises(TypeError):
        cohort_io.csv_bytes(["a"], [[object()]])


def test_jsonl_bytes_one_object_per_line() -> None:
    out = cohort_io.jsonl_bytes([{"b": 1, "a": 2}, {"c": [1]}])
    assert out == b'{"a":2,"b":1}\n{"c":[1]}\n'
    assert cohort_io.jsonl_bytes([]) == b""
    assert all(json.loads(line) for line in out.splitlines())


def test_sha256_hex_and_file(tmp_path) -> None:
    assert cohort_io.sha256_hex(b"abc") == hashlib.sha256(b"abc").hexdigest()
    assert cohort_io.sha256_hex(b"") == hashlib.sha256(b"").hexdigest()
    data = os.urandom(10_000)
    path = tmp_path / "blob.bin"
    path.write_bytes(data)
    assert cohort_io.sha256_file(path) == hashlib.sha256(data).hexdigest()
    assert cohort_io.sha256_file(path, chunk_bytes=7) == hashlib.sha256(data).hexdigest()
    with pytest.raises(ValueError):
        cohort_io.sha256_file(path, chunk_bytes=0)


def test_annotation_rule_is_the_most_specific_name_and_hash_seed_free() -> None:
    long_bad = "History of unacceptable prior treatment related to a prior/other malignancy"
    got = tcga_nsclc.classify_annotation(long_bad, None)
    assert got.rule == "exclude:history_of_unacceptable_prior_treatment_related_to_a_prior_other_malignancy"
    assert tcga_nsclc.classify_annotation("History of unacceptable prior treatment", None).rule == (
        "exclude:history_of_unacceptable_prior_treatment"
    )
    long_ok = "History of acceptable prior treatment related to a prior/other malignancy"
    assert tcga_nsclc.classify_annotation(long_ok, None).rule == (
        "keep:history_of_acceptable_prior_treatment_related_to_a_prior_other_malignancy"
    )
    code = (
        "from wsi_ai.datasets.tcga_nsclc import classify_annotation as c;"
        f"print(c({long_bad!r}, None).rule, c({long_ok!r}, None).rule)"
    )
    outputs = set()
    for seed in ("0", "1", "2", "random"):
        env = {**os.environ, "PYTHONHASHSEED": seed}
        env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1]) + os.pathsep + env.get("PYTHONPATH", "")
        outputs.add(subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True).stdout)
    assert len(outputs) == 1
