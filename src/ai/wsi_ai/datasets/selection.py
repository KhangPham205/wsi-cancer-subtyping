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


def _evaluate_file(hit: Mapping[str, Any], case_index: Mapping[str, dict[str, Any]]) -> _Evaluated:
    """Parse one files hit and record every rule it fails (the rules of later tasks extend this)."""
    raw_id, raw_name = hit.get("file_id"), hit.get("file_name")
    ev = _Evaluated(file_id=_text(raw_id), file_name=_text(raw_name))
    file_cases = _items(hit.get("cases"))
    file_case = file_cases[0] if len(file_cases) == 1 and isinstance(file_cases[0], dict) else {}
    case_id = file_case.get("case_id")
    case = case_index.get(case_id) if isinstance(case_id, str) else None

    if not tcga_nsclc.is_safe_file_identity(raw_id, raw_name):
        # The strings are untrusted: nothing else is read from this row (D-13a).
        ev.codes.append(Reason.X_UNSAFE_NAME)
        return ev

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
    ev.case_id = _text(case_id)
    project_id = _dict(case.get("project")).get("project_id")
    if project_id in tcga_nsclc.PROJECT_TO_CLASS:
        ev.project_id = project_id
        ev.class_label = tcga_nsclc.PROJECT_TO_CLASS[project_id]
    else:
        incomplete = True
    patient_id = case.get("submitter_id")
    if not isinstance(patient_id, str) or _PATIENT_ID.fullmatch(patient_id) is None:
        incomplete = True
    else:
        ev.patient_id = patient_id
        if slide is not None and slide[:12] != patient_id:
            incomplete = True
    if file_case.get("submitter_id") not in (None, case.get("submitter_id")):
        incomplete = True

    tss = _dict(case.get("tissue_source_site"))
    if _institution_name_usable(tss.get("name")):
        ev.tss_name = tss["name"]
    else:
        incomplete = True
    ev.tss_code = _text(tss.get("code"))

    primary = [d for d in _items(case.get("diagnoses")) if isinstance(d, dict) and d.get("diagnosis_is_primary_disease") is True]
    if len(primary) == 1:
        ev.primary_diagnosis = _text(primary[0].get("primary_diagnosis"))
        ev.morphology = _text(primary[0].get("morphology"))
    else:
        incomplete = True

    sample_submitter = sample.get("submitter_id")
    if isinstance(sample_submitter, str) and ev.patient_id and sample_submitter.startswith(ev.patient_id + "-"):
        ev.sample_submitter_id = sample_submitter
    else:
        incomplete = True

    md5, size = hit.get("md5sum"), hit.get("file_size")
    if isinstance(md5, str) and _MD5_HEX.fullmatch(md5) and isinstance(size, int) and not isinstance(size, bool) and size >= 0:
        ev.md5sum, ev.file_size = md5, size
    else:
        incomplete = True

    if incomplete:
        ev.codes.append(Reason.X_META_INCOMPLETE)
    return ev


# --------------------------------------------------------------------------- the frame
def build_frame(meta: FrozenMetadata, cfg: SelectionConfig) -> Frame:
    """Apply the D-09..D-15 rules to *meta* and return the frame (rows sorted by ``patient_id``).

    Tracer scope: files that fail nothing become rows; later tasks add the remaining exclusion rules,
    the annotation policy, the one-slide rule and the institution filter.
    """
    case_index = _index_cases(meta.cases)
    evaluated = [_evaluate_file(hit, case_index) for hit in meta.files]

    names = sorted({ev.tss_name for ev in evaluated if ev.tss_name})
    institutions = resolve_institutions(names)

    rows = []
    for ev in evaluated:
        if ev.codes:
            continue
        institution = institutions[ev.tss_name]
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
            )
        )
    rows.sort(key=lambda r: (r.patient_id, r.dx_index, r.file_name))
    return Frame(rows=tuple(rows))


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
