"""Label rule, exclusions, annotations and the frame of the TCGA-NSCLC cohort (Phase 6, 06-08).

Every input is the SYNTHETIC GDC of ``gdc_fixtures`` (uuid5 ids, ``TCGA-Z*`` barcodes); nothing
is read from the real cohort and nothing here says anything about it.
"""

from __future__ import annotations

import copy
import dataclasses
import hashlib
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
from gdc_fixtures import (
    PRESET_DR46_LIKE,
    PRESET_SMALL,
    CohortSpec,
    SiteSpec,
    SyntheticGdc,
    header_record,
    make_cohort,
)

from wsi_ai.datasets import selection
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
from wsi_ai.datasets.tcga_nsclc import SelectionConfig, slide_ref_for
from wsi_ai.slide_identity import compute_slide_id
from wsi_ai.tasks.labels import load_labeled_dataset
from wsi_ai.tasks.splits import (
    SITE_CV_5X3,
    SplitConfig,
    make_cv_split,
    make_split,
    site_preserved_kfold,
)
from wsi_ai.tasks.task_config import TaskConfig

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
