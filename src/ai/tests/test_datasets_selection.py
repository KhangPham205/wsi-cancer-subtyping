"""Label rule, exclusions, annotations and the frame of the TCGA-NSCLC cohort (Phase 6, 06-08).

Every input is the SYNTHETIC GDC of ``gdc_fixtures`` (uuid5 ids, ``TCGA-Z*`` barcodes); nothing
is read from the real cohort and nothing here says anything about it.
"""

from __future__ import annotations

import copy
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
    SyntheticGdc,
    make_cohort,
)

from wsi_ai.datasets import selection
from wsi_ai.datasets.errors import SelectionError
from wsi_ai.datasets.selection import (
    SELECTION_COLUMNS,
    Frame,
    FrozenMetadata,
    SelectionResult,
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
