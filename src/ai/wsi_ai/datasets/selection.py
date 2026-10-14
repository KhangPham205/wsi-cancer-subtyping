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

The second half of the module is the deterministic draw (D-19..D-26): ``hash_rank`` (every seeded order),
``apply_header_stage`` (TIFF-header exclusions and re-pairing), ``draw_selection`` (within-institution balanced
allocation, reserve, site-disjoint test set, fold column = CV repeat 0, magnification policies) and
``assert_selection_invariants``.  Nothing here uses :mod:`random` or Python's ``hash``.

Standard library plus :mod:`wsi_ai.datasets.tcga_nsclc`, :mod:`wsi_ai.datasets.tiff_header`,
:mod:`wsi_ai.datasets.institutions`, :mod:`wsi_ai.datasets.errors` and :mod:`wsi_ai.slide_identity` only; no I/O.
Library messages carry counts and category strings, never barcodes, GDC ids or file names (D-57).
"""

from __future__ import annotations

import dataclasses
import hashlib
import re
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, NoReturn

from wsi_ai.datasets import tcga_nsclc
from wsi_ai.datasets.errors import SelectionError, SelectionInvariantError
from wsi_ai.datasets.institutions import canonical_key, resolve_institutions, site_slug
from wsi_ai.datasets.tcga_nsclc import Reason, SelectionConfig
from wsi_ai.datasets.tiff_header import classify_magnification
from wsi_ai.slide_identity import SLIDE_ID_PATTERN, compute_slide_id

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



# =========================================================================== the draw (D-19..D-26)
#: ``manifest/selection_v1.csv`` columns (D-27 order).  ``fold`` is CV repeat 0 only: there are no ``fold_r1`` /
#: ``fold_r2`` columns (D-25); Phase 7 generates repeats 1-2 with ``make_cv_split(grouping="site")``.
SELECTION_COLUMNS = (
    "patient_id",
    "class_label",
    "site_id",
    "split",
    "fold",
    "gdc_file_id",
    "file_name",
    "md5sum",
    "file_size",
    "gdc_case_id",
    "project_id",
    "tss_code",
    "institution_name",
    "sample_submitter_id",
    "slide_submitter_id",
    "dx_index",
    "primary_diagnosis",
    "morphology_icdo3",
    "annotation_flags",
    "mag_class",
    "header_mpp",
    "header_app_mag",
    "scanner_id",
    "scan_year",
    "compression",
    "unit_mag",
    "draw_rank",
    "origin",
    "replaces_patient_id",
)

#: ``manifest/reserve_v1.csv`` columns (D-29): the selection columns plus the reserve bookkeeping.
RESERVE_COLUMNS = (*SELECTION_COLUMNS, "reserve_rank", "status", "used_for_patient_id")

#: The D-19 rule text recorded under ``magnification_policy.rule`` when the policy is ``auto``.
AUTO_RULE = (
    "auto: apply balance unless it raises E_FRAME_TOO_SMALL, E_TEST_UNREACHABLE or an invariant error; "
    "otherwise 40x_only (D-19, no pair-count threshold)"
)

#: Errors of the ``balance`` draw that make ``auto`` fall back to ``40x_only`` (D-19).
_BALANCE_FALLBACK_CODES = ("E_FRAME_TOO_SMALL", "E_TEST_UNREACHABLE", "E_INVARIANT")

#: Unit order inside a site: 20x units are filled first (D-22 step 4); 40x units lose first on a trim tie (step 6).
_FILL_ORDER = {"20x": 0, "40x": 1, "all": 2}
_TRIM_ORDER = {"40x": 0, "all": 0, "20x": 1}

_UNIT_MAGS = ("20x", "40x")


def hash_rank(seed: int, *salt: str, key: str) -> str:
    """The D-21 rank ``sha256("|".join([str(seed), *salt, key]))`` as hex; independent of ``PYTHONHASHSEED``.

    Every seeded order of the draw sorts by ``(hash_rank(...), key)``, so equal ranks cannot reorder.
    """
    payload = "|".join([str(seed), *salt, key]).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


@dataclass(frozen=True)
class HeaderedRow:
    """A frame row that survived the header stage together with the header values the draw carries on."""

    row: FrameRow
    mag_class: str
    mpp: float
    app_mag: float | None
    scanner_id: str
    scan_year: int | None
    compression: str


@dataclass(frozen=True)
class SelectionRow:
    """One drawn patient (columns: :data:`SELECTION_COLUMNS`).  ``fold`` is ``None`` for test rows."""

    patient_id: str
    class_label: str
    site_id: str
    split: str
    fold: int | None
    gdc_file_id: str
    file_name: str
    md5sum: str
    file_size: int
    gdc_case_id: str
    project_id: str
    tss_code: str
    institution_name: str
    sample_submitter_id: str
    slide_submitter_id: str
    dx_index: int
    primary_diagnosis: str
    morphology_icdo3: str
    annotation_flags: str
    mag_class: str
    header_mpp: float
    header_app_mag: float | None
    scanner_id: str
    scan_year: int | None
    compression: str
    unit_mag: str
    draw_rank: int
    origin: str = "draw"
    replaces_patient_id: str = ""

    columns = SELECTION_COLUMNS

    @property
    def slide_ref(self) -> str:
        """``tcga_nsclc/slides/<gdc_file_id>/<file_name>`` (re-validates the identity, D-13a)."""
        return tcga_nsclc.slide_ref_for(self.gdc_file_id, self.file_name)

    @property
    def slide_id(self) -> str:
        """``compute_slide_id(slide_ref)``: the one derivation every later artifact uses."""
        return compute_slide_id(self.slide_ref)

    def to_dict(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in self.columns}


@dataclass(frozen=True)
class ReserveRow(SelectionRow):
    """A reserve patient (columns: :data:`RESERVE_COLUMNS`); ``status`` becomes ``used`` / ``failed`` in D-47."""

    reserve_rank: int = 0
    status: str = "unused"
    used_for_patient_id: str = ""

    columns = RESERVE_COLUMNS


@dataclass(frozen=True)
class SelectionResult:
    """The outcome of :func:`draw_selection`.

    ``exclusions`` holds every exclusion row of the pool (metadata, header, frame stage); ``eligible`` is the
    pool the draw ran on, and ``config`` is the configuration as requested (``magnification_policy.applied``
    names the policy actually used).  ``replacements`` is empty for a plain draw and holds the
    :class:`wsi_ai.datasets.replacement.ReplacementRow` log once QC failures are applied (D-47).
    """

    config: SelectionConfig
    selected: tuple[SelectionRow, ...]
    reserve: tuple[ReserveRow, ...]
    exclusions: tuple[Exclusion, ...]
    counts: dict[str, Any]
    per_site: dict[str, Any]
    per_partition: dict[str, Any]
    per_fold: dict[int, Any]
    warnings: list[str]
    magnification_policy: dict[str, Any]
    frame: Frame
    eligible: tuple[HeaderedRow, ...] = ()
    replacements: tuple[Any, ...] = ()


# --------------------------------------------------------------------------- header stage (D-20)
def _number(value: object) -> float | None:
    """*value* as a float when it is a finite real number (not a bool), else ``None``."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if number == number and number not in (float("inf"), float("-inf")) else None


def _index_headers(headers: Mapping[str, Mapping[str, Any]] | Iterable[Mapping[str, Any]]) -> Mapping[str, Any]:
    """Header records by ``gdc_file_id``: a mapping is used as given, an iterable of records is indexed."""
    if isinstance(headers, Mapping):
        return headers
    index: dict[str, Any] = {}
    for record in headers:
        file_id = record.get("gdc_file_id") if isinstance(record, Mapping) else None
        if isinstance(file_id, str):
            index[file_id] = record
    return index


def _effective_policy(cfg: SelectionConfig, policy: str | None) -> str:
    """The policy a stage runs under: ``auto`` starts as ``balance`` (D-19)."""
    chosen = policy or cfg.mag_policy
    return "balance" if chosen == "auto" else chosen


def _exclusion(row: FrameRow, stage: str, code: Reason) -> Exclusion:
    return Exclusion(
        gdc_file_id=row.gdc_file_id,
        patient_id=row.patient_id,
        project_id=row.project_id,
        site_id=row.site_id,
        stage=stage,
        reason_code=code.value,
        detail=code.value,
    )


def _header_outcome(record: Mapping[str, Any], cfg: SelectionConfig) -> tuple[Reason | None, str, float | None]:
    """``(failing code or None, mag_class, mpp)`` of one header record (D-10 header rules, D-16 classifier)."""
    if record.get("status") != "ok":
        return Reason.X_QC_HEADER, "unknown", None
    mpp = _number(record.get("mpp"))
    if mpp is None:
        return Reason.X_QC_NO_MPP, "unknown", None
    mag = classify_magnification(mpp, mpp_40x=cfg.mpp_40x, mpp_20x=cfg.mpp_20x)
    if mag not in _UNIT_MAGS:
        return Reason.X_QC_MPP_RANGE, mag, mpp
    return None, mag, mpp


def _unit_mag(mag_class: str, policy: str) -> str:
    return mag_class if policy == "balance" else "all"


def apply_header_stage(
    frame: Frame,
    headers: Mapping[str, Mapping[str, Any]] | Iterable[Mapping[str, Any]],
    cfg: SelectionConfig,
    *,
    policy: str | None = None,
) -> tuple[list[HeaderedRow], list[Exclusion]]:
    """Header-stage exclusions, then the pairing recomputed on the survivors (D-19, D-20).

    Every frame row needs a header record (``E_HEADERS_MISSING`` with a count otherwise).  A record with
    ``status`` not ok gives ``X_QC_HEADER``, an absent MPP ``X_QC_NO_MPP``, an MPP outside both ranges of *cfg*
    ``X_QC_MPP_RANGE`` and a 20x slide under ``40x_only`` ``X_MAG20`` (stage ``header``).  Sites left without a
    balanced pair (under ``balance``: without a balanced pair in any (site, magnification) unit) then give
    ``X_SITE_SINGLE_CLASS`` (stage ``frame``).  *policy* defaults to ``cfg.mag_policy``; ``auto`` is judged as ``balance``.
    Returns the surviving rows (frame order) and the new exclusion rows.
    """
    applied = _effective_policy(cfg, policy)
    index = _index_headers(headers)
    missing = sum(1 for row in frame.rows if not isinstance(index.get(row.gdc_file_id), Mapping))
    if missing:
        raise SelectionError("E_HEADERS_MISSING", f"{missing} of {len(frame.rows)} frame rows have no header record")

    kept: list[HeaderedRow] = []
    exclusions: list[Exclusion] = []
    for row in frame.rows:
        record = index[row.gdc_file_id]
        code, mag, mpp = _header_outcome(record, cfg)
        if code is None and mag == "20x" and applied == "40x_only":
            code = Reason.X_MAG20
        if code is not None or mpp is None:
            exclusions.append(_exclusion(row, "header", code or Reason.X_QC_NO_MPP))
            continue
        scan_year = record.get("scan_year")
        scanner = record.get("scanscope_id")
        compression = record.get("compression")
        kept.append(
            HeaderedRow(
                row=row,
                mag_class=mag,
                mpp=mpp,
                app_mag=_number(record.get("app_mag")),
                scanner_id=scanner if isinstance(scanner, str) else "",
                scan_year=scan_year if isinstance(scan_year, int) and not isinstance(scan_year, bool) else None,
                compression=compression if isinstance(compression, str) else "",
            )
        )

    pairs: dict[str, int] = {}
    counts: dict[tuple[str, str], Counter[str]] = {}
    for h in kept:
        counts.setdefault((h.row.site_id, _unit_mag(h.mag_class, applied)), Counter())[h.row.class_label] += 1
        pairs.setdefault(h.row.site_id, 0)
    for (site, _mag), n in counts.items():
        pairs[site] += min(n["LUAD"], n["LUSC"])
    survivors: list[HeaderedRow] = []
    for h in kept:
        if pairs[h.row.site_id] > 0:
            survivors.append(h)
        else:
            exclusions.append(_exclusion(h.row, "frame", Reason.X_SITE_SINGLE_CLASS))
    return survivors, exclusions


def _frame_mag_by_class(
    frame: Frame, headers: Mapping[str, Mapping[str, Any]] | Iterable[Mapping[str, Any]], cfg: SelectionConfig
) -> dict[str, dict[str, int]]:
    """Frame rows with a usable header per (mag_class, class), before ``X_MAG20`` and before re-pairing."""
    index = _index_headers(headers)
    table = {mag: dict.fromkeys(tcga_nsclc.CLASSES, 0) for mag in _UNIT_MAGS}
    for row in frame.rows:
        record = index.get(row.gdc_file_id)
        if not isinstance(record, Mapping):
            continue
        code, mag, _mpp = _header_outcome(record, cfg)
        if code is None:
            table[mag][row.class_label] += 1
    return {mag: table[mag] for mag in sorted(table, reverse=True)}


# --------------------------------------------------------------------------- allocation (D-22)
def _site_pairs(alloc: Mapping[str, Mapping[str, int]], site: str) -> int:
    return sum(alloc[site].values())


def _allocate(site_units: Mapping[str, Mapping[str, int]], cap: int, target: int) -> dict[str, dict[str, int]]:
    """D-22 steps 4-6: pairs per (site, unit) from the balanced capacities ``m[u]``.

    Initial ``a_s = min(cap, M_s)`` spread over the units 20x first (each at most ``m[u]``); top-up passes over
    sites ordered by ``(-M_s, site_id)``; trim over sites ordered by ``(-a_s, site_id)`` from the unit with the
    most pairs (40x first on ties).
    """
    capacity = {site: sum(units.values()) for site, units in site_units.items()}
    alloc: dict[str, dict[str, int]] = {site: dict.fromkeys(units, 0) for site, units in site_units.items()}
    for site, units in site_units.items():
        remaining = min(cap, capacity[site])
        for mag in sorted(units, key=_FILL_ORDER.__getitem__):
            take = min(units[mag], remaining)
            alloc[site][mag] = take
            remaining -= take
    total = sum(_site_pairs(alloc, site) for site in alloc)

    if total < target:
        order = sorted(site_units, key=lambda site: (-capacity[site], site))
        while total < target:
            added = False
            for site in order:
                if total >= target:
                    break
                if _site_pairs(alloc, site) < capacity[site]:
                    for mag in sorted(site_units[site], key=_FILL_ORDER.__getitem__):
                        if alloc[site][mag] < site_units[site][mag]:
                            alloc[site][mag] += 1
                            break
                    total += 1
                    added = True
            if not added:
                raise SelectionError(
                    "E_FRAME_TOO_SMALL",
                    f"the eligible pool holds {total} balanced pairs per class, below the target of {target}",
                )
    while total > target:
        order = sorted(alloc, key=lambda site: (-_site_pairs(alloc, site), site))
        trimmable = next((site for site in order if _site_pairs(alloc, site) > 1), None)
        if trimmable is None:
            raise SelectionError("E_FRAME_TOO_SMALL", "target below one pair per dual-class site")
        mag = min((m for m, n in alloc[trimmable].items() if n > 0), key=lambda m: (-alloc[trimmable][m], _TRIM_ORDER[m]))
        alloc[trimmable][mag] -= 1
        total -= 1
    return alloc


def _pick_test_sites(a_s: Mapping[str, int], cfg: SelectionConfig) -> list[str]:
    """D-24: whole institutions summing to exactly ``test_per_class`` pairs, or ``E_TEST_UNREACHABLE``."""
    remaining = cfg.test_per_class
    order = sorted(a_s, key=lambda site: (hash_rank(cfg.seed, "test", key=site), site))
    taken: list[str] = []
    for site in order:
        if remaining == 0:
            break
        if a_s[site] == cfg.per_site_cap and a_s[site] <= remaining:
            taken.append(site)
            remaining -= a_s[site]
    if remaining > 0:
        fill = next((site for site in order if site not in taken and a_s[site] == remaining), None)
        if fill is None:
            raise SelectionError(
                "E_TEST_UNREACHABLE",
                f"no set of whole institutions sums to {cfg.test_per_class} test pairs per class",
            )
        taken.append(fill)
    return taken


def _assign_folds(a_s: Mapping[str, int], dev_sites: list[str], cfg: SelectionConfig) -> dict[str, int]:
    """D-25: dev sites ordered by ``(-a_s, rank)`` each go to the fold with the fewest pairs (ties: lowest index)."""
    order = sorted(dev_sites, key=lambda site: (-a_s[site], hash_rank(cfg.seed, "folds", key=site), site))
    loads = [0] * cfg.n_folds
    fold_of: dict[str, int] = {}
    for site in order:
        fold = min(range(cfg.n_folds), key=lambda i: (loads[i], i))
        fold_of[site] = fold
        loads[fold] += a_s[site]
    return fold_of


# --------------------------------------------------------------------------- the draw
def _selection_row(
    h: HeaderedRow, *, split: str, fold: int | None, unit_mag: str, draw_rank: int, cls: type[SelectionRow], **extra: Any
) -> SelectionRow:
    row = h.row
    return cls(
        patient_id=row.patient_id,
        class_label=row.class_label,
        site_id=row.site_id,
        split=split,
        fold=fold,
        gdc_file_id=row.gdc_file_id,
        file_name=row.file_name,
        md5sum=row.md5sum,
        file_size=row.file_size,
        gdc_case_id=row.gdc_case_id,
        project_id=row.project_id,
        tss_code=row.tss_code,
        institution_name=row.institution_name,
        sample_submitter_id=row.sample_submitter_id,
        slide_submitter_id=row.slide_submitter_id,
        dx_index=row.dx_index,
        primary_diagnosis=row.primary_diagnosis,
        morphology_icdo3=row.morphology_icdo3,
        annotation_flags=row.annotation_flags,
        mag_class=h.mag_class,
        header_mpp=h.mpp,
        header_app_mag=h.app_mag,
        scanner_id=h.scanner_id,
        scan_year=h.scan_year,
        compression=h.compression,
        unit_mag=unit_mag,
        draw_rank=draw_rank,
        **extra,
    )


def _class_counts(rows: Iterable[SelectionRow]) -> dict[str, int]:
    counter = Counter(row.class_label for row in rows)
    return {cls: counter.get(cls, 0) for cls in tcga_nsclc.CLASSES}


def _sort_exclusions(exclusions: Iterable[Exclusion]) -> tuple[Exclusion, ...]:
    return tuple(
        sorted(
            exclusions,
            key=lambda e: (tcga_nsclc.STAGE_ORDER.index(e.stage), e.reason_code, e.patient_id, e.gdc_file_id),
        )
    )


def _policy_record(
    *,
    requested: str,
    applied: str,
    balance_feasible: bool | None,
    fallback_reason: str | None,
    selected: Iterable[SelectionRow],
    frame_mag_by_class: dict[str, dict[str, int]],
) -> dict[str, Any]:
    n20 = _class_counts(row for row in selected if row.mag_class == "20x")
    return {
        "requested": requested,
        "applied": applied,
        "balance_feasible": balance_feasible,
        "fallback_reason": fallback_reason,
        "pairs_20x": min(n20.values()),
        "frame_mag_by_class": frame_mag_by_class,
        "rule": AUTO_RULE
        if requested == "auto"
        else f"explicit: {requested} requested and applied without fallback (D-19)",
    }


def _draw(
    frame: Frame,
    headers: Mapping[str, Mapping[str, Any]] | Iterable[Mapping[str, Any]],
    cfg: SelectionConfig,
    applied: str,
    *,
    balance_feasible: bool | None,
    fallback_reason: str | None,
) -> SelectionResult:
    """One D-22..D-25 draw under the concrete policy *applied* (``balance`` or ``40x_only``)."""
    index = _index_headers(headers)
    eligible, new_exclusions = apply_header_stage(frame, index, cfg, policy=applied)

    # O[u][c]: eligible patients of each (site, unit magnification) and class, ordered by (rank, patient_id)
    pools: dict[tuple[str, str], dict[str, list[HeaderedRow]]] = {}
    for h in eligible:
        unit = (h.row.site_id, _unit_mag(h.mag_class, applied))
        pools.setdefault(unit, {cls: [] for cls in tcga_nsclc.CLASSES})[h.row.class_label].append(h)
    orders: dict[tuple[str, str], dict[str, list[HeaderedRow]]] = {}
    for (site, mag), by_class in sorted(pools.items()):
        orders[(site, mag)] = {
            cls: sorted(
                members,
                key=lambda h, cls=cls, site=site, mag=mag: (
                    hash_rank(cfg.seed, site, mag, cls, key=h.row.patient_id),
                    h.row.patient_id,
                ),
            )
            for cls, members in by_class.items()
        }
    site_units: dict[str, dict[str, int]] = {}
    for (site, mag), by_class in orders.items():
        capacity = min(len(by_class["LUAD"]), len(by_class["LUSC"]))
        if capacity > 0:
            site_units.setdefault(site, {})[mag] = capacity

    alloc = _allocate(site_units, cfg.per_site_cap, cfg.target_per_class)
    a_s = {site: _site_pairs(alloc, site) for site in alloc}
    test_sites = _pick_test_sites(a_s, cfg)
    dev_sites = sorted(site for site in a_s if site not in test_sites)
    fold_of = _assign_folds(a_s, dev_sites, cfg)

    def partition(site: str) -> tuple[str, int | None]:
        if site in test_sites:
            return "test", None
        fold = fold_of[site]
        return ("val" if fold == 0 else "train"), fold

    selected: list[SelectionRow] = []
    reserve: list[SelectionRow] = []
    short_reserve = 0
    for (site, mag), by_class in orders.items():
        n_pairs = alloc.get(site, {}).get(mag, 0)
        if n_pairs < 1:
            continue
        split, fold = partition(site)
        for cls in tcga_nsclc.CLASSES:
            ordered = by_class[cls]
            for position, h in enumerate(ordered[:n_pairs], start=1):
                selected.append(
                    _selection_row(h, split=split, fold=fold, unit_mag=mag, draw_rank=position, cls=SelectionRow)
                )
            spare = ordered[n_pairs : n_pairs + cfg.reserve_per_stratum]
            short_reserve += cfg.reserve_per_stratum - len(spare)
            for offset, h in enumerate(spare, start=1):
                reserve.append(
                    _selection_row(
                        h,
                        split=split,
                        fold=fold,
                        unit_mag=mag,
                        draw_rank=n_pairs + offset,
                        cls=ReserveRow,
                        reserve_rank=offset,
                    )
                )
    selected.sort(key=lambda row: row.patient_id)
    reserve.sort(key=lambda row: row.patient_id)

    per_site: dict[str, Any] = {}
    for site in sorted(a_s):
        site_rows = [row for row in selected if row.site_id == site]
        counts = _class_counts(site_rows)
        split, fold = partition(site)
        per_site[site] = {
            **counts,
            "pairs": a_s[site],
            "partition": "test" if split == "test" else "dev",
            "fold": fold,
            "units": {mag: n for mag, n in sorted(alloc[site].items()) if n > 0},
        }
    per_partition: dict[str, Any] = {
        name: _class_counts(row for row in selected if row.split == name) for name in ("train", "val", "test")
    }
    per_partition["dev"] = _class_counts(row for row in selected if row.split != "test")
    per_fold: dict[int, Any] = {}
    for fold in range(cfg.n_folds):
        members = [row for row in selected if row.fold == fold]
        per_fold[fold] = {
            **_class_counts(members),
            "patients": len(members),
            "sites": sum(1 for site in dev_sites if fold_of[site] == fold),
        }

    exclusions = _sort_exclusions([*frame.exclusions, *new_exclusions])
    by_stage_code: dict[str, dict[str, int]] = {}
    for exclusion in exclusions:
        codes = by_stage_code.setdefault(exclusion.stage, {})
        codes[exclusion.reason_code] = codes.get(exclusion.reason_code, 0) + 1
    counts: dict[str, Any] = {
        "eligible": {cls: sum(h.row.class_label == cls for h in eligible) for cls in tcga_nsclc.CLASSES},
        "selected": _class_counts(selected),
        "reserve": _class_counts(reserve),
        "pairs": sum(a_s.values()),
        "target_per_class": cfg.target_per_class,
        "test_per_class": cfg.test_per_class,
        "sites": {"selected": len(a_s), "test": len(test_sites), "dev": len(dev_sites)},
        "exclusions_by_stage_code": {
            stage: dict(sorted(by_stage_code[stage].items()))
            for stage in tcga_nsclc.STAGE_ORDER
            if stage in by_stage_code
        },
    }
    warnings: list[str] = []
    if short_reserve:
        warnings.append(f"{short_reserve} (unit, class) reserve slots are empty: fewer spare patients than requested")
    if any(e.reason_code == Reason.X_BALANCE_DROP.value for e in exclusions) and any(
        n != cfg.target_per_class for n in counts["selected"].values()
    ):
        warnings.append("selected totals differ from the target because of X_BALANCE_DROP rows")

    result = SelectionResult(
        config=cfg,
        selected=tuple(selected),
        reserve=tuple(reserve),  # type: ignore[arg-type]
        exclusions=exclusions,
        counts=counts,
        per_site=per_site,
        per_partition=per_partition,
        per_fold=per_fold,
        warnings=warnings,
        magnification_policy=_policy_record(
            requested=cfg.mag_policy,
            applied=applied,
            balance_feasible=balance_feasible,
            fallback_reason=fallback_reason,
            selected=selected,
            frame_mag_by_class=_frame_mag_by_class(frame, index, cfg),
        ),
        frame=frame,
        eligible=tuple(eligible),
    )
    assert_selection_invariants(result)
    return result


def draw_selection(
    frame: Frame,
    headers: Mapping[str, Mapping[str, Any]] | Iterable[Mapping[str, Any]],
    cfg: SelectionConfig,
) -> SelectionResult:
    """The deterministic within-institution balanced draw of D-19..D-26 (header stage included).

    *frame* is the in-memory :func:`build_frame` result; *headers* are the canonical header records (a mapping
    by ``gdc_file_id`` or an iterable of records) and must cover every frame row.  The result carries the
    selected and reserve rows, the exclusions of every stage, the per-site / partition / fold counts and the
    recorded ``magnification_policy``; :func:`assert_selection_invariants` has already passed.
    """
    if cfg.mag_policy in ("balance", "40x_only"):
        return _draw(
            frame,
            headers,
            cfg,
            cfg.mag_policy,
            balance_feasible=True if cfg.mag_policy == "balance" else None,
            fallback_reason=None,
        )
    try:  # auto: balance if feasible, else 40x_only (D-19)
        return _draw(frame, headers, cfg, "balance", balance_feasible=True, fallback_reason=None)
    except SelectionError as exc:
        if exc.code not in _BALANCE_FALLBACK_CODES:
            raise
        return _draw(frame, headers, cfg, "40x_only", balance_feasible=False, fallback_reason=exc.code)


def simulate_policies(
    frame: Frame,
    headers: Mapping[str, Mapping[str, Any]] | Iterable[Mapping[str, Any]],
    cfg: SelectionConfig,
) -> dict[str, dict[str, Any]]:
    """Read-only input for the Q-B checkpoint: the outcome of ``balance`` and of ``40x_only`` on *headers*.

    Each entry is ``{pairs, pairs_20x, per_site_pairs, test_reachable: True}`` or ``{error: code}`` when that
    draw raises a selection error.  ``E_HEADERS_MISSING`` is a precondition and propagates.
    """
    out: dict[str, dict[str, Any]] = {}
    for policy in ("balance", "40x_only"):
        try:
            result = _draw(
                frame,
                headers,
                dataclasses.replace(cfg, mag_policy=policy),
                policy,
                balance_feasible=None,
                fallback_reason=None,
            )
        except SelectionError as exc:
            if exc.code == "E_HEADERS_MISSING":
                raise
            out[policy] = {"error": exc.code}
            continue
        out[policy] = {
            "pairs": result.counts["pairs"],
            "pairs_20x": result.magnification_policy["pairs_20x"],
            "per_site_pairs": {site: info["pairs"] for site, info in result.per_site.items()},
            "test_reachable": True,
        }
    return out


# --------------------------------------------------------------------------- invariants (D-26)
def _fail(message: str) -> NoReturn:
    raise SelectionInvariantError(message=message)


def _unbalanced(rows: Iterable[SelectionRow], key: Any) -> tuple[int, int]:
    """``(groups with LUAD != LUSC, groups)`` of *rows* grouped by ``key(row)``."""
    groups: dict[Any, Counter[str]] = {}
    for row in rows:
        groups.setdefault(key(row), Counter())[row.class_label] += 1
    return sum(1 for n in groups.values() if n["LUAD"] != n["LUSC"]), len(groups)


def _check_identity_and_fields(rows: tuple[SelectionRow, ...]) -> None:
    """md5, file size, safe file identity and the ``slide_id`` derivation of every selected / reserve row."""
    bad_md5 = sum(1 for row in rows if not (isinstance(row.md5sum, str) and _MD5_HEX.fullmatch(row.md5sum)))
    if bad_md5:
        _fail(f"{bad_md5} rows have a malformed md5sum (32 lowercase hex characters required)")
    bad_size = sum(
        1 for row in rows if not (isinstance(row.file_size, int) and not isinstance(row.file_size, bool) and row.file_size > 0)
    )
    if bad_size:
        _fail(f"{bad_size} rows have a file size that is not a positive integer")
    unsafe = 0
    slide_ids: Counter[str] = Counter()
    for row in rows:
        try:
            tcga_nsclc.validate_file_identity(row.gdc_file_id, row.file_name)
        except SelectionError:
            unsafe += 1
            continue
        slide_id = compute_slide_id(tcga_nsclc.slide_ref_for(row.gdc_file_id, row.file_name))
        if SLIDE_ID_PATTERN.fullmatch(slide_id) is None:
            _fail("a slide_id does not match the registry pattern")
        slide_ids[slide_id] += 1
    if unsafe:
        _fail(f"{unsafe} rows fail the file identity check (D-13a)")
    if any(n > 1 for n in slide_ids.values()):
        _fail(f"{sum(n - 1 for n in slide_ids.values() if n > 1)} slide_id values are shared by several rows")


def _check_exclusion_rows(result: SelectionResult) -> None:
    """Every excluded file has exactly one exclusion row and is not drawn; every frame file is eligible xor excluded."""
    ids = [e.gdc_file_id for e in result.exclusions]
    repeated = len(ids) - len(set(ids))
    if repeated:
        _fail(f"{repeated} excluded files have more than one exclusion row")
    excluded = set(ids)
    drawn = {row.gdc_file_id for row in (*result.selected, *result.reserve)}
    if drawn & excluded:
        _fail(f"{len(drawn & excluded)} selected or reserve rows are files that were excluded")
    eligible = {h.row.gdc_file_id for h in result.eligible}
    if eligible & excluded:
        _fail(f"{len(eligible & excluded)} files are both eligible and excluded")
    frame_files = {row.gdc_file_id for row in result.frame.rows}
    lost = frame_files - eligible - excluded
    if lost:
        _fail(f"{len(lost)} frame files are neither eligible nor excluded (no exclusion row)")
    if drawn - eligible:
        _fail(f"{len(drawn - eligible)} selected or reserve rows are outside the eligible pool")
    missing = {e.gdc_file_id for e in result.frame.exclusions} - excluded
    if missing:
        _fail(f"{len(missing)} frame exclusion rows are missing from the result")


def _check_partitions(result: SelectionResult) -> None:
    """The split / fold columns agree, and no site is in the test and the dev partition or in two folds."""
    n_folds = result.config.n_folds
    rows = (*result.selected, *result.reserve)
    inconsistent = 0
    for row in rows:
        if row.split == "test":
            inconsistent += row.fold is not None
        elif isinstance(row.fold, int) and not isinstance(row.fold, bool) and 0 <= row.fold < n_folds:
            inconsistent += row.split != ("val" if row.fold == 0 else "train")
        else:
            inconsistent += 1
    if inconsistent:
        _fail(f"{inconsistent} rows have a split that does not match their fold (test: no fold; val = fold 0)")
    in_test = {row.site_id for row in rows if row.split == "test"}
    in_dev = {row.site_id for row in rows if row.split != "test"}
    if in_test & in_dev:
        _fail(f"{len(in_test & in_dev)} sites appear in both the test and the dev partition")
    folds_of: dict[str, set[Any]] = {}
    for row in rows:
        if row.split != "test":
            folds_of.setdefault(row.site_id, set()).add(row.fold)
    spanning = [site for site, folds in folds_of.items() if len(folds) > 1]
    if spanning:
        _fail(f"{len(spanning)} sites span more than one fold")


def _check_replacement_bookkeeping(result: SelectionResult) -> None:
    """Used reserve rows and ``reserve_replacement`` selection rows describe each other one to one (D-47)."""
    used = {row.patient_id: row for row in result.reserve if getattr(row, "status", "unused") == "used"}
    replaced = {row.patient_id: row for row in result.selected if row.origin != "draw"}
    bad_origin = sum(1 for row in replaced.values() if row.origin != "reserve_replacement" or not row.replaces_patient_id)
    if bad_origin:
        _fail(f"{bad_origin} selected rows have an origin other than draw or reserve_replacement")
    if set(used) != set(replaced):
        _fail(f"{len(set(used) ^ set(replaced))} replacement rows lack their used reserve row or selected row")
    mismatched = sum(1 for key, row in used.items() if row.used_for_patient_id != replaced[key].replaces_patient_id)
    if mismatched:
        _fail(f"{mismatched} used reserve rows name another failed patient than their selected row")
    stray = sum(1 for row in result.reserve if getattr(row, "status", "unused") not in ("unused", "used", "failed"))
    if stray:
        _fail(f"{stray} reserve rows have a status other than unused, used or failed")


def assert_selection_invariants(result: SelectionResult) -> None:
    """Raise :class:`SelectionInvariantError` (``E_INVARIANT``) when *result* breaks a D-26 rule.

    Checked: one row and one slide per patient; selection and reserve disjoint; md5, file size, safe file
    identity and ``slide_id`` derivation of every row; one exclusion row per excluded file; split/fold columns;
    no site in test and dev or in two folds; LUAD == LUSC per partition, fold and site (and per (site,
    magnification) unit under ``balance``); totals equal to the target unless ``X_BALANCE_DROP`` rows exist or a failed
    patient could not be replaced (D-47); used reserve rows mirror the ``reserve_replacement`` selection rows.
    Messages name the violated rule and counts only, never patient or file identifiers.
    """
    cfg = result.config
    selected = result.selected
    applied = result.magnification_policy.get("applied")

    for name, rows in (("selected", selected), ("reserve", result.reserve)):
        patients = [row.patient_id for row in rows]
        if len(set(patients)) != len(patients):
            _fail(f"{name} has {len(patients) - len(set(patients))} repeated patient rows (one row per patient)")
        files = [row.gdc_file_id for row in rows]
        if len(set(files)) != len(files):
            _fail(f"{name} has {len(files) - len(set(files))} repeated slides (one slide per patient)")
    # A reserve row with status "used" is the bookkeeping of a replacement and is also a selected row (D-47);
    # every other reserve row must be disjoint from the selection.
    open_reserve = tuple(row for row in result.reserve if getattr(row, "status", "unused") != "used")
    overlap = {row.patient_id for row in selected} & {row.patient_id for row in open_reserve}
    overlap_files = {row.gdc_file_id for row in selected} & {row.gdc_file_id for row in open_reserve}
    if overlap or overlap_files:
        _fail(f"selection and reserve overlap in {max(len(overlap), len(overlap_files))} patients")
    _check_replacement_bookkeeping(result)

    _check_identity_and_fields((*selected, *open_reserve))
    _check_exclusion_rows(result)
    _check_partitions(result)

    checks = (
        ("partitions", lambda row: row.split),
        ("folds", lambda row: row.fold),
        ("sites", lambda row: row.site_id),
    )
    for kind, key in checks:
        bad, total = _unbalanced(selected, key)
        if bad:
            _fail(f"LUAD != LUSC in {bad} of {total} {kind}")
    if applied == "balance":
        bad, total = _unbalanced(selected, lambda row: (row.site_id, row.unit_mag))
        if bad:
            _fail(f"LUAD != LUSC in {bad} of {total} (site, magnification) units under balance")

    unreplaced = any(not getattr(r, "replacement_patient_id", "x") for r in result.replacements)
    if not unreplaced and not any(e.reason_code == Reason.X_BALANCE_DROP.value for e in result.exclusions):
        totals = _class_counts(selected)
        if any(n != cfg.target_per_class for n in totals.values()):
            _fail(
                f"selected totals {totals['LUAD']} + {totals['LUSC']} differ from the target "
                f"{cfg.target_per_class} per class"
            )


__all__ = [
    "EXCLUSION_COLUMNS",
    "FRAME_COLUMNS",
    "RESERVE_COLUMNS",
    "SELECTION_COLUMNS",
    "Exclusion",
    "Frame",
    "FrameRow",
    "FrozenMetadata",
    "HeaderedRow",
    "ReserveRow",
    "SelectionResult",
    "SelectionRow",
    "apply_header_stage",
    "assert_selection_invariants",
    "build_frame",
    "draw_selection",
    "hash_rank",
    "resolve_slide_submitter",
    "simulate_policies",
]
