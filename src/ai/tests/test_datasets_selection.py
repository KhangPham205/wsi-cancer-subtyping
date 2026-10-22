"""Label rule, exclusions, annotations and the frame of the TCGA-NSCLC cohort (Phase 6, 06-08).

Every input is the SYNTHETIC GDC of ``gdc_fixtures`` (uuid5 ids, ``TCGA-Z*`` barcodes); nothing
is read from the real cohort and nothing here says anything about it.
"""

from __future__ import annotations

import copy
import csv
import dataclasses
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
import yaml
from gdc_fixtures import (
    PRESET_DR46_LIKE,
    PRESET_SMALL,
    CohortSpec,
    SiteSpec,
    SyntheticGdc,
    header_record,
    make_cohort,
)
from test_datasets_label_csv_loaders import (
    RETRIEVED_AT,
    SyntheticBuild,
    build_synthetic_cohort,
    freeze_synthetic,
)
from wsi_ai import privacy
from wsi_ai.datasets import cohort_io, selection
from wsi_ai.datasets.errors import SelectionError, SelectionInvariantError
from wsi_ai.datasets.selection import (
    SELECTION_COLUMNS,
    Frame,
    FrozenMetadata,
    SelectionResult,
    apply_header_stage,
    assert_selection_invariants,
    build_frame,
    draw_selection,
    hash_rank,
)
from wsi_ai.datasets.tcga_nsclc import (
    CLASS_DISPLAY_NAMES,
    GDC_CITATION,
    PUBLIC_TEXT_FIELDS,
    TCGA_ACKNOWLEDGEMENT,
    Reason,
    SelectionConfig,
    attribution_text,
    slide_ref_for,
)
from wsi_ai.slide_identity import compute_slide_id
from wsi_ai.tasks.labels import load_labeled_dataset
from wsi_ai.tasks.splits import (
    SITE_CV_5X3,
    SplitConfig,
    make_cv_split,
    make_split,
    site_preserved_kfold,
)
from wsi_ai.tasks.task_config import TaskConfig, load_task_config

AI_ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent

CFG = SelectionConfig()


def _meta(gdc: SyntheticGdc) -> FrozenMetadata:
    return FrozenMetadata(
        files=tuple(gdc.files),
        cases=tuple(gdc.cases),
        annotations=tuple(gdc.annotations),
        projects=tuple(gdc.projects),
        status=gdc.status,
        freeze={"data_release": gdc.status["data_release"]},
    )


@pytest.fixture(scope="module")
def small() -> SyntheticGdc:
    return make_cohort(PRESET_SMALL)


@pytest.fixture(scope="module")
def small_frame(small: SyntheticGdc) -> Frame:
    return build_frame(_meta(small), CFG)


def _row_of(frame: Frame, gdc: SyntheticGdc, trap: str) -> Any:
    file_id = gdc.traps[trap]
    return next((row for row in frame.rows if row.gdc_file_id == file_id), None)


# ------------------------------------------------------------------ tracer: label, slide, order
def test_frozen_metadata_properties(small: SyntheticGdc) -> None:
    meta = _meta(small)
    assert meta.synthetic is True
    assert meta.data_release == small.status["data_release"]


def test_label_from_project_id_not_filename(small: SyntheticGdc, small_frame: Frame) -> None:
    """The swapped_tss trap is a LUAD case whose barcode TSS code belongs to a LUSC site: it stays LUAD."""
    row = _row_of(small_frame, small, "swapped_tss")
    assert row is not None
    assert row.class_label == "LUAD" and row.project_id == "TCGA-LUAD"
    lusc_partner = _row_of(small_frame, small, "two_dx_files")
    assert lusc_partner is not None and lusc_partner.class_label == "LUSC"
    assert lusc_partner.project_id == "TCGA-LUSC"
    # Both share the trap site's institution: the label never follows the TSS code.
    assert row.site_id == lusc_partner.site_id


def test_label_ignores_file_name_and_barcode(small: SyntheticGdc) -> None:
    """Changing the TSS code of a clean LUAD patient leaves its label (the project) untouched."""
    meta = _meta(small)
    clean = next(h for h in meta.files if h["cases"][0]["project"]["project_id"] == "TCGA-LUAD")
    baseline = {r.gdc_file_id: r for r in build_frame(meta, CFG).rows}[clean["file_id"]]
    assert baseline.class_label == "LUAD"
    # The class is the project, even when everything else in the row looks LUSC-like.
    swapped = copy.deepcopy(list(meta.cases))
    for case in swapped:
        if case["case_id"] == clean["cases"][0]["case_id"]:
            case["tissue_source_site"]["code"] = "ZZ"
    changed = FrozenMetadata(meta.files, tuple(swapped), meta.annotations, meta.projects, meta.status, meta.freeze)
    row = {r.gdc_file_id: r for r in build_frame(changed, CFG).rows}[clean["file_id"]]
    assert row.class_label == "LUAD" and row.tss_code == "ZZ"


def test_slide_resolved_by_filename_not_cardinality(small: SyntheticGdc, small_frame: Frame) -> None:
    """A sample listing DX1, DX2 and DX10 resolves the slide each file actually holds (RESEARCH C1)."""
    hit = next(h for h in small.files if h["file_id"] == small.traps["multi_slide_sample"])
    listed = [s["submitter_id"] for p in hit["cases"][0]["samples"][0]["portions"] for s in p["slides"]]
    assert len(listed) == 3
    slide = selection.resolve_slide_submitter(hit["file_name"], hit["cases"][0])
    assert slide is not None and slide.endswith("-DX1")
    row = _row_of(small_frame, small, "multi_slide_sample")
    assert row is not None and row.slide_submitter_id == slide and row.dx_index == 1


def test_dx1_does_not_match_dx10(small: SyntheticGdc) -> None:
    dx10 = next(h for h in small.files if h["file_id"] == small.traps["dx10_file"])
    slide = selection.resolve_slide_submitter(dx10["file_name"], dx10["cases"][0])
    assert slide is not None and slide.endswith("-DX10")
    case = {"samples": [{"portions": [{"slides": [{"submitter_id": "S-DX1"}, {"submitter_id": "S-DX10"}]}]}]}
    assert selection.resolve_slide_submitter("S-DX10.ABC.svs", case) == "S-DX10"
    assert selection.resolve_slide_submitter("S-DX1.ABC.svs", case) == "S-DX1"
    assert selection.resolve_slide_submitter("S-DX2.ABC.svs", case) is None
    # A name that fits two different slides is ambiguous.
    clash = {"samples": [{"portions": [{"slides": [{"submitter_id": "S"}, {"submitter_id": "S.A"}]}]}]}
    assert selection.resolve_slide_submitter("S.A.x.svs", clash) is None


def test_frame_rows_sorted_by_patient_id(small_frame: Frame) -> None:
    patients = [row.patient_id for row in small_frame.rows]
    assert patients and patients == sorted(patients)
    assert selection.FRAME_COLUMNS[:11] == (
        "patient_id",
        "class_label",
        "site_id",
        "institution_name",
        "tss_code",
        "gdc_file_id",
        "file_name",
        "md5sum",
        "file_size",
        "dx_index",
        "slide_submitter_id",
    )
    assert tuple(small_frame.rows[0].to_dict()) == selection.FRAME_COLUMNS
    assert selection.EXCLUSION_COLUMNS == (
        "gdc_file_id",
        "patient_id",
        "project_id",
        "site_id",
        "stage",
        "reason_code",
        "detail",
    )


# ------------------------------------------------------------------ helpers for the exclusion tests
def _with(
    meta: FrozenMetadata, *, files: Any = None, cases: Any = None, annotations: Any = None
) -> FrozenMetadata:
    return FrozenMetadata(
        tuple(meta.files if files is None else files),
        tuple(meta.cases if cases is None else cases),
        tuple(meta.annotations if annotations is None else annotations),
        meta.projects,
        meta.status,
        meta.freeze,
    )


def _exclusion_of(frame: Frame, gdc: SyntheticGdc, trap: str) -> Any:
    file_id = gdc.traps[trap]
    found = [e for e in frame.exclusions if e.gdc_file_id == file_id]
    assert len(found) <= 1
    return found[0] if found else None


def _case_of(meta: FrozenMetadata, trap_patient: str) -> dict[str, Any]:
    return next(c for c in meta.cases if c["submitter_id"] == trap_patient)


# ------------------------------------------------------------------ morphology and diagnoses
def test_non_primary_diagnosis_rows_ignored(small: SyntheticGdc, small_frame: Frame) -> None:
    """The patient has a non-primary 8070/3 row; only the primary diagnosis decides, so the LUAD stays."""
    row = _row_of(small_frame, small, "non_primary_diagnosis")
    assert row is not None and row.class_label == "LUAD"
    assert row.morphology_icdo3 != "8070/3"
    assert _exclusion_of(small_frame, small, "non_primary_diagnosis") is None


@pytest.mark.parametrize("trap", ["morph_outside", "mixed_morph", "mixed_8045", "not_reported"])
def test_morph_outside_allowlist_X_MORPH(small: SyntheticGdc, small_frame: Frame, trap: str) -> None:
    exclusion = _exclusion_of(small_frame, small, trap)
    assert exclusion is not None and exclusion.reason_code == "X_MORPH"
    assert exclusion.stage == "metadata" and exclusion.detail == "X_MORPH"
    assert _row_of(small_frame, small, trap) is None


def test_mixed_morph_excluded(small: SyntheticGdc, small_frame: Frame) -> None:
    """8560/3 (adenosquamous) is mixed, not LUAD; 8045/3 is not a squamous cell carcinoma."""
    assert small.traps["mixed_morph"] != small.traps["mixed_8045"]
    for trap in ("mixed_morph", "mixed_8045"):
        assert _exclusion_of(small_frame, small, trap).reason_code == "X_MORPH"


@pytest.mark.parametrize("trap", ["mimic", "mimic_8310"])
def test_metastasis_mimic_default_and_flag(small: SyntheticGdc, small_frame: Frame, trap: str) -> None:
    exclusion = _exclusion_of(small_frame, small, trap)
    assert exclusion is not None and exclusion.reason_code == "X_METASTASIS_MIMIC"
    assert _row_of(small_frame, small, trap) is None
    keep = build_frame(_meta(small), SelectionConfig(exclude_metastasis_mimic=False))
    assert _exclusion_of(keep, small, trap) is None
    row = _row_of(keep, small, trap)
    assert row is not None and row.class_label == "LUAD"


def test_mimic_morphology_in_a_lusc_case_is_X_MORPH(small: SyntheticGdc) -> None:
    """The mimic morphologies are LUAD patterns; in a LUSC case they are simply not allowlisted."""
    meta = _meta(small)
    patient = small.expected["trap_patient"]["two_dx_files"]
    case = copy.deepcopy(_case_of(meta, patient))
    case["diagnoses"][0]["morphology"] = "8490/3"
    cases = [case if c["case_id"] == case["case_id"] else c for c in meta.cases]
    frame = build_frame(_with(meta, cases=cases), CFG)
    kept = next(e for e in frame.exclusions if e.gdc_file_id == small.traps["two_dx_files"])
    assert kept.reason_code == "X_MORPH"


# ------------------------------------------------------------------ sample, slide type, incomplete metadata
def test_recurrent_sample_X_SAMPLE_TYPE(small: SyntheticGdc, small_frame: Frame) -> None:
    exclusion = _exclusion_of(small_frame, small, "recurrent")
    assert exclusion is not None and exclusion.reason_code == "X_SAMPLE_TYPE"
    assert exclusion.detail == "X_SAMPLE_TYPE"


@pytest.mark.parametrize("trap", ["not_dx", "not_dx_slide_name"])
def test_not_dx_by_preservation_or_slide_name(small: SyntheticGdc, small_frame: Frame, trap: str) -> None:
    exclusion = _exclusion_of(small_frame, small, trap)
    assert exclusion is not None and exclusion.reason_code == "X_NOT_DX" and exclusion.detail == "X_NOT_DX"


def test_file_name_inconsistency_X_META_INCOMPLETE(small: SyntheticGdc, small_frame: Frame) -> None:
    exclusion = _exclusion_of(small_frame, small, "filename_inconsistent")
    assert exclusion is not None and exclusion.reason_code == "X_META_INCOMPLETE"
    assert exclusion.detail == "X_META_INCOMPLETE"
    assert exclusion.patient_id == small.expected["trap_patient"]["filename_inconsistent"]


@pytest.mark.parametrize("trap", ["two_primary", "missing_tss_name"])
def test_ambiguous_or_missing_case_data_X_META_INCOMPLETE(small: SyntheticGdc, small_frame: Frame, trap: str) -> None:
    exclusion = _exclusion_of(small_frame, small, trap)
    assert exclusion is not None and exclusion.reason_code == "X_META_INCOMPLETE"


@pytest.mark.parametrize("diagnoses", [None, []])
def test_null_diagnoses_meta_incomplete(small: SyntheticGdc, diagnoses: Any) -> None:
    """A case whose diagnoses list is empty or null gives X_META_INCOMPLETE (edge DATA-01)."""
    meta = _meta(small)
    patient = small.expected["trap_patient"]["two_dx_files"]
    case = copy.deepcopy(_case_of(meta, patient))
    case["diagnoses"] = diagnoses
    cases = [case if c["case_id"] == case["case_id"] else c for c in meta.cases]
    frame = build_frame(_with(meta, cases=cases), CFG)
    exclusion = next(e for e in frame.exclusions if e.gdc_file_id == small.traps["two_dx_files"])
    assert exclusion.reason_code == "X_META_INCOMPLETE"
    assert not any(r.gdc_file_id == small.traps["two_dx_files"] for r in frame.rows)


def test_patient_id_must_match_the_slide_barcode(small: SyntheticGdc) -> None:
    meta = _meta(small)
    patient = small.expected["trap_patient"]["two_dx_files"]
    case = copy.deepcopy(_case_of(meta, patient))
    case["submitter_id"] = "TCGA-Z0-9999"
    cases = [case if c["case_id"] == case["case_id"] else c for c in meta.cases]
    files = copy.deepcopy(list(meta.files))
    for hit in files:
        if hit["cases"][0]["case_id"] == case["case_id"]:
            hit["cases"][0]["submitter_id"] = "TCGA-Z0-9999"
    frame = build_frame(_with(meta, files=files, cases=cases), CFG)
    exclusion = next(e for e in frame.exclusions if e.gdc_file_id == small.traps["two_dx_files"])
    assert exclusion.reason_code == "X_META_INCOMPLETE"


# ------------------------------------------------------------------ one slide per patient
def test_one_slide_lowest_dx_then_filename_X_EXTRA_SLIDE(small: SyntheticGdc, small_frame: Frame) -> None:
    for kept, extra in (
        ("two_dx_files", "two_dx_files_extra"),
        ("multi_slide_sample", "dx10_file"),
        ("dx_tie", "dx_tie_extra"),
    ):
        row = _row_of(small_frame, small, kept)
        exclusion = _exclusion_of(small_frame, small, extra)
        assert row is not None, kept
        assert exclusion is not None and exclusion.reason_code == "X_EXTRA_SLIDE", extra
        assert exclusion.detail == "X_EXTRA_SLIDE" and exclusion.patient_id == row.patient_id
        assert _row_of(small_frame, small, extra) is None
    tie_kept = _row_of(small_frame, small, "dx_tie")
    tie_extra = next(h for h in small.files if h["file_id"] == small.traps["dx_tie_extra"])
    assert tie_kept.file_name < tie_extra["file_name"]  # the smaller file_name wins ...
    assert tie_kept.gdc_file_id > tie_extra["file_id"]  # ... although its id is the larger one


def test_dx_index_is_compared_numerically(small: SyntheticGdc) -> None:
    """DX2 beats DX10 (a string comparison would keep DX10)."""
    meta = _meta(small)
    hits = list(meta.files)
    dx1 = next(h for h in hits if h["file_id"] == small.traps["multi_slide_sample"])
    dx10 = next(h for h in hits if h["file_id"] == small.traps["dx10_file"])
    dx2 = copy.deepcopy(dx10)
    slide2 = dx10["file_name"].split(".")[0].replace("-DX10", "-DX2")
    dx2["file_id"] = "11111111-2222-5333-8444-555555555555"
    dx2["file_name"] = f"{slide2}.{dx2['file_id'].upper()}.svs"
    files = [h for h in hits if h is not dx1] + [dx2]
    frame = build_frame(_with(meta, files=files), CFG)
    kept = next(r for r in frame.rows if r.gdc_file_id == dx2["file_id"])
    assert kept.dx_index == 2
    extra = next(e for e in frame.exclusions if e.gdc_file_id == dx10["file_id"])
    assert extra.reason_code == "X_EXTRA_SLIDE"


# ------------------------------------------------------------------ unsafe identities
UNSAFE_TRAPS = [
    "unsafe_dotdot_name",
    "unsafe_slash_name",
    "unsafe_backslash_name",
    "unsafe_double_dot_name",
    "unsafe_leading_dot_name",
    "unsafe_file_id",
]


@pytest.mark.parametrize("trap", UNSAFE_TRAPS)
def test_unsafe_file_name_or_id_X_UNSAFE_NAME(small: SyntheticGdc, small_frame: Frame, trap: str) -> None:
    exclusion = _exclusion_of(small_frame, small, trap)
    assert exclusion is not None and exclusion.reason_code == "X_UNSAFE_NAME"
    assert exclusion.stage == "metadata" and exclusion.detail == "X_UNSAFE_NAME"
    assert not any(row.gdc_file_id == small.traps[trap] for row in small_frame.rows)
    for row in small_frame.rows:  # no unsafe string ever reaches a row
        assert "/" not in row.file_name and "\\" not in row.file_name and ".." not in row.file_name


def test_unsafe_row_is_judged_before_any_other_rule(small: SyntheticGdc) -> None:
    """An unsafe file that would also fail X_MORPH reports only X_UNSAFE_NAME (the strings are untrusted)."""
    meta = _meta(small)
    patient = small.expected["trap_patient"]["unsafe_slash_name"]
    case = copy.deepcopy(_case_of(meta, patient))
    case["diagnoses"][0]["morphology"] = "8490/3"
    case["tissue_source_site"]["name"] = None
    cases = [case if c["case_id"] == case["case_id"] else c for c in meta.cases]
    frame = build_frame(_with(meta, cases=cases), CFG)
    exclusion = next(e for e in frame.exclusions if e.gdc_file_id == small.traps["unsafe_slash_name"])
    assert exclusion.reason_code == "X_UNSAFE_NAME" and exclusion.detail == "X_UNSAFE_NAME"
    assert exclusion.site_id == ""


# ------------------------------------------------------------------ first failing rule, detail, bookkeeping
def test_reason_code_is_first_failing_detail_lists_all(small: SyntheticGdc) -> None:
    meta = _meta(small)
    patient = small.expected["trap_patient"]["recurrent"]
    case = copy.deepcopy(_case_of(meta, patient))
    case["diagnoses"][0]["morphology"] = "8070/3"  # a LUAD case with a squamous morphology
    cases = [case if c["case_id"] == case["case_id"] else c for c in meta.cases]
    frame = build_frame(_with(meta, cases=cases), CFG)
    exclusion = next(e for e in frame.exclusions if e.gdc_file_id == small.traps["recurrent"])
    assert exclusion.reason_code == "X_SAMPLE_TYPE"
    assert exclusion.detail == "X_SAMPLE_TYPE;X_MORPH"


def test_every_excluded_file_has_exactly_one_exclusion_row(small: SyntheticGdc, small_frame: Frame) -> None:
    all_ids = [hit["file_id"] for hit in small.files]
    row_ids = {row.gdc_file_id for row in small_frame.rows}
    excluded = [e.gdc_file_id for e in small_frame.exclusions]
    assert len(set(excluded)) == len(excluded)  # one row per file
    assert row_ids.isdisjoint(excluded)
    assert sorted(row_ids | set(excluded)) == sorted(all_ids)
    assert all(e.reason_code in e.detail.split(";") for e in small_frame.exclusions)


def test_duplicate_file_ids_are_refused(small: SyntheticGdc) -> None:
    meta = _meta(small)
    files = [*meta.files, copy.deepcopy(meta.files[0])]
    with pytest.raises(SelectionError) as info:
        build_frame(_with(meta, files=files), CFG)
    assert info.value.code == "E_METADATA_INCONSISTENT"


# ------------------------------------------------------------------ annotations (patient level, fail closed)
def _annotation(patient: str, category: str, classification: str = "Notification") -> dict[str, Any]:
    return {
        "case_submitter_id": patient,
        "entity_submitter_id": patient,
        "entity_type": "Case",
        "category": category,
        "classification": classification,
        "status": "Approved",
        "state": "released",
    }


def test_annotation_exclude_keep_and_redaction(small: SyntheticGdc, small_frame: Frame) -> None:
    """Every verified DR46 spelling, the Redaction classification and a mixed patient land as the fixture says."""
    traps = [t for t in small.traps if t.startswith("annot_") and t != "annot_unknown"]
    assert len(traps) >= 20
    for trap in traps:
        outcome = small.expected["by_trap"][trap]
        if outcome == "eligible":
            assert _row_of(small_frame, small, trap) is not None, trap
        else:
            exclusion = _exclusion_of(small_frame, small, trap)
            assert exclusion is not None and exclusion.reason_code == outcome == "X_ANNOT", trap
            assert exclusion.stage == "metadata"
    redaction = _exclusion_of(small_frame, small, "annot_redaction_keep_category")
    assert redaction.detail == "X_ANNOT;classification:redaction"
    named = _exclusion_of(small_frame, small, "annot_unacceptable")
    assert named.detail == "X_ANNOT;exclude:history_of_unacceptable_prior_treatment_related_to_a_prior_other_malignancy"
    assert _row_of(small_frame, small, "annot_acceptable") is not None  # "un" is not a substring match


def test_annotation_applies_to_every_file_of_the_patient(small: SyntheticGdc) -> None:
    meta = _meta(small)
    patient = small.expected["trap_patient"]["two_dx_files"]
    annotations = [*meta.annotations, _annotation(patient, "Neoadjuvant therapy")]
    frame = build_frame(_with(meta, annotations=annotations), CFG)
    for trap in ("two_dx_files", "two_dx_files_extra"):
        exclusion = _exclusion_of(frame, small, trap)
        assert exclusion.reason_code == "X_ANNOT"
        assert exclusion.detail == "X_ANNOT;exclude:neoadjuvant_therapy"  # patient level, before X_EXTRA_SLIDE
    assert not any(r.patient_id == patient for r in frame.rows)


@pytest.mark.parametrize(
    ("category", "term"),
    [
        ("Subject withdrew consent", "consent"),
        ("Specimen identity discrepancy", "identity"),
        ("Pathology outside specification", "pathology outside specification"),
        ("Center QC failed", "qc failed"),
        ("Tumor type incorrect", "tumor type"),
    ],
)
def test_annotation_rule_excludes_consent_identity_pathology_qc(
    small: SyntheticGdc, small_frame: Frame, category: str, term: str
) -> None:
    meta = _meta(small)
    row = small_frame.rows[0]
    frame = build_frame(_with(meta, annotations=[*meta.annotations, _annotation(row.patient_id, category)]), CFG)
    exclusion = next(e for e in frame.exclusions if e.gdc_file_id == row.gdc_file_id)
    assert exclusion.reason_code == "X_ANNOT" and exclusion.detail == f"X_ANNOT;annotation_rule:{term}"
    assert not any(r.patient_id == row.patient_id for r in frame.rows)
    consent = _exclusion_of(small_frame, small, "annot_consent")
    assert consent.detail == "X_ANNOT;annotation_rule:consent"


def test_unknown_annotation_category_fails_closed() -> None:
    gdc = make_cohort(CohortSpec(PRESET_SMALL.sites, include_traps=True, include_unknown_annotation=True))
    assert gdc.expected["unknown_categories"] == ["Synthetic novel category"]
    with pytest.raises(SelectionError) as info:
        build_frame(_meta(gdc), CFG)
    assert info.value.code == "E_UNKNOWN_ANNOTATION_CATEGORY"
    assert "Synthetic novel category" in info.value.message
    assert "TCGA-" not in info.value.message  # no barcode in a library message (D-57)


def test_annotation_without_a_case_fails_closed(small: SyntheticGdc) -> None:
    meta = _meta(small)
    orphan = {"category": "Neoadjuvant therapy", "classification": "Notification"}
    with pytest.raises(SelectionError) as info:
        build_frame(_with(meta, annotations=[*meta.annotations, orphan]), CFG)
    assert info.value.code == "E_METADATA_INCONSISTENT"


def test_annotation_flags_sorted_slugs(small: SyntheticGdc, small_frame: Frame) -> None:
    assert _row_of(small_frame, small, "annot_keep").annotation_flags == "prior_malignancy"
    acceptable = _row_of(small_frame, small, "annot_acceptable")
    assert acceptable.annotation_flags == "history_of_acceptable_prior_treatment_related_to_a_prior_other_malignancy"
    assert _row_of(small_frame, small, "annot_bcr_notification").annotation_flags == "bcr_notification"
    assert _row_of(small_frame, small, "swapped_tss").annotation_flags == ""
    meta = _meta(small)
    row = small_frame.rows[0]
    extra = [
        _annotation(row.patient_id, "Qualification metrics changed"),
        _annotation(row.patient_id, "General", "Observation"),
        _annotation(row.patient_id, "General", "Observation"),
        _annotation(row.patient_id, "Prior malignancy"),
    ]
    frame = build_frame(_with(meta, annotations=[*meta.annotations, *extra]), CFG)
    flagged = next(r for r in frame.rows if r.patient_id == row.patient_id)
    assert flagged.annotation_flags == "general;prior_malignancy;qualification_metrics_changed"


# ------------------------------------------------------------------ institutions
def test_single_class_site_X_SITE_SINGLE_CLASS(small: SyntheticGdc, small_frame: Frame) -> None:
    exclusion = _exclusion_of(small_frame, small, "single_class_site")
    assert exclusion is not None and exclusion.reason_code == "X_SITE_SINGLE_CLASS"
    assert exclusion.stage == "frame" and exclusion.detail == "X_SITE_SINGLE_CLASS"
    assert exclusion.site_id == "synthetic_single_class_site"
    eta = [e for e in small_frame.exclusions if e.site_id == "synthetic_eta_cancer_center"]
    assert len(eta) == 2 and {e.reason_code for e in eta} == {"X_SITE_SINGLE_CLASS"}
    assert not any(r.site_id in {"synthetic_single_class_site", "synthetic_eta_cancer_center"} for r in small_frame.rows)


def test_alias_makes_fox_chase_dual_class(small: SyntheticGdc, small_frame: Frame) -> None:
    """'Fox Chase' (LUAD) and 'Fox Chase Cancer Center' (LUSC) are one institution with both classes."""
    luad = _row_of(small_frame, small, "alias_fox_chase")
    lusc = _row_of(small_frame, small, "alias_fox_chase_partner")
    assert luad is not None and lusc is not None
    assert luad.site_id == lusc.site_id == "fox_chase_cancer_center"
    assert luad.institution_name == lusc.institution_name == "Fox Chase Cancer Center"
    entry = next(i for i in small_frame.institutions if i["site_id"] == "fox_chase_cancer_center")
    assert set(entry["raw_names"]) == {"Fox Chase", "Fox Chase Cancer Center"}
    assert entry["dual_class"] is True and entry["luad_eligible"] == 1 and entry["lusc_eligible"] == 1


def test_mayo_pair_stays_distinct_and_long_name_is_truncated(small: SyntheticGdc, small_frame: Frame) -> None:
    mayo = _row_of(small_frame, small, "mayo_rochester")
    washu = _row_of(small_frame, small, "mayo_washington")
    assert mayo.site_id != washu.site_id
    long_row = _row_of(small_frame, small, "long_institution")
    assert len(long_row.site_id) <= 48


# ------------------------------------------------------------------ the whole frame
def test_frame_matches_fixture_expected(small: SyntheticGdc, small_frame: Frame) -> None:
    by_file = small.expected["by_file"]
    outcome = {row.gdc_file_id: "eligible" for row in small_frame.rows}
    outcome.update({e.gdc_file_id: e.reason_code for e in small_frame.exclusions})
    assert outcome == by_file
    for row in small_frame.rows:
        assert row.class_label == small.expected["class_of_file"][row.gdc_file_id]
        assert row.patient_id == small.expected["patient_of_file"][row.gdc_file_id]
    # eligible patients per site (after the metadata stage), keyed through the merged institution
    site_ids: dict[str, set[str]] = {}
    for raw, group in small.expected["canonical_institution"].items():
        entry = next(i for i in small_frame.institutions if raw in i["raw_names"])
        site_ids.setdefault(group, set()).add(entry["site_id"])
    assert all(len(ids) == 1 for ids in site_ids.values())  # equal group = one site_id
    assert len({next(iter(ids)) for ids in site_ids.values()}) == len(site_ids)  # different groups differ
    table = {i["site_id"]: (i["luad_eligible"], i["lusc_eligible"]) for i in small_frame.institutions}
    for group, expected in small.expected["eligible_by_site"].items():
        assert table[next(iter(site_ids[group]))] == (expected["LUAD"], expected["LUSC"]), group


def test_frame_tables_and_counts(small: SyntheticGdc, small_frame: Frame) -> None:
    assert small_frame.institutions
    for entry in small_frame.institutions:
        assert set(entry) == {"raw_names", "representative", "site_id", "luad_eligible", "lusc_eligible", "dual_class"}
        assert entry["dual_class"] == (entry["luad_eligible"] > 0 and entry["lusc_eligible"] > 0)
    assert [i["site_id"] for i in small_frame.institutions] == sorted(i["site_id"] for i in small_frame.institutions)
    categories = {(c["category"], c["classification"]): c for c in small_frame.annotation_categories}
    assert set(next(iter(categories.values()))) == {"category", "classification", "action", "rule", "n_patients"}
    assert categories[("Neoadjuvant therapy", "Notification")]["action"] == "exclude"
    assert categories[("Prior malignancy", "Notification")]["action"] == "keep"
    assert categories[("Subject withdrew consent", "Notification")]["rule"] == "annotation_rule:consent"
    assert categories[("Genotype mismatch", "Redaction")]["n_patients"] == 1

    counts = small_frame.counts
    assert counts["pool"] == {
        "files": len(small.files),
        "patients": len(set(small.expected["patient_of_file"].values())),
    }
    excluded = sum(n for codes in counts["by_stage_code"].values() for n in codes.values())
    assert excluded == len(small_frame.exclusions) == len(small.files) - len(small_frame.rows)
    assert counts["by_stage_code"]["frame"] == {"X_SITE_SINGLE_CLASS": 4}
    assert counts["by_stage_code"]["metadata"]["X_UNSAFE_NAME"] == 6
    assert counts["frame_rows"] == {
        "LUAD": sum(r.class_label == "LUAD" for r in small_frame.rows),
        "LUSC": sum(r.class_label == "LUSC" for r in small_frame.rows),
    }
    assert counts["eligible_patients"]["LUAD"] >= counts["frame_rows"]["LUAD"]
    assert counts["institutions"] == {
        "total": len(small_frame.institutions),
        "dual_class": sum(i["dual_class"] for i in small_frame.institutions),
    }
    stages = [e.stage for e in small_frame.exclusions]
    assert stages == sorted(stages, key=lambda stage: ("metadata", "header", "frame").index(stage))


def test_exclusions_are_sorted_by_stage_code_patient_file(small_frame: Frame) -> None:
    order = ("metadata", "header", "frame", "qc", "balance")
    keys = [(order.index(e.stage), e.reason_code, e.patient_id, e.gdc_file_id) for e in small_frame.exclusions]
    assert keys == sorted(keys)


def test_build_frame_is_deterministic(small: SyntheticGdc, small_frame: Frame) -> None:
    assert build_frame(_meta(small), CFG) == small_frame


def test_build_frame_empty_metadata() -> None:
    """No files: no rows, no exclusions, zero counts (edge DATA-01)."""
    frame = build_frame(_meta(make_cohort(CohortSpec(sites=()))), CFG)
    assert frame.rows == () and frame.exclusions == ()
    assert frame.institutions == ()
    assert frame.counts["pool"] == {"files": 0, "patients": 0}
    assert frame.counts["by_stage_code"] == {}
    assert frame.counts["eligible_patients"] == {"LUAD": 0, "LUSC": 0}
    assert frame.counts["frame_rows"] == {"LUAD": 0, "LUSC": 0}
    assert frame.counts["institutions"] == {"total": 0, "dual_class": 0}


# =================================================================== the draw (06-10)
@pytest.fixture(scope="module")
def dr46() -> SyntheticGdc:
    return make_cohort(PRESET_DR46_LIKE)


@pytest.fixture(scope="module")
def dr46_frame(dr46: SyntheticGdc) -> Frame:
    return build_frame(_meta(dr46), CFG)


@pytest.fixture(scope="module")
def dr46_result(dr46: SyntheticGdc, dr46_frame: Frame) -> SelectionResult:
    return draw_selection(dr46_frame, dr46.headers, CFG)


def _label_csv(tmp_path: Path, result: SelectionResult) -> Path:
    """The selected rows as a label CSV the Phase 5 loaders read (slide_id derived from slide_ref)."""
    lines = ["slide_id,slide_ref,patient_id,class_label,split,fold,site_id"]
    for row in result.selected:
        ref = slide_ref_for(row.gdc_file_id, row.file_name)
        fold = "" if row.fold is None else str(row.fold)
        lines.append(
            ",".join([compute_slide_id(ref), ref, row.patient_id, row.class_label, row.split, fold, row.site_id])
        )
    path = tmp_path / "labels.csv"
    path.write_text("\n".join(lines) + "\n")
    return path


def _patient_task() -> TaskConfig:
    return TaskConfig(
        task_id="tcga_nsclc_luad_lusc",
        task_name="TCGA-NSCLC LUAD vs LUSC (synthetic)",
        label_mapping={"LUAD": 0, "LUSC": 1},
    )


def test_hash_rank_is_the_documented_sha256() -> None:
    expected = hashlib.sha256(b"1337|site_a|40x|LUAD|P1").hexdigest()
    assert hash_rank(1337, "site_a", "40x", "LUAD", key="P1") == expected
    assert hash_rank(1337, key="k") == hashlib.sha256(b"1337|k").hexdigest()
    assert hash_rank(1338, key="k") != hash_rank(1337, key="k")


def test_selection_columns_are_d27_and_have_no_repeat_fold_columns() -> None:
    assert SELECTION_COLUMNS[:5] == ("patient_id", "class_label", "site_id", "split", "fold")
    assert SELECTION_COLUMNS[-3:] == ("draw_rank", "origin", "replaces_patient_id")
    assert len(SELECTION_COLUMNS) == 29
    assert not [c for c in SELECTION_COLUMNS if c.startswith("fold_")]
    assert selection.RESERVE_COLUMNS == (*SELECTION_COLUMNS, "reserve_rank", "status", "used_for_patient_id")


def test_dr46_like_default_draw_shape(dr46_result: SelectionResult) -> None:
    result = dr46_result
    assert _counts_by_class(result.selected) == {"LUAD": 75, "LUSC": 75}
    assert Counter(info["pairs"] for info in result.per_site.values()) == {4: 1, 3: 20, 2: 4, 1: 3}
    assert len(result.per_site) == 28
    test_sites = [site for site, info in result.per_site.items() if info["partition"] == "test"]
    assert len(test_sites) == 5
    test_rows = [row for row in result.selected if row.split == "test"]
    assert _counts_by_class(test_rows) == {"LUAD": 15, "LUSC": 15}
    assert {row.site_id for row in test_rows} == set(test_sites)
    assert len([row for row in result.selected if row.split != "test"]) == 120
    assert [row.patient_id for row in result.selected] == sorted(row.patient_id for row in result.selected)


def _counts_by_class(rows: Any) -> dict[str, int]:
    counter = Counter(row.class_label for row in rows)
    return {"LUAD": counter["LUAD"], "LUSC": counter["LUSC"]}


def test_draw_satisfies_phase5_cv_oracle(tmp_path: Path, dr46_result: SelectionResult) -> None:
    ds = load_labeled_dataset(_label_csv(tmp_path, dr46_result), _patient_task())
    folds = site_preserved_kfold(ds)
    assert [len(f.val) for f in folds] == [24, 24, 24, 24, 24]
    cv = make_cv_split(ds, SITE_CV_5X3)  # raises CVSplitError on any tolerance violation, all 3 repeats
    assert len(cv.folds) == 15
    split = make_split(ds, SplitConfig(strategy="predefined"))
    assert (len(split.train), len(split.val), len(split.test)) == (96, 24, 30)


def test_hash_rank_independent_of_pythonhashseed() -> None:
    code = f"""
import sys
sys.path[:0] = [{str(TESTS_DIR)!r}, {str(AI_ROOT)!r}]
from gdc_fixtures import PRESET_DR46_LIKE, make_cohort
from wsi_ai.datasets.selection import FrozenMetadata, build_frame, draw_selection
from wsi_ai.datasets.tcga_nsclc import SelectionConfig
g = make_cohort(PRESET_DR46_LIKE)
meta = FrozenMetadata(files=tuple(g.files), cases=tuple(g.cases), annotations=tuple(g.annotations),
                      projects=tuple(g.projects), status=g.status, freeze={{"data_release": g.status["data_release"]}})
cfg = SelectionConfig()
result = draw_selection(build_frame(meta, cfg), g.headers, cfg)
print(",".join(row.patient_id + ":" + str(row.fold) for row in result.selected))
"""
    outputs = []
    for hash_seed in ("1", "2"):
        env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
        env["PYTHONHASHSEED"] = hash_seed
        proc = subprocess.run(
            [sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=300, check=False
        )
        assert proc.returncode == 0, proc.stderr
        outputs.append(proc.stdout.strip())
    assert outputs[0] == outputs[1] and outputs[0].count(",") == 149


def test_selection_module_never_imports_random() -> None:
    source = (AI_ROOT / "wsi_ai" / "datasets" / "selection.py").read_text()
    assert not [line for line in source.splitlines() if line.startswith(("import random", "from random"))]


# =================================================================== allocation, test, folds, reserve, invariants
_TSS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def _spec(*sites: int | tuple[int, ...]) -> CohortSpec:
    """Hand-checkable cohort: each entry is ``pairs`` or ``(luad, lusc[, luad_20x, lusc_20x])`` of one site."""
    out = []
    for number, site in enumerate(sites, start=1):
        luad, lusc, *extra = site if isinstance(site, tuple) else (site, site)
        luad20, lusc20 = extra if extra else (0, 0)
        code = "Z" + _TSS[number - 1]
        out.append(SiteSpec(f"Synthetic Site {number:02d}", code, code, luad, lusc, luad20, lusc20))
    return CohortSpec(tuple(out), include_traps=False)


def _site(number: int) -> str:
    return f"synthetic_site_{number:02d}"


def _run(spec: CohortSpec, **cfg_kwargs: Any) -> SelectionResult:
    gdc = make_cohort(spec)
    frame = build_frame(_meta(gdc), CFG)
    return draw_selection(frame, gdc.headers, SelectionConfig(**cfg_kwargs))


def _pairs(result: SelectionResult) -> dict[str, int]:
    return {site: info["pairs"] for site, info in result.per_site.items()}


def _error_code(spec: CohortSpec, **cfg_kwargs: Any) -> str:
    with pytest.raises(SelectionError) as info:
        _run(spec, **cfg_kwargs)
    return info.value.code


def test_draw_balanced_per_site_exact_target() -> None:
    result = _run(_spec(3, 3, 3, 3, 3), target_per_class=10, per_site_cap=2, mag_policy="40x_only")
    assert _counts_by_class(result.selected) == {"LUAD": 10, "LUSC": 10}
    assert _pairs(result) == dict.fromkeys((_site(n) for n in range(1, 6)), 2)
    for site in result.per_site:
        rows = [row for row in result.selected if row.site_id == site]
        assert _counts_by_class(rows) == {"LUAD": 2, "LUSC": 2}


def test_top_up_largest_sites_first() -> None:
    result = _run(_spec(5, 4, 2, 1), target_per_class=8, per_site_cap=2, n_folds=3, mag_policy="40x_only")
    # initial min(cap, M_s) = 2, 2, 2, 1 (sum 7); the single top-up goes to the site with the largest M_s
    assert _pairs(result) == {_site(1): 3, _site(2): 2, _site(3): 2, _site(4): 1}


def test_trim_when_over_target() -> None:
    result = _run(_spec(5, 4, 3, 3, 2, 2), target_per_class=10, per_site_cap=2, mag_policy="40x_only")
    # initial 2 per site (sum 12): trim -1 over sites ordered by (-a_s, site_id): sites 01 then 02
    assert _pairs(result) == {_site(1): 1, _site(2): 1, _site(3): 2, _site(4): 2, _site(5): 2, _site(6): 2}


def test_reserve_disjoint_two_per_unit() -> None:
    result = _run(_spec(5, 4, 3, 3, 2, 2), target_per_class=10, per_site_cap=2, mag_policy="40x_only")
    chosen = {row.patient_id for row in result.selected}
    assert chosen.isdisjoint(row.patient_id for row in result.reserve)
    assert {row.gdc_file_id for row in result.selected}.isdisjoint(row.gdc_file_id for row in result.reserve)
    per_unit: Counter[tuple[str, str]] = Counter((row.site_id, row.class_label) for row in result.reserve)
    # pairs per class beyond the draw: 4 and 3 spare (capped at 2), then 1, 1, 0, 0
    assert [per_unit[(_site(n), "LUAD")] for n in range(1, 7)] == [2, 2, 1, 1, 0, 0]
    assert per_unit == Counter({(_site(n), c): k for n, k in zip(range(1, 5), (2, 2, 1, 1), strict=True) for c in ("LUAD", "LUSC")})
    for row in result.reserve:
        assert (row.status, row.used_for_patient_id, row.origin, row.replaces_patient_id) == ("unused", "", "draw", "")
        drawn = result.per_site[row.site_id]["pairs"]
        assert row.draw_rank == drawn + row.reserve_rank
        mates = [r for r in result.selected if r.site_id == row.site_id]
        assert row.split == mates[0].split and row.fold == mates[0].fold
    assert any("reserve" in warning for warning in result.warnings)
    assert [row.patient_id for row in result.reserve] == sorted(row.patient_id for row in result.reserve)


def test_test_split_whole_sites_exact_per_class(dr46_result: SelectionResult) -> None:
    result = dr46_result
    capped = [site for site, info in result.per_site.items() if info["pairs"] == CFG.per_site_cap]
    expected = sorted(capped, key=lambda site: (hash_rank(CFG.seed, "test", key=site), site))[:5]
    test_sites = sorted(site for site, info in result.per_site.items() if info["partition"] == "test")
    assert test_sites == sorted(expected)
    for site in test_sites:
        rows = [row for row in (*result.selected, *result.reserve) if row.site_id == site]
        assert {row.split for row in rows} == {"test"}
        assert _counts_by_class([r for r in rows if r in result.selected]) == {"LUAD": 3, "LUSC": 3}
    assert result.counts["test_per_class"] == 15 == CFG.target_per_class // 5
    assert result.per_partition["test"] == {"LUAD": 15, "LUSC": 15}


def test_test_split_fills_with_the_site_that_equals_the_remainder() -> None:
    result = _run(_spec(5, 4, 2, 1), target_per_class=8, per_site_cap=2, n_folds=3, mag_policy="40x_only")
    assert [s for s, info in result.per_site.items() if info["partition"] == "test"] == [_site(4)]
    assert result.per_partition["test"] == {"LUAD": 1, "LUSC": 1}


def test_fold_column_site_disjoint_balanced_no_repeat_columns(dr46_result: SelectionResult) -> None:
    dev = [row for row in dr46_result.selected if row.split != "test"]
    assert {row.fold for row in dev} == {0, 1, 2, 3, 4}
    site_fold: dict[str, set[int | None]] = {}
    for row in dev:
        site_fold.setdefault(row.site_id, set()).add(row.fold)
    assert all(len(folds) == 1 for folds in site_fold.values())
    for fold in range(5):
        members = [row for row in dev if row.fold == fold]
        assert _counts_by_class(members)["LUAD"] == _counts_by_class(members)["LUSC"]
    assert not [name for name in vars(dev[0]) if name.startswith("fold_")]
    assert not hasattr(dev[0], "fold_r1") and not hasattr(dev[0], "fold_r2")


def test_fold_sizes_sum_to_dev_within_greedy_bound(dr46_result: SelectionResult) -> None:
    sizes = [info["patients"] for _, info in sorted(dr46_result.per_fold.items())]
    assert sum(sizes) == 120 == dr46_result.per_partition["dev"]["LUAD"] * 2
    dev_pairs = [info["pairs"] for info in dr46_result.per_site.values() if info["partition"] == "dev"]
    assert max(sizes) - min(sizes) <= 2 * max(dev_pairs)
    uneven = _run(_spec(5, 4, 3, 3, 2, 2, 1), target_per_class=14, per_site_cap=3, mag_policy="40x_only")
    uneven_sizes = [info["patients"] for info in uneven.per_fold.values()]
    uneven_dev = [info["pairs"] for info in uneven.per_site.values() if info["partition"] == "dev"]
    assert sum(uneven_sizes) == sum(uneven_dev) * 2
    assert max(uneven_sizes) - min(uneven_sizes) <= 2 * max(uneven_dev)


def test_split_val_is_fold0_test_fold_empty(dr46_result: SelectionResult) -> None:
    for row in (*dr46_result.selected, *dr46_result.reserve):
        if row.fold is None:
            assert row.split == "test"
        else:
            assert row.split == ("val" if row.fold == 0 else "train")


def test_frame_too_small_raises() -> None:
    assert _error_code(_spec(2, 2), target_per_class=10, per_site_cap=2, mag_policy="40x_only") == "E_FRAME_TOO_SMALL"
    with pytest.raises(SelectionError, match="below one pair per dual-class site") as info:
        _run(_spec(3, 3, 3), target_per_class=2, per_site_cap=2, mag_policy="40x_only")
    assert info.value.code == "E_FRAME_TOO_SMALL"


def test_seed_changes_selection() -> None:
    spec = _spec(5, 5, 5, 5, 5, 5)
    first = _run(spec, target_per_class=10, per_site_cap=2, seed=1, mag_policy="40x_only")
    again = _run(spec, target_per_class=10, per_site_cap=2, seed=1, mag_policy="40x_only")
    other = _run(spec, target_per_class=10, per_site_cap=2, seed=2, mag_policy="40x_only")
    assert [r.patient_id for r in first.selected] == [r.patient_id for r in again.selected]
    assert {r.patient_id for r in first.selected} != {r.patient_id for r in other.selected}


def test_test_unreachable_raises() -> None:
    # 8 sites x 2 pairs trimmed to 15: no site holds a_s == cap (3) or == the remaining 3
    assert _error_code(_spec(*([2] * 8)), target_per_class=15, per_site_cap=3, mag_policy="40x_only") == "E_TEST_UNREACHABLE"


@pytest.fixture(scope="module")
def rich_result(small: SyntheticGdc, small_frame: Frame) -> SelectionResult:
    """A draw on the trap-laden synthetic cohort: exclusions of the metadata, header and frame stages."""
    cfg = SelectionConfig(target_per_class=16, per_site_cap=2, n_folds=3, mag_policy="40x_only")
    return draw_selection(small_frame, small.headers, cfg)


def test_header_stage_codes(small: SyntheticGdc, small_frame: Frame) -> None:
    kept, excluded = apply_header_stage(small_frame, small.headers, CFG, policy="balance")
    header_rows = {e.gdc_file_id: e for e in excluded if e.stage == "header"}
    expected = {f: code for f, code in small.expected["header_outcome"].items() if code != "ok"}
    assert {f: e.reason_code for f, e in header_rows.items()} == expected
    assert set(expected.values()) == {"X_QC_HEADER", "X_QC_NO_MPP", "X_QC_MPP_RANGE"}
    assert len(excluded) == len({e.gdc_file_id for e in excluded})
    assert {h.row.gdc_file_id for h in kept}.isdisjoint(header_rows)
    kinds = {"error": "X_QC_HEADER", "no_mpp": "X_QC_NO_MPP", "mpp_range": "X_QC_MPP_RANGE"}
    for kind, code in kinds.items():
        file_id = next(iter(f for f, c in expected.items() if c == code))
        assert header_record(file_id, kind)["gdc_file_id"] == file_id
        assert header_rows[file_id].stage == "header" and header_rows[file_id].detail == code


def test_header_stage_classifies_with_the_config_ranges(small: SyntheticGdc, small_frame: Frame) -> None:
    wide = SelectionConfig(mpp_40x=(0.20, 0.40))  # 0.35 now counts as 40x
    _, excluded = apply_header_stage(small_frame, small.headers, wide, policy="balance")
    assert "X_QC_MPP_RANGE" not in {e.reason_code for e in excluded}


def test_invariants_detect_injected_leak(dr46_result: SelectionResult) -> None:
    result = dr46_result
    assert_selection_invariants(result)
    selected = list(result.selected)

    dev_index = next(i for i, row in enumerate(selected) if row.split != "test")
    leaked = selected.copy()
    leaked[dev_index] = dataclasses.replace(leaked[dev_index], split="test", fold=None)
    with pytest.raises(SelectionInvariantError) as site_leak:
        assert_selection_invariants(dataclasses.replace(result, selected=tuple(leaked)))
    assert site_leak.value.code == "E_INVARIANT" and "test and the dev" in str(site_leak.value)

    with pytest.raises(SelectionInvariantError, match="repeated patient"):
        assert_selection_invariants(dataclasses.replace(result, selected=(*selected, selected[0])))

    clash = dataclasses.replace(result.reserve[0], patient_id=selected[0].patient_id)
    with pytest.raises(SelectionInvariantError, match="overlap") as overlap:
        assert_selection_invariants(dataclasses.replace(result, reserve=(clash, *result.reserve[1:])))
    for error in (site_leak.value, overlap.value):
        assert selected[0].patient_id not in str(error) and selected[0].gdc_file_id not in str(error)


def test_invariants_detect_class_imbalance_and_total_drift(dr46_result: SelectionResult) -> None:
    result = dr46_result
    flipped = list(result.selected)
    index = next(i for i, row in enumerate(flipped) if row.class_label == "LUAD")
    flipped[index] = dataclasses.replace(flipped[index], class_label="LUSC")
    with pytest.raises(SelectionInvariantError, match="LUAD != LUSC"):
        assert_selection_invariants(dataclasses.replace(result, selected=tuple(flipped)))
    with pytest.raises(SelectionInvariantError, match="differ from the target"):
        assert_selection_invariants(dataclasses.replace(result, config=SelectionConfig(target_per_class=74)))
    dropped = dataclasses.replace(
        result.exclusions[0] if result.exclusions else _balance_drop(result), reason_code="X_BALANCE_DROP", stage="balance"
    )
    assert_selection_invariants(
        dataclasses.replace(result, config=SelectionConfig(target_per_class=74), exclusions=(dropped,))
    )


def _balance_drop(result: SelectionResult) -> Any:
    row = result.selected[0]
    return selection.Exclusion(
        gdc_file_id="x", patient_id=row.patient_id, project_id=row.project_id, site_id=row.site_id,
        stage="balance", reason_code="X_BALANCE_DROP", detail="X_BALANCE_DROP",
    )


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"md5sum": "XYZ"}, "md5"),
        ({"file_size": 0}, "file size"),
        ({"file_name": "../escape.svs"}, "file identity"),
        ({"gdc_file_id": "not-a-uuid"}, "file identity"),
    ],
)
def test_invariants_detect_bad_file_fields(rich_result: SelectionResult, change: dict[str, Any], message: str) -> None:
    rows = list(rich_result.selected)
    rows[0] = dataclasses.replace(rows[0], **change)
    with pytest.raises(SelectionInvariantError, match=message):
        assert_selection_invariants(dataclasses.replace(rich_result, selected=tuple(rows)))


def test_invariants_detect_exclusion_row_problems(rich_result: SelectionResult) -> None:
    assert_selection_invariants(rich_result)
    excl = rich_result.exclusions
    assert len(excl) > 10
    with pytest.raises(SelectionInvariantError, match="more than one exclusion row"):
        assert_selection_invariants(dataclasses.replace(rich_result, exclusions=(*excl, excl[0])))
    with pytest.raises(SelectionInvariantError, match="neither eligible nor excluded"):
        header_row = next(e for e in excl if e.stage == "header")
        assert_selection_invariants(
            dataclasses.replace(rich_result, exclusions=tuple(e for e in excl if e is not header_row))
        )
    chosen = rich_result.selected[0]
    with pytest.raises(SelectionInvariantError, match="excluded"):
        assert_selection_invariants(
            dataclasses.replace(
                rich_result,
                exclusions=(*excl, dataclasses.replace(excl[0], gdc_file_id=chosen.gdc_file_id)),
            )
        )


def test_invariants_detect_split_fold_mismatch(dr46_result: SelectionResult) -> None:
    rows = list(dr46_result.selected)
    index = next(i for i, row in enumerate(rows) if row.split == "train")
    rows[index] = dataclasses.replace(rows[index], split="val")
    with pytest.raises(SelectionInvariantError, match="split"):
        assert_selection_invariants(dataclasses.replace(dr46_result, selected=tuple(rows)))


def test_invariants_detect_slide_id_collision(dr46_result: SelectionResult) -> None:
    rows = list(dr46_result.selected)
    rows[1] = dataclasses.replace(rows[1], gdc_file_id=rows[0].gdc_file_id, file_name=rows[0].file_name)
    with pytest.raises(SelectionInvariantError):
        assert_selection_invariants(dataclasses.replace(dr46_result, selected=tuple(rows)))
    assert dr46_result.selected[0].slide_id == compute_slide_id(dr46_result.selected[0].slide_ref)


def test_ties_break_by_site_id_and_lowest_fold_index() -> None:
    # equal M_s: the single top-up goes to the lowest site_id
    topped = _run(_spec(3, 3, 3), target_per_class=4, per_site_cap=1, n_folds=3, mag_policy="40x_only")
    assert _pairs(topped) == {_site(1): 2, _site(2): 1, _site(3): 1}
    order = sorted(topped.per_site, key=lambda s: (-topped.per_site[s]["pairs"], hash_rank(CFG.seed, "folds", key=s), s))
    assert [topped.per_site[s]["fold"] for s in order] == [0, 1, 2]  # equal (zero) loads: lowest index first
    # four equal sites over two folds: 0, 1, then the tie at load 1/1 goes to fold 0, then fold 1
    even = _run(_spec(3, 3, 3, 3), target_per_class=4, per_site_cap=1, n_folds=2, mag_policy="40x_only")
    order = sorted(even.per_site, key=lambda s: (hash_rank(CFG.seed, "folds", key=s), s))
    assert [even.per_site[s]["fold"] for s in order] == [0, 1, 0, 1]


def test_empty_frame_and_no_spare_reserve() -> None:
    with pytest.raises(SelectionError) as info:
        draw_selection(Frame(), {}, SelectionConfig(target_per_class=10, per_site_cap=2))
    assert info.value.code == "E_FRAME_TOO_SMALL"
    # every patient of every unit is drawn: no spare patient, hence no reserve row
    result = _run(_spec(2, 2, 2, 2, 1, 1), target_per_class=10, per_site_cap=2, mag_policy="40x_only")
    assert result.reserve == ()
    singles = [info for site, info in result.per_site.items() if info["pairs"] == 1]
    assert len(singles) == 2 and all(info["partition"] == "dev" and info["fold"] is not None for info in singles)


def test_seeded_order_is_rank_then_key(dr46_result: SelectionResult) -> None:
    groups: dict[tuple[str, str, str], list[Any]] = {}
    for h in dr46_result.eligible:
        groups.setdefault((h.row.site_id, h.mag_class, h.row.class_label), []).append(h.row.patient_id)
    drawn: dict[tuple[str, str, str], list[Any]] = {}
    for row in (*dr46_result.selected, *dr46_result.reserve):
        drawn.setdefault((row.site_id, row.unit_mag, row.class_label), []).append(row)
    assert drawn
    for (site, mag, cls), rows in drawn.items():
        rows.sort(key=lambda r: r.draw_rank)
        order = sorted(groups[(site, mag, cls)], key=lambda pid: (hash_rank(CFG.seed, site, mag, cls, key=pid), pid))
        assert [r.patient_id for r in rows] == order[: len(rows)]
        assert [r.draw_rank for r in rows] == list(range(1, len(rows) + 1))
    assert [r.patient_id for r in dr46_result.selected] == sorted(r.patient_id for r in dr46_result.selected)


def test_equal_ranks_cannot_reorder_the_key_breaks_ties(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(selection, "hash_rank", lambda seed, *salt, key: "0")
    result = _run(_spec(4, 4, 4, 4, 4), target_per_class=10, per_site_cap=2, mag_policy="40x_only")
    assert _pairs(result) == dict.fromkeys((_site(n) for n in range(1, 6)), 2)
    by_class = {c: sorted(r.patient_id for r in result.selected if r.class_label == c and r.site_id == _site(1)) for c in ("LUAD", "LUSC")}
    pool = sorted(h.row.patient_id for h in result.eligible if h.row.site_id == _site(1) and h.row.class_label == "LUAD")
    assert by_class["LUAD"] == pool[:2]


# =================================================================== magnification policies (D-19)
POLICY_KEYS = {"requested", "applied", "balance_feasible", "fallback_reason", "pairs_20x", "frame_mag_by_class", "rule"}


def _balance_infeasible_spec() -> CohortSpec:
    """Balance trims every site below the cap (test unreachable); 40x_only keeps five cap-sized sites.

    Sites 01-05 hold 3 + 3 patients at 40x; sites 06-08 hold 1 + 1 at 40x and 3 + 3 at 20x (M_s = 4 under balance,
    1 under 40x_only).
    """
    return _spec(3, 3, 3, 3, 3, (1, 1, 3, 3), (1, 1, 3, 3), (1, 1, 3, 3))


def _run_policy(spec: CohortSpec, policy: str, **cfg_kwargs: Any) -> SelectionResult:
    return _run(spec, mag_policy=policy, **cfg_kwargs)


def test_balance_policy_balances_mag_within_site(dr46: SyntheticGdc, dr46_frame: Frame) -> None:
    result = draw_selection(dr46_frame, dr46.headers, SelectionConfig(mag_policy="balance"))
    groups: dict[tuple[str, str], Counter[str]] = {}
    for row in result.selected:
        groups.setdefault((row.site_id, row.unit_mag), Counter())[row.class_label] += 1
    assert groups and all(n["LUAD"] == n["LUSC"] for n in groups.values())
    assert {mag for _, mag in groups} == {"40x", "20x"}
    twenty = [row for row in result.selected if row.mag_class == "20x"]
    assert _counts_by_class(twenty) == {"LUAD": 1, "LUSC": 1}  # the one balanced 20x pair of site 18
    assert all(row.unit_mag == row.mag_class for row in result.selected)
    policy = result.magnification_policy
    assert (policy["requested"], policy["applied"], policy["balance_feasible"], policy["fallback_reason"]) == (
        "balance",
        "balance",
        True,
        None,
    )
    assert policy["pairs_20x"] == 1


def test_40x_only_X_MAG20(dr46: SyntheticGdc, dr46_frame: Frame) -> None:
    result = draw_selection(dr46_frame, dr46.headers, SelectionConfig(mag_policy="40x_only"))
    twenty = {r.gdc_file_id for r in dr46_frame.rows if dr46.headers[r.gdc_file_id]["mag_class"] == "20x"}
    mag20 = [e for e in result.exclusions if e.reason_code == "X_MAG20"]
    assert len(twenty) == 5 and {e.gdc_file_id for e in mag20} == twenty
    assert {e.stage for e in mag20} == {"header"}
    assert not [row for row in (*result.selected, *result.reserve) if row.mag_class == "20x"]
    assert all(row.unit_mag == "all" for row in result.selected)
    policy = result.magnification_policy
    assert (policy["applied"], policy["balance_feasible"], policy["pairs_20x"]) == ("40x_only", None, 0)

    # the 20x patient is excluded BEFORE pairing, so its site loses its pair (stage frame)
    result = _run(_spec((1, 0, 0, 1), 3, 3, 3, 3, 3), target_per_class=10, per_site_cap=2, mag_policy="40x_only")
    by_site = {(e.stage, e.reason_code) for e in result.exclusions if e.site_id == _site(1)}
    assert by_site == {("header", "X_MAG20"), ("frame", "X_SITE_SINGLE_CLASS")}
    balanced = _run(_spec((1, 0, 0, 1), 3, 3, 3, 3, 3), target_per_class=10, per_site_cap=2, mag_policy="balance")
    assert {(e.stage, e.reason_code) for e in balanced.exclusions if e.site_id == _site(1)} == {
        ("frame", "X_SITE_SINGLE_CLASS")
    }


def test_auto_policy_balance_if_feasible_else_40x_only(dr46: SyntheticGdc, dr46_frame: Frame) -> None:
    feasible = draw_selection(dr46_frame, dr46.headers, SelectionConfig())  # default mag_policy is auto
    policy = feasible.magnification_policy
    assert (policy["requested"], policy["applied"], policy["balance_feasible"], policy["fallback_reason"]) == (
        "auto",
        "balance",
        True,
        None,
    )
    assert feasible.config.mag_policy == "auto"

    spec = _balance_infeasible_spec()
    kwargs = {"target_per_class": 15, "per_site_cap": 3}
    fallback = _run_policy(spec, "auto", **kwargs)
    policy = fallback.magnification_policy
    assert (policy["requested"], policy["applied"], policy["balance_feasible"]) == ("auto", "40x_only", False)
    assert policy["fallback_reason"] == "E_TEST_UNREACHABLE" and policy["pairs_20x"] == 0
    assert _counts_by_class(fallback.selected) == {"LUAD": 15, "LUSC": 15}
    # an explicit policy never falls back
    assert _error_code(spec, mag_policy="balance", **kwargs) == "E_TEST_UNREACHABLE"
    explicit = _run_policy(spec, "40x_only", **kwargs)
    assert explicit.magnification_policy["fallback_reason"] is None
    assert [r.patient_id for r in explicit.selected] == [r.patient_id for r in fallback.selected]


def test_auto_policy_falls_back_on_an_invariant_error(monkeypatch: pytest.MonkeyPatch) -> None:
    real = selection.assert_selection_invariants
    calls: list[str] = []

    def failing_for_balance(result: SelectionResult) -> None:
        calls.append(result.magnification_policy["applied"])
        if result.magnification_policy["applied"] == "balance":
            raise SelectionInvariantError(message="injected")
        real(result)

    monkeypatch.setattr(selection, "assert_selection_invariants", failing_for_balance)
    result = _run(_spec(*([3] * 6)), target_per_class=10, per_site_cap=2)
    assert calls == ["balance", "40x_only"]
    assert result.magnification_policy["fallback_reason"] == "E_INVARIANT"
    assert result.magnification_policy["balance_feasible"] is False


def test_auto_policy_does_not_swallow_other_errors() -> None:
    gdc = make_cohort(_spec(*([3] * 6)))
    frame = build_frame(_meta(gdc), CFG)
    with pytest.raises(SelectionError) as info:
        draw_selection(frame, {}, SelectionConfig(target_per_class=10, per_site_cap=2))
    assert info.value.code == "E_HEADERS_MISSING"


@pytest.mark.parametrize("policy", ["auto", "balance", "40x_only"])
def test_headers_required_E_HEADERS_MISSING(policy: str) -> None:
    gdc = make_cohort(_spec(*([3] * 6)))
    frame = build_frame(_meta(gdc), CFG)
    headers = dict(gdc.headers)
    del headers[frame.rows[0].gdc_file_id]
    with pytest.raises(SelectionError, match="1 of 36 frame rows") as info:
        draw_selection(frame, headers, SelectionConfig(target_per_class=10, per_site_cap=2, mag_policy=policy))
    assert info.value.code == "E_HEADERS_MISSING"
    assert frame.rows[0].gdc_file_id not in str(info.value) and frame.rows[0].patient_id not in str(info.value)


def test_magnification_policy_record_keys(dr46: SyntheticGdc, dr46_frame: Frame) -> None:
    for policy in ("auto", "balance", "40x_only"):
        record = draw_selection(dr46_frame, dr46.headers, SelectionConfig(mag_policy=policy)).magnification_policy
        assert set(record) == POLICY_KEYS and record["requested"] == policy
        assert record["frame_mag_by_class"] == {
            "40x": {"LUAD": 96, "LUSC": 93},
            "20x": {"LUAD": 1, "LUSC": 4},
        }
        assert isinstance(record["rule"], str) and record["rule"]
    auto = draw_selection(dr46_frame, dr46.headers, SelectionConfig()).magnification_policy
    assert "E_FRAME_TOO_SMALL" in auto["rule"] and "E_TEST_UNREACHABLE" in auto["rule"] and "invariant" in auto["rule"]
    assert "threshold" in auto["rule"] or "no pair-count" in auto["rule"]


def test_simulate_policies_reports_both_outcomes(dr46: SyntheticGdc, dr46_frame: Frame) -> None:
    both = selection.simulate_policies(dr46_frame, dr46.headers, SelectionConfig())
    assert set(both) == {"balance", "40x_only"}
    assert both["balance"]["pairs"] == both["40x_only"]["pairs"] == 75
    assert (both["balance"]["pairs_20x"], both["40x_only"]["pairs_20x"]) == (1, 0)
    assert len(both["balance"]["per_site_pairs"]) == 28 and both["balance"]["test_reachable"] is True
    assert selection.simulate_policies(dr46_frame, dr46.headers, SelectionConfig()) == both  # read-only

    gdc = make_cohort(_balance_infeasible_spec())
    frame = build_frame(_meta(gdc), CFG)
    outcome = selection.simulate_policies(frame, gdc.headers, SelectionConfig(target_per_class=15, per_site_cap=3))
    assert outcome["balance"] == {"error": "E_TEST_UNREACHABLE"}
    assert outcome["40x_only"]["pairs"] == 15 and outcome["40x_only"]["pairs_20x"] == 0
    with pytest.raises(SelectionError) as info:
        selection.simulate_policies(frame, {}, SelectionConfig())
    assert info.value.code == "E_HEADERS_MISSING"


# =================================================================== artifacts: frozen metadata, rendering, checksums (06-11)
_ISO_TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
D31_TOP_KEYS = [
    "task_id",
    "task_name",
    "description",
    "label_source",
    "label_mapping",
    "prediction_unit",
    "grouping",
    "dataset_manifest",
    "dataset",
    "label_provenance",
    "acknowledgement",
    "attribution",
    "gdc_citation",
    "class_display_names",
]
D31_DATASET_KEYS = [
    "name",
    "cohort_id",
    "source",
    "gdc_data_release",
    "gdc_api_tag",
    "dbgap_accession",
    "gdc_filters",
    "one_slide_per_patient",
    "selection_seed",
    "per_site_per_class_cap",
    "target_per_class",
    "reserve_per_stratum",
    "magnification_policy",
    "site_column",
    "fold_column",
    "test_split",
    "n_folds",
    "counts",
    "selection_manifest_sha256",
    "label_csv_sha256",
    "selection_config_fingerprint",
    "exclusions",
    "excluded_classes_note",
    "synthetic",
]
D31_PROVENANCE_KEYS = [
    "gdc_api",
    "retrieved_at",
    "files_sha256",
    "cases_sha256",
    "annotations_sha256",
    "projects_sha256",
    "status_sha256",
    "manifest_sha256",
    "headers_sha256",
    "qc_failures_sha256",
]
SMALL_CFG = SelectionConfig(target_per_class=15, per_site_cap=1)
R46_STATUS = {
    "data_release": "Data Release 46.0 - August 10, 2026",
    "data_release_version": {"major": 46, "minor": 0, "release_date": "2026-08-10"},
    "tag": "8.5.0",
    "status": "OK",
}


@pytest.fixture
def built(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SyntheticBuild:
    return build_synthetic_cohort(tmp_path, monkeypatch)


def _named(build: SyntheticBuild, relative: str) -> Path:
    return build.root / relative


def _yaml_of(build: SyntheticBuild) -> dict[str, Any]:
    return yaml.safe_load(build.outputs[build.config_out].decode("ascii"))


def _summary_of(build: SyntheticBuild) -> dict[str, Any]:
    return json.loads(build.outputs[_named(build, "manifest/summary_v1.json")].decode("utf-8"))


def _keys_anywhere(value: Any) -> set[str]:
    if isinstance(value, dict):
        return {str(k) for k in value} | {k for item in value.values() for k in _keys_anywhere(item)}
    if isinstance(value, list):
        return {k for item in value for k in _keys_anywhere(item)}
    return set()


# ------------------------------------------------------------------ frozen metadata: tamper and interruption
def test_frozen_write_then_load_round_trips(built: SyntheticBuild) -> None:
    freeze = built.meta.freeze
    assert set(freeze) == {
        "gdc_api_url",
        "data_release",
        "api_tag",
        "release_date",
        "retrieved_at",
        "dbgap_accession",
        "filters",
        "fields",
        "counts",
        "sha256",
        "tool",
    }
    assert freeze["tool"] == "build_selection/1" and freeze["data_release"] == "0.0"
    assert freeze["retrieved_at"] == RETRIEVED_AT and freeze["dbgap_accession"] == "phs000000"
    assert sorted(freeze["sha256"]) == [
        "gdc_annotations_dr0.json",
        "gdc_cases_dr0.json",
        "gdc_files_dr0.json",
        "gdc_manifest_dr0.tsv",
        "gdc_projects_dr0.json",
        "gdc_status.json",
    ]
    assert built.meta.synthetic is True
    assert {h["file_id"] for h in built.meta.files} == {h["file_id"] for h in built.gdc.files}
    assert freeze["counts"]["files"] == len(built.gdc.files)
    files_on_disk = sorted(p.name for p in (built.freeze_root / "metadata").iterdir())
    assert files_on_disk == sorted([*freeze["sha256"], "freeze_v1.json"])


def test_frozen_write_refuses_existing_metadata_without_force(tmp_path: Path) -> None:
    gdc_cohort = make_cohort(PRESET_SMALL)
    root = tmp_path / "raw" / "tcga_nsclc"
    freeze_synthetic(root, gdc_cohort)
    with pytest.raises(FileExistsError):
        freeze_synthetic(root, gdc_cohort)
    again = freeze_synthetic(root, gdc_cohort, force=True)
    assert again == cohort_io.load_frozen_metadata(root).freeze


@pytest.mark.parametrize("damage", ["edit_part", "delete_part", "edit_sha", "delete_freeze", "garbage_freeze", "noncanonical"])
def test_frozen_metadata_tamper_detected(tmp_path: Path, damage: str) -> None:
    root = tmp_path / "raw" / "tcga_nsclc"
    freeze_synthetic(root, make_cohort(PRESET_SMALL))
    assert cohort_io.load_frozen_metadata(root).freeze["sha256"]
    meta = root / "metadata"
    if damage == "edit_part":
        part = meta / "gdc_files_dr0.json"
        part.write_bytes(part.read_bytes() + b" ")
    elif damage == "delete_part":
        (meta / "gdc_cases_dr0.json").unlink()
    elif damage == "edit_sha":
        record = json.loads((meta / "freeze_v1.json").read_text())
        record["sha256"]["gdc_status.json"] = "0" * 64
        (meta / "freeze_v1.json").write_bytes(cohort_io.canonical_json_bytes(record))
    elif damage == "delete_freeze":
        (meta / "freeze_v1.json").unlink()
    elif damage == "garbage_freeze":
        (meta / "freeze_v1.json").write_text("not json")
    else:  # a hand-edited record that still parses (pretty-printed)
        record = json.loads((meta / "freeze_v1.json").read_text())
        (meta / "freeze_v1.json").write_text(json.dumps(record, indent=2))
    with pytest.raises(SelectionError) as info:
        cohort_io.load_frozen_metadata(root)
    assert info.value.code == "E_METADATA_TAMPERED"


def test_interrupted_freeze_detected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Metadata files without ``freeze_v1.json`` (or changed after it) never load as a partial snapshot (edge: concurrency)."""
    root = tmp_path / "raw" / "tcga_nsclc"
    cohort = make_cohort(PRESET_SMALL)
    real_write = cohort_io.atomic_write_bytes
    written: list[str] = []

    def crash_before_freeze(path: Path, data: bytes) -> None:
        if Path(path).name == "freeze_v1.json":
            raise OSError("simulated crash before the freeze record")
        written.append(Path(path).name)
        real_write(path, data)

    monkeypatch.setattr(cohort_io, "atomic_write_bytes", crash_before_freeze)
    with pytest.raises(OSError, match="simulated"):
        freeze_synthetic(root, cohort)
    monkeypatch.setattr(cohort_io, "atomic_write_bytes", real_write)
    assert len(written) == 6 and not (root / "metadata" / "freeze_v1.json").exists()
    with pytest.raises(SelectionError) as info:
        cohort_io.load_frozen_metadata(root)
    assert info.value.code == "E_METADATA_TAMPERED"

    # finishing the freeze needs force (the directory is not empty), and then it loads
    freeze_synthetic(root, cohort, force=True)
    assert cohort_io.load_frozen_metadata(root).freeze["tool"] == "build_selection/1"
    # a file changed after the freeze record is just as fatal
    part = root / "metadata" / "gdc_annotations_dr0.json"
    part.write_bytes(part.read_bytes() + b"\n")
    with pytest.raises(SelectionError) as info:
        cohort_io.load_frozen_metadata(root)
    assert info.value.code == "E_METADATA_TAMPERED"


def test_forced_rewrite_removes_the_old_record_first(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "raw" / "tcga_nsclc"
    cohort = make_cohort(PRESET_SMALL)
    freeze_synthetic(root, cohort)
    real_write = cohort_io.atomic_write_bytes
    calls = {"n": 0}

    def crash_midway(path: Path, data: bytes) -> None:
        calls["n"] += 1
        if calls["n"] == 3:
            raise OSError("simulated crash")
        real_write(path, data)

    monkeypatch.setattr(cohort_io, "atomic_write_bytes", crash_midway)
    with pytest.raises(OSError, match="simulated"):
        freeze_synthetic(root, cohort, force=True)
    monkeypatch.setattr(cohort_io, "atomic_write_bytes", real_write)
    with pytest.raises(SelectionError) as info:  # the stale record must not vouch for half-rewritten files
        cohort_io.load_frozen_metadata(root)
    assert info.value.code == "E_METADATA_TAMPERED"


# ------------------------------------------------------------------ headers_v1.jsonl
def test_headers_v1_bytes_last_record_wins_sorted_no_probed_at(tmp_path: Path) -> None:
    older = {"gdc_file_id": "b-id", "status": "error", "probed_at": "2000-01-01T00:00:00Z"}
    newer = {"status": "ok", "gdc_file_id": "b-id", "mpp": 0.252, "probed_at": "2000-01-02T00:00:00Z"}
    other = {"gdc_file_id": "a-id", "status": "ok", "mpp": None}
    data = cohort_io.headers_v1_bytes([older, other, newer])
    lines = data.decode("utf-8").splitlines()
    assert [json.loads(line)["gdc_file_id"] for line in lines] == ["a-id", "b-id"]
    assert lines[1] == '{"gdc_file_id":"b-id","mpp":0.252,"status":"ok"}'
    assert b"probed_at" not in data
    assert cohort_io.headers_v1_bytes(reversed([older, other, newer])) != data  # last record wins, so order matters
    path = tmp_path / "headers_v1.jsonl"
    path.write_bytes(data)
    assert cohort_io.read_headers_v1(path) == {"a-id": other, "b-id": {"gdc_file_id": "b-id", "mpp": 0.252, "status": "ok"}}
    assert cohort_io.headers_v1_bytes([]) == b""
    with pytest.raises(ValueError):
        cohort_io.headers_v1_bytes([{"status": "ok"}])
    with pytest.raises(SelectionError) as info:
        cohort_io.read_headers_v1(tmp_path / "missing.jsonl")
    assert info.value.code == "E_HEADERS_MISSING"


# ------------------------------------------------------------------ rebuild from frozen inputs, byte identity
def test_draw_rebuilds_frame_ignores_edited_frame_csv(built: SyntheticBuild) -> None:
    from test_datasets_label_csv_loaders import rerender

    frame_csv = built.root / "manifest" / "frame_v1.csv"
    selection_csv = built.root / "manifest" / "selection_v1.csv"
    original = frame_csv.read_bytes()
    frame_csv.write_bytes(original + b"edited,row\n")
    selection_csv.write_bytes(selection_csv.read_bytes().replace(b"LUAD", b"LUSC", 1))
    again = rerender(built)
    assert again == built.outputs  # inputs are rebuilt from the frozen metadata, never read back from the CSVs
    assert cohort_io.verify_outputs(again) == ["manifest/frame_v1.csv", "manifest/selection_v1.csv"]
    cohort_io.write_outputs(again)
    assert frame_csv.read_bytes() == original and cohort_io.verify_outputs(again) == []


def test_outputs_byte_identical_two_runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from test_datasets_label_csv_loaders import rerender

    first = build_synthetic_cohort(tmp_path / "run1", monkeypatch)
    second = build_synthetic_cohort(tmp_path / "run2", monkeypatch)

    def relative(build: SyntheticBuild) -> dict[str, bytes]:
        base = build.repo.parent
        return {str(path.relative_to(base)).replace("run1", "RUN").replace("run2", "RUN"): data for path, data in build.outputs.items()}

    assert relative(first) == relative(second)
    assert rerender(first) == first.outputs  # and a rerun in the same tree
    for path, data in first.outputs.items():
        assert path.read_bytes() == data


def test_outputs_contain_no_timestamps_or_abs_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    build = build_synthetic_cohort(tmp_path, monkeypatch)
    import socket

    forbidden = [str(tmp_path), str(build.repo), socket.gethostname(), str(Path.home())]
    for path, data in build.outputs.items():
        text = data.decode("utf-8")
        for needle in forbidden:
            assert needle not in text, f"{path.name} contains a machine-specific string"
        assert set(_ISO_TIMESTAMP.findall(text)) <= {RETRIEVED_AT}, f"{path.name} contains a timestamp"
    assert RETRIEVED_AT in build.outputs[build.config_out].decode("ascii")  # the frozen retrieved_at, once


def test_dataset_manifest_and_sums_paths_follow_relative_path_rule(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    canonical = build_synthetic_cohort(tmp_path / "canon", monkeypatch, write=False, canonical_layout=True)
    doc = _yaml_of(canonical)
    assert doc["dataset_manifest"] == "../../data/raw/tcga_nsclc/labels/tcga_nsclc_luad_lusc_v1.csv"
    sums = canonical.outputs[canonical.sums_out].decode("utf-8").splitlines()
    by_path = {line.split("  ", 1)[1]: line.split("  ", 1)[0] for line in sums}
    label = canonical.outputs[canonical.root / "labels" / "tcga_nsclc_luad_lusc_v1.csv"]
    assert by_path["../../../data/raw/tcga_nsclc/labels/tcga_nsclc_luad_lusc_v1.csv"] == hashlib.sha256(label).hexdigest()
    assert by_path["../../configs/tcga_nsclc_luad_lusc.yaml"] == hashlib.sha256(canonical.outputs[canonical.config_out]).hexdigest()
    assert all(_HEX64.match(digest) for digest in by_path.values())
    assert list(by_path) == sorted(by_path)
    manifest_sha = canonical.outputs[canonical.root / "manifest" / "selection_v1.sha256"].decode("utf-8").splitlines()
    manifest_paths = [line.split("  ", 1)[1] for line in manifest_sha]
    assert "selection_v1.csv" in manifest_paths and "../labels/tcga_nsclc_luad_lusc_v1.csv" in manifest_paths
    assert "../metadata/freeze_v1.json" in manifest_paths and "../qc/headers_v1.jsonl" in manifest_paths
    assert "../../../../experiments/configs/tcga_nsclc_luad_lusc.yaml" in manifest_paths
    assert "SHA256SUMS.v1" not in " ".join(manifest_paths) and "selection_v1.sha256" not in " ".join(manifest_paths)

    # the same rule in a non-canonical layout, checked by sha256sum itself
    built = build_synthetic_cohort(tmp_path / "other", monkeypatch)
    assert _yaml_of(built)["dataset_manifest"] == "../raw/tcga_nsclc/labels/tcga_nsclc_luad_lusc_v1.csv"
    checker = shutil.which("sha256sum")
    if checker is None:
        pytest.skip("sha256sum is not installed")
    for sums_file in (built.sums_out, built.root / "manifest" / "selection_v1.sha256"):
        done = subprocess.run(
            [checker, "-c", sums_file.name], cwd=sums_file.parent, capture_output=True, text=True, check=False
        )
        assert done.returncode == 0, done.stdout + done.stderr


def test_generated_yaml_and_sums_have_no_barcodes_uuids_filenames(built: SyntheticBuild) -> None:
    for path in (built.config_out, built.sums_out):
        text = built.outputs[path].decode("utf-8")
        assert privacy.TCGA_BARCODE.search(text) is None, path.name
        assert privacy.GDC_UUID.search(text) is None, path.name
        assert ".svs" not in text.lower(), path.name
    # the cohort's own identifiers are present in the CSVs that stay under data/raw, so the scan has teeth
    selection_text = built.outputs[_named(built, "manifest/selection_v1.csv")].decode("utf-8")
    assert privacy.TCGA_BARCODE.search(selection_text) is not None and ".svs" in selection_text


# ------------------------------------------------------------------ the YAML
def test_task_yaml_is_ascii_and_quotes_release(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    build = build_synthetic_cohort(tmp_path, monkeypatch, status=R46_STATUS)
    raw = build.outputs[build.config_out]
    text = raw.decode("ascii")  # pure ASCII: non-ASCII text is escaped, not written
    assert text.startswith("# GENERATED by build_selection.py - do not edit\n")
    assert "gdc_data_release: '46.0'" in text and "Data Release 46.0 (2026-08-10)" in text
    assert "retrieved_at: '2000-01-02T03:04:05Z'" in text
    loaded = yaml.safe_load(text)
    assert loaded["dataset"]["gdc_data_release"] == "46.0" and isinstance(loaded["dataset"]["gdc_data_release"], str)
    assert isinstance(loaded["label_provenance"]["retrieved_at"], str)
    assert loaded["gdc_citation"] == GDC_CITATION and "–" in loaded["gdc_citation"]  # escaped on disk, exact once loaded
    assert loaded["class_display_names"]["LUAD"]["vi"] == CLASS_DISPLAY_NAMES["LUAD"]["vi"]
    assert "\\u" in text  # the escapes are what keeps the file ASCII
    assert loaded["dataset"]["synthetic"] is False  # this status carries no synthetic marker


def test_task_yaml_loads_under_c_locale(built: SyntheticBuild) -> None:
    code = (
        "import json, sys; from wsi_ai.tasks.task_config import load_task_config; "
        "print(json.dumps(load_task_config(sys.argv[1]).to_dict(), sort_keys=True))"
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    env.update(PYTHONUTF8="0", LC_ALL="C", LANG="C", PYTHONCOERCECLOCALE="0", PYTHONPATH=str(AI_ROOT))
    done = subprocess.run(
        [sys.executable, "-c", code, str(built.config_out)], env=env, capture_output=True, text=True, timeout=120, check=False
    )
    assert done.returncode == 0, done.stderr[-2000:]
    expected = json.dumps(load_task_config(built.config_out).to_dict(), sort_keys=True)
    assert done.stdout.strip() == expected


def test_yaml_keys_and_no_extra_paths(built: SyntheticBuild) -> None:
    doc = _yaml_of(built)
    assert list(doc) == D31_TOP_KEYS
    dataset = doc["dataset"]
    assert list(dataset) == D31_DATASET_KEYS
    assert dataset["fold_column"] == "fold" and dataset["site_column"] == "site_id"
    assert "cv_fold_columns" not in _keys_anywhere(doc) and not [k for k in _keys_anywhere(doc) if k.startswith("fold_r")]
    path_suffixed = [k for k in _keys_anywhere(doc) if k.endswith(("_manifest", "_path", "_dir", "_file", "_csv"))]
    assert path_suffixed == ["dataset_manifest"]
    assert doc["acknowledgement"] == TCGA_ACKNOWLEDGEMENT and doc["gdc_citation"] == GDC_CITATION
    assert doc["attribution"] == attribution_text("0.0", "phs000000")
    assert doc["class_display_names"] == CLASS_DISPLAY_NAMES
    assert doc["label_mapping"] == {"LUAD": 0, "LUSC": 1} and doc["prediction_unit"] == "slide" and doc["grouping"] == "patient"
    assert dataset["synthetic"] is True and dataset["name"] == "tcga_nsclc_luad_lusc_v1"
    assert dataset["exclusions"] == [reason.value for reason in Reason]
    assert dataset["cohort_id"] == cohort_io.compute_cohort_id(built.outputs[built.root / "labels" / "tcga_nsclc_luad_lusc_v1.csv"])
    assert dataset["selection_config_fingerprint"] == built.cfg.fingerprint()
    provenance = doc["label_provenance"]
    assert list(provenance) == D31_PROVENANCE_KEYS
    sha = built.meta.freeze["sha256"]
    assert provenance["files_sha256"] == sha["gdc_files_dr0.json"] and provenance["status_sha256"] == sha["gdc_status.json"]
    assert provenance["manifest_sha256"] == sha["gdc_manifest_dr0.tsv"]
    assert provenance["headers_sha256"] == hashlib.sha256(built.headers_bytes).hexdigest()
    assert provenance["qc_failures_sha256"] is None and provenance["gdc_api"] == "https://gdc.invalid"
    assert dataset["magnification_policy"]["headers_sha256"] == provenance["headers_sha256"]
    # nothing but dataset_manifest may look like a path, and no identifier of the cohort is in the file
    scan = {key: value for key, value in doc.items() if key != "dataset_manifest"}
    assert privacy.scan_public_payload(scan, url_fields=PUBLIC_TEXT_FIELDS | {"gdc_api"}) == []


def test_label_csv_columns_order_and_cohort_id(built: SyntheticBuild) -> None:
    label = built.outputs[built.root / "labels" / "tcga_nsclc_luad_lusc_v1.csv"]
    text = label.decode("utf-8")
    assert not text.startswith("\ufeff") and "\r" not in text  # UTF-8 without BOM, "\n" endings (edge: encoding)
    reader = csv.DictReader(io.StringIO(text, newline=""))
    assert reader.fieldnames == [
        "slide_id",
        "slide_ref",
        "patient_id",
        "class_label",
        "split",
        "fold",
        "site_id",
        "tss_code",
        "gdc_file_id",
        "gdc_case_id",
        "md5sum",
        "file_size",
        "sample_submitter_id",
        "slide_submitter_id",
        "project_id",
        "primary_diagnosis",
        "morphology_icdo3",
        "gdc_data_release",
        "selection_version",
        "mag_class",
        "compression",
        "annotation_flags",
    ]
    rows = list(reader)
    assert len(rows) == 150
    patients = [row["patient_id"] for row in rows]
    assert patients == sorted(patients)
    selected = {row.patient_id: row for row in built.result.selected}
    for row in rows:
        chosen = selected[row["patient_id"]]
        assert row["slide_ref"] == slide_ref_for(chosen.gdc_file_id, chosen.file_name)
        assert row["slide_id"] == compute_slide_id(row["slide_ref"])
        assert (row["gdc_data_release"], row["selection_version"], row["mag_class"]) == ("0.0", "v1", chosen.mag_class)
        assert row["compression"] == chosen.compression and row["md5sum"] == chosen.md5sum
    assert _yaml_of(built)["dataset"]["cohort_id"] == "coh_" + hashlib.sha256(label).hexdigest()[:16]
    test_rows = [row for row in rows if row["split"] == "test"]
    assert len(test_rows) == 30 and all(row["fold"] == "" for row in test_rows)  # fold is empty on test rows
    assert all(row["fold"] != "" for row in rows if row["split"] != "test")


# ------------------------------------------------------------------ the summary
def test_summary_has_d29_sections(built: SyntheticBuild) -> None:
    summary = _summary_of(built)
    assert summary["synthetic"] is True
    parameters = summary["parameters"]
    assert set(parameters) == {"config", "requested_policy", "applied_policy", "input_sha256"}
    assert SelectionConfig.from_dict(parameters["config"]) == built.cfg
    assert parameters["config"]["target_per_class"] == 75 and parameters["config"]["per_site_cap"] == 3
    assert parameters["requested_policy"] == "auto" and parameters["applied_policy"] == "balance"
    hashes = parameters["input_sha256"]
    assert hashes["qc/qc_failures.csv"] is None
    assert set(hashes) == {
        "metadata/freeze_v1.json",
        *(f"metadata/{name}" for name in built.meta.freeze["sha256"]),
        "qc/headers_v1.jsonl",
        "qc/qc_failures.csv",
    }
    assert all(_HEX64.match(value) for key, value in hashes.items() if key != "qc/qc_failures.csv")
    assert hashes["metadata/freeze_v1.json"] == hashlib.sha256((built.freeze_root / "metadata" / "freeze_v1.json").read_bytes()).hexdigest()

    assert summary["counts"]["selected"] == {"LUAD": 75, "LUSC": 75} and summary["counts"]["target_per_class"] == 75
    assert set(summary["counts"]["exclusions_by_stage_code"]) == set(built.result.counts["exclusions_by_stage_code"])
    assert summary["counts"]["per_fold"] == summary["per_fold"] and sorted(summary["per_fold"]) == ["0", "1", "2", "3", "4"]
    assert all(info["LUAD"] == info["LUSC"] for info in summary["per_fold"].values())
    assert summary["per_partition"]["test"] == {"LUAD": 15, "LUSC": 15} and set(summary["per_partition"]) == {"train", "val", "test", "dev"}
    assert len(summary["per_site"]) == 28 and len(summary["institutions"]) == built.result.frame.counts["institutions"]["total"]
    assert summary["bytes_selected"] == sum(row.file_size for row in built.result.selected)
    policy = summary["magnification_policy"]
    assert policy["headers_sha256"] == hashlib.sha256(built.headers_bytes).hexdigest()
    assert {"requested", "applied", "balance_feasible", "fallback_reason", "pairs_20x", "frame_mag_by_class", "rule"} <= set(policy)
    assert summary["warnings"] == built.result.warnings

    expected = summary["expected_vs_actual"]
    assert expected["pool_files"] == {"expected": 1053, "actual": len(built.gdc.files)}
    assert expected["pool_patients"]["expected"] == 956 and expected["annotation_excluded_patients"]["expected"] == 47
    assert expected["eligible_patients"]["expected"] == {"context": 909, "research_post_mimic": 906}
    assert expected["eligible_patients"]["actual"] == 194
    assert expected["frame_rows"]["expected"] == {
        "context": {"total": 794, "LUAD": 427, "LUSC": 367},
        "research_post_mimic": {"total": 792, "LUAD": 425, "LUSC": 367},
    }
    assert expected["frame_rows"]["actual"] == {"total": 194, "LUAD": 97, "LUSC": 97}
    assert expected["institutions"]["expected"] == {
        "total": 39,
        "dual_class_before_exclusions": 29,
        "dual_class_after_exclusions": 28,
    }
    assert expected["institutions"]["actual"]["total"] == 28 and expected["institutions"]["actual"]["dual_class_after_exclusions"] == 28


def test_summary_expected_vs_actual_counts_annotation_patients(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    build = build_synthetic_cohort(tmp_path, monkeypatch, PRESET_SMALL, cfg=SMALL_CFG)
    by_file = build.gdc.expected["by_file"]
    patients = {build.gdc.expected["patient_of_file"][f] for f, code in by_file.items() if code == "X_ANNOT"}
    actual = _summary_of(build)["expected_vs_actual"]["annotation_excluded_patients"]["actual"]
    assert actual == len(patients) > 0
    assert _summary_of(build)["parameters"]["config"]["target_per_class"] == 15
    assert build.result.warnings and _summary_of(build)["warnings"] == build.result.warnings


def test_qc_failures_bytes_are_hashed_into_summary_yaml_and_sums(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    failures = b"failed_patient_id,reason_code\n"
    build = build_synthetic_cohort(tmp_path, monkeypatch, qc_failures_bytes=failures)
    digest = hashlib.sha256(failures).hexdigest()
    assert _summary_of(build)["parameters"]["input_sha256"]["qc/qc_failures.csv"] == digest
    assert _yaml_of(build)["label_provenance"]["qc_failures_sha256"] == digest
    assert f"{digest}  ../qc/qc_failures.csv" in build.outputs[_named(build, "manifest/selection_v1.sha256")].decode("utf-8")


# =================================================================== guards: synthetic and canonical layout, verify naming (06-11)
def _canonical(repo: Path) -> tuple[Path, Path, Path]:
    """The three canonical logical targets below a repository root: data dir, task config, checksum file."""
    return repo / "data" / "raw", repo / cohort_io.CANONICAL_CONFIG_REL, repo / cohort_io.CANONICAL_SUMS_REL


def _rerendered(build: SyntheticBuild, **changes: Any) -> cohort_io.RenderedOutputs:
    """The build's result rendered under a changed context (other data dir, config or sums location)."""
    return cohort_io.render_outputs(build.result, dataclasses.replace(build.ctx, **changes))


def _tree(path: Path) -> list[str]:
    return sorted(str(p) for p in path.rglob("*")) if path.exists() else []


def test_synthetic_metadata_cannot_write_canonical_task_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    build = build_synthetic_cohort(tmp_path, monkeypatch, write=False)
    _, config, sums = _canonical(build.repo)
    for changes in ({"config_out": config}, {"sums_out": sums}, {"config_out": config, "sums_out": sums}):
        outputs = _rerendered(build, **changes)
        with pytest.raises(SelectionError) as info:
            cohort_io.write_outputs(outputs)
        assert info.value.code == "E_SYNTHETIC_GUARD"
    assert not config.exists() and not sums.exists() and not (build.repo / "experiments" / "configs").exists()
    assert not (build.root / "manifest").exists() and not (build.root / "labels").exists()  # nothing written before the guard fired


def test_synthetic_metadata_refuses_canonical_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    build = build_synthetic_cohort(tmp_path, monkeypatch, write=False)
    canonical_data, _, _ = _canonical(build.repo)
    for data_dir in (canonical_data, canonical_data / "tcga_nsclc", canonical_data / "elsewhere" / "deeper"):
        outputs = _rerendered(build, data_dir=data_dir)
        with pytest.raises(SelectionError) as info:
            cohort_io.write_outputs(outputs)
        assert info.value.code == "E_SYNTHETIC_GUARD"
    assert not canonical_data.exists()
    # a sibling of data/raw is not the canonical data dir
    sibling = build.repo / "data" / "raw_synthetic_scratch"
    cohort_io.write_outputs(_rerendered(build, data_dir=sibling))
    assert (sibling / "tcga_nsclc" / "manifest" / "summary_v1.json").is_file()
    # every synthetic summary says so
    summary = json.loads((sibling / "tcga_nsclc" / "manifest" / "summary_v1.json").read_text())
    assert summary["synthetic"] is True
    assert yaml.safe_load(build.outputs[build.config_out].decode("ascii"))["dataset"]["synthetic"] is True


def test_canonical_outputs_require_canonical_layout_E_NONCANONICAL_LAYOUT(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    build = build_synthetic_cohort(tmp_path, monkeypatch, write=False, status=R46_STATUS)  # real-looking metadata
    assert build.meta.synthetic is False
    canonical_data, config, sums = _canonical(build.repo)
    for changes in ({"config_out": config}, {"sums_out": sums}):
        with pytest.raises(SelectionError) as info:
            cohort_io.write_outputs(_rerendered(build, **changes))  # data dir is the tmp dir, not <repo>/data/raw
        assert info.value.code == "E_NONCANONICAL_LAYOUT"
    assert not config.exists() and not sums.exists()
    # the guard is a pure check: the canonical layout with real metadata passes (nothing is written here)
    assert cohort_io.check_write_targets(data_dir=canonical_data, config_out=config, sums_out=sums, synthetic=False) is None
    # non-canonical targets with real metadata are fine, so are commands that write only below the data dir
    cohort_io.write_outputs(build.outputs)
    assert cohort_io.verify_outputs(build.outputs) == []
    assert cohort_io.check_write_targets(data_dir=tmp_path / "raw", config_out=None, sums_out=None, synthetic=False) is None


def test_check_write_targets_without_config_or_sums_applies_only_the_data_dir_rule(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = build_synthetic_cohort(tmp_path, monkeypatch, write=False).repo
    canonical_data, config, _ = _canonical(repo)
    assert cohort_io.check_write_targets(data_dir=tmp_path / "x", config_out=None, sums_out=None, synthetic=True) is None
    for synthetic_dir in (canonical_data, canonical_data / "tcga_nsclc"):
        with pytest.raises(SelectionError) as info:
            cohort_io.check_write_targets(data_dir=synthetic_dir, config_out=None, sums_out=None, synthetic=True)
        assert info.value.code == "E_SYNTHETIC_GUARD"
    # a real-metadata command that writes only under the data dir may use any data dir
    assert cohort_io.check_write_targets(data_dir=tmp_path / "x", config_out=None, sums_out=None, synthetic=False) is None
    # symlinks do not smuggle a synthetic write into the canonical tree
    canonical_data.mkdir(parents=True)
    link = tmp_path / "link_to_canonical"
    link.symlink_to(canonical_data, target_is_directory=True)
    with pytest.raises(SelectionError) as info:
        cohort_io.check_write_targets(data_dir=link, config_out=None, sums_out=None, synthetic=True)
    assert info.value.code == "E_SYNTHETIC_GUARD"
    with pytest.raises(SelectionError) as info:
        cohort_io.check_write_targets(data_dir=tmp_path / "x", config_out=config, sums_out=None, synthetic=True)
    assert info.value.code == "E_SYNTHETIC_GUARD"


def test_guard_honours_wsi_repo_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    build = build_synthetic_cohort(tmp_path, monkeypatch, write=False)
    other = tmp_path / "other_repo"
    (other / "src" / "ai" / "wsi_ai").mkdir(parents=True)
    (other / "experiments").mkdir()
    # <build.repo> is no longer the repository, so its canonical paths are ordinary paths ...
    monkeypatch.setenv("WSI_REPO_ROOT", str(other))
    _, old_config, _ = _canonical(build.repo)
    assert cohort_io.check_write_targets(data_dir=tmp_path / "x", config_out=old_config, sums_out=None, synthetic=True) is None
    # ... and the new root's are guarded
    with pytest.raises(SelectionError) as info:
        cohort_io.check_write_targets(data_dir=tmp_path / "x", config_out=other / cohort_io.CANONICAL_CONFIG_REL, sums_out=None, synthetic=True)
    assert info.value.code == "E_SYNTHETIC_GUARD"


def test_verify_reports_root_relative_names_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    build = build_synthetic_cohort(tmp_path, monkeypatch, write=False)
    config = build.repo / "experiments" / "configs" / "task_under_test.yaml"
    sums = build.repo / "experiments" / "datasets" / "tcga_nsclc" / "SHA256SUMS.test"
    outputs = _rerendered(build, config_out=config, sums_out=sums)
    cohort_io.write_outputs(outputs)
    assert cohort_io.verify_outputs(outputs) == []

    selection_csv = build.root / "manifest" / "selection_v1.csv"
    selection_csv.write_bytes(selection_csv.read_bytes().replace(b"LUAD", b"LUSC", 1))
    lines = sums.read_text().splitlines()
    index = next(i for i, line in enumerate(lines) if line.endswith("/exclusions_v1.csv"))
    lines[index] = "0" * 64 + lines[index][64:]
    sums.write_text("\n".join(lines) + "\n")
    names = cohort_io.verify_outputs(outputs)
    assert names == sorted(names) and len(names) == len(set(names))
    assert "manifest/selection_v1.csv" in names  # root-relative
    assert "experiments/datasets/tcga_nsclc/SHA256SUMS.test" in names  # repo-relative for the sums
    assert "manifest/exclusions_v1.csv" in names  # the file the doctored line points at: the line's digest is wrong
    assert "experiments/configs/task_under_test.yaml" not in names
    joined = "\n".join(names)
    assert privacy.TCGA_BARCODE.search(joined) is None and privacy.GDC_UUID.search(joined) is None
    assert str(tmp_path) not in joined

    # outside the repository the file name is all that is reported
    outside = _rerendered(build, config_out=tmp_path / "cfg" / "task.yaml", sums_out=tmp_path / "sums" / "SHA256SUMS.v1")
    cohort_io.write_outputs(outside)
    (tmp_path / "cfg" / "task.yaml").write_bytes(b"edited\n")
    assert "task.yaml" in cohort_io.verify_outputs(outside)


def test_verify_never_reads_outside_the_layout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    build = build_synthetic_cohort(tmp_path, monkeypatch)
    secret = tmp_path.parent / "outside_secret.txt"
    secret.write_text("not part of the cohort")
    lines = build.sums_out.read_text().splitlines()
    lines.append(hashlib.sha256(secret.read_bytes()).hexdigest() + "  ../../outside_secret.txt")
    lines.append("not a checksum line")
    build.sums_out.write_text("\n".join(lines) + "\n")
    names = cohort_io.verify_outputs(build.outputs)
    assert "SHA256SUMS.v1" in names
    assert any("outside the cohort layout" in name for name in names) and any("malformed line" in name for name in names)
    assert not any("outside_secret" in name for name in names)
