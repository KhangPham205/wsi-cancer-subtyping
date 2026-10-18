"""The ``sources/1.0`` registry: models, strict load, lock merge and the D-12 rules (KB-01).

stdlib, pydantic and PyYAML (through :mod:`wsi_ai.knowledge._yaml`) only; API-safe.

``knowledge/sources.yaml`` is the hand-curated registry (D-10) and
``knowledge/sources.lock.yaml`` the machine-written pins (D-11).
:func:`validate_registry` returns every D-12 finding as a sorted list of
:class:`~wsi_ai.knowledge.errors.RegistryIssue`; :func:`load_registry` raises
:class:`~wsi_ai.knowledge.errors.RegistryError` when that list is not empty, so every
consumer that holds a :class:`Registry` can trust that an ``active`` entry is approved,
licensed, reviewed and pinned.  Issue details are JSON pointers or file labels, never a
value from the file.

D-10 completions recorded here:

* ``SourceEntry.repo_file``: the first-party file path relative to the knowledge dir
  (``^firstparty/[a-z0-9_.-]+\\.md$``).  ``sources pin --from-repo`` copies that file and
  guard G4 uses it to prove every ``firstparty/*.md`` is referenced.
* ``identifiers`` is the :class:`Identifiers` model; ``api.terms`` items are
  :class:`ApiTerm`.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from types import MappingProxyType
from typing import Annotated, Any, Literal, get_args

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    StrictBool,
    StrictInt,
    StrictStr,
    ValidationError,
)

from wsi_ai.knowledge._yaml import load_strict
from wsi_ai.knowledge.errors import RegistryError, RegistryIssue

REGISTRY_SCHEMA = "sources/1.0"
LOCK_SCHEMA = "sources-lock/1.0"
REGISTRY_FILE = "sources.yaml"
LOCK_FILE = "sources.lock.yaml"
CHANGELOG_FILE = "CHANGELOG.md"

SOURCE_ID_PATTERN = r"^[a-z0-9_]{3,64}$"
SOURCE_VERSION_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$"
CORPUS_VERSION_PATTERN = r"^\d{4}\.\d{2}\.\d+$"
JURISDICTION_PATTERN = r"^(?:[A-Z]{2}|INTL)$"
REPO_FILE_PATTERN = r"^firstparty/[a-z0-9_.-]+\.md$"
_HTTPS_URL_PATTERN = r"^https://[^\s/]+(?:/\S*)?$"
_DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SOURCE_ID_RE = re.compile(SOURCE_ID_PATTERN)

Status = Literal[
    "proposed", "approved", "pending_acquisition", "active", "revoked", "excluded"
]
Format = Literal["html", "jats_xml", "json_api", "pdf", "docx", "markdown"]
Acquisition = Literal["http", "efetch", "api", "manual", "repo"]
Language = Literal["en", "vi"]
Audience = Literal["patient", "health_professional", "mixed"]
LicenceId = Literal[
    "LicenseRef-NCI-free-of-copyright",
    "LicenseRef-CDC-public-domain",
    "CC-BY-4.0",
    "CC-BY-NC-4.0",
    "CC-BY-NC-ND-4.0",
    "OGL-UK-3.0",
    "LicenseRef-VN-IPL-Art15",
    "LicenseRef-proprietary",
    "MIT",
    "LicenseRef-synthetic-test-fixture",
]
EvidenceType = Literal[
    "guideline_recommendation",
    "evidence_summary",
    "review",
    "primary_study",
    "reference_text",
    "terminology",
    "patient_education",
    "project_statement",
]
HtmlProfile = Literal["cancer_gov", "cdc_gov", "nhs_uk", "ncbi_bookshelf", "generic"]

STATUSES: tuple[str, ...] = get_args(Status)
FORMATS: tuple[str, ...] = get_args(Format)
ACQUISITIONS: tuple[str, ...] = get_args(Acquisition)
LANGUAGES: tuple[str, ...] = get_args(Language)
AUDIENCES: tuple[str, ...] = get_args(Audience)
LICENCE_IDS: tuple[str, ...] = get_args(LicenceId)
EVIDENCE_TYPES: tuple[str, ...] = get_args(EvidenceType)
EXCLUDE_REASONS: tuple[str, ...] = (
    "dosage",
    "treatment_regimen",
    "prognosis",
    "third_party_copyright",
    "off_label",
    "off_topic",
    "jurisdiction",
    "boilerplate",
    "figure",
)
#: D-28's topic list; 11-18 pins it equal to ``payload.TOPICS`` (payload owns TOPICS).
SECTION_TOPICS: tuple[str, ...] = (
    "overview",
    "histopathology",
    "ihc",
    "molecular_testing",
    "pdl1",
    "staging_workup",
    "referral_mdt",
    "care_pathway",
    "treatment_general",
    "patient_support",
    "symptoms",
    "terminology",
    "ai_output",
)
DEFAULT_EXCLUDED_BLOCK_TYPES: tuple[str, ...] = (
    "figure",
    "image",
    "caption",
    "reference_list",
    "navigation",
)

PROPRIETARY_LICENCE = "LicenseRef-proprietary"
#: Content fields every non-excluded entry needs (V3); ``url`` is V8's.
_CONTENT_FIELDS: tuple[str, ...] = (
    "title",
    "publisher",
    "format",
    "acquisition",
    "language",
    "audience",
    "jurisdiction",
    "publication_year",
    "source_version",
    "evidence_type",
    "guideline_context",
    "attribution",
    "default_applicable_labels",
    "sections",
    "refetch",
)


def _check_date(value: str) -> str:
    if _DATE_PATTERN.fullmatch(value) is None:
        raise ValueError("expected YYYY-MM-DD")
    date.fromisoformat(value)
    return value


IsoDate = Annotated[StrictStr, AfterValidator(_check_date)]
Text300 = Annotated[StrictStr, Field(min_length=1, max_length=300)]
Name = Annotated[StrictStr, Field(min_length=1, max_length=120)]
Line = Annotated[StrictStr, Field(min_length=1, max_length=300)]
HttpsUrl = Annotated[StrictStr, Field(pattern=_HTTPS_URL_PATTERN, max_length=300)]
Label = Annotated[StrictStr, Field(min_length=1, max_length=40)]
Permission = StrictBool | Literal["notice_required"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SourceFlags(_Model):
    synthetic: StrictBool = False


class Identifiers(_Model):
    pmcid: Name | None = None
    pmid: Name | None = None
    doi: Name | None = None
    nbk: Name | None = None
    decision_no: Line | None = None


class Permissions(_Model):
    store: Permission
    index: Permission
    display_excerpt: Permission
    display_translation: Permission
    ground_llm: Permission
    quote_in_repo: Permission
    commercial: Permission


class Licence(_Model):
    id: LicenceId
    url: HttpsUrl | None = None
    verified_at: IsoDate | None = None
    verified_quote: Text300 | None = None
    permissions: Permissions | None = None


class Attribution(_Model):
    citation: Text300 | None = None
    credit_line: Line | None = None
    translation_notice: Line | None = None
    adapted_attribution: Line | None = None
    no_endorsement: Line | None = None
    as_at_required: StrictBool = False


class SectionRule(_Model):
    path: tuple[Line, ...] | None = None
    match_prefix: Line | None = None
    match: Line | None = None
    self_only: StrictBool = False
    topic: StrictStr
    applicable_labels: tuple[Label, ...] | None = None


class ExcludedSectionRule(_Model):
    path: tuple[Line, ...] | None = None
    match_prefix: Line | None = None
    match: Line | None = None
    self_only: StrictBool = False
    reason: StrictStr


class HtmlOptions(_Model):
    profile: HtmlProfile
    main_selector: Line | None = None
    drop_selectors: tuple[Line, ...] = ()


class HeadingRule(_Model):
    level: Annotated[StrictInt, Field(ge=1, le=4)]
    pattern: Line | None = None
    exact: tuple[Line, ...] | None = None


class ApiTerm(_Model):
    term: Line
    term_id: (
        Annotated[StrictStr, Field(min_length=1, max_length=40)] | StrictInt | None
    ) = None
    topic: StrictStr
    applicable_labels: tuple[Label, ...] | None = None


class ApiOptions(_Model):
    base_url: HttpsUrl
    dictionary: Literal["Cancer.gov"]
    audience: Name
    language: Name
    terms: tuple[ApiTerm, ...] = ()


class SecondApproval(_Model):
    approved_by: Name
    approved_at: IsoDate
    basis: Line
    record: Line


class Review(_Model):
    proposed_by: Name | None = None
    approved_by: Name | None = None
    approved_at: IsoDate | None = None
    record: Line | None = None
    second_approval: SecondApproval | None = None


class Refetch(_Model):
    cadence_days: Annotated[StrictInt, Field(gt=0, le=3650)]
    on_change: Literal["re-review"]


class Exclusion(_Model):
    reason: Text300
    evidence_url: HttpsUrl
    evidence_quote: Text300 | None = None
    checked_at: IsoDate


class NonCommercialUse(_Model):
    confirmed_by: Name
    confirmed_at: IsoDate
    record: Line


class Pin(_Model):
    """One current lock pin (D-11); format rules on its values are V12's."""

    source_version: StrictStr
    method: Acquisition
    url: StrictStr | None = None
    final_url: StrictStr | None = None
    acquired_from_url: StrictStr | None = None
    raw_file: StrictStr
    sha256: StrictStr
    bytes: Annotated[StrictInt, Field(ge=0)]
    retrieved_at: StrictStr
    http_last_modified: StrictStr | None = None
    etag: StrictStr | None = None
    content_type: StrictStr | None = None
    acquired_by: Name | None = None
    pinned_by: Name
    pinned_at: StrictStr
    original_sha256: StrictStr | None = None


class LockFile(_Model):
    schema_version: Literal["sources-lock/1.0"] = LOCK_SCHEMA
    pins: dict[StrictStr, Pin] = Field(default_factory=dict)


class ReviewRecord(_Model):
    """The front matter of ``reviews/<source_id>.md`` (D-15); the body is not parsed."""

    source_id: StrictStr
    licence_id: LicenceId
    licence_verified_at: IsoDate | None = None
    ai_tdm_clause: Line
    images_excluded: StrictBool
    third_party_tables: tuple[Line, ...] = ()
    dosage_scan_count: Annotated[StrictInt, Field(ge=0)] | None = None
    intents: tuple[Name, ...] = ()
    second_approval_required: StrictBool
    drafted_by: Name


class _SourceCore(_Model):
    """Fields shared by :class:`SourceEntry` and :class:`SnapshotEntry`."""

    source_id: StrictStr
    status: Status
    title: Line | None = None
    publisher: Line | None = None
    url: HttpsUrl | None = None
    alt_urls: tuple[HttpsUrl, ...] = ()
    identifiers: Identifiers | None = None
    first_party: StrictBool = False
    flags: SourceFlags = Field(default_factory=SourceFlags)
    format: Format | None = None
    acquisition: Acquisition | None = None
    language: Language | None = None
    audience: Audience | None = None
    jurisdiction: Annotated[StrictStr, Field(pattern=JURISDICTION_PATTERN)] | None = (
        None
    )
    publication_year: Annotated[StrictInt, Field(ge=1900, le=2100)] | None = None
    source_version: (
        Annotated[StrictStr, Field(pattern=SOURCE_VERSION_PATTERN)] | None
    ) = None
    evidence_type: EvidenceType | None = None
    evidence_level: Line | None = None
    guideline_context: (
        Annotated[StrictStr, Field(min_length=1, max_length=80)] | None
    ) = None
    classification_edition: Name | None = None
    licence: Licence
    display_allowed: StrictBool | None = None
    display_policy_reason: Text300 | None = None
    attribution: Attribution | None = None
    default_applicable_labels: tuple[Label, ...] | None = None
    repo_file: Annotated[StrictStr, Field(pattern=REPO_FILE_PATTERN)] | None = None
    exclusion: Exclusion | None = None


class SourceEntry(_SourceCore):
    """One ``sources/1.0`` entry (D-10); :attr:`pin` is merged from the lock by the loader."""

    sections: tuple[SectionRule, ...] | None = None
    excluded_sections: tuple[ExcludedSectionRule, ...] = ()
    excluded_block_types: tuple[Label, ...] = DEFAULT_EXCLUDED_BLOCK_TYPES
    unknown_heading_policy: Literal["fail"] = "fail"
    html: HtmlOptions | None = None
    heading_rules: tuple[HeadingRule, ...] | None = None
    api: ApiOptions | None = None
    review: Review | None = None
    refetch: Refetch | None = None
    notes: Text300 | None = None

    _pin: Pin | None = PrivateAttr(default=None)

    @property
    def pin(self) -> Pin | None:
        """The current lock pin, or ``None`` (set only by :func:`load_registry`)."""
        return self._pin


class SnapshotEntry(_SourceCore):
    """``sources.json`` row (D-36): the entry minus section rules, format options, review,
    refetch and notes, plus the pinned ``source_sha256``, ``retrieved_at`` and ``fetch``."""

    source_sha256: StrictStr
    retrieved_at: StrictStr
    fetch: Pin


class RegistryFile(_Model):
    schema_version: Literal["sources/1.0"]
    corpus_id: Annotated[StrictStr, Field(pattern=SOURCE_ID_PATTERN)]
    corpus_version: Annotated[StrictStr, Field(pattern=CORPUS_VERSION_PATTERN)]
    labels: Annotated[tuple[Label, ...], Field(min_length=1)]
    non_commercial_use: NonCommercialUse | None = None
    sources: tuple[SourceEntry, ...]


@dataclass(frozen=True)
class Registry:
    """A validated registry with the lock pins merged into its entries."""

    knowledge_dir: Path
    file: RegistryFile
    lock: LockFile
    entries: tuple[SourceEntry, ...]
    _by_id: Mapping[str, SourceEntry] = field(
        repr=False, compare=False, default_factory=dict
    )

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "_by_id", MappingProxyType({e.source_id: e for e in self.entries})
        )

    @property
    def labels(self) -> tuple[str, ...]:
        return self.file.labels

    def get(self, source_id: str) -> SourceEntry | None:
        return self._by_id.get(source_id)

    def active(self) -> tuple[SourceEntry, ...]:
        return tuple(e for e in self.entries if e.status == "active")

    def pin(self, source_id: str) -> Pin | None:
        return self.lock.pins.get(source_id)


# --------------------------------------------------------------------------- helpers


def _pointer(loc: Iterable[Any]) -> str:
    return "/" + "/".join(str(part) for part in loc)


def _issue(code: str, source_id: str | None, detail: str) -> RegistryIssue:
    return RegistryIssue(code, source_id, detail)


def _sort(issues: Iterable[RegistryIssue]) -> list[RegistryIssue]:
    return sorted(set(issues), key=lambda i: (i.code, i.source_id or "", i.detail))


def _raw_source_id(data: Any, index: Any) -> str | None:
    try:
        value = data["sources"][index]["source_id"]
    except (KeyError, IndexError, TypeError):
        return None
    return value if isinstance(value, str) else None


def _strip_fetch(node: Any, loc: tuple[Any, ...], found: list[tuple[Any, ...]]) -> Any:
    """Copy of *node* without any ``fetch`` key; *found* collects their locations (V15)."""
    if isinstance(node, Mapping):
        out = {}
        for key, value in node.items():
            if key == "fetch":
                found.append((*loc, key))
                continue
            out[key] = _strip_fetch(value, (*loc, key), found)
        return out
    if isinstance(node, list):
        return [_strip_fetch(value, (*loc, i), found) for i, value in enumerate(node)]
    return node


def _read_yaml(path: Path, origin: str) -> tuple[Any, list[RegistryIssue]]:
    try:
        return load_strict(path.read_bytes(), origin=origin), []
    except RegistryError as exc:
        return None, list(exc.issues)


def _load_lock(knowledge_dir: Path) -> tuple[LockFile | None, list[RegistryIssue]]:
    path = knowledge_dir / LOCK_FILE
    if not path.is_file():
        return LockFile(), []
    data, issues = _read_yaml(path, LOCK_FILE)
    if issues:
        return None, issues
    try:
        return LockFile.model_validate(data if data is not None else {}), []
    except ValidationError as exc:
        found = []
        for err in exc.errors():
            loc = err["loc"]
            sid = (
                loc[1]
                if len(loc) > 1 and loc[0] == "pins" and isinstance(loc[1], str)
                else None
            )
            found.append(_issue("lock_invalid", sid, f"{LOCK_FILE}:{_pointer(loc)}"))
        return None, found


# --------------------------------------------------------------------------- rules


def _check_ids(
    entries: tuple[SourceEntry, ...],
) -> tuple[list[RegistryIssue], set[int]]:
    """V1; returns the issues and the indexes of entries whose id is unusable."""
    issues: list[RegistryIssue] = []
    bad: set[int] = set()
    seen: dict[str, int] = {}
    for i, entry in enumerate(entries):
        sid = entry.source_id
        detail = f"/sources/{i}/source_id"
        if _SOURCE_ID_RE.fullmatch(sid) is None:
            folded = sid.casefold()
            code = (
                "legacy_fixture_spelling"
                if folded.startswith(("evalfixture", "fixture"))
                else "invalid_source_id"
            )
            issues.append(_issue(code, None, detail))
            bad.add(i)
            continue
        if sid.startswith("fixture"):
            issues.append(_issue("legacy_fixture_spelling", sid, detail))
            bad.add(i)
            continue
        if sid in seen:
            issues.append(_issue("duplicate_source_id", sid, detail))
            bad.add(i)
            continue
        seen[sid] = i
    return issues, bad


def _check_content(i: int, entry: SourceEntry) -> list[RegistryIssue]:
    """V3: exclusion for excluded entries, content fields and licence for the rest."""
    sid = entry.source_id
    base = f"/sources/{i}"
    if entry.status == "excluded":
        if entry.exclusion is None:
            return [_issue("exclusion_missing", sid, f"{base}/exclusion")]
        return []
    if entry.licence.id == PROPRIETARY_LICENCE:
        return [_issue("proprietary_not_excluded", sid, f"{base}/licence/id")]
    issues = [
        _issue("field_missing", sid, f"{base}/{name}")
        for name in _CONTENT_FIELDS
        if getattr(entry, name) is None
    ]
    if entry.licence.url is None:
        issues.append(_issue("field_missing", sid, f"{base}/licence/url"))
    if entry.licence.permissions is None:
        issues.append(_issue("field_missing", sid, f"{base}/licence/permissions"))
    if entry.attribution is not None and entry.attribution.citation is None:
        issues.append(_issue("field_missing", sid, f"{base}/attribution/citation"))
    if entry.acquisition == "efetch" and (
        entry.identifiers is None or not entry.identifiers.pmcid
    ):
        issues.append(_issue("field_missing", sid, f"{base}/identifiers/pmcid"))
    return issues


# --------------------------------------------------------------------------- public API


def _parse(
    knowledge_dir: Path,
) -> tuple[RegistryFile | None, LockFile | None, list[RegistryIssue]]:
    path = knowledge_dir / REGISTRY_FILE
    if not path.is_file():
        return None, None, [_issue("registry_file_missing", None, REGISTRY_FILE)]
    data, issues = _read_yaml(path, REGISTRY_FILE)
    if issues:
        return None, None, issues
    found: list[tuple[Any, ...]] = []
    data = _strip_fetch(data, (), found)
    issues = [
        _issue(
            "fetch_block_in_registry",
            _raw_source_id(data, loc[1])
            if len(loc) > 2 and loc[0] == "sources"
            else None,
            _pointer(loc),
        )
        for loc in found
    ]
    if isinstance(data, Mapping) and data.get("sources") == []:
        return None, None, [*issues, _issue("empty_registry", None, "/sources")]
    try:
        registry_file = RegistryFile.model_validate(data)
    except ValidationError as exc:
        for err in exc.errors():
            loc = err["loc"]
            sid = (
                _raw_source_id(data, loc[1])
                if len(loc) > 1 and loc[0] == "sources"
                else None
            )
            issues.append(_issue("schema_invalid", sid, _pointer(loc)))
        return None, None, issues
    lock, lock_issues = _load_lock(knowledge_dir)
    return registry_file, lock, [*issues, *lock_issues]


def _validate(
    knowledge_dir: Path, allow_fixtures: bool
) -> tuple[RegistryFile | None, LockFile | None, list[RegistryIssue]]:
    registry_file, lock, issues = _parse(knowledge_dir)
    if registry_file is None:
        return None, None, _sort(issues)
    entries = registry_file.sources
    id_issues, bad = _check_ids(entries)
    issues.extend(id_issues)
    for i, entry in enumerate(entries):
        if i in bad:
            continue
        issues.extend(_check_content(i, entry))
    return registry_file, lock, _sort(issues)


def validate_registry(
    knowledge_dir: Path | str, *, allow_fixtures: bool = False
) -> list[RegistryIssue]:
    """Every D-12 finding for the tree at *knowledge_dir*, sorted; ``[]`` when valid."""
    return _validate(Path(knowledge_dir), allow_fixtures)[2]


def load_registry(
    knowledge_dir: Path | str, *, allow_fixtures: bool = False
) -> Registry:
    """Validate and load the registry; raises :class:`RegistryError` on any issue."""
    root = Path(knowledge_dir)
    registry_file, lock, issues = _validate(root, allow_fixtures)
    if issues or registry_file is None or lock is None:
        raise RegistryError(issues)
    entries = []
    for entry in registry_file.sources:
        merged = entry.model_copy()
        merged._pin = lock.pins.get(entry.source_id)
        entries.append(merged)
    return Registry(
        knowledge_dir=root, file=registry_file, lock=lock, entries=tuple(entries)
    )
