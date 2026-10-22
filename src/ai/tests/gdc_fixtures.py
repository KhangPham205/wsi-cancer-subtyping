"""Deterministic SYNTHETIC GDC metadata for the Phase 6 test suites.

Everything here is SYNTHETIC: uuid5 file/case/slide ids, ``TCGA-Z*`` barcodes (no real
TCGA identifier is ever contained, fetched or derived) and a status payload that marks
itself synthetic (D-08). The fixtures verify software behaviour (selection rules, header
probe, downloader, QC); they say nothing about the real cohort and must never be reported
as it.

Imported by ``src/ai/tests`` directly and by ``experiments/tests`` through the
``sys.path`` insertion in ``experiments/tests/conftest.py`` (one copy, no duplicate).
Pure stdlib, no ``pytest`` import, no ``wsi_ai`` import: the generator must stay
importable before any library module exists and in any interpreter.

Payload shapes mirror the live GDC responses (DATASET sections 1.1/1.2, RESEARCH
Pattern 1): a *files* hit nests ``cases[0].samples[*].portions[*].slides[*]`` and lists
every DX slide of the sample, a *cases* hit carries ``tissue_source_site`` and
``diagnoses``, an *annotations* hit carries ``category`` and ``classification``.

Semantics of the spec dataclasses
---------------------------------
``SiteSpec.luad`` / ``lusc`` count the patients scanned at 40x; ``luad_20x`` /
``lusc_20x`` are *additional* patients scanned at 20x (MPP 0.5005). The eligible pairs of
a site are therefore ``min(luad + luad_20x, lusc + lusc_20x)``. ``CohortSpec(sites=())``
is always an empty cohort (traps are only added next to at least one site).
"""

from __future__ import annotations

import dataclasses
import hashlib
import re
import uuid
from dataclasses import dataclass, field
from typing import Any

SYNTHETIC_RELEASE = "Data Release 0.0 - SYNTHETIC"
DBGAP_ACCESSION = "phs000000"
CLASSES = ("LUAD", "LUSC")
PROJECT_OF_CLASS = {"LUAD": "TCGA-LUAD", "LUSC": "TCGA-LUSC"}

_NAMESPACE = uuid.UUID("b3c9a1e2-7f40-5d86-9a15-0c2e4f6a8b10")

# Synthetic tissue-source-site codes: always "Z" + one alphanumeric, so every barcode
# starts "TCGA-Z". Presets allocate from the front, trap institutions from the back.
_TSS_POOL = tuple("Z" + c for c in "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ")

# D-17 header record keys, in order (the canonical order of qc/headers_v1.jsonl rows).
HEADER_KEYS = (
    "gdc_file_id",
    "status",
    "error_code",
    "width",
    "height",
    "tile_width",
    "tile_height",
    "tiff_compression_tag",
    "compression",
    "quality",
    "app_mag",
    "mpp",
    "mag_class",
    "appmag_mpp_mismatch",
    "mirax_converted",
    "scanscope_id",
    "scan_date",
    "scan_year",
)

# Allowlisted primary diagnoses cycled over clean patients (ICD-O-3 morphology codes).
_CLEAN_DIAGNOSES = {
    "LUAD": (
        ("Adenocarcinoma, NOS", "8140/3"),
        ("Adenocarcinoma with mixed subtypes", "8255/3"),
        ("Acinar cell carcinoma", "8550/3"),
        ("Papillary adenocarcinoma, NOS", "8260/3"),
    ),
    "LUSC": (
        ("Squamous cell carcinoma, NOS", "8070/3"),
        ("Squamous cell carcinoma, keratinizing, NOS", "8071/3"),
        ("Squamous cell carcinoma, large cell, nonkeratinizing, NOS", "8072/3"),
        ("Basaloid squamous cell carcinoma", "8083/3"),
    ),
}
_DISEASE_TYPE = {
    "LUAD": "Adenomas and Adenocarcinomas",
    "LUSC": "Squamous Cell Neoplasms",
}


# ----------------------------------------------------------------------------- specs
@dataclass(frozen=True)
class SiteSpec:
    """One synthetic institution. See the module docstring for the 20x semantics."""

    name: str
    tss_luad: str
    tss_lusc: str
    luad: int
    lusc: int
    luad_20x: int = 0
    lusc_20x: int = 0


@dataclass(frozen=True)
class CohortSpec:
    sites: tuple[SiteSpec, ...]
    include_traps: bool = True
    include_unknown_annotation: bool = False


def _small_preset() -> CohortSpec:
    sizes = (
        ("Synthetic Alpha Medical Center", 4, 4, 1, 1),
        ("Synthetic Beta Hospital", 3, 3, 0, 0),
        ("Synthetic Gamma Institute", 3, 2, 0, 0),
        ("Synthetic Delta Clinic", 2, 3, 0, 0),
        ("Synthetic Epsilon University", 2, 2, 0, 0),
        ("Synthetic Zeta Center", 1, 1, 0, 0),
    )
    sites = [
        SiteSpec(name, _TSS_POOL[2 * i], _TSS_POOL[2 * i + 1], luad, lusc, luad20, lusc20)
        for i, (name, luad, lusc, luad20, lusc20) in enumerate(sizes)
    ]
    # One single-class institution: its patients end at X_SITE_SINGLE_CLASS.
    sites.append(SiteSpec("Synthetic Eta Cancer Center", _TSS_POOL[12], _TSS_POOL[13], 2, 0))
    return CohortSpec(tuple(sites), include_traps=True)


def _dr46_like_preset() -> CohortSpec:
    """28 dual-class sites shaped like the RESEARCH simulation, without traps.

    Eligible pairs per site: one site with 6, twenty with 4, four with 2, three with 1,
    so the default 75-pair draw gives one 4+4 site, 20 sites at 3+3, 4 at 2+2 and 3 at 1+1.
    Four of the 4-pair sites carry 20x patients (three LUSC-only, one balanced 20x pair);
    their pair count is unchanged and their 40x pairs stay >= the default cap of 3.
    """
    pairs = [6] + [4] * 20 + [2] * 4 + [1] * 3
    sites = []
    for index, n_pairs in enumerate(pairs):
        number = index + 1
        luad = lusc = n_pairs
        luad_20x = lusc_20x = 0
        if number in (3, 8, 13):  # LUSC-only 20x patient: totals stay 4 / 4
            lusc, lusc_20x = n_pairs - 1, 1
        elif number == 18:  # a balanced 20x pair: 3 + 1 per class
            luad, luad_20x, lusc, lusc_20x = n_pairs - 1, 1, n_pairs - 1, 1
        code = _TSS_POOL[index]
        sites.append(
            SiteSpec(f"Synthetic Site {number:02d}", code, code, luad, lusc, luad_20x, lusc_20x)
        )
    return CohortSpec(tuple(sites), include_traps=False)


PRESET_SMALL = _small_preset()
PRESET_DR46_LIKE = _dr46_like_preset()


# ----------------------------------------------------------------------------- payload
def synthetic_status() -> dict[str, Any]:
    """The ``/status`` payload; ``synthetic`` and the release string are the D-08 marker."""
    return {
        "synthetic": True,
        "data_release": SYNTHETIC_RELEASE,
        "data_release_version": {"major": 0, "minor": 0, "release_date": "2000-01-01"},
        "tag": "0.0.0-synthetic",
        "status": "OK",
    }


@dataclass(frozen=True)
class SyntheticGdc:
    """A complete synthetic GDC: payloads, served bytes, header records and expectations."""

    status: dict[str, Any]
    projects: list[dict[str, Any]]
    files: list[dict[str, Any]]
    cases: list[dict[str, Any]]
    annotations: list[dict[str, Any]]
    manifest_rows: list[dict[str, Any]]
    manifest_tsv: bytes
    file_bytes: dict[str, bytes]
    headers: dict[str, dict[str, Any]]
    traps: dict[str, str]
    expected: dict[str, Any]

    def with_file_bytes(self, mapping: dict[str, bytes]) -> SyntheticGdc:
        """Swap the served bytes of some files; md5sum / file_size follow in files and manifest."""
        unknown = sorted(set(mapping) - set(self.file_bytes))
        if unknown:
            raise KeyError(f"unknown file ids: {len(unknown)}")
        new_bytes = {**self.file_bytes, **mapping}
        files = []
        for hit in self.files:
            if hit["file_id"] in mapping:
                data = mapping[hit["file_id"]]
                hit = {**hit, "md5sum": _md5(data), "file_size": len(data)}
            files.append(hit)
        rows = []
        for row in self.manifest_rows:
            if row["id"] in mapping:
                data = mapping[row["id"]]
                row = {**row, "md5": _md5(data), "size": len(data)}
            rows.append(row)
        return dataclasses.replace(
            self,
            files=files,
            file_bytes=new_bytes,
            manifest_rows=rows,
            manifest_tsv=manifest_tsv_bytes(rows),
        )


def manifest_tsv_bytes(rows: list[dict[str, Any]]) -> bytes:
    """The ``/manifest`` body: header + rows as given, ``\\n`` separated, NO trailing newline."""
    lines = ["id\tfilename\tmd5\tsize\tstate"]
    lines += [
        f"{row['id']}\t{row['filename']}\t{row['md5']}\t{row['size']}\t{row['state']}"
        for row in rows
    ]
    return "\n".join(lines).encode("utf-8")


def manifest_order(ids: list[str]) -> list[str]:
    """A deterministic order that is deliberately NOT sorted by id (GDC's body is unsorted)."""
    ordered = sorted(ids, key=lambda i: hashlib.sha256(("manifest|" + i).encode()).hexdigest())
    if len(ordered) > 1 and ordered == sorted(ids):
        ordered.reverse()
    return ordered


def _md5(data: bytes) -> str:
    return hashlib.md5(data, usedforsecurity=False).hexdigest()


def _uuid(*parts: str) -> str:
    return str(uuid.uuid5(_NAMESPACE, "|".join(parts)))


def _file_payload(file_id: str) -> bytes:
    """Small deterministic bytes (256-480) whose md5/size are the manifest values."""
    digest = hashlib.sha256(("bytes|" + file_id).encode()).digest()
    blocks = 8 + digest[0] % 8
    return b"".join(hashlib.sha256(digest + bytes([i])).digest() for i in range(blocks))


def _mag_class(mpp: float | None) -> str:
    if mpp is None:
        return "unknown"
    if 0.20 <= mpp <= 0.30:
        return "40x"
    if 0.45 <= mpp <= 0.55:
        return "20x"
    return "other"


def header_record(file_id: str, kind: str = "40x") -> dict[str, Any]:
    """A D-17 header record. kind: 40x | 20x | mirax | no_mpp | mpp_range | error."""
    record: dict[str, Any] = dict.fromkeys(HEADER_KEYS)
    record["gdc_file_id"] = file_id
    if kind == "error":
        record["status"] = "error"
        record["error_code"] = "E_RANGE_UNSUPPORTED"
        return record
    record["status"] = "ok"
    settings: dict[str, Any] = {
        "width": 41831,
        "height": 27912,
        "tile_width": 240,
        "tile_height": 240,
        "tiff_compression_tag": 7,
        "compression": "JPEG",
        "quality": 70,
        "app_mag": 40,
        "mpp": 0.2520,
        "mirax_converted": False,
        "scanscope_id": "SSZ001",
        "scan_date": "2013-12-11",
        "scan_year": 2013,
    }
    if kind == "20x":
        settings.update(app_mag=20, mpp=0.5005)
    elif kind == "mirax":
        settings.update(
            width=68608,
            height=35072,
            tile_width=256,
            tile_height=256,
            tiff_compression_tag=33005,
            compression="J2K",
            app_mag=20,
            mpp=0.2325,
            mirax_converted=True,
            scanscope_id=None,
            scan_date=None,
            scan_year=None,
        )
    elif kind == "no_mpp":
        settings.update(mpp=None)
    elif kind == "mpp_range":
        settings.update(mpp=0.35)
    elif kind != "40x":
        raise ValueError(f"unknown header kind: {kind}")
    record.update(settings)
    record["mag_class"] = _mag_class(record["mpp"])
    record["appmag_mpp_mismatch"] = (record["app_mag"] == 40) != (record["mag_class"] == "40x")
    return record


def header_outcome(record: dict[str, Any]) -> str:
    """The header-stage outcome a record must produce: ``ok`` or its X_QC_* code (D-10)."""
    if record["status"] != "ok":
        return "X_QC_HEADER"
    if record["mpp"] is None:
        return "X_QC_NO_MPP"
    if record["mag_class"] not in ("40x", "20x"):
        return "X_QC_MPP_RANGE"
    return "ok"


# ----------------------------------------------------------------------------- builder
@dataclass(frozen=True)
class _FileSpec:
    """One DX file of a patient. ``outcome`` is the file's own outcome if the patient is clean.

    ``listed`` is the ``(portion, dx)`` slides the sample lists (GDC lists every DX slide of the
    sample on each file); ``None`` lists only the file's own slide. ``file_name`` may contain
    ``{id}`` (the upper-case file id) and ``{slide}`` (the file's slide submitter id), and is
    otherwise used verbatim.
    """

    dx: str = "DX1"
    portion: str = "00"
    listed: tuple[tuple[str, str], ...] | None = None
    file_id: str | None = None
    file_name: str | None = None
    outcome: str = "eligible"
    trap: str | None = None


_DEFAULT_FILES = (_FileSpec(),)


@dataclass
class _Builder:
    files: list[dict[str, Any]] = field(default_factory=list)
    cases: list[dict[str, Any]] = field(default_factory=list)
    annotations: list[dict[str, Any]] = field(default_factory=list)
    file_bytes: dict[str, bytes] = field(default_factory=dict)
    headers: dict[str, dict[str, Any]] = field(default_factory=dict)
    by_file: dict[str, str] = field(default_factory=dict)
    patient_of_file: dict[str, str] = field(default_factory=dict)
    site_of_file: dict[str, str] = field(default_factory=dict)
    class_of_file: dict[str, str] = field(default_factory=dict)
    traps: dict[str, str] = field(default_factory=dict)
    trap_patient: dict[str, str] = field(default_factory=dict)
    trap_institution: dict[str, list[str]] = field(default_factory=dict)
    annotation_categories: dict[str, str] = field(default_factory=dict)
    canonical_institution: dict[str, str] = field(default_factory=dict)
    unknown_categories: list[str] = field(default_factory=list)
    _patients: int = 0
    _files_by_site: dict[str, int] = field(default_factory=dict)

    def add_patient(
        self,
        *,
        site: str,
        tss: str,
        cls: str,
        institution: str | None = None,
        header_kind: str = "40x",
        missing_tss_name: bool = False,
        sample_type: str = "Primary Tumor",
        sample_code: str = "01",
        preservation: str = "FFPE",
        morphology: tuple[str, str] | None = None,
        extra_diagnoses: tuple[tuple[str, str], ...] = (),
        primary_rows: int = 1,
        files: tuple[_FileSpec, ...] = _DEFAULT_FILES,
        annotations: tuple[tuple[str, str], ...] = (),
        outcome: str = "eligible",
        trap: str | None = None,
    ) -> tuple[str, list[str]]:
        """Add one patient (a case and its DX files); returns (case submitter id, [file ids]).

        ``outcome`` is the patient-level outcome: when it is not ``eligible`` it is the outcome of
        every file of the patient (patient-level rules come before ``X_EXTRA_SLIDE`` in D-10).
        ``trap`` registers the first file under that trap name.
        """
        institution = site if institution is None else institution
        if not missing_tss_name:
            self.canonical_institution.setdefault(institution, site)
        self._patients += 1
        n = self._patients
        barcode = f"TCGA-{tss}-{n:04d}"
        case_id = _uuid("case", site, str(n))
        sample = f"{barcode}-{sample_code}Z"
        project = {"project_id": PROJECT_OF_CLASS[cls]}

        choices = _CLEAN_DIAGNOSES[cls]
        morph_name, morph_code = morphology or choices[n % len(choices)]
        primary = [(morph_name, morph_code)]
        primary += [choices[(n + k) % len(choices)] for k in range(1, primary_rows)]
        diagnoses = [
            {
                "primary_diagnosis": name,
                "morphology": code,
                "diagnosis_is_primary_disease": True,
                "classification_of_tumor": "primary",
                "tissue_or_organ_of_origin": "Upper lobe, lung",
                "prior_malignancy": "no",
                "synchronous_malignancy": "No",
            }
            for name, code in primary
        ]
        diagnoses += [
            {
                "primary_diagnosis": name,
                "morphology": code,
                "diagnosis_is_primary_disease": False,
                "classification_of_tumor": "recurrence",
                "tissue_or_organ_of_origin": "Upper lobe, lung",
                "prior_malignancy": "no",
                "synchronous_malignancy": "No",
            }
            for name, code in extra_diagnoses
        ]
        file_diagnoses = [
            {
                "primary_diagnosis": row["primary_diagnosis"],
                "morphology": row["morphology"],
                "tissue_or_organ_of_origin": row["tissue_or_organ_of_origin"],
            }
            for row in diagnoses
        ]
        tss_record: dict[str, Any] = {
            "code": tss,
            "name": None if missing_tss_name else institution,
        }
        self.cases.append(
            {
                "case_id": case_id,
                "submitter_id": barcode,
                "project": project,
                "primary_site": "Bronchus and lung",
                "disease_type": _DISEASE_TYPE[cls],
                "tissue_source_site": tss_record,
                "diagnoses": diagnoses,
            }
        )
        for category, classification in annotations:
            self.annotations.append(
                {
                    "case_submitter_id": barcode,
                    "entity_submitter_id": barcode,
                    "entity_type": "Case",
                    "category": category,
                    "classification": classification,
                    "status": "Approved",
                    "state": "released",
                }
            )

        file_ids: list[str] = []
        for spec_index, spec in enumerate(files):
            listed = spec.listed or ((spec.portion, spec.dx),)
            portions: dict[str, list[dict[str, str]]] = {}
            for portion, dx in listed:
                portions.setdefault(portion, []).append(
                    {
                        "submitter_id": f"{sample}-{portion}-{dx}",
                        "slide_id": _uuid("slide", site, str(n), portion, dx),
                    }
                )
            own_slide = f"{sample}-{spec.portion}-{spec.dx}"
            count = self._files_by_site.get(site, 0)
            self._files_by_site[site] = count + 1
            file_id = spec.file_id or _uuid("file", site, str(count))
            template = spec.file_name or "{slide}.{id}.svs"
            file_name = template.replace("{slide}", own_slide).replace("{id}", file_id.upper())
            payload = _file_payload(file_id)
            self.files.append(
                {
                    "file_id": file_id,
                    "file_name": file_name,
                    "md5sum": _md5(payload),
                    "file_size": len(payload),
                    "state": "released",
                    "access": "open",
                    "data_format": "SVS",
                    "experimental_strategy": "Diagnostic Slide",
                    "data_type": "Slide Image",
                    "cases": [
                        {
                            "case_id": case_id,
                            "submitter_id": barcode,
                            "project": project,
                            "samples": [
                                {
                                    "sample_type": sample_type,
                                    "submitter_id": sample,
                                    "tissue_type": "Tumor",
                                    "preservation_method": preservation,
                                    "portions": [
                                        {"slides": slides} for slides in portions.values()
                                    ],
                                }
                            ],
                            "diagnoses": file_diagnoses,
                        }
                    ],
                }
            )
            self.file_bytes[file_id] = payload
            self.headers[file_id] = header_record(file_id, header_kind)
            self.by_file[file_id] = outcome if outcome != "eligible" else spec.outcome
            self.patient_of_file[file_id] = barcode
            self.site_of_file[file_id] = site
            self.class_of_file[file_id] = cls
            name = (trap or spec.trap) if spec_index == 0 else spec.trap
            if name is not None:
                self.traps[name] = file_id
                self.trap_patient[name] = barcode
            file_ids.append(file_id)
        return barcode, file_ids


def _project_records() -> list[dict[str, Any]]:
    return [
        {
            "project_id": PROJECT_OF_CLASS[cls],
            "program": {"dbgap_accession_number": DBGAP_ACCESSION},
        }
        for cls in CLASSES
    ]


def make_cohort(spec: CohortSpec = PRESET_SMALL) -> SyntheticGdc:
    """Build the synthetic GDC for ``spec`` (deterministic: equal specs give equal payloads).

    With ``include_traps`` (and at least one site) every real-data trap is added next to the spec's
    sites; ``SyntheticGdc.traps`` names the file of each trap and ``expected["by_trap"]`` its
    outcome. ``CohortSpec(sites=())`` is always an empty cohort.
    """
    builder = _Builder()
    for site in spec.sites:
        for cls, n_40x, n_20x, tss in (
            ("LUAD", site.luad, site.luad_20x, site.tss_luad),
            ("LUSC", site.lusc, site.lusc_20x, site.tss_lusc),
        ):
            for _ in range(n_40x):
                builder.add_patient(site=site.name, tss=tss, cls=cls)
            for _ in range(n_20x):
                builder.add_patient(site=site.name, tss=tss, cls=cls, header_kind="20x")
    if spec.include_traps and spec.sites:
        _add_traps(builder, spec)
    return _finalize(builder)


# ----------------------------------------------------------------------------- traps
_TRAP_SITE = "Synthetic Trap Site"
_SINGLE_CLASS_SITE = "Synthetic Single Class Site"
# More than 48 characters: the D-15 site slug is truncated.
_LONG_INSTITUTION = (
    "Synthetic Institute of Extraordinarily Long Institutional Names for Slug Truncation"
)
_UNKNOWN_CATEGORY = "Synthetic novel category"
_CONSENT_CATEGORY = "Subject withdrew consent"
_HISTORY_UNACCEPTABLE = (
    "History of unacceptable prior treatment related to a prior/other malignancy"
)
_HISTORY_ACCEPTABLE = "History of acceptable prior treatment related to a prior/other malignancy"

# The annotation categories verified on the live DR46 metadata (RESEARCH "Verified real
# annotation categories"): (category, classification, D-11 verdict). The two long "History of
# ... prior treatment" strings differ only by "un": a substring match would turn an exclusion
# into a keep.
_VERIFIED_ANNOTATIONS = (
    ("Item is noncanonical", "Notification", "keep"),
    ("Prior malignancy", "Notification", "keep"),
    ("Synchronous malignancy", "Notification", "exclude"),
    (_HISTORY_UNACCEPTABLE, "Notification", "exclude"),
    (_HISTORY_ACCEPTABLE, "Notification", "keep"),
    ("Neoadjuvant therapy", "Notification", "exclude"),
    ("Genotype mismatch", "Redaction", "exclude"),
    ("BCR Notification", "Notification", "keep"),
    ("Qualification metrics changed", "Notification", "keep"),
    ("Sample compromised", "Notification", "exclude"),
    ("General", "Observation", "keep"),
    ("Item may not meet study protocol", "Observation", "exclude"),
    ("Case submitted is found to be a recurrence after submission", "Notification", "exclude"),
    ("Molecular analysis outside specification", "Notification", "keep"),
    ("Tumor tissue origin incorrect", "Redaction", "exclude"),
    ("Item does not meet study protocol", "Notification", "exclude"),
    ("Duplicate case", "Redaction", "exclude"),
)
_NAMED_ANNOTATION_TRAPS = {
    "Neoadjuvant therapy": "annot_neoadjuvant",
    _HISTORY_UNACCEPTABLE: "annot_unacceptable",
    _HISTORY_ACCEPTABLE: "annot_acceptable",
    "Prior malignancy": "annot_keep",
    "Genotype mismatch": "annot_redaction",
}


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def _add_traps(builder: _Builder, spec: CohortSpec) -> None:
    """Add one patient (or file) per trap, in dedicated trap sites (TSS codes from the back)."""
    used = {code for site in spec.sites for code in (site.tss_luad, site.tss_lusc)}
    free = [code for code in reversed(_TSS_POOL) if code not in used]

    def codes() -> tuple[str, str]:
        if len(free) < 2:
            raise ValueError("the spec's sites leave no synthetic TSS codes for the trap sites")
        return free.pop(0), free.pop(0)

    # ---- the main trap site: dual-class through clean patients, so every trap below is judged
    # on its own rule and not on the site filter.
    luad_tss, lusc_tss = codes()
    tss_of = {"LUAD": luad_tss, "LUSC": lusc_tss}

    def patient(cls: str, **kwargs: Any) -> tuple[str, list[str]]:
        return builder.add_patient(site=_TRAP_SITE, tss=tss_of[cls], cls=cls, **kwargs)

    for cls in CLASSES:
        for _ in range(2):
            patient(cls)

    # label and TSS: a LUAD case whose barcode TSS code is a LUSC site's code stays LUAD (D-09)
    builder.add_patient(site=_TRAP_SITE, tss=lusc_tss, cls="LUAD", trap="swapped_tss")

    # one sample lists three DX slides (DX1, DX2, DX10); each file is its own record (C1)
    three = (("00", "DX1"), ("00", "DX2"), ("00", "DX10"))
    patient(
        "LUAD",
        files=(
            _FileSpec(dx="DX1", listed=three),
            _FileSpec(dx="DX10", listed=three, outcome="X_EXTRA_SLIDE", trap="dx10_file"),
        ),
        trap="multi_slide_sample",
    )
    # DX1 is kept, DX2 is extra
    two = (("00", "DX1"), ("00", "DX2"))
    patient(
        "LUSC",
        files=(
            _FileSpec(dx="DX1", listed=two),
            _FileSpec(dx="DX2", listed=two, outcome="X_EXTRA_SLIDE", trap="two_dx_files_extra"),
        ),
        trap="two_dx_files",
    )
    # A DX-index tie across two portions: the lexicographically smaller file_name wins, and its
    # file id is deliberately the LARGER one so that "smallest id" cannot pass by accident.
    low, high = sorted(_uuid("file", _TRAP_SITE, f"tie-{k}") for k in "ab")
    tie = (("00", "DX1"), ("01", "DX1"))
    patient(
        "LUAD",
        files=(
            _FileSpec(dx="DX1", portion="00", listed=tie, file_id=high),
            _FileSpec(
                dx="DX1",
                portion="01",
                listed=tie,
                file_id=low,
                outcome="X_EXTRA_SLIDE",
                trap="dx_tie_extra",
            ),
        ),
        trap="dx_tie",
    )

    # diagnoses: non-primary rows are ignored; the primary morphology decides
    patient(
        "LUAD",
        extra_diagnoses=(("Squamous cell carcinoma, NOS", "8070/3"),),
        trap="non_primary_diagnosis",
    )
    for name, cls, morphology, outcome in (
        ("morph_outside", "LUAD", ("Squamous cell carcinoma, NOS", "8070/3"), "X_MORPH"),
        ("mixed_morph", "LUAD", ("Adenosquamous carcinoma", "8560/3"), "X_MORPH"),
        ("mixed_8045", "LUSC", ("Combined small cell carcinoma", "8045/3"), "X_MORPH"),
        ("not_reported", "LUAD", ("Not Reported", "Not Reported"), "X_MORPH"),
        ("mimic", "LUAD", ("Signet ring cell carcinoma", "8490/3"), "X_METASTASIS_MIMIC"),
        ("mimic_8310", "LUAD", ("Clear cell adenocarcinoma, NOS", "8310/3"), "X_METASTASIS_MIMIC"),
    ):
        patient(cls, morphology=morphology, outcome=outcome, trap=name)

    # sample, preservation and slide type
    patient(
        "LUAD",
        sample_type="Recurrent Tumor",
        sample_code="02",
        outcome="X_SAMPLE_TYPE",
        trap="recurrent",
    )
    patient("LUSC", preservation="OCT", outcome="X_NOT_DX", trap="not_dx")
    patient("LUSC", files=(_FileSpec(dx="TS1"),), outcome="X_NOT_DX", trap="not_dx_slide_name")

    # incomplete metadata
    patient(
        "LUAD",
        files=(_FileSpec(file_name="WRONG-PREFIX.{id}.svs"),),
        outcome="X_META_INCOMPLETE",
        trap="filename_inconsistent",
    )
    patient("LUSC", primary_rows=2, outcome="X_META_INCOMPLETE", trap="two_primary")
    patient("LUAD", missing_tss_name=True, outcome="X_META_INCOMPLETE", trap="missing_tss_name")

    # the six unsafe identities of D-13a: remote identifiers that must never become a path
    for index, (name, file_name) in enumerate(
        (
            ("unsafe_dotdot_name", "../x.svs"),
            ("unsafe_slash_name", "a/b.svs"),
            ("unsafe_backslash_name", "a\\b.svs"),
            ("unsafe_double_dot_name", "x..svs"),
            ("unsafe_leading_dot_name", ".x.svs"),
        )
    ):
        patient(
            CLASSES[index % 2],
            files=(_FileSpec(file_name=file_name),),
            outcome="X_UNSAFE_NAME",
            trap=name,
        )
    patient(
        "LUAD",
        files=(_FileSpec(file_id="../../etc", file_name="{slide}.UNSAFE-ID.svs"),),
        outcome="X_UNSAFE_NAME",
        trap="unsafe_file_id",
    )

    # annotations: the verified DR46 spellings, one patient per category
    for index, (category, classification, verdict) in enumerate(_VERIFIED_ANNOTATIONS):
        patient(
            CLASSES[index % 2],
            annotations=((category, classification),),
            outcome="X_ANNOT" if verdict == "exclude" else "eligible",
            trap=_NAMED_ANNOTATION_TRAPS.get(category) or f"annot_{_slug(category)}",
        )
        builder.annotation_categories[category] = verdict
    # a Redaction classification excludes whatever the category says (D-11)
    patient(
        "LUSC",
        annotations=(("Qualification metrics changed", "Redaction"),),
        outcome="X_ANNOT",
        trap="annot_redaction_keep_category",
    )
    # one excluding annotation among keeping ones excludes the patient
    patient(
        "LUAD",
        annotations=(("Prior malignancy", "Notification"), ("Neoadjuvant therapy", "Notification")),
        outcome="X_ANNOT",
        trap="annot_mixed",
    )
    # consent withdrawal is excluded by rule, never by a spelling reconciliation (D-11)
    patient(
        "LUSC",
        annotations=((_CONSENT_CATEGORY, "Notification"),),
        outcome="X_ANNOT",
        trap="annot_consent",
    )
    builder.annotation_categories[_CONSENT_CATEGORY] = "exclude_by_rule"
    if spec.include_unknown_annotation:
        # fail closed: the whole build raises E_UNKNOWN_ANNOTATION_CATEGORY listing the string
        patient(
            "LUAD",
            annotations=((_UNKNOWN_CATEGORY, "Notification"),),
            outcome="E_UNKNOWN_ANNOTATION_CATEGORY",
            trap="annot_unknown",
        )
        builder.unknown_categories.append(_UNKNOWN_CATEGORY)

    # header-stage outcomes (D-17): all are eligible at the metadata stage
    patient("LUAD", header_kind="mirax", trap="mirax")  # J2K, AppMag 20 at mpp 0.2325: ok, mismatch
    patient("LUSC", header_kind="no_mpp", trap="no_mpp")
    patient("LUAD", header_kind="mpp_range", trap="mpp_range")
    patient("LUSC", header_kind="error", trap="header_error")
    patient("LUAD", header_kind="20x", trap="header_20x")

    # ---- a single-class institution: its patients end at X_SITE_SINGLE_CLASS
    a, b = codes()
    builder.add_patient(site=_SINGLE_CLASS_SITE, tss=a, cls="LUSC", trap="single_class_site")
    builder.add_patient(site=_SINGLE_CLASS_SITE, tss=b, cls="LUSC")

    # ---- institution spellings (D-14): alias pairs merge, the Mayo pair stays distinct
    def institution_pair(group: str, luad_name: str, lusc_name: str, trap: str) -> None:
        luad_code, lusc_code = codes()
        builder.add_patient(site=group, tss=luad_code, cls="LUAD", institution=luad_name, trap=trap)
        builder.add_patient(
            site=group,
            tss=lusc_code,
            cls="LUSC",
            institution=lusc_name,
            trap=f"{trap}_partner",
        )
        builder.trap_institution[trap] = [luad_name, lusc_name]

    institution_pair(
        "Fox Chase Cancer Center", "Fox Chase", "Fox Chase Cancer Center", "alias_fox_chase"
    )
    institution_pair(
        "Ontario Institute for Cancer Research",
        "Ontario Institute for Cancer Research (OICR)",
        "OICR",
        "alias_oicr",
    )
    institution_pair("St. Joseph's", "St Joseph's", "St. Joseph's", "alias_st_josephs")
    for trap, name in (
        ("mayo_rochester", "Mayo Clinic - Rochester"),
        ("mayo_washington", "Washington University - Mayo Clinic"),
        ("long_institution", _LONG_INSTITUTION),
    ):
        institution_pair(name, name, name, trap)


def _finalize(builder: _Builder) -> SyntheticGdc:
    by_file = dict(builder.by_file)

    # Eligible patients per canonical site after the metadata stage (single-class sites keep
    # their patients here; the frame stage then excludes them).
    eligible_by_site: dict[str, dict[str, int]] = {}
    seen: set[str] = set()
    for file_id, outcome in by_file.items():
        if outcome != "eligible" or builder.patient_of_file[file_id] in seen:
            continue
        seen.add(builder.patient_of_file[file_id])
        counts = eligible_by_site.setdefault(builder.site_of_file[file_id], {"LUAD": 0, "LUSC": 0})
        counts[builder.class_of_file[file_id]] += 1
    for file_id, outcome in list(by_file.items()):
        if outcome != "eligible":
            continue
        counts = eligible_by_site[builder.site_of_file[file_id]]
        if counts["LUAD"] == 0 or counts["LUSC"] == 0:
            by_file[file_id] = "X_SITE_SINGLE_CLASS"

    header_outcomes = {
        file_id: header_outcome(builder.headers[file_id])
        for file_id, outcome in by_file.items()
        if outcome == "eligible"
    }

    manifest_rows = [
        {
            "id": hit["file_id"],
            "filename": hit["file_name"],
            "md5": hit["md5sum"],
            "size": hit["file_size"],
            "state": "validated",
        }
        for hit in builder.files
    ]
    order = {
        file_id: i for i, file_id in enumerate(manifest_order([r["id"] for r in manifest_rows]))
    }
    manifest_rows.sort(key=lambda row: order[row["id"]])

    expected = {
        # file id -> D-10 reason code after the metadata stage, "eligible" if it survives; a file
        # of an unknown annotation category maps to E_UNKNOWN_ANNOTATION_CATEGORY (a run error)
        "by_file": by_file,
        # trap name -> the outcome of its file (the same codes)
        "by_trap": {name: by_file[file_id] for name, file_id in builder.traps.items()},
        "eligible_by_site": eligible_by_site,
        # eligible file id -> "ok" or the header-stage code (X_QC_HEADER / X_QC_NO_MPP / X_QC_MPP_RANGE)
        "header_outcome": header_outcomes,
        "unknown_categories": list(builder.unknown_categories),
        # trap name -> case submitter id (the patient the trap belongs to)
        "trap_patient": dict(builder.trap_patient),
        # trap name -> the raw institution spellings of an institution trap
        "trap_institution": {k: list(v) for k, v in builder.trap_institution.items()},
        # raw institution name -> the group that must merge into one site (equal group = one site)
        "canonical_institution": dict(builder.canonical_institution),
        # verified annotation category -> "keep" | "exclude" | "exclude_by_rule"
        "annotation_categories": dict(builder.annotation_categories),
        "class_of_file": dict(builder.class_of_file),
        "patient_of_file": dict(builder.patient_of_file),
        "site_of_file": dict(builder.site_of_file),
    }
    return SyntheticGdc(
        status=synthetic_status(),
        projects=_project_records(),
        files=builder.files,
        cases=builder.cases,
        annotations=builder.annotations,
        manifest_rows=manifest_rows,
        manifest_tsv=manifest_tsv_bytes(manifest_rows),
        file_bytes=builder.file_bytes,
        headers=builder.headers,
        traps=dict(builder.traps),
        expected=expected,
    )
