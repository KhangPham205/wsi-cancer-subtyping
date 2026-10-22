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

D-12 completions (the rule text leaves these open):

* V3: an ``efetch`` source needs ``identifiers.pmcid`` (V12 checks the pin id against it).
* V9: an invalid ``heading_rules`` item (not exactly one of ``pattern`` | ``exact``, or a
  pattern that does not compile) is ``format_options_missing``;
  ``default_applicable_labels`` outside the file labels is ``section_rule_invalid``.
* V10: ``review.record`` must be ``reviews/<source_id>.md`` (an optional ``knowledge/``
  prefix is accepted); anything else is ``review_record_mismatch``.
* V11 also covers ``non_commercial_use.confirmed_by``.
* V12: a pin's ``method`` equals the entry's ``acquisition``, ``raw_file`` is a bare
  basename and ``pinned_at`` is UTC like ``retrieved_at``; a lock that fails its schema is
  ``lock_invalid``; a missing lock file means no pins.  Pins are cross-checked only when
  every entry id passes V1, since a broken id cannot be matched to its pin.
"""

from __future__ import annotations

import os
import re
import string
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from types import MappingProxyType
from typing import Annotated, Any, Literal, get_args
from urllib.parse import parse_qs, urlsplit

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

Status = Literal["proposed", "approved", "pending_acquisition", "active", "revoked", "excluded"]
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
FIRST_PARTY_LICENCE = "MIT"
FIXTURE_LICENCE = "LicenseRef-synthetic-test-fixture"
FIRST_PARTY_PREFIX = "firstparty_"
FIRST_PARTY_PUBLISHER = "This project"

#: R-32 / D-13: the fixture id prefixes and the one environment switch.
FIXTURE_SOURCE_PREFIXES = ("synthetic_", "evalfixture_")
SYNTHETIC_CORPUS_ENV = "WSI_ALLOW_SYNTHETIC_CORPUS"

#: V4: host-suffix denylist, plus host + path-prefix pairs.
DENYLISTED_HOSTS: tuple[str, ...] = (
    "nccn.org",
    "esmo.org",
    "annalsofoncology.org",
    "iarc.who.int",
    "tumourclassification.iarc.who.int",
    "cancer.org",
    "cancerresearchuk.org",
)
DENYLISTED_PATH_PREFIXES: tuple[tuple[str, str], ...] = (("medlineplus.gov", "/ency/"),)

#: V11: casefolded approver names that are never a human approval.
AI_APPROVER_DENYLIST = frozenset(
    {"claude", "claude-assisted", "ai", "assistant", "executor", "gpt", "llm"}
)

_T: bool = True
_F: bool = False
_NOTICE: Literal["notice_required"] = "notice_required"


def _row(
    **overrides: bool | Literal["notice_required"],
) -> dict[str, bool | Literal["notice_required"]]:
    row: dict[str, bool | Literal["notice_required"]] = {
        "store": _T,
        "index": _T,
        "display_excerpt": _T,
        "display_translation": _T,
        "ground_llm": _T,
        "quote_in_repo": _T,
        "commercial": _T,
    }
    row.update(overrides)
    return row


#: V5: the most each licence class permits (CORPUS §2; D-12 V5).
LICENCE_CLASS_MAX: dict[str, dict[str, bool | Literal["notice_required"]]] = {
    "LicenseRef-NCI-free-of-copyright": _row(display_translation=_NOTICE),
    "LicenseRef-CDC-public-domain": _row(display_translation=_F),
    "CC-BY-4.0": _row(),
    "CC-BY-NC-4.0": _row(commercial=_F),
    "CC-BY-NC-ND-4.0": _row(display_translation=_F, commercial=_F),
    "OGL-UK-3.0": _row(),
    "LicenseRef-VN-IPL-Art15": _row(commercial=_F),
    "LicenseRef-proprietary": {key: _F for key in _row()},
    "MIT": _row(),
    "LicenseRef-synthetic-test-fixture": _row(),
}

#: V5: attribution parts each licence class requires (``as_at_required`` must be true).
LICENCE_ATTRIBUTION_REQUIRED: dict[str, tuple[str, ...]] = {
    licence_id: () for licence_id in get_args(LicenceId)
} | {
    "LicenseRef-NCI-free-of-copyright": ("credit_line", "translation_notice"),
    "LicenseRef-CDC-public-domain": ("no_endorsement",),
    "OGL-UK-3.0": ("as_at_required", "adapted_attribution"),
}
#: CC BY classes: ``adapted_attribution`` is required when ``display_translation`` is truthy.
CC_BY_LICENCES: tuple[str, ...] = ("CC-BY-4.0", "CC-BY-NC-4.0", "CC-BY-NC-ND-4.0")

#: V10: licences that need the supervisor's second approval (besides manual acquisition).
SECOND_APPROVAL_LICENCES: tuple[str, ...] = (
    "CC-BY-NC-ND-4.0",
    "OGL-UK-3.0",
    "LicenseRef-VN-IPL-Art15",
)

#: V12 host rules.
EFETCH_HOST = "eutils.ncbi.nlm.nih.gov"
API_HOST = "webapis.cancer.gov"
VN_AGGREGATOR_HOSTS: tuple[str, ...] = ("luatvietnam.vn", "thuvienphapluat.vn", "hieuluat.vn")
_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")
_UTC_TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|\+00:00)$")
_FRONT_MATTER = re.compile(r"\A---[ \t]*\r?\n(.*?)^---[ \t]*\r?$", re.DOTALL | re.MULTILINE)

_PERMISSION_RANK: dict[bool | str, int] = {False: 0, "notice_required": 1, True: 2}
CITATION_PLACEHOLDERS: tuple[str, ...] = (
    "url",
    "retrieved_at",
    "section",
    "source_version",
)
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
    term_id: Annotated[StrictStr, Field(min_length=1, max_length=40)] | StrictInt | None = None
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
    jurisdiction: Annotated[StrictStr, Field(pattern=JURISDICTION_PATTERN)] | None = None
    publication_year: Annotated[StrictInt, Field(ge=1900, le=2100)] | None = None
    source_version: Annotated[StrictStr, Field(pattern=SOURCE_VERSION_PATTERN)] | None = None
    evidence_type: EvidenceType | None = None
    evidence_level: Line | None = None
    guideline_context: Annotated[StrictStr, Field(min_length=1, max_length=80)] | None = None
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
    _by_id: Mapping[str, SourceEntry] = field(repr=False, compare=False, default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "_by_id", MappingProxyType({e.source_id: e for e in self.entries}))

    @property
    def labels(self) -> tuple[str, ...]:
        return self.file.labels

    def get(self, source_id: str) -> SourceEntry | None:
        return self._by_id.get(source_id)

    def active(self) -> tuple[SourceEntry, ...]:
        return tuple(e for e in self.entries if e.status == "active")

    def pin(self, source_id: str) -> Pin | None:
        return self.lock.pins.get(source_id)

    def snapshot_entry(self, source_id: str) -> SnapshotEntry:
        """The ``sources.json`` row for *source_id* (D-36); ``KeyError`` for an unknown id.

        Raises :class:`RegistryError` with ``pin_missing`` for an unpinned source.
        """
        entry = self._by_id[source_id]
        pin = self.pin(source_id)
        if pin is None:
            raise RegistryError([RegistryIssue("pin_missing", source_id, "")])
        core = {name: getattr(entry, name) for name in _SourceCore.model_fields}
        return SnapshotEntry(
            **core, source_sha256=pin.sha256, retrieved_at=pin.retrieved_at, fetch=pin
        )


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
            sid = loc[1] if len(loc) > 1 and loc[0] == "pins" and isinstance(loc[1], str) else None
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
    if entry.acquisition == "efetch" and (entry.identifiers is None or not entry.identifiers.pmcid):
        issues.append(_issue("field_missing", sid, f"{base}/identifiers/pmcid"))
    return issues


def _check_fixture(i: int, entry: SourceEntry, allow_fixtures: bool) -> list[RegistryIssue]:
    """V2: a fixture prefix iff ``flags.synthetic``; fixtures only with *allow_fixtures*."""
    sid = entry.source_id
    prefixed = sid.casefold().startswith(FIXTURE_SOURCE_PREFIXES)
    if prefixed != entry.flags.synthetic:
        return [_issue("fixture_flag_mismatch", sid, f"/sources/{i}/flags/synthetic")]
    if prefixed and not allow_fixtures:
        return [_issue("fixture_in_production", sid, f"/sources/{i}/source_id")]
    return []


def _is_ai_name(name: str | None) -> bool:
    if name is None:
        return False
    folded = re.sub(r"[\s_]+", "-", name.strip().casefold())
    return folded in AI_APPROVER_DENYLIST


def _check_approvers(i: int, entry: SourceEntry) -> list[RegistryIssue]:
    """V11: neither approval may name an AI or agent."""
    review = entry.review
    if review is None:
        return []
    issues = []
    if _is_ai_name(review.approved_by):
        issues.append(_issue("ai_approver", entry.source_id, f"/sources/{i}/review/approved_by"))
    second = review.second_approval
    if second is not None and _is_ai_name(second.approved_by):
        issues.append(
            _issue(
                "ai_approver",
                entry.source_id,
                f"/sources/{i}/review/second_approval/approved_by",
            )
        )
    return issues


def _check_hosts(i: int, entry: SourceEntry) -> list[RegistryIssue]:
    """V4: no URL of a non-excluded source is on the denylist."""
    urls = [("url", entry.url)] + [(f"alt_urls/{n}", u) for n, u in enumerate(entry.alt_urls)]
    return [
        _issue("denylisted_host", entry.source_id, f"/sources/{i}/{name}")
        for name, url in urls
        if url is not None and is_denylisted_url(url)
    ]


def _check_licence(i: int, entry: SourceEntry) -> list[RegistryIssue]:
    """V5: permissions within the class maximum, required attribution, citation template."""
    sid = entry.source_id
    base = f"/sources/{i}"
    licence_id = entry.licence.id
    issues: list[RegistryIssue] = []
    if licence_id == FIRST_PARTY_LICENCE and not entry.first_party:
        issues.append(_issue("permission_exceeds_licence", sid, f"{base}/licence/id"))
    if licence_id == FIXTURE_LICENCE and not is_fixture_source(sid, entry.flags):
        issues.append(_issue("permission_exceeds_licence", sid, f"{base}/licence/id"))
    permissions = entry.licence.permissions
    if permissions is not None:
        ceiling = LICENCE_CLASS_MAX[licence_id]
        for key, value in permissions.model_dump().items():
            if _PERMISSION_RANK[value] > _PERMISSION_RANK[ceiling[key]]:
                issues.append(
                    _issue(
                        "permission_exceeds_licence",
                        sid,
                        f"{base}/licence/permissions/{key}",
                    )
                )
    attribution = entry.attribution
    if attribution is None:
        return issues
    required = list(LICENCE_ATTRIBUTION_REQUIRED[licence_id])
    if (
        licence_id in CC_BY_LICENCES
        and permissions is not None
        and permissions.display_translation is not False
    ):
        required.append("adapted_attribution")
    for name in dict.fromkeys(required):
        value = getattr(attribution, name)
        if value is None or value is False:
            issues.append(_issue("attribution_required", sid, f"{base}/attribution/{name}"))
    if attribution.citation is not None and not citation_template_valid(attribution.citation):
        issues.append(_issue("citation_template_invalid", sid, f"{base}/attribution/citation"))
    return issues


def _check_display(i: int, entry: SourceEntry) -> list[RegistryIssue]:
    """V7: ``display_allowed`` agrees with ``display_excerpt`` and carries a reason when false."""
    permissions = entry.licence.permissions
    if entry.display_allowed is True and (
        permissions is None or permissions.display_excerpt is False
    ):
        return [
            _issue(
                "display_policy_invalid",
                entry.source_id,
                f"/sources/{i}/display_allowed",
            )
        ]
    if entry.display_allowed is False and entry.display_policy_reason is None:
        return [
            _issue(
                "display_policy_invalid",
                entry.source_id,
                f"/sources/{i}/display_policy_reason",
            )
        ]
    return []


def _check_first_party(i: int, entry: SourceEntry) -> list[RegistryIssue]:
    """V8: the seven first-party markers agree; only first-party sources have no URL."""
    markers = {
        "first_party": entry.first_party,
        "source_id": entry.source_id.startswith(FIRST_PARTY_PREFIX),
        "publisher": entry.publisher == FIRST_PARTY_PUBLISHER,
        "licence/id": entry.licence.id == FIRST_PARTY_LICENCE,
        "evidence_type": entry.evidence_type == "project_statement",
        "acquisition": entry.acquisition == "repo",
        "repo_file": entry.repo_file is not None,
    }
    issues = []
    if len(set(markers.values())) > 1:
        expected = entry.first_party
        issues = [
            _issue("first_party_inconsistent", entry.source_id, f"/sources/{i}/{name}")
            for name, value in markers.items()
            if value != expected
        ]
    if entry.url is None and not entry.first_party:
        issues.append(_issue("first_party_inconsistent", entry.source_id, f"/sources/{i}/url"))
    return issues


def _check_active_scope(
    i: int, entry: SourceEntry, registry_file: RegistryFile
) -> list[RegistryIssue]:
    """V6 (Q-C non-commercial confirmation) and V13 (VN sources on a .gov.vn host)."""
    issues = []
    permissions = entry.licence.permissions
    if (
        permissions is not None
        and permissions.commercial is False
        and registry_file.non_commercial_use is None
    ):
        issues.append(_issue("q_c_unconfirmed", entry.source_id, "/non_commercial_use"))
    if entry.jurisdiction == "VN" and not _url_host(entry.url).endswith(".gov.vn"):
        issues.append(_issue("vn_host_not_gov", entry.source_id, f"/sources/{i}/url"))
    return issues


def _matcher_count(rule: SectionRule | ExcludedSectionRule) -> int:
    return sum(value is not None for value in (rule.path, rule.match_prefix, rule.match))


def _labels_ok(labels: tuple[str, ...] | None, allowed: tuple[str, ...]) -> bool:
    return labels is None or (len(labels) > 0 and set(labels) <= set(allowed))


def _check_sections(i: int, entry: SourceEntry, labels: tuple[str, ...]) -> list[RegistryIssue]:
    """V9 section rules: one matcher each, valid topics, reasons and labels, non-empty include."""
    sid = entry.source_id
    base = f"/sources/{i}"
    bad: list[str] = []
    if not _labels_ok(entry.default_applicable_labels, labels):
        bad.append(f"{base}/default_applicable_labels")
    if entry.sections is not None and not entry.sections:
        bad.append(f"{base}/sections")
    rules: list[tuple[str, SectionRule | ExcludedSectionRule]] = [
        (f"{base}/sections/{n}", rule) for n, rule in enumerate(entry.sections or ())
    ] + [(f"{base}/excluded_sections/{n}", rule) for n, rule in enumerate(entry.excluded_sections)]
    for pointer, rule in rules:
        if _matcher_count(rule) != 1 or rule.path == ():
            bad.append(pointer)
        elif rule.self_only and rule.path is None:
            bad.append(f"{pointer}/self_only")
        if isinstance(rule, SectionRule):
            if rule.topic not in SECTION_TOPICS:
                bad.append(f"{pointer}/topic")
            if not _labels_ok(rule.applicable_labels, labels):
                bad.append(f"{pointer}/applicable_labels")
        elif rule.reason not in EXCLUDE_REASONS:
            bad.append(f"{pointer}/reason")
    if entry.api is not None:
        for n, term in enumerate(entry.api.terms):
            if term.topic not in SECTION_TOPICS:
                bad.append(f"{base}/api/terms/{n}/topic")
            if not _labels_ok(term.applicable_labels, labels):
                bad.append(f"{base}/api/terms/{n}/applicable_labels")
    return [_issue("section_rule_invalid", sid, pointer) for pointer in bad]


def _check_format(i: int, entry: SourceEntry) -> list[RegistryIssue]:
    """V9 format options: ``html`` for html, ``heading_rules`` for pdf/docx, ``api.terms``."""
    sid = entry.source_id
    base = f"/sources/{i}"
    if entry.format == "html" and entry.html is None:
        return [_issue("format_options_missing", sid, f"{base}/html")]
    if entry.format in ("pdf", "docx"):
        if not entry.heading_rules:
            return [_issue("format_options_missing", sid, f"{base}/heading_rules")]
        issues = []
        for n, rule in enumerate(entry.heading_rules):
            if (rule.pattern is None) == (rule.exact is None) or rule.exact == ():
                issues.append(_issue("format_options_missing", sid, f"{base}/heading_rules/{n}"))
            elif rule.pattern is not None:
                try:
                    re.compile(rule.pattern)
                except re.error:
                    issues.append(
                        _issue("format_options_missing", sid, f"{base}/heading_rules/{n}/pattern")
                    )
        return issues
    if entry.format == "json_api" and (entry.api is None or not entry.api.terms):
        return [_issue("format_options_missing", sid, f"{base}/api/terms")]
    return []


def _second_approval_required(entry: SourceEntry) -> bool:
    return entry.acquisition == "manual" or entry.licence.id in SECOND_APPROVAL_LICENCES


def _check_review_record(i: int, entry: SourceEntry, knowledge_dir: Path) -> list[RegistryIssue]:
    sid = entry.source_id
    base = f"/sources/{i}/review/record"
    record = entry.review.record if entry.review is not None else None
    if record is None:
        return [_issue("review_missing", sid, base)]
    expected = f"reviews/{sid}.md"
    if record.removeprefix("knowledge/") != expected:
        return [_issue("review_record_mismatch", sid, base)]
    path = knowledge_dir / expected
    if not path.is_file():
        return [_issue("review_missing", sid, base)]
    try:
        front = load_review_record(path)
    except RegistryError as exc:
        return [issue._replace(source_id=sid) for issue in exc.issues]
    mismatched = [
        name
        for name, ok in (
            ("source_id", front.source_id == sid),
            ("licence_id", front.licence_id == entry.licence.id),
            (
                "licence_verified_at",
                entry.licence.verified_at is None
                or front.licence_verified_at == entry.licence.verified_at,
            ),
        )
        if not ok
    ]
    return [_issue("review_record_mismatch", sid, f"{expected}:{name}") for name in mismatched]


def _check_active(
    i: int,
    entry: SourceEntry,
    knowledge_dir: Path,
    lock: LockFile | None,
    *,
    allow_missing_pins: bool = False,
) -> list[RegistryIssue]:
    """V10: approval, review record, matching pin, verified licence, second approval.

    *allow_missing_pins* skips only the ``pin_missing`` finding: pinning creates
    the pin, so the first pin of an active entry can never be written when the
    pin-time load requires it (11-15).  ``validate`` never sets it.
    """
    sid = entry.source_id
    base = f"/sources/{i}"
    issues: list[RegistryIssue] = []
    review = entry.review
    if review is None:
        issues.append(_issue("review_missing", sid, f"{base}/review"))
    else:
        for name in ("approved_by", "approved_at"):
            if getattr(review, name) is None:
                issues.append(_issue("review_missing", sid, f"{base}/review/{name}"))
        issues.extend(_check_review_record(i, entry, knowledge_dir))
        if _second_approval_required(entry) and review.second_approval is None:
            issues.append(_issue("second_approval_missing", sid, f"{base}/review/second_approval"))
    if lock is not None:
        pin = lock.pins.get(sid)
        if pin is None:
            if not allow_missing_pins:
                issues.append(_issue("pin_missing", sid, f"/pins/{sid}"))
        elif pin.source_version != entry.source_version:
            issues.append(_issue("pin_version_mismatch", sid, f"/pins/{sid}/source_version"))
    if entry.licence.verified_at is None:
        issues.append(_issue("licence_unverified", sid, f"{base}/licence/verified_at"))
    return issues


def _is_utc_timestamp(value: str) -> bool:
    if _UTC_TIMESTAMP.fullmatch(value) is None:
        return False
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


def _check_pin(sid: str, pin: Pin, entry: SourceEntry) -> list[RegistryIssue]:
    """V12 for one pin of a non-excluded source.

    A ``repo`` pin on a fixture source is the packaged-corpus provenance
    (11-15): the bytes are generated from specs shipped in the repo, so no
    URL/host rule applies.  Any other method mismatch is ``lock_invalid``.
    """
    base = f"/pins/{sid}"
    invalid: list[str] = []
    mismatch: list[str] = []
    for name in ("sha256", "original_sha256"):
        value = getattr(pin, name)
        if value is not None and _SHA256_HEX.fullmatch(value) is None:
            invalid.append(name)
    for name in ("retrieved_at", "pinned_at"):
        if not _is_utc_timestamp(getattr(pin, name)):
            invalid.append(name)
    raw = pin.raw_file
    if not raw or raw.startswith(".") or "/" in raw or "\\" in raw:
        invalid.append("raw_file")
    if pin.method != entry.acquisition and not (
        pin.method == "repo" and is_fixture_source(entry.source_id, entry.flags)
    ):
        invalid.append("method")
    if pin.method == "manual":
        if pin.acquired_by is None:
            invalid.append("acquired_by")
        source_host = _url_host(pin.acquired_from_url)
        if any(_host_is(source_host, host) for host in VN_AGGREGATOR_HOSTS):
            mismatch.append("acquired_from_url")
    elif pin.method in ("http", "efetch", "api"):
        if pin.url is None:
            invalid.append("url")
        elif pin.method == "http":
            allowed = {_url_host(u) for u in (entry.url, *entry.alt_urls) if u}
            for name in ("url", "final_url"):
                value = getattr(pin, name)
                if value is not None and _url_host(value) not in allowed:
                    mismatch.append(name)
        elif pin.method == "efetch":
            pmcid = entry.identifiers.pmcid if entry.identifiers is not None else None
            digits = pmcid.upper().removeprefix("PMC") if pmcid else None
            ids = parse_qs(urlsplit(pin.url).query).get("id", [])
            if _url_host(pin.url) != EFETCH_HOST or ids != [digits]:
                mismatch.append("url")
        elif _url_host(pin.url) != API_HOST:
            mismatch.append("url")
    return [_issue("lock_invalid", sid, f"{base}/{name}") for name in invalid] + [
        _issue("lock_host_mismatch", sid, f"{base}/{name}") for name in mismatch
    ]


def _check_lock(lock: LockFile, entries: Mapping[str, SourceEntry]) -> list[RegistryIssue]:
    """V12: every pin names a known, non-excluded source and passes :func:`_check_pin`."""
    issues: list[RegistryIssue] = []
    for sid, pin in sorted(lock.pins.items()):
        entry = entries.get(sid)
        if entry is None or entry.status == "excluded":
            issues.append(_issue("lock_invalid", sid if entry else None, f"/pins/{sid}"))
            continue
        issues.extend(_check_pin(sid, pin, entry))
    return issues


def _check_changelog(knowledge_dir: Path, corpus_version: str) -> list[RegistryIssue]:
    """V14: ``CHANGELOG.md`` has a ``## <corpus_version>`` heading."""
    path = knowledge_dir / CHANGELOG_FILE
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        text = ""
    heading = re.compile(rf"^##[ \t]+{re.escape(corpus_version)}[ \t]*$", re.MULTILINE)
    if heading.search(text) is None:
        return [_issue("changelog_version_missing", None, CHANGELOG_FILE)]
    return []


# --------------------------------------------------------------------------- public helpers


def _url_host(url: str | None) -> str:
    if not url:
        return ""
    try:
        return (urlsplit(url).hostname or "").casefold()
    except ValueError:
        return ""


def _host_is(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


def is_denylisted_url(url: str) -> bool:
    """True when *url*'s host (or host + path prefix) is on the V4 denylist."""
    host = _url_host(url)
    if any(_host_is(host, domain) for domain in DENYLISTED_HOSTS):
        return True
    path = urlsplit(url).path
    return any(
        _host_is(host, domain) and path.startswith(prefix)
        for domain, prefix in DENYLISTED_PATH_PREFIXES
    )


def _flags_synthetic(flags: Any) -> bool:
    if flags is None:
        return False
    if isinstance(flags, Mapping):
        if "synthetic" in flags:
            return bool(flags["synthetic"])
        return _flags_synthetic(flags.get("flags"))
    value = getattr(flags, "synthetic", None)
    if value is not None:
        return bool(value)
    return _flags_synthetic(getattr(flags, "flags", None))


def is_fixture_source(source_id: str, flags: Any = None) -> bool:
    """True for a casefolded fixture prefix or a truthy ``synthetic`` flag (D-13).

    *flags* is a mapping or :class:`SourceFlags` (item level), or an object or mapping
    that carries one under ``flags`` (metadata level).
    """
    if source_id.casefold().startswith(FIXTURE_SOURCE_PREFIXES):
        return True
    return _flags_synthetic(flags)


def synthetic_corpus_allowed(environ: Mapping[str, str] | None = None) -> bool:
    """The only synthetic-corpus switch: ``WSI_ALLOW_SYNTHETIC_CORPUS`` equal to ``"1"``."""
    env = os.environ if environ is None else environ
    return env.get(SYNTHETIC_CORPUS_ENV) == "1"


_CITATION_PROBE = {
    "url": "https://example.org/a",
    "retrieved_at": datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC),
    "section": "A > B",
    "source_version": "v1",
}


def citation_template_valid(template: str) -> bool:
    """The V5 dummy render: only the D-10 placeholders, ``retrieved_at`` with a strftime spec."""
    try:
        parts = list(string.Formatter().parse(template))
    except ValueError:
        return False
    for _, name, spec, conversion in parts:
        if name is None:
            continue
        if name not in CITATION_PLACEHOLDERS or conversion is not None:
            return False
        if (name == "retrieved_at") != bool(spec) or (spec and "%" not in spec):
            return False
    try:
        template.format(**_CITATION_PROBE)
    except (ValueError, KeyError, IndexError, AttributeError, TypeError):
        return False
    return True


def render_citation(
    template: str,
    *,
    url: str | None,
    retrieved_at: datetime,
    section: str,
    source_version: str,
) -> str:
    """Render a validated citation template (D-29); a null URL renders as an empty string."""
    if not citation_template_valid(template):
        raise ValueError("invalid citation template")
    return template.format(
        url=url or "",
        retrieved_at=retrieved_at,
        section=section,
        source_version=source_version,
    )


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
            _raw_source_id(data, loc[1]) if len(loc) > 2 and loc[0] == "sources" else None,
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
            sid = _raw_source_id(data, loc[1]) if len(loc) > 1 and loc[0] == "sources" else None
            issues.append(_issue("schema_invalid", sid, _pointer(loc)))
        return None, None, issues
    lock, lock_issues = _load_lock(knowledge_dir)
    return registry_file, lock, [*issues, *lock_issues]


def _validate(
    knowledge_dir: Path, allow_fixtures: bool, allow_missing_pins: bool = False
) -> tuple[RegistryFile | None, LockFile | None, list[RegistryIssue]]:
    registry_file, lock, issues = _parse(knowledge_dir)
    if registry_file is None:
        return None, None, _sort(issues)
    entries = registry_file.sources
    id_issues, bad = _check_ids(entries)
    issues.extend(id_issues)
    if registry_file.non_commercial_use is not None and _is_ai_name(
        registry_file.non_commercial_use.confirmed_by
    ):
        issues.append(_issue("ai_approver", None, "/non_commercial_use/confirmed_by"))
    for i, entry in enumerate(entries):
        if i in bad:
            continue
        issues.extend(_check_fixture(i, entry, allow_fixtures))
        issues.extend(_check_approvers(i, entry))
        content = _check_content(i, entry)
        issues.extend(content)
        if entry.status == "excluded" or entry.licence.id == PROPRIETARY_LICENCE:
            continue
        issues.extend(_check_hosts(i, entry))
        issues.extend(_check_licence(i, entry))
        issues.extend(_check_display(i, entry))
        issues.extend(_check_first_party(i, entry))
        issues.extend(_check_sections(i, entry, registry_file.labels))
        issues.extend(_check_format(i, entry))
        if entry.status == "active":
            issues.extend(_check_active_scope(i, entry, registry_file))
            issues.extend(_check_active(i, entry, knowledge_dir, lock, allow_missing_pins=allow_missing_pins))
    if lock is not None and not bad:
        # Pins are cross-checked only when every entry id is usable (V1 clean).
        issues.extend(_check_lock(lock, {e.source_id: e for e in entries}))
    issues.extend(_check_changelog(knowledge_dir, registry_file.corpus_version))
    return registry_file, lock, _sort(issues)


def load_review_record(path: Path | str) -> ReviewRecord:
    """The D-15 front matter of one review record (between ``---`` lines); the body is ignored.

    Raises :class:`RegistryError` with ``review_missing`` for a missing file and
    ``review_record_mismatch`` for absent, unparsable or invalid front matter.
    """
    target = Path(path)
    label = f"reviews/{target.name}"
    try:
        text = target.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise RegistryError([_issue("review_missing", None, label)]) from None
    except (OSError, UnicodeDecodeError):
        raise RegistryError([_issue("review_record_mismatch", None, label)]) from None
    match = _FRONT_MATTER.match(text)
    if match is None:
        raise RegistryError([_issue("review_record_mismatch", None, f"{label}:front_matter")])
    try:
        data = load_strict(match.group(1), origin=label)
    except RegistryError as exc:
        raise RegistryError(
            [_issue("review_record_mismatch", None, i.detail) for i in exc.issues]
        ) from None
    try:
        return ReviewRecord.model_validate(data)
    except ValidationError as exc:
        raise RegistryError(
            [
                _issue("review_record_mismatch", None, f"{label}:{_pointer(err['loc'])}")
                for err in exc.errors()
            ]
        ) from None


def validate_registry(
    knowledge_dir: Path | str, *, allow_fixtures: bool = False, allow_missing_pins: bool = False
) -> list[RegistryIssue]:
    """Every D-12 finding for the tree at *knowledge_dir*, sorted; ``[]`` when valid.

    *allow_missing_pins* is a pin-time tolerance (the pin being written creates
    the missing pin); ``validate`` callers leave it ``False``.
    """
    return _validate(Path(knowledge_dir), allow_fixtures, allow_missing_pins)[2]


def load_registry(
    knowledge_dir: Path | str, *, allow_fixtures: bool = False, allow_missing_pins: bool = False
) -> Registry:
    """Validate and load the registry; raises :class:`RegistryError` on any issue."""
    root = Path(knowledge_dir)
    registry_file, lock, issues = _validate(root, allow_fixtures, allow_missing_pins)
    if issues or registry_file is None or lock is None:
        raise RegistryError(issues)
    entries = []
    for entry in registry_file.sources:
        merged = entry.model_copy()
        merged._pin = lock.pins.get(entry.source_id)
        entries.append(merged)
    return Registry(knowledge_dir=root, file=registry_file, lock=lock, entries=tuple(entries))
