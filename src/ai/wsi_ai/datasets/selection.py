"""Cohort frame of the TCGA-NSCLC acquisition: label rule, exclusions, annotations, one slide per patient.

``build_frame(meta, cfg)`` turns the frozen GDC metadata (:class:`FrozenMetadata`) into the eligible
pool of the draw, offline and deterministically (D-07, D-09..D-15):

* the class label is ``cases.project.project_id`` (``TCGA-LUAD`` -> ``LUAD``, ``TCGA-LUSC`` -> ``LUSC``) cross-checked
  with the primary-disease morphology; it is never derived from a barcode, TSS code, file name, folder, site or
  image (D-09);
* the slide of a file is the unique sample slide whose ``submitter_id + "."`` prefixes ``file_name``
  (:func:`resolve_slide_submitter`, RESEARCH C1), so a sample listing several DX slides does not drop its patient;
* remote strings never become paths: ``X_UNSAFE_NAME`` is evaluated first and the other rules are skipped for an
  unsafe row (D-13a).

Standard library plus :mod:`wsi_ai.datasets.tcga_nsclc`, :mod:`wsi_ai.datasets.institutions` and
:mod:`wsi_ai.datasets.errors` only; no I/O.  Library messages carry counts and category strings, never barcodes,
GDC ids or file names (D-57).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from wsi_ai.datasets import tcga_nsclc
from wsi_ai.datasets.errors import SelectionError
from wsi_ai.datasets.institutions import canonical_key, resolve_institutions, site_slug
from wsi_ai.datasets.tcga_nsclc import Reason, SelectionConfig

#: ``manifest/frame_v1.csv`` columns (D-13 order first, then the columns the selection manifest copies).
FRAME_COLUMNS = (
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
    "gdc_case_id",
    "project_id",
    "sample_submitter_id",
    "primary_diagnosis",
    "morphology_icdo3",
    "annotation_flags",
)

#: ``manifest/exclusions_v1.csv`` columns (D-29 order).
EXCLUSION_COLUMNS = (
    "gdc_file_id",
    "patient_id",
    "project_id",
    "site_id",
    "stage",
    "reason_code",
    "detail",
)

_PATIENT_ID = re.compile(r"^TCGA-[A-Z0-9]{2}-[A-Z0-9]{4}$")
_DX_SUFFIX = re.compile(r"-DX(\d+)$")
_MD5_HEX = re.compile(r"^[0-9a-f]{32}$")


# --------------------------------------------------------------------------- data classes
@dataclass(frozen=True)
class FrozenMetadata:
    """The frozen GDC metadata every offline step reads (D-07): sorted hit lists, status and freeze record."""

    files: tuple[dict[str, Any], ...]
    cases: tuple[dict[str, Any], ...]
    annotations: tuple[dict[str, Any], ...]
    projects: tuple[dict[str, Any], ...]
    status: dict[str, Any]
    freeze: dict[str, Any]

    @property
    def synthetic(self) -> bool:
        """True when the status payload marks the metadata as synthetic (D-08)."""
        return self.status.get("synthetic") is True

    @property
    def data_release(self) -> str:
        """The GDC data release recorded by the freeze."""
        return self.freeze["data_release"]


@dataclass(frozen=True)
class FrameRow:
    """One eligible patient: the chosen slide, label and institution (columns: :data:`FRAME_COLUMNS`)."""

    patient_id: str
    class_label: str
    site_id: str
    institution_name: str
    tss_code: str
    gdc_file_id: str
    file_name: str
    md5sum: str
    file_size: int
    dx_index: int
    slide_submitter_id: str
    gdc_case_id: str
    project_id: str
    sample_submitter_id: str
    primary_diagnosis: str
    morphology_icdo3: str
    annotation_flags: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in FRAME_COLUMNS}


@dataclass(frozen=True)
class Exclusion:
    """One excluded file: ``reason_code`` is the first failing rule, ``detail`` lists every failing code."""

    gdc_file_id: str
    patient_id: str
    project_id: str
    site_id: str
    stage: str
    reason_code: str
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in EXCLUSION_COLUMNS}


@dataclass(frozen=True)
class Frame:
    """The result of :func:`build_frame`: rows, exclusions, the two audit tables and the counts."""

    rows: tuple[FrameRow, ...] = ()
    exclusions: tuple[Exclusion, ...] = ()
    institutions: tuple[dict[str, Any], ...] = ()
    annotation_categories: tuple[dict[str, Any], ...] = ()
    counts: dict[str, Any] = field(default_factory=dict)


# --------------------------------------------------------------------------- helpers
def _items(value: object) -> list[Any]:
    """*value* as a list when it is a list or tuple, else an empty list (GDC sends ``null`` for absent lists)."""
    return list(value) if isinstance(value, (list, tuple)) else []


def _dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def resolve_slide_submitter(file_name: str, file_case: Mapping[str, Any]) -> str | None:
    """The slide submitter id of a file: the unique listed slide whose ``submitter_id + "."`` prefixes *file_name*.

    A files-endpoint hit lists every DX slide of its sample, not only the slide it holds, and a plain
    ``startswith`` would match ``DX10`` for ``DX1``; the trailing ``"."`` stops that (RESEARCH Pattern 1).
    ``None`` when no slide or several different slides match.
    """
    if not isinstance(file_name, str):
        return None
    hits: list[str] = []
    for sample in _items(_dict(file_case).get("samples")):
        for portion in _items(_dict(sample).get("portions")):
            for slide in _items(_dict(portion).get("slides")):
                submitter = _dict(slide).get("submitter_id")
                if isinstance(submitter, str) and submitter and file_name.startswith(submitter + "."):
                    if submitter not in hits:
                        hits.append(submitter)
    return hits[0] if len(hits) == 1 else None


def _institution_name_usable(name: object) -> bool:
    """True when *name* can become an institution key and a ``site_id`` slug."""
    if not isinstance(name, str) or not name.strip() or not canonical_key(name):
        return False
    try:
        site_slug(name)
    except ValueError:
        return False
    return True


def _index_cases(cases: tuple[dict[str, Any], ...]) -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = {}
    for record in cases:
        case_id = _dict(record).get("case_id")
        if not isinstance(case_id, str):
            continue
        if case_id in index:
            raise SelectionError("E_METADATA_INCONSISTENT", "the frozen cases list repeats a case id")
        index[case_id] = record
    return index


@dataclass
class _Evaluated:
    """Per-file working record: the parsed fields plus the failing codes found so far."""

    file_id: str
    file_name: str
    codes: list[Reason] = field(default_factory=list)
    annot_rules: tuple[str, ...] = ()
    patient_id: str = ""
    project_id: str = ""
    class_label: str = ""
    tss_code: str = ""
    tss_name: str = ""
    case_id: str = ""
    md5sum: str = ""
    file_size: int = 0
    sample_submitter_id: str = ""
    slide_submitter_id: str = ""
    dx_index: int = 0
    primary_diagnosis: str = ""
    morphology: str = ""


def _read_case(ev: _Evaluated, case: Mapping[str, Any]) -> bool:
    """Copy project, patient id and institution of *case* into *ev*; False when any of them is unusable."""
    complete = True
    project_id = _dict(case.get("project")).get("project_id")
    if project_id in tcga_nsclc.PROJECT_TO_CLASS:
        ev.project_id = project_id
        ev.class_label = tcga_nsclc.PROJECT_TO_CLASS[project_id]
    else:
        complete = False
    patient_id = case.get("submitter_id")
    if isinstance(patient_id, str) and _PATIENT_ID.fullmatch(patient_id) is not None:
        ev.patient_id = patient_id
    else:
        complete = False
    tss = _dict(case.get("tissue_source_site"))
    if _institution_name_usable(tss.get("name")):
        ev.tss_name = tss["name"]
    else:
        complete = False
    ev.tss_code = _text(tss.get("code"))
    return complete


def _evaluate_file(
    hit: Mapping[str, Any],
    case_index: Mapping[str, dict[str, Any]],
    cfg: SelectionConfig,
    annot_exclude: Mapping[str, tuple[str, ...]],
) -> _Evaluated:
    """Parse one files hit and record every metadata rule it fails (D-09, D-10), in table order."""
    raw_id, raw_name = hit.get("file_id"), hit.get("file_name")
    ev = _Evaluated(file_id=_text(raw_id), file_name=_text(raw_name))
    file_cases = _items(hit.get("cases"))
    file_case = file_cases[0] if len(file_cases) == 1 and isinstance(file_cases[0], dict) else {}
    case_id = file_case.get("case_id")
    case = case_index.get(case_id) if isinstance(case_id, str) else None
    ev.case_id = _text(case_id)

    if not tcga_nsclc.is_safe_file_identity(raw_id, raw_name):
        # The strings are untrusted: no other rule is evaluated for this row (D-13a); the case-level
        # identity is read only so the audit row can name the patient and site when they are sound.
        ev.codes.append(Reason.X_UNSAFE_NAME)
        if case is not None:
            _read_case(ev, case)
        return ev

    failing: set[Reason] = set()
    incomplete = len(file_cases) != 1 or not file_case or case is None
    samples = _items(file_case.get("samples"))
    sample = samples[0] if len(samples) == 1 and isinstance(samples[0], dict) else {}
    if len(samples) != 1 or not sample:
        incomplete = True
    slide = resolve_slide_submitter(ev.file_name, file_case)
    if slide is None:
        incomplete = True
    else:
        ev.slide_submitter_id = slide
        match = _DX_SUFFIX.search(slide)
        ev.dx_index = int(match.group(1)) if match else 0

    case = case or {}
    if not _read_case(ev, case):
        incomplete = True
    if ev.patient_id and slide is not None and slide[:12] != ev.patient_id:
        incomplete = True
    if file_case.get("submitter_id") not in (None, case.get("submitter_id")):
        incomplete = True

    primary = [
        d for d in _items(case.get("diagnoses")) if isinstance(d, dict) and d.get("diagnosis_is_primary_disease") is True
    ]
    if len(primary) == 1:
        ev.primary_diagnosis = _text(primary[0].get("primary_diagnosis"))
        ev.morphology = _text(primary[0].get("morphology"))
    else:
        incomplete = True

    sample_submitter = sample.get("submitter_id")
    sample_code: str | None = None
    if isinstance(sample_submitter, str) and ev.patient_id and sample_submitter.startswith(ev.patient_id + "-"):
        ev.sample_submitter_id = sample_submitter
        sample_code = sample_submitter[13:15]  # TCGA-XX-XXXX-01Z: characters 13:15
    else:
        incomplete = True

    md5, size = hit.get("md5sum"), hit.get("file_size")
    if isinstance(md5, str) and _MD5_HEX.fullmatch(md5) and isinstance(size, int) and not isinstance(size, bool) and size >= 0:
        ev.md5sum, ev.file_size = md5, size
    else:
        incomplete = True
    if incomplete:
        failing.add(Reason.X_META_INCOMPLETE)

    # A rule is judged only on data that exists; a missing piece is already X_META_INCOMPLETE.
    if sample and (sample.get("sample_type") != "Primary Tumor" or (sample_code is not None and sample_code != "01")):
        failing.add(Reason.X_SAMPLE_TYPE)
    if (slide is not None and _DX_SUFFIX.search(slide) is None) or (sample and sample.get("preservation_method") != "FFPE"):
        failing.add(Reason.X_NOT_DX)
    if len(primary) == 1 and ev.class_label:
        morphology = ev.morphology  # "" when absent or not a string, which is not allowlisted
        mimic = ev.class_label == "LUAD" and morphology in tcga_nsclc.METASTASIS_MIMIC_MORPHOLOGIES
        if mimic:
            if cfg.exclude_metastasis_mimic:
                failing.add(Reason.X_METASTASIS_MIMIC)
        elif morphology not in tcga_nsclc.MORPHOLOGY_ALLOWLIST[ev.class_label]:
            failing.add(Reason.X_MORPH)  # not allowlisted, mixed, non-NSCLC or "Not Reported"
    if ev.patient_id in annot_exclude:
        failing.add(Reason.X_ANNOT)
        ev.annot_rules = annot_exclude[ev.patient_id]

    ev.codes.extend(code for code in tcga_nsclc.METADATA_RULE_ORDER if code in failing)
    return ev


def _detail(ev: _Evaluated) -> str:
    """The failing codes in rule order, ``X_ANNOT`` followed by the annotation rules that fired."""
    parts: list[str] = []
    for code in ev.codes:
        parts.append(code.value)
        if code is Reason.X_ANNOT:
            parts.extend(ev.annot_rules)
    return ";".join(parts)


# --------------------------------------------------------------------------- annotations (D-11)
def _annotation_patient(record: Mapping[str, Any]) -> str:
    """The patient (``case_submitter_id``) an annotation belongs to; an annotation naming none fails closed."""
    patient = record.get("case_submitter_id")
    if isinstance(patient, str) and patient:
        return patient
    entity = record.get("entity_submitter_id")
    if isinstance(entity, str) and _PATIENT_ID.fullmatch(entity[:12]) is not None:
        return entity[:12]
    raise SelectionError("E_METADATA_INCONSISTENT", "an annotation names no case, so its eligibility is undecidable")


def _classify_annotations(
    annotations: tuple[dict[str, Any], ...],
) -> tuple[dict[str, tuple[str, ...]], dict[str, tuple[str, ...]], tuple[dict[str, Any], ...]]:
    """Patient-level decisions: (excluding rules by patient, keep slugs by patient, category table).

    Every category is classified by :func:`wsi_ai.datasets.tcga_nsclc.classify_annotation`.  A category that
    is neither excluded, kept nor matched by a rule raises ``E_UNKNOWN_ANNOTATION_CATEGORY`` listing the
    strings, before any row is produced: eligibility is never decided silently (D-11).
    """
    exclude: dict[str, set[str]] = {}
    keep: dict[str, set[str]] = {}
    table: dict[tuple[str, str], dict[str, Any]] = {}
    unknown: set[str] = set()
    for record in annotations:
        patient = _annotation_patient(record)
        category = _text(record.get("category"))
        classification = record.get("classification")
        classification = classification if isinstance(classification, str) else None
        decision = tcga_nsclc.classify_annotation(category, classification)
        if decision.action == "unknown":
            unknown.add(category or "(missing category)")
            continue
        if decision.action == "exclude":
            exclude.setdefault(patient, set()).add(decision.rule)
        else:
            keep.setdefault(patient, set()).add(decision.rule.removeprefix("keep:"))
        entry = table.setdefault(
            (category, classification or ""),
            {"category": category, "classification": classification or "", "action": decision.action,
             "rule": decision.rule, "patients": set()},
        )
        entry["patients"].add(patient)
    if unknown:
        listed = ", ".join(repr(name) for name in sorted(unknown))
        raise SelectionError(
            "E_UNKNOWN_ANNOTATION_CATEGORY",
            f"{len(unknown)} annotation categor{'y is' if len(unknown) == 1 else 'ies are'} neither excluded, "
            f"kept nor matched by a rule (add each to ANNOTATION_EXCLUDE or ANNOTATION_KEEP after sign-off): {listed}",
        )
    categories = tuple(
        {
            "category": entry["category"],
            "classification": entry["classification"],
            "action": entry["action"],
            "rule": entry["rule"],
            "n_patients": len(entry["patients"]),
        }
        for _, entry in sorted(table.items())
    )
    return (
        {patient: tuple(sorted(rules)) for patient, rules in exclude.items()},
        {patient: tuple(sorted(slugs)) for patient, slugs in keep.items()},
        categories,
    )


# --------------------------------------------------------------------------- the frame
def build_frame(meta: FrozenMetadata, cfg: SelectionConfig) -> Frame:
    """Apply the D-09..D-15 rules to *meta* and return the frame (rows sorted by ``patient_id``).

    Every file ends as exactly one row or one exclusion: ``reason_code`` is the first failing rule of
    :data:`wsi_ai.datasets.tcga_nsclc.METADATA_RULE_ORDER`, ``detail`` lists every failing code (``X_ANNOT``
    is followed by the annotation rules that fired).  Annotations act per patient and are fail-closed (D-11);
    among a patient's surviving DX files the lowest DX index wins, ties the smallest ``file_name``, the others
    are ``X_EXTRA_SLIDE`` (D-12); patients at institutions without an eligible patient of each class end at
    ``X_SITE_SINGLE_CLASS`` in the ``frame`` stage (D-13).
    """
    case_index = _index_cases(meta.cases)
    seen_ids: set[str] = set()
    for hit in meta.files:
        file_id = hit.get("file_id")
        if isinstance(file_id, str):
            if file_id in seen_ids:
                raise SelectionError("E_METADATA_INCONSISTENT", "the frozen files list repeats a file id")
            seen_ids.add(file_id)

    annot_exclude, annot_keep, annotation_categories = _classify_annotations(meta.annotations)
    evaluated = [_evaluate_file(hit, case_index, cfg, annot_exclude) for hit in meta.files]

    # one slide per patient among the survivors (D-12)
    survivors: dict[str, list[_Evaluated]] = {}
    for ev in evaluated:
        if not ev.codes:
            survivors.setdefault(ev.patient_id, []).append(ev)
    chosen: list[_Evaluated] = []
    for group in survivors.values():
        group.sort(key=lambda e: (e.dx_index, e.file_name))
        chosen.append(group[0])
        for extra in group[1:]:
            extra.codes.append(Reason.X_EXTRA_SLIDE)

    names = sorted({ev.tss_name for ev in evaluated if ev.tss_name})
    institutions = resolve_institutions(names)

    # the institution filter: a site needs an eligible patient of each class (D-13)
    eligible: dict[str, dict[str, int]] = {}
    for ev in chosen:
        site = institutions[ev.tss_name].site_id
        eligible.setdefault(site, dict.fromkeys(tcga_nsclc.CLASSES, 0))[ev.class_label] += 1
    dual_class = {site for site, n in eligible.items() if all(n[c] > 0 for c in tcga_nsclc.CLASSES)}

    rows: list[FrameRow] = []
    exclusions: list[Exclusion] = []
    for ev in chosen:
        institution = institutions[ev.tss_name]
        if institution.site_id not in dual_class:
            exclusions.append(
                Exclusion(
                    gdc_file_id=ev.file_id,
                    patient_id=ev.patient_id,
                    project_id=ev.project_id,
                    site_id=institution.site_id,
                    stage="frame",
                    reason_code=Reason.X_SITE_SINGLE_CLASS.value,
                    detail=Reason.X_SITE_SINGLE_CLASS.value,
                )
            )
            continue
        rows.append(
            FrameRow(
                patient_id=ev.patient_id,
                class_label=ev.class_label,
                site_id=institution.site_id,
                institution_name=institution.representative,
                tss_code=ev.tss_code,
                gdc_file_id=ev.file_id,
                file_name=ev.file_name,
                md5sum=ev.md5sum,
                file_size=ev.file_size,
                dx_index=ev.dx_index,
                slide_submitter_id=ev.slide_submitter_id,
                gdc_case_id=ev.case_id,
                project_id=ev.project_id,
                sample_submitter_id=ev.sample_submitter_id,
                primary_diagnosis=ev.primary_diagnosis,
                morphology_icdo3=ev.morphology,
                annotation_flags=";".join(annot_keep.get(ev.patient_id, ())),
            )
        )
    rows.sort(key=lambda r: (r.patient_id, r.dx_index, r.file_name))
    exclusions.extend(
        Exclusion(
            gdc_file_id=ev.file_id,
            patient_id=ev.patient_id,
            project_id=ev.project_id,
            site_id=institutions[ev.tss_name].site_id if ev.tss_name else "",
            stage="metadata",
            reason_code=ev.codes[0].value,
            detail=_detail(ev),
        )
        for ev in evaluated
        if ev.codes
    )
    exclusions.sort(
        key=lambda e: (tcga_nsclc.STAGE_ORDER.index(e.stage), e.reason_code, e.patient_id, e.gdc_file_id)
    )

    # institution table: one entry per merged institution, ordered by site_id
    merged = {inst.site_id: inst for inst in institutions.values()}
    institution_table = tuple(
        {
            "raw_names": list(inst.raw_names),
            "representative": inst.representative,
            "site_id": site,
            "luad_eligible": eligible.get(site, {}).get("LUAD", 0),
            "lusc_eligible": eligible.get(site, {}).get("LUSC", 0),
            "dual_class": site in dual_class,
        }
        for site, inst in sorted(merged.items())
    )

    by_stage_code: dict[str, dict[str, int]] = {}
    for exclusion in exclusions:
        codes = by_stage_code.setdefault(exclusion.stage, {})
        codes[exclusion.reason_code] = codes.get(exclusion.reason_code, 0) + 1
    counts: dict[str, Any] = {
        "pool": {"files": len(meta.files), "patients": len({ev.patient_id for ev in evaluated if ev.patient_id})},
        "by_stage_code": {
            stage: dict(sorted(by_stage_code[stage].items()))
            for stage in tcga_nsclc.STAGE_ORDER
            if stage in by_stage_code
        },
        "eligible_patients": {c: sum(ev.class_label == c for ev in chosen) for c in tcga_nsclc.CLASSES},
        "frame_rows": {c: sum(row.class_label == c for row in rows) for c in tcga_nsclc.CLASSES},
        "institutions": {"total": len(institution_table), "dual_class": len(dual_class)},
    }
    return Frame(
        rows=tuple(rows),
        exclusions=tuple(exclusions),
        institutions=institution_table,
        annotation_categories=annotation_categories,
        counts=counts,
    )


__all__ = [
    "EXCLUSION_COLUMNS",
    "FRAME_COLUMNS",
    "Exclusion",
    "FrozenMetadata",
    "Frame",
    "FrameRow",
    "build_frame",
    "resolve_slide_submitter",
]
