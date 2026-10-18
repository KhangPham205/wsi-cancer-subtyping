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

logger = logging.getLogger(__name__)

USER_AGENT = "wsi-cancer-subtyping-kb/1.0 (academic, non-commercial)"
MAX_BYTES = 10 * 2**20
HTTP_BACKOFF_S = (1.0, 2.0, 4.0)
GLOSSARY_BASE = "https://webapis.cancer.gov/glossary/v1"
GLOSSARY_BACKOFF_S = (1.0, 2.0, 4.0, 8.0, 16.0)
EFETCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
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
        backoff: tuple[float, ...] = HTTP_BACKOFF_S,
        tries: int | None = None,
    ) -> _Fetched:
        """One logical GET: paced, retried on 429/5xx/timeout, streamed under the cap.

        ``TimeoutException`` becomes ``FetchError("timeout")``, any other transport
        failure ``FetchError("unreachable")``, a final non-2xx
        ``FetchError("http_status")``.  Only ``429`` and ``5xx`` are retried.
        """
        attempts = len(backoff) + 1 if tries is None else tries
        for attempt in range(attempts):
            self._pace(channel)
            try:
                with self._client.stream("GET", url, params=params) as response:
                    if response.status_code == 429 or response.status_code >= 500:
                        pending: str | None = f"HTTP {response.status_code}"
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
        """Refuse a fetch whose final host left the entry's registry hosts."""
        allowed = {
            self._final_host(url) for url in (entry.url, *entry.alt_urls) if url is not None
        }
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

    def fetch_efetch(self, entry: SourceEntry) -> StagedFetch:
        """Fetch one ``efetch`` entry (a PMC JATS article) into staging.

        The request carries the NCBI ``tool``/``email``/``api_key`` only as
        parameters; the recorded URL is the bare ``db=pmc&id=<digits>&retmode=xml``
        form, so the operator's credentials never reach ``fetch.json``.  The
        response is accepted only as genuine JATS for the requested PMCID with a
        ``<body>`` and at least one licence URL.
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
        if not _jats.jats_licence_urls(article):
            raise FetchError("response carries no licence", reason="licence_missing")
        recorded = f"{EFETCH_URL}?db=pmc&id={digits}&retmode=xml"
        return self.stage(
            entry,
            "efetch",
            fetched.body,
            url=recorded,
            final_url=fetched.url,
            status=fetched.status,
            headers=fetched.headers,
            file_name=f"PMC{digits}.xml",
        )

    # -- glossary api

    def _glossary_json(self, fetched: _Fetched, what: str) -> Any:
        try:
            return json.loads(fetched.body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise FetchError(
                f"glossary {what} is not JSON", reason="http_status"
            ) from None

    def fetch_glossary(self, entry: SourceEntry) -> StagedFetch:
        """Fetch one ``api`` entry (NCI glossary terms) as a canonical bundle.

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
        return self.stage(
            entry,
            "api",
            canonical_json_line(bundle),
            url=search_url,
            final_url=final_url,
            status=status,
            headers=headers,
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
    """The payload path for a pin: staging moves, manual/repo copies (Task 2).

    The Task 1 tracer supports the staging path only; manual and repo pins land
    in Task 2, which also adds the V12 host rules, the pin lock and the stale
    ``.tmp-*`` cleanup.
    """
    if staged_fetch is not None:
        if file is None:
            payload = staged_fetch.staging_dir / staged_fetch.file_name
        else:
            payload = Path(file)
        if method != staged_fetch.fetch_json.get("method"):
            raise ConfigError("pin method does not match the staged fetch", reason="invalid_value")
        return payload, staged_fetch
    if method in ("manual", "repo"):
        raise ConfigError("manual and repo pins arrive in Task 2", reason="invalid_value")
    if file is None:
        raise ConfigError("pin needs a file or a staged fetch", reason="invalid_value")
    return Path(file), None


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

    An existing version directory holding different bytes raises
    :class:`~wsi_ai.knowledge.errors.RawIntegrityError` (``raw_version_conflict``)
    and changes nothing; the same bytes are an idempotent no-op that still
    rewrites an identical lock (Task 2 refines the same-bytes path; the tracer
    refuses any existing version directory).
    """
    _ = (acquired_by, acquired_from_url, original_file)
    knowledge_path = Path(knowledge_dir)
    raw_path = Path(raw_root)
    if not raw_path.is_absolute():
        raise ConfigError("raw root must be absolute", reason="unsafe_path")
    loaded = registry_mod.load_registry(knowledge_path, allow_fixtures=allow_fixtures)
    entry = loaded.get(source_id)
    if entry is None:
        raise RegistryError([RegistryIssue("lock_invalid", None, f"/pins/{source_id}")])
    if entry.status == "excluded":
        raise RegistryError([RegistryIssue("lock_invalid", source_id, f"/pins/{source_id}")])
    if entry.source_version is None:
        raise ConfigError("entry has no source_version", reason="invalid_value")

    payload_path, staged = _resolve_payload(method, file, staged_fetch)
    payload_bytes = payload_path.read_bytes()
    digest = sha256_hex(payload_bytes)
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
        fetch_record: dict[str, Any] = dict(record)
        retrieved_iso = _retrieved_at_iso(method, str(record.get("retrieved_at")))
        http_last_modified = headers.get("last_modified")
        etag = headers.get("etag")
        content_type = headers.get("content_type")
    else:  # pragma: no cover - manual/repo paths arrive in Task 2
        raise ConfigError("manual and repo pins arrive in Task 2", reason="invalid_value")

    version_dir = ensure_within(raw_path, raw_path / source_id / entry.source_version)
    existing = version_dir / raw_name
    if version_dir.is_dir() or existing.exists():
        raise RawIntegrityError(
            "raw version exists with different bytes (raw_version_conflict)",
            reason="raw_version_conflict",
        )

    tmp_dir = ensure_within(raw_path, version_dir.parent / f".tmp-{secrets.token_hex(4)}")
    tmp_dir.mkdir(parents=True, exist_ok=False)
    try:
        if staged is not None:
            shutil.move(str(payload_path), tmp_dir / raw_name)
            staged_record = staged.staging_dir / "fetch.json"
            if staged_record.is_file():
                shutil.move(str(staged_record), tmp_dir / "fetch.json")
            else:  # pragma: no cover - Fetcher.stage always writes fetch.json
                atomic_write_bytes(tmp_dir / "fetch.json", canonical_json_line(fetch_record))
            try:
                staged.staging_dir.rmdir()
            except OSError:
                pass
        else:  # pragma: no cover - manual/repo paths arrive in Task 2
            shutil.copy2(payload_path, tmp_dir / raw_name)
            atomic_write_bytes(tmp_dir / "fetch.json", canonical_json_line(fetch_record))
        os.rename(tmp_dir, version_dir)
    except BaseException:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise

    if method != entry.acquisition:
        raise RegistryError(
            [RegistryIssue("lock_invalid", source_id, f"/pins/{source_id}/method")]
        )

    pin = Pin(
        source_version=entry.source_version,
        method=method,
        url=url,
        final_url=final_url,
        raw_file=raw_name,
        sha256=digest,
        bytes=len(payload_bytes),
        retrieved_at=retrieved_iso,
        http_last_modified=http_last_modified,
        etag=etag,
        content_type=content_type,
        pinned_by=pinned_by,
        pinned_at=_pinned_at_iso(pinned_at),
    )
    lock = loaded.lock.model_copy(deep=True)
    lock.pins[source_id] = pin
    _write_lock(knowledge_path, lock)
    return pin


def verify_pins(
    knowledge_dir: Path | str,
    raw_dirs: list[Path | str],
    *,
    source_id: str | None = None,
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
    loaded = registry_mod.load_registry(knowledge_path)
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
