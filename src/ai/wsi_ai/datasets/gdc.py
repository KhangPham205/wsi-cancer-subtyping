"""GDC API client and open-access metadata snapshot for the TCGA-NSCLC tooling (Phase 6, D-05/D-06).

Torch-free: standard library plus ``httpx``.  The client reads **open-access metadata only**:
the files, cases, projects and annotations endpoints, never free-text annotation notes and never a
controlled-access field.  ``fetch_metadata_snapshot`` is what ``build_selection.py freeze`` writes;
the downloader and the header probe reuse :class:`GdcClient` for the data endpoint.

Safety properties of :class:`GdcClient`:

* every request carries ``User-Agent`` and ``Accept-Encoding: identity``; ``HEAD`` is never used
  (the GDC answers it with 400) and redirects are not followed;
* a listing is accepted only when its hits equal ``pagination.total`` with unique ids
  (``E_GDC_PAGINATION``), and every file's md5/size must equal the ``/manifest`` row
  (``E_METADATA_INCONSISTENT``);
* transport errors, 429 and 5xx retry with an injected backoff and then raise
  ``E_GDC_UNAVAILABLE``.

Library messages carry counts and codes only: never barcodes, GDC UUIDs or file names (D-57).
"""

from __future__ import annotations

import csv
import hashlib
import io
import os
import re
import time
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Self
from urllib.parse import urlsplit

import httpx

from wsi_ai import privacy
from wsi_ai.datasets.errors import GdcError

DEFAULT_GDC_API_URL = "https://api.gdc.cancer.gov"
#: The only new environment variable of Phase 6 (D-55); read here and by the CLIs, never by backend settings.
GDC_URL_ENV = "WSI_GDC_API_URL"
USER_AGENT = "wsi-cancer-subtyping/1.0 (research; GDC open-access)"

#: Files endpoint fields (DATASET 1.1).  Open-access metadata only.
FILE_FIELDS: tuple[str, ...] = (
    "file_id",
    "file_name",
    "md5sum",
    "file_size",
    "state",
    "access",
    "data_format",
    "experimental_strategy",
    "data_type",
    "cases.case_id",
    "cases.submitter_id",
    "cases.project.project_id",
    "cases.samples.sample_type",
    "cases.samples.submitter_id",
    "cases.samples.tissue_type",
    "cases.samples.preservation_method",
    "cases.samples.portions.slides.submitter_id",
    "cases.samples.portions.slides.slide_id",
    "cases.diagnoses.primary_diagnosis",
    "cases.diagnoses.morphology",
    "cases.diagnoses.tissue_or_organ_of_origin",
)

#: Cases endpoint fields (DATASET 1.1): label cross-check and tissue source site.
CASE_FIELDS: tuple[str, ...] = (
    "case_id",
    "submitter_id",
    "project.project_id",
    "primary_site",
    "disease_type",
    "tissue_source_site.code",
    "tissue_source_site.name",
    "diagnoses.primary_diagnosis",
    "diagnoses.morphology",
    "diagnoses.diagnosis_is_primary_disease",
    "diagnoses.classification_of_tumor",
    "diagnoses.tissue_or_organ_of_origin",
    "diagnoses.prior_malignancy",
    "diagnoses.synchronous_malignancy",
)

#: Annotation fields (DATASET 1.2 plus ``classification``).  Free-text ``notes`` are never requested.
ANNOTATION_FIELDS: tuple[str, ...] = (
    "case_submitter_id",
    "entity_submitter_id",
    "entity_type",
    "category",
    "classification",
)

PROJECT_FIELDS: tuple[str, ...] = ("project_id", "program.dbgap_accession_number")

#: Annotation entity types that can bear on a case's eligibility (DATASET 1.2).
ANNOTATION_ENTITY_TYPES: tuple[str, ...] = ("case", "sample", "slide", "portion")

Endpoint = Literal["files", "cases", "annotations", "projects"]

#: Keys that identify a hit, in preference order (duplicate detection in :meth:`GdcClient.query`).
_HIT_ID_KEYS = ("id", "file_id", "case_id", "annotation_id", "project_id")
_MANIFEST_COLUMNS = ("id", "filename", "md5", "size", "state")
#: Hosts for which a plain-``http`` base URL is accepted (the synthetic server of the tests).
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
#: ``Content-Range`` as the GDC sends it: the ``bytes `` unit is optional (RESEARCH Pitfall 5, D-36).
_CONTENT_RANGE_RE = re.compile(r"^(?:bytes\s+)?(\d+)-(\d+)/(\d+|\*)$")
_RELEASE_RE = re.compile(r"Data Release (\d+(?:\.\d+)?)")
MD5_CHUNK_BYTES = 8 * 2**20


# ----------------------------------------------------------------------------- filters
def _in(field: str, values: Sequence[str]) -> dict[str, Any]:
    return {"op": "in", "content": {"field": field, "value": list(values)}}


def dx_files_filter(projects: Sequence[str]) -> dict[str, Any]:
    """The diagnostic-slide filter of the files endpoint, exactly DATASET 1.1."""
    return {
        "op": "and",
        "content": [
            _in("cases.project.project_id", projects),
            _in("data_type", ["Slide Image"]),
            _in("experimental_strategy", ["Diagnostic Slide"]),
            _in("data_format", ["SVS"]),
            _in("access", ["open"]),
        ],
    }


def cases_filter(projects: Sequence[str]) -> dict[str, Any]:
    """The same selection for the cases endpoint (``project.`` and ``files.`` prefixes)."""
    return {
        "op": "and",
        "content": [
            _in("project.project_id", projects),
            _in("files.data_type", ["Slide Image"]),
            _in("files.experimental_strategy", ["Diagnostic Slide"]),
            _in("files.data_format", ["SVS"]),
            _in("files.access", ["open"]),
        ],
    }


def annotations_filter(projects: Sequence[str]) -> dict[str, Any]:
    """Annotations of the projects on a case, sample, slide or portion (DATASET 1.2)."""
    return {
        "op": "and",
        "content": [
            _in("project.project_id", projects),
            _in("entity_type", ANNOTATION_ENTITY_TYPES),
        ],
    }


def projects_filter(projects: Sequence[str]) -> dict[str, Any]:
    """The projects endpoint filter (dbGaP accession for the attribution line)."""
    return _in("project_id", projects)


# ----------------------------------------------------------------------------- records
@dataclass(frozen=True)
class ManifestRow:
    """One row of the GDC ``/manifest`` TSV (``id filename md5 size state``)."""

    id: str
    filename: str
    md5: str
    size: int
    state: str


@dataclass(frozen=True)
class MetadataSnapshot:
    """Everything ``freeze`` needs: the status payload and sorted open-access hit lists."""

    status: dict[str, Any]
    projects: list[dict[str, Any]]
    files: list[dict[str, Any]]
    cases: list[dict[str, Any]]
    annotations: list[dict[str, Any]]
    manifest_rows: list[ManifestRow]


def parse_manifest_tsv(body: bytes | str) -> list[ManifestRow]:
    """Parse a ``/manifest`` body into rows sorted by id (the GDC order is unspecified)."""
    text = body.decode("utf-8-sig") if isinstance(body, bytes) else body
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter="\t")
    if reader.fieldnames is None or any(c not in reader.fieldnames for c in _MANIFEST_COLUMNS):
        raise GdcError("E_METADATA_INCONSISTENT", "manifest is missing required columns")
    rows: list[ManifestRow] = []
    for record in reader:
        try:
            size = int(record["size"])
        except (TypeError, ValueError):
            raise GdcError("E_METADATA_INCONSISTENT", "manifest row has a non-integer size") from None
        rows.append(
            ManifestRow(
                id=record["id"],
                filename=record["filename"],
                md5=record["md5"],
                size=size,
                state=record["state"],
            )
        )
    return sorted(rows, key=lambda row: row.id)


def manifest_tsv_bytes(rows: Iterable[ManifestRow]) -> bytes:
    """The normal form of a manifest: header, rows sorted by id, ``\\n`` endings, one trailing newline.

    The GDC body is unsorted and has no trailing newline (RESEARCH Pitfall 4); this is what the
    freeze writes and hashes, so equal rows always give equal bytes.
    """
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, delimiter="\t", lineterminator="\n")
    writer.writerow(_MANIFEST_COLUMNS)
    for row in sorted(rows, key=lambda item: item.id):
        writer.writerow((row.id, row.filename, row.md5, row.size, row.state))
    return buffer.getvalue().encode("utf-8")


# ----------------------------------------------------------------------------- pure helpers
def parse_release(status: dict[str, Any]) -> str:
    """The data release of a ``/status`` payload as ``"M.m"``.

    Prefers the structured ``data_release_version {major, minor}``; falls back to the
    ``Data Release N[.m]`` text of ``data_release`` (a bare major gets ``.0``).
    """
    version = status.get("data_release_version")
    if isinstance(version, dict):
        major, minor = version.get("major"), version.get("minor")
        if all(isinstance(part, int) and not isinstance(part, bool) for part in (major, minor)):
            return f"{major}.{minor}"
    text = status.get("data_release")
    match = _RELEASE_RE.search(text) if isinstance(text, str) else None
    if match is None:
        raise GdcError("E_RELEASE_MISMATCH", "the GDC status does not report a data release")
    release = match.group(1)
    return release if "." in release else f"{release}.0"


def check_release(status: dict[str, Any], *, expect: str = "46.0", accept: str | None = None) -> str:
    """The release of *status*, or ``E_RELEASE_MISMATCH`` unless it equals *expect* or *accept*."""
    release = parse_release(status)
    if release == expect or (accept is not None and release == accept):
        return release
    raise GdcError(
        "E_RELEASE_MISMATCH",
        f"the GDC reports data release {release} but {expect} is expected; "
        f"review the changes and pass --accept-release {release}",
    )


@dataclass(frozen=True)
class ContentRange:
    """A parsed ``Content-Range``; ``total`` is ``None`` for ``*``."""

    start: int
    end: int
    total: int | None


def parse_content_range(value: str | None) -> ContentRange:
    """Parse ``[bytes ]start-end/total`` (the GDC omits the unit); ``ValueError`` on anything else."""
    if not isinstance(value, str):
        raise ValueError("Content-Range is missing")
    match = _CONTENT_RANGE_RE.match(value.strip())
    if match is None:
        raise ValueError("Content-Range is malformed")
    start, end = int(match.group(1)), int(match.group(2))
    if end < start:
        raise ValueError("Content-Range end precedes start")
    return ContentRange(start, end, None if match.group(3) == "*" else int(match.group(3)))


def md5_file(path: str | os.PathLike[str], chunk_bytes: int = MD5_CHUNK_BYTES) -> str:
    """Hex MD5 of a file, read in *chunk_bytes* pieces (GDC publishes MD5 only)."""
    digest = hashlib.md5(usedforsecurity=False)
    with Path(path).open("rb") as handle:
        while chunk := handle.read(chunk_bytes):
            digest.update(chunk)
    return digest.hexdigest()


def _checked_base_url(url: str) -> str:
    """https, or http on a loopback host only (T-06-09); ``ValueError`` otherwise (URL never echoed)."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme not in {"http", "https"} or not host:
        raise ValueError("the GDC API URL must be an http(s) URL with a host")
    if parts.scheme == "http" and host not in _LOOPBACK_HOSTS:
        raise ValueError("the GDC API URL must use https (plain http is accepted for loopback only)")
    return url.rstrip("/")


# ----------------------------------------------------------------------------- client
class GdcClient:
    """Minimal, polite client for the GDC API (D-05).

    ``base_url`` is the argument, else ``WSI_GDC_API_URL``, else the public GDC.  *transport*
    lets tests inject an ``httpx.MockTransport``; *sleep* and *backoff_s* make retries instant
    and observable in tests.  A request is retried ``retries`` times after the first attempt.
    """

    def __init__(
        self,
        base_url: str | None = None,
        *,
        timeout: float = 60.0,
        user_agent: str = USER_AGENT,
        transport: httpx.BaseTransport | None = None,
        retries: int = 3,
        backoff_s: Sequence[float] = (5, 10, 20),
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        resolved = base_url or os.environ.get(GDC_URL_ENV) or DEFAULT_GDC_API_URL
        self.base_url = _checked_base_url(resolved)
        self._retries = max(int(retries), 0)
        self._backoff_s = tuple(backoff_s) or (0.0,)
        self._sleep = sleep
        self._client = httpx.Client(
            base_url=self.base_url,
            headers={"User-Agent": user_agent, "Accept-Encoding": "identity"},
            timeout=httpx.Timeout(timeout, connect=min(30.0, timeout)),
            follow_redirects=False,
            transport=transport,
        )

    # -- lifecycle
    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    # -- transport with retries
    def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        """One logical request: retry transport errors, 429 and 5xx; any other non-2xx is final."""
        attempts = self._retries + 1
        for attempt in range(attempts):
            retryable = True
            try:
                response = self._client.request(method, path, **kwargs)
            except httpx.TransportError:
                reason = "transport error"
            else:
                if response.is_success:
                    return response
                reason = f"HTTP {response.status_code}"
                retryable = response.status_code == 429 or response.status_code >= 500
            if not retryable or attempt == attempts - 1:
                raise GdcError("E_GDC_UNAVAILABLE", f"{method} {path}: {reason}")
            self._sleep(self._backoff_s[min(attempt, len(self._backoff_s) - 1)])
        raise AssertionError("unreachable")  # pragma: no cover

    def _json(self, response: httpx.Response, what: str) -> Any:
        try:
            return response.json()
        except ValueError:
            raise GdcError("E_GDC_UNAVAILABLE", f"{what}: response is not JSON") from None

    # -- API
    def status(self) -> dict[str, Any]:
        """``GET /status`` (release string, structured release version, tag)."""
        payload = self._json(self._request("GET", "/status"), "status")
        if not isinstance(payload, dict):
            raise GdcError("E_GDC_UNAVAILABLE", "status: unexpected payload")
        return payload

    def query(
        self,
        endpoint: Endpoint,
        filters: dict[str, Any],
        fields: Iterable[str] | str,
        page_size: int = 2000,
    ) -> list[dict[str, Any]]:
        """All hits of a listing, paged with ``from``/``size``.

        The listing is accepted only when the collected hits equal ``pagination.total`` and carry
        unique ids; a short or duplicated listing raises ``E_GDC_PAGINATION``.  A total of 0 is
        answered after one request.
        """
        if page_size < 1:
            raise ValueError("page_size must be >= 1")
        field_text = fields if isinstance(fields, str) else ",".join(fields)
        hits: list[dict[str, Any]] = []
        seen: set[str] = set()
        total: int | None = None
        while total is None or len(hits) < total:
            body = {
                "filters": filters,
                "fields": field_text,
                "from": len(hits),
                "size": page_size,
                "format": "json",
            }
            data = self._json(self._request("POST", f"/{endpoint}", json=body), endpoint)
            try:
                page = data["data"]["hits"]
                page_total = int(data["data"]["pagination"]["total"])
            except (KeyError, TypeError, ValueError):
                raise GdcError("E_GDC_PAGINATION", f"{endpoint}: response lacks hits or pagination") from None
            if total is None:
                total = page_total
            elif page_total != total:
                raise GdcError("E_GDC_PAGINATION", f"{endpoint}: total changed during paging")
            if not isinstance(page, list):
                raise GdcError("E_GDC_PAGINATION", f"{endpoint}: hits are not a list")
            if not page:
                break  # a short listing: the final check below raises
            for hit in page:
                key = next((str(hit[k]) for k in _HIT_ID_KEYS if isinstance(hit, dict) and hit.get(k)), None)
                if key is not None:
                    if key in seen:
                        raise GdcError("E_GDC_PAGINATION", f"{endpoint}: duplicate hit ids in listing")
                    seen.add(key)
                hits.append(hit)
        if total is None or len(hits) != total:
            raise GdcError(
                "E_GDC_PAGINATION",
                f"{endpoint}: collected {len(hits)} hits but pagination.total is {total}",
            )
        return hits

    def manifest(self, ids: Iterable[str]) -> list[ManifestRow]:
        """``POST /manifest`` for *ids* as rows sorted by id; no request for an empty id list."""
        unique = sorted(set(ids))
        if not unique:
            return []
        response = self._request("POST", "/manifest", json={"ids": unique})
        return parse_manifest_tsv(response.content)

    @contextmanager
    def stream_range(self, file_id: str, start: int = 0, end: int | None = None) -> Iterator[httpx.Response]:
        """Stream ``GET /data/<file_id>``, with ``Range: bytes=<start>-[<end>]`` when asked for a part.

        The id must be a lowercase GDC UUID; anything else raises ``E_UNSAFE_NAME`` before a request
        is built (T-06-11).  No ``Range`` header is sent when ``start == 0`` and *end* is ``None``.
        The response is yielded as is, whatever its status: resume, 416 and adopt decisions belong to
        the downloader, which also owns per-request retries of a body that drops mid-stream.
        """
        if (
            not isinstance(file_id, str)
            or file_id != file_id.lower()
            or privacy.GDC_UUID.fullmatch(file_id) is None
        ):
            raise GdcError("E_UNSAFE_NAME", "the GDC file id is not a lowercase UUID")
        if start < 0 or (end is not None and end < start):
            raise ValueError("invalid byte range")
        headers: dict[str, str] = {}
        if start > 0 or end is not None:
            headers["Range"] = f"bytes={start}-" if end is None else f"bytes={start}-{end}"
        with self._client.stream("GET", f"/data/{file_id}", headers=headers) as response:
            yield response


# ----------------------------------------------------------------------------- snapshot
def cross_check_manifest(files: Sequence[dict[str, Any]], rows: Sequence[ManifestRow]) -> None:
    """Every listed file must have a manifest row with equal md5 and size (D-06).

    Raises ``E_METADATA_INCONSISTENT`` with counts only.
    """
    listed = {str(hit["file_id"]): hit for hit in files}
    by_id: dict[str, ManifestRow] = {}
    duplicate_rows = 0
    for row in rows:
        duplicate_rows += row.id in by_id
        by_id[row.id] = row
    missing = len(listed.keys() - by_id.keys())
    unlisted = len(by_id.keys() - listed.keys())
    md5_bad = size_bad = 0
    for file_id in listed.keys() & by_id.keys():
        hit, row = listed[file_id], by_id[file_id]
        md5_bad += str(hit.get("md5sum", "")).lower() != row.md5.lower()
        size_bad += hit.get("file_size") != row.size
    if missing or unlisted or duplicate_rows or md5_bad or size_bad:
        raise GdcError(
            "E_METADATA_INCONSISTENT",
            f"files listing and manifest disagree: {missing} ids without a manifest row, "
            f"{unlisted} manifest rows not listed, {duplicate_rows} duplicate manifest rows, "
            f"{md5_bad} md5 mismatches, {size_bad} size mismatches",
        )


def _normalised_file_hit(hit: dict[str, Any]) -> dict[str, Any]:
    """Keep ``file_id`` only: the live GDC repeats it as ``id`` (RESEARCH Pitfall 3)."""
    record = dict(hit)
    alias = record.pop("id", None)
    file_id = record.get("file_id")
    if file_id is None:
        if alias is None:
            raise GdcError("E_METADATA_INCONSISTENT", "a file hit has neither file_id nor id")
        record["file_id"] = alias
    elif alias is not None and alias != file_id:
        raise GdcError("E_METADATA_INCONSISTENT", "a file hit has an id that differs from its file_id")
    return record


def _annotation_sort_key(hit: dict[str, Any]) -> tuple[str, ...]:
    """Case, entity, category; ``classification`` and the hit's own id only break exact ties."""
    return tuple(
        str(hit.get(key) or "")
        for key in ("case_submitter_id", "entity_submitter_id", "category", "classification", "id")
    )


def fetch_metadata_snapshot(client: GdcClient, projects: Sequence[str]) -> MetadataSnapshot:
    """Fetch status, projects, files, cases, annotations and the manifest; cross-check; sort.

    *projects* is required (the CLI passes ``tcga_nsclc.PROJECTS``).  Hit lists are sorted
    (files by ``file_id``, cases by ``case_id``, annotations by case submitter id, entity
    submitter id and category) so that equal GDC state gives equal bytes.
    """
    project_ids = tuple(projects)
    status = client.status()
    project_hits = client.query("projects", projects_filter(project_ids), PROJECT_FIELDS)
    files = [_normalised_file_hit(hit) for hit in client.query("files", dx_files_filter(project_ids), FILE_FIELDS)]
    cases = client.query("cases", cases_filter(project_ids), CASE_FIELDS)
    annotations = client.query("annotations", annotations_filter(project_ids), ANNOTATION_FIELDS)
    files.sort(key=lambda hit: str(hit["file_id"]))
    cases.sort(key=lambda hit: str(hit.get("case_id") or ""))
    annotations.sort(key=_annotation_sort_key)
    project_hits.sort(key=lambda hit: str(hit.get("project_id") or ""))
    rows = client.manifest(str(hit["file_id"]) for hit in files)
    cross_check_manifest(files, rows)
    return MetadataSnapshot(
        status=status,
        projects=project_hits,
        files=files,
        cases=cases,
        annotations=annotations,
        manifest_rows=rows,
    )
