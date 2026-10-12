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
    by_trap: dict[str, str] = field(default_factory=dict)
    trap_patient: dict[str, str] = field(default_factory=dict)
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
    ) -> tuple[str, list[str]]:
        """Add one clean patient with one DX1 file; returns (case submitter id, [file ids])."""
        institution = site if institution is None else institution
        self.canonical_institution.setdefault(institution, site)
        self._patients += 1
        n = self._patients
        barcode = f"TCGA-{tss}-{n:04d}"
        case_id = _uuid("case", site, str(n))
        sample = f"{barcode}-01Z"
        portion = f"{sample}-00"
        slide = f"{portion}-DX1"
        slide_uuid = _uuid("slide", site, str(n), "1")

        count = self._files_by_site.get(site, 0)
        self._files_by_site[site] = count + 1
        file_id = _uuid("file", site, str(count))
        file_name = f"{slide}.{file_id.upper()}.svs"
        payload = _file_payload(file_id)

        morph_name, morphology = _CLEAN_DIAGNOSES[cls][n % len(_CLEAN_DIAGNOSES[cls])]
        project = {"project_id": PROJECT_OF_CLASS[cls]}
        sample_record = {
            "sample_type": "Primary Tumor",
            "submitter_id": sample,
            "tissue_type": "Tumor",
            "preservation_method": "FFPE",
            "portions": [{"slides": [{"submitter_id": slide, "slide_id": slide_uuid}]}],
        }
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
                        "samples": [sample_record],
                        "diagnoses": [
                            {
                                "primary_diagnosis": morph_name,
                                "morphology": morphology,
                                "tissue_or_organ_of_origin": "Upper lobe, lung",
                            }
                        ],
                    }
                ],
            }
        )
        self.cases.append(
            {
                "case_id": case_id,
                "submitter_id": barcode,
                "project": project,
                "primary_site": "Bronchus and lung",
                "disease_type": _DISEASE_TYPE[cls],
                "tissue_source_site": {"code": tss, "name": institution},
                "diagnoses": [
                    {
                        "primary_diagnosis": morph_name,
                        "morphology": morphology,
                        "diagnosis_is_primary_disease": True,
                        "classification_of_tumor": "primary",
                        "tissue_or_organ_of_origin": "Upper lobe, lung",
                        "prior_malignancy": "no",
                        "synchronous_malignancy": "No",
                    }
                ],
            }
        )
        self.file_bytes[file_id] = payload
        self.headers[file_id] = header_record(file_id, header_kind)
        self.by_file[file_id] = "eligible"
        self.patient_of_file[file_id] = barcode
        self.site_of_file[file_id] = site
        self.class_of_file[file_id] = cls
        return barcode, [file_id]


def _project_records() -> list[dict[str, Any]]:
    return [
        {
            "project_id": PROJECT_OF_CLASS[cls],
            "program": {"dbgap_accession_number": DBGAP_ACCESSION},
        }
        for cls in CLASSES
    ]


def make_cohort(spec: CohortSpec = PRESET_SMALL) -> SyntheticGdc:
    """Build the synthetic GDC for ``spec`` (deterministic: equal specs give equal payloads)."""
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
    return _finalize(builder)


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
        "by_file": by_file,
        "by_trap": dict(builder.by_trap),
        "eligible_by_site": eligible_by_site,
        "header_outcome": header_outcomes,
        "unknown_categories": list(builder.unknown_categories),
        "trap_patient": dict(builder.trap_patient),
        "canonical_institution": dict(builder.canonical_institution),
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
