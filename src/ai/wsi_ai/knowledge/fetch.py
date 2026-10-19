"""Acquisition fetchers for KB-02: http, PMC efetch (JATS) and the NCI glossary API (D-18).

Safety properties
-----------------
* Every request carries an academic, non-commercial ``User-Agent`` (the exact
  value is pinned in ``USER_AGENT`` below) and follows redirects
  (``follow_redirects=True``).  The redirect policy differs from Phase 6's GDC
  client on purpose: registry hosts move between www/non-www and http/https,
  so redirects are followed and then the final URL's host must equal the entry
  ``url``/``alt_urls`` host (``efetch``: the E-utilities host; glossary API:
  the webapis host), else ``FetchError("redirect_host")``.
* Response bodies stream through a 10 MB decoded-byte cap
  (``FetchError("too_large")``), so a decompression bomb never lands in memory.
* 429/5xx/timeouts retry after 1, 2, 4 s (glossary API: 1, 2, 4, 8, 16 s, max
  5 tries) through the injected *sleep*; per-host spacing (http 1.0 s, efetch
  0.34 s, api 0.5 s) uses the injected *clock*.
* ``efetch`` responses are accepted only as genuine JATS with a licence
  (``wsi_ai.knowledge._jats`` with an XXE-safe parser, shared with the
  normaliser in 11-14).
* HTML missing its expected marker, or titled like a bot wall, is refused
  before staging (``FetchError("unexpected_content")``).
* Staging writes go only under ignored ``data/knowledge/staging``:
  ``ensure_gitignored`` fails closed before any write, and every path goes
  through ``ensure_within`` + ``atomic_write_bytes``.
* The operator's NCBI tool/email/API key travel only as request parameters and
  never appear in ``fetch.json``, in staged file names or in any log line.
* This module is imported only by ``sources`` and ``cli`` (AST-enforced in
  11-11, which also allows ``knowledge/testing/synthetic.py`` to use
  ``pin_file``); it must never be imported by app code.

Timeouts come from ``KnowledgeSettings.http_timeout_s``.  stdlib plus httpx;
bs4/lxml are imported lazily inside the functions that need them.
"""

from __future__ import annotations

import json
import logging
import os
import re
import secrets
import shutil
import subprocess
import time
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

import httpx
import yaml

from wsi_ai.knowledge import _jats
from wsi_ai.knowledge import registry as registry_mod
from wsi_ai.knowledge._fsio import atomic_write_bytes, ensure_within
from wsi_ai.knowledge.canonical import canonical_json_line, sha256_hex
from wsi_ai.knowledge.errors import (
    ConfigError,
    FetchError,
    KnowledgeError,
    RawIntegrityError,
    RegistryError,
    RegistryIssue,
)
from wsi_ai.knowledge.registry import LockFile, Pin, Registry, SourceEntry
from wsi_ai.knowledge.settings import KnowledgeSettings
from wsi_ai.runtime.filelock import FileLock

logger = logging.getLogger(__name__)

USER_AGENT = "wsi-cancer-subtyping-kb/1.0 (academic, non-commercial)"
MAX_BYTES = 10 * 2**20
HTTP_BACKOFF_S = (1.0, 2.0, 4.0)
GLOSSARY_BASE = "https://webapis.cancer.gov/glossary/v1"
GLOSSARY_BACKOFF_S = (1.0, 2.0, 4.0, 8.0, 16.0)
EFETCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
#: Europe PMC REST search consulted by ``check`` for retractions/corrections (D-20).
EUROPE_PMC_SEARCH = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
TOOL_VERSION = "fetch-1.0.0"

#: Schema marker of the staged NCI glossary bundle.
GLOSSARY_SCHEMA = "nci-glossary-bundle/1.0"

#: Minimum seconds between two requests on one channel (D-18 rate limits).
_SPACING_S = {"http": 1.0, "efetch": 0.34, "api": 0.5}

#: Default staged file name per acquisition method.
_FILE_NAME = {"http": "page.html", "efetch": "article.xml", "api": "terms.json"}

#: Title fragments of bot walls and challenge pages (RESEARCH Pitfall 4: these
#: answer HTTP 200, so the status and content type alone cannot refuse them).
_CHALLENGE_TITLE_PATTERNS = (
    "Checking your browser",
    "Access Denied",
    "Just a moment",
    "reCAPTCHA",
)

#: Fallback main-content selector per HTML profile; an entry's explicit
#: ``main_selector`` wins over its profile default.
_PROFILE_MARKERS = {
    "cancer_gov": "main",
    "cdc_gov": "main",
    "nhs_uk": "main",
    "ncbi_bookshelf": "div.document",
    "generic": "main, article, h1",
}

_PMCID_RE = re.compile(r"PMC\d+", re.IGNORECASE)

#: Request parameters that carry the operator's NCBI credentials; stripped from
#: every recorded URL so they never reach ``fetch.json``.
_CREDENTIAL_PARAMS = frozenset({"tool", "email", "api_key"})


def _scrub_credentials(final_url: str) -> str:
    """*final_url* without the NCBI credential parameters (request-only values)."""
    parts = urlsplit(final_url)
    if not parts.query:
        return final_url
    kept = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if key not in _CREDENTIAL_PARAMS
    ]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(kept), parts.fragment))


class StagedFetch(NamedTuple):
    """One staged fetch: the directory, the file and its ``fetch.json`` record."""

    source_id: str
    ts: str
    staging_dir: Path
    file_name: str
    sha256: str
    bytes: int
    fetch_json: dict[str, Any]


class FetchOutcome(NamedTuple):
    """One row of :func:`fetch_all_auto`: success or a recorded per-source failure."""

    source_id: str
    ok: bool
    staged: StagedFetch | None
    error_code: str | None
    reason: str | None


class _Fetched(NamedTuple):
    """One accepted HTTP response: status, headers, final URL and capped body."""

    status: int
    headers: httpx.Headers
    url: str
    body: bytes


class _EfetchRefetch(NamedTuple):
    """One accepted efetch response without staging: body, record URLs and licence set."""

    body: bytes
    recorded_url: str
    final_url: str
    status: int
    headers: httpx.Headers
    file_name: str
    licence_urls: list[str]


class _GlossaryRefetch(NamedTuple):
    """One rebuilt glossary bundle without staging: bundle, record URLs and status."""

    bundle: bytes
    search_url: str
    final_url: str
    status: int
    headers: httpx.Headers


def _nearest_existing_dir(target: Path) -> Path:
    """The nearest existing directory at or above *target* (a file is never returned)."""
    anchor = Path(target)
    while not anchor.is_dir():
        parent = anchor.parent
        if parent == anchor:
            break
        anchor = parent
    return anchor


def ensure_gitignored(target: Path | str) -> None:
    """Refuse *target* unless git ignores it (the D-18 runtime guard).

    Skipped when the target is not inside a git work tree.  A target that is
    tracked (``check-ignore`` exit 1) raises ``FetchError("data_not_gitignored")``;
    any other git failure (including a missing git executable) also fails closed,
    so copyrighted third-party text can never be staged where git would track it.
    Messages name the condition, never the path.
    """
    path = Path(target)
    anchor = _nearest_existing_dir(path)
    try:
        probe = subprocess.run(
            ["git", "rev-parse", "--is-inside-work-tree"],
            cwd=anchor,
            capture_output=True,
            text=True,
        )
        if probe.returncode != 0 or probe.stdout.strip() != "true":
            return
        proc = subprocess.run(
            ["git", "check-ignore", "-q", str(path)],
            cwd=anchor,
            capture_output=True,
            text=True,
        )
    except OSError:
        raise FetchError(
            "could not verify the target is git-ignored", reason="data_not_gitignored"
        ) from None
    if proc.returncode == 0:
        return
    if proc.returncode == 1:
        raise FetchError("target is not git-ignored", reason="data_not_gitignored")
    raise FetchError(
        "could not verify the target is git-ignored", reason="data_not_gitignored"
    )


class Fetcher:
    """The three automated fetchers with injected transport, clock and sleep.

    *transport* lets tests inject an ``httpx.MockTransport``; *sleep* and *clock*
    make retries instant and spacing observable; *now* pins the staging timestamp.
    """

    def __init__(
        self,
        settings: Any,
        *,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self._settings = settings
        self._sleep = sleep
        self._clock = clock
        self._now = now if now is not None else (lambda: datetime.now(UTC))
        self._last: dict[str, float] = {}
        timeout = float(settings.http_timeout_s)
        self._client = httpx.Client(
            headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"},
            timeout=httpx.Timeout(timeout, connect=min(30.0, timeout)),
            follow_redirects=True,
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> Fetcher:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    # -- pacing and transport

    def _pace(self, channel: str) -> None:
        """Sleep through the injected *sleep* until the channel spacing has passed."""
        spacing = _SPACING_S[channel]
        moment = self._clock()
        previous = self._last.get(channel)
        if previous is not None:
            wait = spacing - (moment - previous)
            if wait > 0:
                self._sleep(wait)
                moment = self._clock()
        self._last[channel] = moment

    @staticmethod
    def _read_capped(response: httpx.Response) -> bytes:
        """Read the streamed body, refusing past ``MAX_BYTES`` decoded bytes."""
        total = 0
        chunks: list[bytes] = []
        for chunk in response.iter_bytes():
            total += len(chunk)
            if total > MAX_BYTES:
                raise FetchError("response exceeds the size cap", reason="too_large")
            chunks.append(chunk)
        return b"".join(chunks)

    def _get(
        self,
        channel: str,
        url: str,
        *,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        backoff: tuple[float, ...] = HTTP_BACKOFF_S,
        tries: int | None = None,
        accept_304: bool = False,
    ) -> _Fetched:
        """One logical GET: paced, retried on 429/5xx/timeout, streamed under the cap.

        ``TimeoutException`` becomes ``FetchError("timeout")``, any other transport
        failure ``FetchError("unreachable")``, a final non-2xx
        ``FetchError("http_status")``.  Only ``429`` and ``5xx`` are retried.
        With *accept_304* (the ``check`` conditional GET) a ``304`` answer is
        returned with an empty body instead of failing with ``http_status``.
        """
        attempts = len(backoff) + 1 if tries is None else tries
        for attempt in range(attempts):
            self._pace(channel)
            try:
                with self._client.stream("GET", url, params=params, headers=headers) as response:
                    if response.status_code == 429 or response.status_code >= 500:
                        pending: str | None = f"HTTP {response.status_code}"
                    elif accept_304 and response.status_code == 304:
                        return _Fetched(
                            response.status_code,
                            response.headers,
                            str(response.url),
                            b"",
                        )
                    elif not response.is_success:
                        raise FetchError("request failed", reason="http_status")
                    else:
                        return _Fetched(
                            response.status_code,
                            response.headers,
                            str(response.url),
                            self._read_capped(response),
                        )
            except httpx.TimeoutException:
                pending = "timeout"
            except httpx.TransportError:
                pending = "unreachable"
            if attempt >= attempts - 1:
                if pending == "timeout":
                    raise FetchError("request timed out", reason="timeout") from None
                if pending == "unreachable":
                    raise FetchError("host unreachable", reason="unreachable") from None
                raise FetchError("request failed", reason="http_status") from None
            self._sleep(backoff[min(attempt, len(backoff) - 1)])
        raise AssertionError("unreachable")  # pragma: no cover

    # -- checks

    @staticmethod
    def _final_host(final_url: str) -> str:
        try:
            return (urlsplit(final_url).hostname or "").casefold()
        except ValueError:
            return ""

    def _check_final_host(self, entry: SourceEntry, final_url: str) -> None:
        """Refuse a fetch whose final host left the entry's registry hosts.

        ``efetch`` requests always go to the E-utilities host and glossary
        ``api`` requests always go to the webapis host, while the registry
        ``url`` holds the human-readable article/dictionary page — so those
        service hosts are allowed for their own acquisition (11-27: without
        this every real efetch/api fetch fails ``redirect_host``).
        """
        allowed = {
            self._final_host(url) for url in (entry.url, *entry.alt_urls) if url is not None
        }
        if entry.acquisition == "efetch":
            allowed.add(self._final_host(EFETCH_URL))
        elif entry.acquisition == "api":
            allowed.add(self._final_host(GLOSSARY_BASE))
        if self._final_host(final_url) not in allowed:
            raise FetchError("redirect left the registry hosts", reason="redirect_host")

    # -- content expectations (bs4 imported lazily; the http path calls this
    # before staging so a bot wall never becomes a pin)

    @staticmethod
    def _expected_selector(entry: SourceEntry) -> str:
        html = entry.html
        if html is not None and html.main_selector:
            return html.main_selector
        profile = html.profile if html is not None else "generic"
        return _PROFILE_MARKERS[profile]

    def check_expected_content(self, entry: SourceEntry, body: bytes) -> None:
        """Refuse a bot wall or a page missing its main-content marker.

        A challenge ``<title>`` raises first (bot walls answer 200 with a valid
        content type); then the profile's marker — the entry's explicit
        ``main_selector`` or the profile default — must match, else
        ``FetchError("unexpected_content")`` (11-01 row Q4 = ``q4-unexpected``).
        """
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(body, "lxml")
        title = soup.title.string if soup.title is not None and soup.title.string else ""
        if any(pattern in title for pattern in _CHALLENGE_TITLE_PATTERNS):
            raise FetchError("bot wall or challenge page", reason="unexpected_content")
        if soup.select_one(self._expected_selector(entry)) is None:
            raise FetchError("expected content marker missing", reason="unexpected_content")

    # -- staging

    def stage(
        self,
        entry: SourceEntry,
        method: str,
        body: bytes,
        *,
        url: str,
        final_url: str,
        status: int,
        headers: httpx.Headers,
        file_name: str | None = None,
    ) -> StagedFetch:
        """Write *body* plus its ``fetch.json`` record into ignored staging.

        The directory is ``staging/<source_id>/<UTC ts>/``; the guard runs before
        any write, and both files land atomically.  ``fetch.json`` carries the
        D-18 keys; the NCBI credentials travel only as request parameters and are
        never recorded here.
        """
        moment = self._now()
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
        moment = moment.astimezone(UTC)
        stamp = moment.strftime("%Y-%m-%dT%H%M%SZ")
        retrieved = moment.strftime("%Y-%m-%dT%H:%M:%SZ")
        root: Path = self._settings.knowledge_data_dir / "staging"
        directory = ensure_within(root, root / entry.source_id / stamp)
        name = file_name or _FILE_NAME[method]
        digest = sha256_hex(body)
        record: dict[str, Any] = {
            "source_id": entry.source_id,
            "method": method,
            "url": url,
            "final_url": _scrub_credentials(final_url),
            "http_status": status,
            "headers": {
                "etag": headers.get("etag"),
                "last_modified": headers.get("last-modified"),
                "content_type": headers.get("content-type"),
            },
            "retrieved_at": retrieved,
            "sha256": digest,
            "bytes": len(body),
            "tool_version": TOOL_VERSION,
        }
        content_path = directory / name
        record_path = directory / "fetch.json"
        ensure_gitignored(content_path)
        ensure_gitignored(record_path)
        atomic_write_bytes(content_path, body)
        atomic_write_bytes(record_path, canonical_json_line(record))
        logger.info("staged fetch: method=%s status=%d bytes=%d", method, status, len(body))
        return StagedFetch(
            source_id=entry.source_id,
            ts=stamp,
            staging_dir=directory,
            file_name=name,
            sha256=digest,
            bytes=len(body),
            fetch_json=record,
        )

    # -- http

    def fetch_http(self, entry: SourceEntry) -> StagedFetch:
        """Fetch one ``http`` entry (expects ``text/html``) into staging."""
        if entry.url is None:
            raise ConfigError("entry has no url", reason="invalid_value")
        fetched = self._get("http", entry.url)
        self._check_final_host(entry, fetched.url)
        content_type = fetched.headers.get("content-type", "").split(";")[0].strip().lower()
        if content_type != "text/html":
            raise FetchError("unexpected content type", reason="content_type")
        self.check_expected_content(entry, fetched.body)
        return self.stage(
            entry,
            "http",
            fetched.body,
            url=entry.url,
            final_url=fetched.url,
            status=fetched.status,
            headers=fetched.headers,
        )

    # -- efetch

    def refetch_efetch(self, entry: SourceEntry) -> _EfetchRefetch:
        """Re-fetch one ``efetch`` entry without staging (shared by fetch and check).

        The request carries the NCBI ``tool``/``email``/``api_key`` only as
        parameters; the response is accepted only as genuine JATS for the
        requested PMCID with a ``<body>`` and at least one licence URL.
        """
        identifiers = entry.identifiers
        pmcid = identifiers.pmcid if identifiers is not None else None
        if pmcid is None or _PMCID_RE.fullmatch(pmcid) is None:
            raise ConfigError("entry has no PMC id", reason="invalid_value")
        digits = pmcid.upper().removeprefix("PMC")
        params = {"db": "pmc", "id": digits, "retmode": "xml"}
        if self._settings.ncbi_tool:
            params["tool"] = self._settings.ncbi_tool
        if self._settings.ncbi_email:
            params["email"] = self._settings.ncbi_email
        if self._settings.ncbi_api_key:
            params["api_key"] = self._settings.ncbi_api_key
        fetched = self._get("efetch", EFETCH_URL, params=params)
        self._check_final_host(entry, fetched.url)
        article = _jats.parse_jats_article(fetched.body)
        if f"PMC{digits}" not in _jats.jats_pmcids(article):
            raise FetchError("response is not the requested article", reason="not_jats")
        if article.find("body") is None:
            raise FetchError("response has no article body", reason="not_jats")
        licence_urls = _jats.jats_licence_urls(article)
        if not licence_urls:
            raise FetchError("response carries no licence", reason="licence_missing")
        return _EfetchRefetch(
            body=fetched.body,
            recorded_url=f"{EFETCH_URL}?db=pmc&id={digits}&retmode=xml",
            final_url=fetched.url,
            status=fetched.status,
            headers=fetched.headers,
            file_name=f"PMC{digits}.xml",
            licence_urls=licence_urls,
        )

    def fetch_efetch(self, entry: SourceEntry) -> StagedFetch:
        """Fetch one ``efetch`` entry (a PMC JATS article) into staging.

        The recorded URL is the bare ``db=pmc&id=<digits>&retmode=xml`` form, so
        the operator's credentials never reach ``fetch.json``.
        """
        refetched = self.refetch_efetch(entry)
        return self.stage(
            entry,
            "efetch",
            refetched.body,
            url=refetched.recorded_url,
            final_url=refetched.final_url,
            status=refetched.status,
            headers=refetched.headers,
            file_name=refetched.file_name,
        )

    # -- glossary api

    def _glossary_json(self, fetched: _Fetched, what: str) -> Any:
        try:
            return json.loads(fetched.body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise FetchError(
                f"glossary {what} is not JSON", reason="http_status"
            ) from None

    def refetch_glossary(self, entry: SourceEntry) -> _GlossaryRefetch:
        """Rebuild one ``api`` entry's canonical bundle without staging.

        Each ``api.terms`` item is searched with ``matchType=Begins``, picked by
        exact name and fetched by id; the bundle keeps ``definition.text`` only
        and sorts by ``term_id``.  No exact match raises
        ``FetchError("http_status")`` with detail ``term_not_found:<term>``.
        """
        api = entry.api
        if api is None or not api.terms:
            raise ConfigError("entry has no glossary terms", reason="invalid_value")
        terms: list[dict[str, str]] = []
        search_url: str | None = None
        final_url = ""
        status = 0
        headers: httpx.Headers = httpx.Headers()
        for item in api.terms:
            search = (
                f"{GLOSSARY_BASE}/Terms/search/{api.dictionary}/{api.audience}/"
                f"{api.language}/{quote(item.term)}?matchType=Begins&size=10"
            )
            found = self._get("api", search, backoff=GLOSSARY_BACKOFF_S, tries=5)
            if search_url is None:
                search_url = search
            self._check_final_host(entry, found.url)
            payload = self._glossary_json(found, "search response")
            results = payload.get("results", payload) if isinstance(payload, dict) else payload
            if not isinstance(results, list):
                raise FetchError("glossary search is not a list", reason="http_status")
            pick = next((r for r in results if r.get("termName") == item.term), None)
            if pick is None:
                raise FetchError(
                    "glossary term not found", reason="http_status",
                    detail=f"term_not_found:{item.term}",
                )
            detail_url = (
                f"{GLOSSARY_BASE}/Terms/{api.dictionary}/{api.audience}/"
                f"{api.language}/{quote(str(pick.get('termId')))}"
            )
            detail = self._get("api", detail_url, backoff=GLOSSARY_BACKOFF_S, tries=5)
            self._check_final_host(entry, detail.url)
            record = self._glossary_json(detail, "term response")
            if not isinstance(record, dict):
                raise FetchError("glossary term is not an object", reason="http_status")
            definition = record.get("definition", {})
            terms.append(
                {
                    "term_id": str(pick.get("termId")),
                    "term_name": str(pick.get("termName")),
                    "definition_text": str(definition.get("text", "")),
                    "api_url": detail.url,
                }
            )
            final_url = detail.url
            status = detail.status
            headers = detail.headers
        terms.sort(key=lambda term: term["term_id"])
        bundle = {
            "schema": GLOSSARY_SCHEMA,
            "dictionary": api.dictionary,
            "audience": api.audience,
            "language": api.language,
            "terms": terms,
        }
        assert search_url is not None  # api.terms is non-empty, so the loop ran
        return _GlossaryRefetch(
            bundle=canonical_json_line(bundle),
            search_url=search_url,
            final_url=final_url,
            status=status,
            headers=headers,
        )

    def fetch_glossary(self, entry: SourceEntry) -> StagedFetch:
        """Fetch one ``api`` entry (NCI glossary terms) as a canonical bundle."""
        refetched = self.refetch_glossary(entry)
        return self.stage(
            entry,
            "api",
            refetched.bundle,
            url=refetched.search_url,
            final_url=refetched.final_url,
            status=refetched.status,
            headers=refetched.headers,
            file_name="terms.json",
        )

    # -- dispatch

    def fetch_source(self, entry: SourceEntry) -> StagedFetch:
        """Fetch one entry by its acquisition; manual/repo entries are refused."""
        if entry.acquisition == "http":
            return self.fetch_http(entry)
        if entry.acquisition == "efetch":
            return self.fetch_efetch(entry)
        if entry.acquisition == "api":
            return self.fetch_glossary(entry)
        raise ConfigError(
            "entry is not automatically fetchable",
            reason="invalid_value",
            detail="not_auto_fetchable",
        )


#: Acquisitions :func:`fetch_all_auto` stages; manual and repo need a curator.
_AUTO_ACQUISITIONS = ("http", "efetch", "api")


def fetch_all_auto(
    registry: Registry, *, fetcher: Fetcher | None = None
) -> list[FetchOutcome]:
    """Stage every non-excluded ``http``/``efetch``/``api`` entry of *registry*.

    One outcome per staged source; a failure is recorded on its row (error code
    and reason) without stopping the others.  Without *fetcher* the settings
    come from the environment.
    """
    own = fetcher if fetcher is not None else Fetcher(KnowledgeSettings.from_env())
    outcomes: list[FetchOutcome] = []
    for entry in registry.entries:
        if entry.status == "excluded" or entry.acquisition not in _AUTO_ACQUISITIONS:
            continue
        try:
            staged = own.fetch_source(entry)
        except KnowledgeError as exc:
            outcomes.append(
                FetchOutcome(entry.source_id, False, None, exc.error_code, exc.reason)
            )
        except Exception:  # noqa: BLE001 - one bad source never stops the batch
            logger.error("fetch failed: source error", exc_info=True)
            outcomes.append(FetchOutcome(entry.source_id, False, None, "internal_error", None))
        else:
            outcomes.append(FetchOutcome(entry.source_id, True, staged, None, None))
    return outcomes


# ------------------------------------------------------------------ check (D-20)

#: Every state ``sources check`` may report for one source (never anything else).
CHECK_STATES = ("unchanged", "changed", "retracted", "correction_notice", "overdue", "unreachable")


def classify_epmc(result: dict) -> str:
    """The D-20 publication state of one Europe PMC ``result`` (RESEARCH Code Example 4).

    Case-insensitive: a ``Retracted Publication`` pubType or a ``Retraction in``
    comment is ``"retracted"``; an ``Erratum in`` / ``Correction in`` /
    ``Expression of concern in`` comment is ``"correction_notice"``; anything
    else — including missing lists — is ``"unchanged"``.
    """
    raw_types = (result.get("pubTypeList") or {}).get("pubType") or []
    if isinstance(raw_types, str):
        raw_types = [raw_types]
    pub_types = {str(item).casefold() for item in raw_types if isinstance(item, str)}
    raw_cc = (result.get("commentCorrectionList") or {}).get("commentCorrection") or []
    if isinstance(raw_cc, dict):
        raw_cc = [raw_cc]
    cc_types = {
        str(item.get("type", "")).casefold() for item in raw_cc if isinstance(item, dict)
    }
    if "retracted publication" in pub_types or "retraction in" in cc_types:
        return "retracted"
    if cc_types & {"erratum in", "correction in", "expression of concern in"}:
        return "correction_notice"
    return "unchanged"


class CheckResult(NamedTuple):
    """One row of :func:`check_source`: the state, a machine detail and a staging.

    *staged* is set only when ``write_staging`` staged fresh bytes for a changed
    ``http``/``efetch``/``api`` source; ``check`` never writes ``raw/``, the lock
    or the registry (T-11-49).
    """

    source_id: str
    state: str
    detail: str
    staged: StagedFetch | None


def _query_epmc_state(fetcher: Fetcher, entry: SourceEntry) -> str | None:
    """The Europe PMC publication state for an efetch *entry*, or ``None`` when unknown.

    Queried only for efetch sources with a pmcid
    (``search?query=PMCID:<id>&resultType=core&format=json``); the EBI host joins
    the redirect-host allowlist for this request only.  Any failure (transport,
    redirect, unexpected shape) degrades to ``None`` — the sha/licence compare
    still reports, so a down Europe PMC never hides an upstream change.
    """
    identifiers = entry.identifiers
    pmcid = identifiers.pmcid if identifiers is not None else None
    if pmcid is None or _PMCID_RE.fullmatch(pmcid) is None:
        return None
    params = {"query": f"PMCID:{pmcid.upper()}", "resultType": "core", "format": "json"}
    try:
        fetched = fetcher._get("efetch", EUROPE_PMC_SEARCH, params=params)
    except FetchError:
        logger.warning("check: Europe PMC lookup failed; continuing without it")
        return None
    allowed = (urlsplit(EUROPE_PMC_SEARCH).hostname or "").casefold()
    if Fetcher._final_host(fetched.url) != allowed:
        logger.warning("check: Europe PMC left its host; continuing without it")
        return None
    try:
        payload = json.loads(fetched.body.decode("utf-8"))
        results = (payload.get("resultList") or {}).get("result") or []
        if not isinstance(results, list) or not results or not isinstance(results[0], dict):
            return None
        state = classify_epmc(results[0])
    except (ValueError, UnicodeDecodeError, AttributeError):
        return None
    return state if state != "unchanged" else None


def _pinned_raw_bytes(fetcher: Fetcher, source_id: str, pin: Pin) -> bytes | None:
    """The pinned raw bytes, or ``None`` when they are unusable.

    ``check`` degrades to a plain ``sha_changed`` without the licence compare
    rather than failing: a missing or inconsistent local raw is ``verify``'s
    job, while ``changed`` is the conservative state that triggers re-review.
    """
    root: Path = fetcher._settings.knowledge_data_dir / "raw"
    try:
        candidate = ensure_within(root, root / source_id / pin.source_version / pin.raw_file)
        if not candidate.is_file() or candidate.is_symlink():
            return None
        data = candidate.read_bytes()
    except (OSError, ConfigError, ValueError):
        logger.warning("check: pinned raw unreadable; licence compare skipped")
        return None
    if sha256_hex(data) != pin.sha256:
        logger.warning("check: pinned raw does not match the pin; licence compare skipped")
        return None
    return data


def _check_efetch(
    fetcher: Fetcher, entry: SourceEntry, pin: Pin, *, write_staging: bool
) -> CheckResult:
    """The ``efetch`` branch: re-fetch, licence-set compare, Europe PMC classification.

    A retraction or correction notice wins over a byte change (T-11-50); a
    changed body whose JATS licence set differs reports ``licence_changed``.
    """
    refetched = fetcher.refetch_efetch(entry)
    epmc_state = _query_epmc_state(fetcher, entry)
    if sha256_hex(refetched.body) == pin.sha256:
        if epmc_state == "retracted":
            return CheckResult(entry.source_id, "retracted", "europepmc_retracted", None)
        if epmc_state == "correction_notice":
            return CheckResult(
                entry.source_id, "correction_notice", "europepmc_correction", None
            )
        return CheckResult(entry.source_id, "unchanged", "same_sha", None)
    detail = "sha_changed"
    old_bytes = _pinned_raw_bytes(fetcher, entry.source_id, pin)
    if old_bytes is not None:
        try:
            old_urls = set(_jats.jats_licence_urls(_jats.parse_jats_article(old_bytes)))
        except FetchError:
            old_urls = None
        if old_urls is not None and old_urls != set(refetched.licence_urls):
            detail = "licence_changed"
    staged: StagedFetch | None = None
    if write_staging:
        staged = fetcher.stage(
            entry,
            "efetch",
            refetched.body,
            url=refetched.recorded_url,
            final_url=refetched.final_url,
            status=refetched.status,
            headers=refetched.headers,
            file_name=refetched.file_name,
        )
    if epmc_state == "retracted":
        return CheckResult(entry.source_id, "retracted", "europepmc_retracted", staged)
    if epmc_state == "correction_notice":
        return CheckResult(
            entry.source_id, "correction_notice", "europepmc_correction", staged
        )
    return CheckResult(entry.source_id, "changed", detail, staged)


def _check_api(
    fetcher: Fetcher, entry: SourceEntry, pin: Pin, *, write_staging: bool
) -> CheckResult:
    """The ``api`` branch: re-fetch the glossary bundle, then a sha compare."""
    refetched = fetcher.refetch_glossary(entry)
    if sha256_hex(refetched.bundle) == pin.sha256:
        return CheckResult(entry.source_id, "unchanged", "same_sha", None)
    staged: StagedFetch | None = None
    if write_staging:
        staged = fetcher.stage(
            entry,
            "api",
            refetched.bundle,
            url=refetched.search_url,
            final_url=refetched.final_url,
            status=refetched.status,
            headers=refetched.headers,
            file_name="terms.json",
        )
    return CheckResult(entry.source_id, "changed", "sha_changed", staged)


def _coerce_now(now: datetime | Callable[[], datetime] | None) -> datetime:
    """*now* as an aware UTC datetime (a datetime, a callable, or ``None`` for now)."""
    moment = now() if callable(now) else now
    if moment is None:
        return datetime.now(UTC)
    if moment.tzinfo is None:
        return moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC)


def _check_manual(entry: SourceEntry, pin: Pin, *, now: datetime | Callable[[], datetime] | None) -> CheckResult:
    """The ``manual``/``repo`` branch: re-acquire by hand, overdue past the cadence.

    No network is touched.  Without a ``refetch`` cadence the source can never
    be overdue; both states carry the hand-acquisition detail.
    """
    try:
        retrieved = datetime.fromisoformat(pin.retrieved_at.replace("Z", "+00:00"))
    except ValueError:
        raise ConfigError(
            "pin retrieved_at is not a UTC timestamp", reason="invalid_value"
        ) from None
    if retrieved.tzinfo is None:
        retrieved = retrieved.replace(tzinfo=UTC)
    cadence = entry.refetch.cadence_days if entry.refetch is not None else None
    if cadence is not None and (_coerce_now(now) - retrieved).days > cadence:
        return CheckResult(
            entry.source_id, "overdue", "re-acquire by hand; past refetch cadence", None
        )
    return CheckResult(entry.source_id, "unchanged", "re-acquire by hand", None)


def _check_http(
    fetcher: Fetcher, entry: SourceEntry, pin: Pin, *, write_staging: bool
) -> CheckResult:
    """The ``http`` branch: conditional GET, then a sha compare (RESEARCH Pitfall 5).

    ``If-None-Match``/``If-Modified-Since`` come from the pin; ``304`` is
    ``unchanged`` without reading a body.  A ``200`` whose sha equals the pin is
    ``unchanged``; any other accepted body is ``changed`` (different raw bytes,
    not necessarily different content — ``diff`` decides re-review).
    """
    if entry.url is None:
        raise ConfigError("entry has no url", reason="invalid_value")
    conditional: dict[str, str] = {}
    if pin.etag:
        conditional["If-None-Match"] = pin.etag
    if pin.http_last_modified:
        conditional["If-Modified-Since"] = pin.http_last_modified
    fetched = fetcher._get("http", entry.url, headers=conditional or None, accept_304=True)
    fetcher._check_final_host(entry, fetched.url)
    if fetched.status == 304:
        return CheckResult(entry.source_id, "unchanged", "not_modified", None)
    content_type = fetched.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type != "text/html":
        raise FetchError("unexpected content type", reason="content_type")
    fetcher.check_expected_content(entry, fetched.body)
    if sha256_hex(fetched.body) == pin.sha256:
        return CheckResult(entry.source_id, "unchanged", "same_sha", None)
    staged: StagedFetch | None = None
    if write_staging:
        staged = fetcher.stage(
            entry,
            "http",
            fetched.body,
            url=entry.url,
            final_url=fetched.url,
            status=fetched.status,
            headers=fetched.headers,
        )
    return CheckResult(entry.source_id, "changed", "sha_changed", staged)


#: Fetch failures that mean "upstream could not be reached" (a reported state);
#: any other :class:`FetchError` is a loud failure of the check itself.
_UNREACHABLE_REASONS = frozenset({"http_status", "timeout", "unreachable"})


def check_source(
    fetcher: Fetcher,
    registry: Registry,
    source_id: str,
    *,
    write_staging: bool = False,
    now: datetime | Callable[[], datetime] | None = None,
) -> CheckResult:
    """Report whether the pinned *source_id* changed upstream (D-20, never automatic).

    The pinned ``raw/`` file, the lock and the registry are only read, never
    written; with *write_staging* a changed ``http``/``efetch``/``api`` source is
    staged exactly like :meth:`Fetcher.stage` from a ``fetch``.  Transport
    failures (``http_status``/``timeout``/``unreachable``) become the
    ``unreachable`` state so ``check --all`` still checks the other sources;
    any other failure propagates.  *now* (a datetime, a callable or ``None``
    for UTC now) drives only the manual/repo overdue comparison.
    """
    entry = registry.get(source_id)
    if entry is None:
        raise RegistryError([RegistryIssue("lock_invalid", None, f"/pins/{source_id}")])
    if entry.status == "excluded":
        raise ConfigError("entry is excluded", reason="invalid_value")
    pin = registry.pin(source_id)
    if pin is None:
        raise RegistryError([RegistryIssue("lock_invalid", source_id, f"/pins/{source_id}")])
    try:
        if entry.acquisition == "http":
            return _check_http(fetcher, entry, pin, write_staging=write_staging)
        if entry.acquisition == "efetch":
            return _check_efetch(fetcher, entry, pin, write_staging=write_staging)
        if entry.acquisition == "api":
            return _check_api(fetcher, entry, pin, write_staging=write_staging)
        if entry.acquisition in ("manual", "repo"):
            return _check_manual(entry, pin, now=now)
        raise ConfigError(
            "check is not supported for this acquisition",
            reason="invalid_value",
            detail=f"unsupported_acquisition:{entry.acquisition}",
        )
    except FetchError as exc:
        if exc.reason in _UNREACHABLE_REASONS:
            return CheckResult(source_id, "unreachable", exc.reason or "unreachable", None)
        raise


# ------------------------------------------------------------------ pin + verify


class PinCheck(NamedTuple):
    """One row of :func:`verify_pins`: the re-hash outcome for a pinned raw file."""

    source_id: str
    ok: bool
    reason: str | None
    expected_sha256: str | None
    actual_sha256: str | None


#: ``YYYY-MM-DD`` for manual ``--retrieved-at`` (stored as ``<date>T00:00:00Z``).
_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")

#: UTC timestamps (``retrieved_at``/``pinned_at``); mirrors the V12 format rule.
_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|\+00:00)$")

#: Concurrent pins serialize on this file under the raw root (D-19 edge: wait
#: at most 60 s, then ``LockBusyError`` → ``lock_busy``, exit 4).  A module
#: constant (not a parameter) so the must_haves ``pin_file`` signature is exact;
#: tests patch it to 0 for the busy path.
_PIN_LOCK_NAME = ".lock-pin"
_PIN_LOCK_TIMEOUT_S = 60.0


def _utcnow() -> datetime:
    """Now in UTC (an indirection so tests can pin time without subprocesses)."""
    return datetime.now(UTC)


def _pinned_at_iso(pinned_at: datetime | None) -> str:
    """*pinned_at* (or now) as ``YYYY-MM-DDTHH:MM:SSZ``; naive means UTC."""
    moment = pinned_at if pinned_at is not None else _utcnow()
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _retrieved_at_iso(method: str, retrieved_at: str) -> str:
    """Validate *retrieved_at*: ``YYYY-MM-DD`` for manual pins, UTC ISO otherwise."""
    if method == "manual":
        match = _DATE_RE.fullmatch(retrieved_at)
        if match is None:
            raise ConfigError("retrieved_at must be YYYY-MM-DD", reason="invalid_value")
        try:
            date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            raise ConfigError("retrieved_at must be YYYY-MM-DD", reason="invalid_value") from None
        return f"{retrieved_at}T00:00:00Z"
    if _UTC_RE.fullmatch(retrieved_at) is None:
        raise ConfigError("retrieved_at must be a UTC timestamp", reason="invalid_value")
    try:
        datetime.fromisoformat(retrieved_at)
    except ValueError:
        raise ConfigError("retrieved_at must be a UTC timestamp", reason="invalid_value") from None
    return retrieved_at


def _write_lock(knowledge_dir: Path | str, lockfile: LockFile) -> Path:
    """Rewrite ``sources.lock.yaml`` atomically with keys sorted (D-11, D-19).

    One current pin per source: callers replace the dict entry, this writer only
    serialises.  Dumping with ``sort_keys=True`` makes a rewrite of an unchanged
    lock byte-identical, so the idempotent pin path is observable.
    """
    path = Path(knowledge_dir) / "sources.lock.yaml"
    payload = yaml.safe_dump(
        lockfile.model_dump(), sort_keys=True, allow_unicode=True
    ).encode("utf-8")
    atomic_write_bytes(path, payload)
    return path


def _resolve_payload(
    method: str,
    file: Path | str | None,
    staged_fetch: StagedFetch | None,
) -> tuple[Path, StagedFetch | None]:
    """The payload path for a pin: staging moves into place, manual/repo copies."""
    if staged_fetch is not None:
        if file is None:
            payload = staged_fetch.staging_dir / staged_fetch.file_name
        else:
            payload = Path(file)
        if method != staged_fetch.fetch_json.get("method"):
            raise ConfigError("pin method does not match the staged fetch", reason="invalid_value")
        return payload, staged_fetch
    if file is None:
        raise ConfigError("pin needs a file or a staged fetch", reason="invalid_value")
    return Path(file), None


def _clean_stale_tmp(raw_root: Path) -> None:
    """Remove interrupted ``.tmp-*`` publish dirs anywhere under the raw root.

    A pin publishes its version dir by renaming a complete ``.tmp-<8hex>`` dir;
    a crash before the rename leaves a ``.tmp-*`` dir that ``verify`` ignores and
    the next pin (for any source) removes here.  Only directories are removed and
    symlinks are never followed.
    """
    if not raw_root.is_dir():
        return
    for candidate in sorted(raw_root.rglob(".tmp-*")):
        if candidate.is_symlink() or not candidate.is_dir():
            continue
        try:
            candidate.relative_to(raw_root)
        except ValueError:  # pragma: no cover - rglob stays under the root
            continue
        shutil.rmtree(candidate, ignore_errors=True)


def _pin_entry(loaded: Registry, source_id: str) -> SourceEntry:
    """The pinnable entry: unknown and excluded sources are refused (V12)."""
    entry = loaded.get(source_id)
    if entry is None:
        raise RegistryError([RegistryIssue("lock_invalid", None, f"/pins/{source_id}")])
    if entry.status == "excluded":
        raise RegistryError([RegistryIssue("lock_invalid", source_id, f"/pins/{source_id}")])
    if entry.source_version is None:
        raise ConfigError("entry has no source_version", reason="invalid_value")
    return entry


def _build_pin(
    *,
    source_id: str,
    entry: SourceEntry,
    method: str,
    file: Path | str | None,
    staged_fetch: StagedFetch | None,
    pinned_by: str,
    retrieved_at: str,
    acquired_by: str | None,
    acquired_from_url: str | None,
    original_file: Path | str | None,
    pinned_iso: str,
) -> tuple[Pin, Path, StagedFetch | None, dict[str, Any]]:
    """Read-only pin construction: payload bytes, fetch record and the new Pin.

    Reads files but writes nothing, so every refusal (bad method, unreadable
    file, V12 host rule) changes nothing on disk.  Returns the Pin, the payload
    path, the staged fetch (if any) and the fetch record for the raw
    ``fetch.json``.
    """
    payload_path, staged = _resolve_payload(method, file, staged_fetch)
    try:
        payload_bytes = payload_path.read_bytes()
    except OSError:
        raise ConfigError("pin file not readable", reason="invalid_value") from None
    digest = sha256_hex(payload_bytes)
    original_sha: str | None = None
    if original_file is not None:
        try:
            original_sha = sha256_hex(Path(original_file).read_bytes())
        except OSError:
            raise ConfigError("original file not readable", reason="invalid_value") from None
    if staged is not None:
        record = staged.fetch_json
        if digest != staged.sha256 or digest != record.get("sha256"):
            raise ConfigError(
                "staged payload does not match its fetch record", reason="invalid_value"
            )
        url = record.get("url")
        final_url = record.get("final_url")
        headers = record.get("headers") or {}
        raw_name = staged.file_name
        fetch_record = dict(record)
        retrieved_iso = _retrieved_at_iso(method, str(record.get("retrieved_at")))
        http_last_modified = headers.get("last_modified")
        etag = headers.get("etag")
        content_type = headers.get("content_type")
    else:
        raw_name = payload_path.name
        url = acquired_from_url if method == "manual" else None
        final_url = None
        http_last_modified = None
        etag = None
        content_type = None
        retrieved_iso = _retrieved_at_iso(method, retrieved_at)
        fetch_record = {
            "source_id": source_id,
            "method": method,
            "url": url,
            "final_url": final_url,
            "http_status": None,
            "headers": {"etag": None, "last_modified": None, "content_type": None},
            "retrieved_at": retrieved_iso,
            "sha256": digest,
            "bytes": len(payload_bytes),
            "tool_version": TOOL_VERSION,
            "acquired_by": acquired_by,
            "pinned_by": pinned_by,
            "pinned_at": pinned_iso,
            "original_sha256": original_sha,
        }

    pin = Pin(
        source_version=entry.source_version,
        method=method,  # type: ignore[arg-type] - membership in ACQUISITIONS checked by the caller
        url=url,
        final_url=final_url,
        acquired_from_url=acquired_from_url,
        raw_file=raw_name,
        sha256=digest,
        bytes=len(payload_bytes),
        retrieved_at=retrieved_iso,
        http_last_modified=http_last_modified,
        etag=etag,
        content_type=content_type,
        acquired_by=acquired_by,
        pinned_by=pinned_by,
        pinned_at=pinned_iso,
        original_sha256=original_sha,
    )
    pin_issues = registry_mod._check_pin(source_id, pin, entry)
    if pin_issues:
        raise RegistryError(pin_issues)
    return pin, payload_path, staged, fetch_record


def pin_file(
    knowledge_dir: Path | str,
    source_id: str,
    file: Path | str | None,
    *,
    method: str,
    pinned_by: str,
    retrieved_at: str,
    raw_root: Path | str,
    acquired_by: str | None = None,
    acquired_from_url: str | None = None,
    original_file: Path | str | None = None,
    staged_fetch: StagedFetch | None = None,
    allow_fixtures: bool = False,
    pinned_at: datetime | None = None,
) -> Pin:
    """Promote one payload file into an immutable raw version and rewrite the lock.

    The file lands at ``raw_root/<source_id>/<source_version>/<raw_file basename>``
    (moved for staging, copied for manual/repo), ``fetch.json`` beside it, then
    ``sources.lock.yaml`` is rewritten atomically with keys sorted and exactly one
    current pin per source (D-11, D-19, D-37).  ``pinned_at`` defaults to now in
    UTC and is injectable so synthetic pins are byte-reproducible.

    A manual pin needs ``acquired_by`` and a ``YYYY-MM-DD`` ``retrieved_at``
    (stored as ``<date>T00:00:00Z``); ``original_file`` (the curator's ``.doc``
    before conversion) is hashed into ``original_sha256``.  A repo pin copies the
    given file (the CLI resolves ``--from-repo`` to the entry's ``repo_file`` for
    first-party entries only).  The V12 host rules run on the new pin before
    anything is written; concurrent pins serialize on ``raw_root/.lock-pin``.

    An existing version directory holding different bytes raises
    :class:`~wsi_ai.knowledge.errors.RawIntegrityError` (``raw_version_conflict``)
    and changes nothing; the same bytes are an idempotent no-op that still
    rewrites an identical lock (byte-equal before/after).
    """
    knowledge_path = Path(knowledge_dir)
    raw_path = Path(raw_root)
    if not raw_path.is_absolute():
        raise ConfigError("raw root must be absolute", reason="unsafe_path")
    if method not in registry_mod.ACQUISITIONS:
        raise ConfigError("unknown pin method", reason="invalid_value")
    pinned_iso = _pinned_at_iso(pinned_at)

    def build(loaded: Registry) -> tuple[Pin, Path, StagedFetch | None, dict[str, Any]]:
        entry = _pin_entry(loaded, source_id)
        return _build_pin(
            source_id=source_id,
            entry=entry,
            method=method,
            file=file,
            staged_fetch=staged_fetch,
            pinned_by=pinned_by,
            retrieved_at=retrieved_at,
            acquired_by=acquired_by,
            acquired_from_url=acquired_from_url,
            original_file=original_file,
            pinned_iso=pinned_iso,
        )

    # Phase A -- read-only validation.  Every refusal below happens before the
    # pin lock is touched, so a refusal writes nothing, not even the raw root.
    # Missing pins are tolerated: the pin being written creates one (11-15).
    loaded = registry_mod.load_registry(
        knowledge_path, allow_fixtures=allow_fixtures, allow_missing_pins=True
    )
    build(loaded)

    # Phase B -- serialized mutation.  The lock is reloaded under the pin lock:
    # trusting the phase-A read would let two concurrent pins read the same
    # pins and overwrite each other (lost update).
    guard = FileLock(raw_path / _PIN_LOCK_NAME)
    guard.acquire(timeout_s=_PIN_LOCK_TIMEOUT_S)
    try:
        fresh = registry_mod.load_registry(
            knowledge_path, allow_fixtures=allow_fixtures, allow_missing_pins=True
        )
        fresh_entry = _pin_entry(fresh, source_id)
        assert fresh_entry.source_version is not None  # checked by _pin_entry
        pin, payload_path, staged, fetch_record = build(fresh)
        _clean_stale_tmp(raw_path)
        version_dir = ensure_within(raw_path, raw_path / source_id / fresh_entry.source_version)
        existing = version_dir / pin.raw_file
        if existing.is_file() and sha256_hex(existing.read_bytes()) == pin.sha256:
            existing_pin = fresh.lock.pins.get(source_id)
            if existing_pin is not None and existing_pin.sha256 == pin.sha256:
                _write_lock(knowledge_path, fresh.lock)
                return existing_pin
        if version_dir.is_dir() or existing.exists():
            raise RawIntegrityError(
                "raw version exists with different bytes (raw_version_conflict)",
                reason="raw_version_conflict",
            )

        tmp_dir = ensure_within(raw_path, version_dir.parent / f".tmp-{secrets.token_hex(4)}")
        tmp_dir.mkdir(parents=True, exist_ok=False)
        try:
            if staged is not None:
                shutil.move(str(payload_path), tmp_dir / pin.raw_file)
                staged_record = staged.staging_dir / "fetch.json"
                if staged_record.is_file():
                    shutil.move(str(staged_record), tmp_dir / "fetch.json")
                else:  # pragma: no cover - Fetcher.stage always writes fetch.json
                    atomic_write_bytes(tmp_dir / "fetch.json", canonical_json_line(fetch_record))
                try:
                    staged.staging_dir.rmdir()
                except OSError:
                    pass
            else:
                shutil.copy2(payload_path, tmp_dir / pin.raw_file)
                atomic_write_bytes(tmp_dir / "fetch.json", canonical_json_line(fetch_record))
            os.rename(tmp_dir, version_dir)
        except BaseException:
            shutil.rmtree(tmp_dir, ignore_errors=True)
            raise

        lock = fresh.lock.model_copy(deep=True)
        lock.pins[source_id] = pin
        _write_lock(knowledge_path, lock)
        return pin
    finally:
        guard.release()


def verify_pins(
    knowledge_dir: Path | str,
    raw_dirs: list[Path | str],
    *,
    source_id: str | None = None,
    allow_fixtures: bool = False,
) -> list[PinCheck]:
    """Re-hash every pinned raw file against the lock, read-only and offline (R-51).

    Each ``raw_dirs`` entry is an absolute raw root; the first root holding
    ``<source_id>/<source_version>/<raw_file>`` wins (default: the knowledge data
    dir's ``raw``).  Raw files are opened with ``open(path, "rb")`` only: no
    directory is created, nothing is written and no network call is made, so this
    works on a read-only mount.  Returns one :class:`PinCheck` per pin
    (``raw_missing`` / ``raw_sha_mismatch`` for failures); the CLI raises for the
    first failing pin while reporting all checks.
    """
    knowledge_path = Path(knowledge_dir)
    roots = [Path(candidate) for candidate in raw_dirs]
    loaded = registry_mod.load_registry(knowledge_path, allow_fixtures=allow_fixtures)
    if source_id is not None and source_id not in loaded.lock.pins:
        raise RegistryError([RegistryIssue("lock_invalid", None, f"/pins/{source_id}")])
    checks: list[PinCheck] = []
    for sid in sorted(loaded.lock.pins):
        if source_id is not None and sid != source_id:
            continue
        pin = loaded.lock.pins[sid]
        target: Path | None = None
        for root in roots:
            candidate = ensure_within(root, root / sid / pin.source_version / pin.raw_file)
            if candidate.is_file():
                target = candidate
                break
        if target is None:
            checks.append(PinCheck(sid, False, "raw_missing", pin.sha256, None))
            continue
        with open(target, "rb") as handle:
            actual = sha256_hex(handle.read())
        if actual != pin.sha256:
            checks.append(PinCheck(sid, False, "raw_sha_mismatch", pin.sha256, actual))
        else:
            checks.append(PinCheck(sid, True, None, pin.sha256, actual))
    return checks
