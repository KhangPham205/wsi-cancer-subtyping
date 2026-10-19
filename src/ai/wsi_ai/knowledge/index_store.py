"""Published RAG index writer, activator and public verifier (KB-05, D-36, D-39, D-40).

:func:`write_index_files` writes the four content files into a staging
directory; the builder adds ``corpus_report.json`` and the manifest.  Publication
is a single rename owned by :mod:`wsi_ai.knowledge.index_build` — never here.

:func:`activate_index` points ``active.json`` at one verified, policy-clean
index (tmp + ``os.replace`` under ``.lock-active``); fixture-bearing indexes
are refused in the production indexes dir and ``evalfixture_`` sources
everywhere (T-11-76), and unverified or audit-failing indexes never activate
(T-11-77).

:func:`verify_index` is the public collecting verifier: checks 1-2
(publication state), then the same :data:`SHARED_CHECKS
<wsi_ai.knowledge._index_checks.SHARED_CHECKS>` function objects the staged
validator runs, then 11 (live registry) and the live half of 12 (only when an
embedder is given).  Given a ``.tmp-*`` path or a ``verifying`` manifest it
reports check 1 or 2 and never ``ok`` (D-39).

:func:`prune_indexes` is the dry-run-by-default collector (D-40): it protects
the active, pinned, ``--protect``/``--protect-file``,
:func:`external_reference_ids
<wsi_ai.knowledge.index_refs.external_reference_ids>` and newest-kept ids,
and ``--clean-tmp`` reaps old ``.tmp-idx_*`` dirs and unheld ``.lock-*``
files (T-11-78).

``VerifyReport`` is defined in :mod:`wsi_ai.knowledge._index_checks` and
re-exported here; ``verify_staged_index`` is deliberately absent (R-46).
"""

from __future__ import annotations

import json
import os
import shutil
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any

import numpy as np
from pydantic import ValidationError

from wsi_ai.knowledge import _index_checks as _checks
from wsi_ai.knowledge._fsio import atomic_write_bytes
from wsi_ai.knowledge._index_checks import SHARED_CHECKS, CheckFailure, VerifyReport
from wsi_ai.knowledge.audits import AuditInputs, run_audits
from wsi_ai.knowledge.canonical import canonical_json_line, sha256_hex
from wsi_ai.knowledge.errors import (
    ActivationError,
    EmbedderUnavailableError,
    IndexIncompatibleError,
    IndexUnavailableError,
)
from wsi_ai.knowledge.ids import INDEX_ID_PATTERN
from wsi_ai.knowledge.index_files import (
    ACTIVE_FILE,
    ACTIVE_SCHEMA,
    CHUNKS_FILE,
    KG_FILE,
    SOURCES_FILE,
    VECTORS_FILE,
    ActivePointer,
    IndexManifest,
    SourcesSnapshot,
    iter_chunk_rows,
    list_indexes,
    load_vectors as _load_vectors,
    read_active_index,
    read_index_manifest,
)
from wsi_ai.knowledge.index_refs import external_reference_ids
from wsi_ai.knowledge.kg import CompiledKG
from wsi_ai.knowledge.payload import ChunkPayload
from wsi_ai.knowledge.registry import (
    Registry,
    is_fixture_source,
    load_registry,
    synthetic_corpus_allowed,
)
from wsi_ai.runtime import paths as paths_mod
from wsi_ai.runtime.filelock import FileLock

__all__ = [
    "INDEX_ID_PATTERN",
    "SHARED_CHECKS",
    "OpenedRagIndex",
    "VerifyReport",
    "activate_index",
    "open_verified_index",
    "prune_indexes",
    "read_active_index",
    "verify_index",
    "write_index_files",
]


#: Check reasons that raise :class:`IndexUnavailableError` (D-39 checks 1-2, 3, 5-7, 9, 11).
_UNAVAILABLE_REASONS = frozenset({"index_missing", "index_corrupt", "registry_missing"})

#: Check reasons that raise :class:`IndexIncompatibleError` (D-39 checks 4, 8, 10, 12-spec).
_INCOMPATIBLE_REASONS = frozenset(
    {"schema_unsupported", "alias_collision", "synthetic_refused", "embedder_mismatch"}
)


@dataclass(frozen=True)
class OpenedRagIndex:
    """One verified published index: everything Phase 12 hydrates from (D-39).

    ``verified`` is true only when built by :func:`open_verified_index`; test
    builders never construct this type.  ``vectors`` is the read-only ``<f4``
    array (or None with ``load_vectors=False``); ``row_sha256[i]`` is the
    sha256 of ``chunks.jsonl`` line ``i``; ``by_chunk_id`` maps every chunk id
    to its row; ``revoked_sources`` holds the snapshot rows whose live entry
    is missing or has status ``revoked``.
    """

    index_id: str
    index_dir: Path
    manifest: IndexManifest
    chunks: tuple[ChunkPayload, ...]
    row_sha256: tuple[str, ...]
    by_chunk_id: Mapping[str, int]
    vectors: Any = None
    kg: CompiledKG | None = None
    sources_snapshot: SourcesSnapshot | None = None
    live_registry: Registry | None = None
    revoked_sources: tuple[str, ...] = ()
    synthetic: bool = False
    embedder_verified: bool = False
    verified: bool = True
    open_ms: float = 0.0


def write_index_files(
    tmp_dir: Path | str,
    *,
    chunks: Sequence[Any],
    vectors: Any,
    kg_bytes: bytes,
    sources_bytes: bytes,
) -> dict[str, str]:
    """Write the four content files into *tmp_dir*; return ``{name: sha256}`` (D-36).

    ``chunks.jsonl`` holds one canonical JSON line per payload (row ``i`` ↔
    vectors row ``i``); ``vectors.npy`` is ``<f4`` C-order saved with
    ``allow_pickle=False``; ``kg.json`` and ``sources.json`` are the given
    canonical bytes.  Shas are read back from the written files.
    """
    root = Path(tmp_dir)
    root.mkdir(parents=True, exist_ok=True)
    rows = list(chunks)
    array = np.ascontiguousarray(np.asarray(vectors), dtype="<f4")
    if array.ndim != 2 or array.shape[0] != len(rows):
        raise ValueError("vectors rows must match the chunk rows")
    (root / CHUNKS_FILE).write_bytes(
        b"".join(canonical_json_line(chunk.model_dump(mode="json")) for chunk in rows)
    )
    with open(root / VECTORS_FILE, "wb") as handle:
        np.save(handle, array, allow_pickle=False)
    (root / KG_FILE).write_bytes(bytes(kg_bytes))
    (root / SOURCES_FILE).write_bytes(bytes(sources_bytes))
    return {name: sha256_hex((root / name).read_bytes()) for name in (CHUNKS_FILE, VECTORS_FILE, KG_FILE, SOURCES_FILE)}


def _registry_drift(live: Any, snapshot: Any) -> list[str]:
    """Human-readable rows where the live registry moved past the snapshot."""
    drift: list[str] = []
    if snapshot is None:
        return drift
    rows = getattr(snapshot, "sources", None)
    if not isinstance(rows, Mapping):
        return drift
    try:
        live_corpus = live.file.corpus_version
    except AttributeError:
        live_corpus = None
    if live_corpus is not None and live_corpus != snapshot.corpus_version:
        drift.append(f"corpus_version:{snapshot.corpus_version}->{live_corpus}")
    for source_id in sorted(rows):
        entry = live.get(source_id)
        if entry is None:
            drift.append(f"removed:{source_id}")
            continue
        if entry.status != "active":
            drift.append(f"status:{source_id}:{entry.status}")
        elif entry.source_version != rows[source_id].source_version:
            drift.append(f"version:{source_id}:{rows[source_id].source_version}->{entry.source_version}")
    return drift


def _raise_for_check(hit: CheckFailure) -> None:
    """Raise the D-39 exception for one shared-check failure (first failure wins)."""
    if hit.reason in _INCOMPATIBLE_REASONS:
        raise IndexIncompatibleError(
            f"the published index failed verification check {hit.check}",
            reason=hit.reason,  # type: ignore[arg-type]
            detail=hit.detail,
        )
    raise IndexUnavailableError(
        f"the published index failed verification check {hit.check}",
        reason=hit.reason if hit.reason in _UNAVAILABLE_REASONS else "index_corrupt",
        detail=hit.detail,
    )


def _revoked_sources(snapshot: SourcesSnapshot | None, live: Registry) -> list[str]:
    """Snapshot rows whose live entry is missing or has status ``revoked`` (D-39)."""
    rows = getattr(snapshot, "sources", None)
    if not isinstance(rows, Mapping):
        return []
    revoked: list[str] = []
    for source_id in sorted(rows):
        entry = live.get(source_id)
        if entry is None or entry.status == "revoked":
            revoked.append(source_id)
    return revoked


def open_verified_index(
    indexes_dir: Path | str,
    index_id: str | None = None,
    *,
    knowledge_dir: Path,
    pinned_index_id: str | None = None,
    embedder: Any = None,
    load_vectors: bool = True,
    environ: Mapping[str, str] | None = None,
) -> OpenedRagIndex:
    """Open one published index after running D-39 checks 1-12 (first failure raises).

    Resolution is explicit *index_id* > *pinned_index_id* > ``active.json``;
    none of them gives ``IndexUnavailableError("index_missing")`` and there is
    never a fallback to another index.  Checks 1-2 run through the
    :mod:`wsi_ai.knowledge.index_files` readers, checks 3-10 and the spec half
    of 12 through the same :data:`SHARED_CHECKS
    <wsi_ai.knowledge._index_checks.SHARED_CHECKS>` function objects the staged
    validator runs, then 11 loads the live registry and the live half of 12
    verifies *embedder*.  The first failure raises; nothing is ever reported
    ``verified`` when a check failed or was skipped.
    """
    from wsi_ai.knowledge.registry import RegistryError

    started = time.perf_counter()
    root = Path(indexes_dir)
    target = index_id if index_id is not None else pinned_index_id
    if target is None:
        target = read_active_index(root)
    if target is None:
        raise IndexUnavailableError(
            "no index id was given and no activation pointer exists",
            reason="index_missing",
            detail="not_a_published_index",
        )
    manifest = read_index_manifest(root, target)
    directory = root / target
    spec = embedder.spec if embedder is not None else None
    ctx = _checks._load_context(directory, manifest, environ=environ, embedder_spec=spec)
    for fn in SHARED_CHECKS:
        hit = fn(ctx)
        if hit is not None:
            _raise_for_check(hit)
    try:
        live = load_registry(
            Path(knowledge_dir), allow_fixtures=synthetic_corpus_allowed(environ)
        )
    except RegistryError as exc:
        raise IndexUnavailableError(
            "the live registry is not readable", reason="registry_missing", detail="registry_invalid"
        ) from exc
    except OSError as exc:
        raise IndexUnavailableError(
            "the live registry is not readable",
            reason="registry_missing",
            detail="registry_unreadable",
        ) from exc
    embedder_verified = False
    if embedder is not None:
        embedder.verify()
        embedder_verified = True
    chunks = tuple(ctx.chunks or ())
    raw_lines = [
        line for line in ctx.file_bytes.get(CHUNKS_FILE, b"").splitlines() if line.strip()
    ]
    return OpenedRagIndex(
        index_id=target,
        index_dir=directory,
        manifest=manifest,
        chunks=chunks,
        row_sha256=tuple(sha256_hex(line) for line in raw_lines),
        by_chunk_id=MappingProxyType(
            {chunk.chunk_id: pos for pos, chunk in enumerate(chunks)}
        ),
        vectors=_load_vectors(directory) if load_vectors else None,
        kg=ctx.kg,
        sources_snapshot=ctx.snapshot,
        live_registry=live,
        revoked_sources=tuple(_revoked_sources(ctx.snapshot, live)),
        synthetic=bool(manifest.synthetic),
        embedder_verified=embedder_verified,
        verified=True,
        open_ms=(time.perf_counter() - started) * 1000.0,
    )


def verify_index(
    index_dir: Path | str,
    *,
    knowledge_dir: Path | str | None = None,
    audits: bool = False,
    reembed_embedder: Any = None,
    environ: Mapping[str, str] | None = None,
) -> VerifyReport:
    """Collect every D-39 failure for a published index directory (never raises).

    Checks 1-2 gate: a non-pattern name, a missing directory, an unreadable or
    non-``completed`` manifest, or an index-id mismatch returns immediately with
    that single failure and never ``ok``.  Otherwise :data:`SHARED_CHECKS
    <wsi_ai.knowledge._index_checks.SHARED_CHECKS>` run (the spec half of 12 is
    a no-op without *reembed_embedder*), then 11 loads the live registry and the
    live half of 12 verifies the given embedder.  With *audits*, the D-38 audits
    run over the stored artifacts (normalised docs best-effort) and a failing
    audit clears ``ok``.
    """
    from wsi_ai.knowledge.registry import RegistryError

    directory = Path(index_dir)
    name = directory.name
    if INDEX_ID_PATTERN.fullmatch(name) is None or not directory.is_dir():
        return VerifyReport(
            ok=False,
            index_id=None,
            errors=(CheckFailure(1, "index_missing", "not_a_published_index"),),
        )
    try:
        manifest = read_index_manifest(directory.parent, name)
    except IndexUnavailableError as exc:
        check = 1 if exc.reason == "index_missing" else 2
        return VerifyReport(
            ok=False,
            index_id=name,
            errors=(CheckFailure(check, exc.reason or "index_corrupt", exc.detail or "manifest_invalid"),),
        )

    spec = reembed_embedder.spec if reembed_embedder is not None else None
    ctx = _checks._load_context(directory, manifest, environ=environ, embedder_spec=spec)
    errors: list[CheckFailure] = [
        hit for hit in (fn(ctx) for fn in SHARED_CHECKS) if hit is not None
    ]

    drift: list[str] = []
    try:
        from wsi_ai.knowledge.settings import KnowledgeSettings

        resolved = (
            Path(knowledge_dir)
            if knowledge_dir is not None
            else KnowledgeSettings.from_env(environ).knowledge_dir
        )
        live = load_registry(resolved, allow_fixtures=synthetic_corpus_allowed(environ))
    except RegistryError:
        errors.append(CheckFailure(11, "registry_missing", "registry_invalid"))
    except OSError:
        errors.append(CheckFailure(11, "registry_missing", "registry_unreadable"))
    else:
        drift = _registry_drift(live, ctx.snapshot)

    if reembed_embedder is not None:
        try:
            reembed_embedder.verify()
        except (EmbedderUnavailableError, IndexIncompatibleError) as exc:
            errors.append(
                CheckFailure(12, exc.reason or "unreachable", exc.error_code)
            )

    results: Any = None
    if audits:
        from wsi_ai.knowledge.normalizers.model import load_normalized_doc
        from wsi_ai.knowledge.settings import KnowledgeSettings

        try:
            data_root = KnowledgeSettings.from_env(environ).knowledge_data_dir
        except Exception:  # noqa: BLE001 - misconfigured env means no docs to check
            data_root = None
        docs: dict[str, Any] = {}
        if data_root is not None and ctx.snapshot is not None:
            rows = ctx.snapshot.sources
            if isinstance(rows, Mapping):
                for source_id in sorted(rows):
                    try:
                        docs[source_id] = load_normalized_doc(
                            data_root, source_id, rows[source_id].source_version
                        )
                    except Exception:  # noqa: BLE001 - best effort; gaps are reported
                        continue
        template = manifest.embedder.get("document_template") or "{title} \u2014 {section_path}\n\n{text}"
        results = run_audits(
            AuditInputs(
                index_id=name,
                docs=docs,
                chunks=list(ctx.chunks or ()),
                vectors=ctx.vectors,
                compiled_kg=ctx.kg,
                snapshot=ctx.snapshot,
                synthetic=bool(manifest.synthetic),
                embedder=reembed_embedder,
                document_template=str(template),
                reembed_skipped_reason=(
                    None if reembed_embedder is not None else "reembed_not_requested"
                ),
            )
        )

    return VerifyReport(
        ok=not errors and (results is None or bool(results.passed)),
        index_id=name,
        errors=tuple(errors),
        audits=results,
        registry_drift=tuple(drift),
    )


#: The casefolded source prefix refused by activation in every directory (D-40, R-32).
_EVALFIXTURE_PREFIX = "evalfixture_"


def _is_production_indexes_dir(
    indexes_dir: Path, environ: Mapping[str, str] | None
) -> bool:
    """Whether *indexes_dir* is the production default ``paths.rag_indexes_dir()`` (D-40)."""
    return os.path.normpath(str(indexes_dir)) == os.path.normpath(
        str(paths_mod.rag_indexes_dir(environ))
    )


def activate_index(
    indexes_dir: Path | str,
    index_id: str,
    *,
    knowledge_dir: Path | str,
    note: str | None = None,
    by: str | None = None,
    environ: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Point ``active.json`` at one verified, policy-clean index (D-40).

    The index must pass :func:`verify_index` and every stored manifest audit,
    else ``ActivationError("verify_failed")`` (T-11-77).  A synthetic manifest
    or any fixture source gives ``ActivationError("index_contains_fixture")``
    (T-11-76) unless ``synthetic_corpus_allowed(environ)`` holds **and**
    *indexes_dir* differs from the production default
    ``paths.rag_indexes_dir()``; an ``evalfixture_`` source is refused
    everywhere, with or without the switch.  The pointer
    ``{schema_version "rag-active/1.0", index_id, activated_at, activated_by,
    note, previous_index_id}`` is written atomically (tmp + ``os.replace``)
    under ``FileLock(indexes_dir/.lock-active)``.  Returns the pointer mapping.
    """
    from wsi_ai.knowledge.audits import AuditResults, failed_audits

    root = Path(indexes_dir)
    directory = root / index_id
    try:
        manifest = read_index_manifest(root, index_id)
    except IndexUnavailableError as exc:
        raise ActivationError(
            f"index {index_id} cannot be activated",
            reason="verify_failed",
            detail=exc.detail or exc.reason,
        ) from exc
    try:
        rows = list(iter_chunk_rows(directory))
    except IndexUnavailableError as exc:
        raise ActivationError(
            f"index {index_id} cannot be activated",
            reason="verify_failed",
            detail=exc.detail or exc.reason,
        ) from exc
    if any(
        source_id.casefold().startswith(_EVALFIXTURE_PREFIX)
        for source_id in list(manifest.sources)
        + [row.source_id for row in rows]
    ):
        raise ActivationError(
            f"index {index_id} contains an evalfixture source",
            reason="index_contains_fixture",
            detail="evalfixture_source",
        )
    report = verify_index(directory, knowledge_dir=knowledge_dir, environ=environ)
    if not report.ok:
        first = report.errors[0] if report.errors else None
        raise ActivationError(
            f"index {index_id} failed verification",
            reason="verify_failed",
            detail=first.detail if first is not None else "verification_failed",
        )
    try:
        stored = AuditResults.model_validate(manifest.audits)
    except ValidationError:
        stored = None
    if stored is None or not stored.passed or failed_audits(stored):
        raise ActivationError(
            f"index {index_id} has a failing stored audit",
            reason="verify_failed",
            detail="audit_failed",
        )
    fixture = (
        bool(manifest.synthetic)
        or any(is_fixture_source(source_id) for source_id in manifest.sources)
        or any(is_fixture_source(row.source_id, row.flags) for row in rows)
    )
    if fixture and not (
        synthetic_corpus_allowed(environ)
        and not _is_production_indexes_dir(root, environ)
    ):
        raise ActivationError(
            f"index {index_id} contains synthetic or fixture sources",
            reason="index_contains_fixture",
            detail="synthetic_manifest" if manifest.synthetic else "fixture_source",
        )
    try:
        previous = read_active_index(root)
    except IndexUnavailableError:
        previous = None
    pointer = {
        "schema_version": ACTIVE_SCHEMA,
        "index_id": index_id,
        "activated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "activated_by": by,
        "note": note,
        "previous_index_id": previous,
    }
    ActivePointer.model_validate(pointer)
    with FileLock(root / ".lock-active"):
        atomic_write_bytes(
            root / ACTIVE_FILE,
            (json.dumps(pointer, indent=2, sort_keys=True) + "\n").encode("utf-8"),
        )
    return pointer


def _read_protect_file(path: Path | str) -> set[str]:
    """Index ids from *path*: one per line, blanks and ``#`` comments skipped."""
    ids: set[str] = set()
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            ids.add(stripped)
    return ids


def _lock_file_is_free(path: Path) -> bool:
    """Whether the existing lock file *path* has no live holder (D-40).

    Opens the file as-is (never creates it) and probes with a non-blocking
    ``flock``; without ``fcntl`` (non-POSIX) every lock reads as held so
    nothing is ever reaped there.
    """
    try:
        import fcntl
    except ImportError:  # pragma: no cover - non-POSIX fallback
        return False
    try:
        fd = os.open(path, os.O_RDWR)
    except OSError:
        return False
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:  # pragma: no cover - unlock of a held fd cannot fail
            pass
        return True
    finally:
        os.close(fd)


def prune_indexes(
    indexes_dir: Path | str,
    *,
    keep: int = 2,
    protect: Sequence[str] | str = (),
    protect_file: Path | str | None = None,
    clean_tmp: bool = False,
    min_age_hours: float = 24,
    remove_invalid: bool = False,
    apply: bool = False,
    settings: Any = None,
) -> dict[str, Any]:
    """Collect (and with *apply*, delete) unprotected index entries (D-40).

    A dry run unless *apply*: without it nothing is deleted and the removal
    list is reported as ``would_remove``; with it the same entries are
    deleted and reported as ``removed``.  Protected ids are the active index,
    the pinned index (``settings.pinned_index_id``), *protect*,
    *protect_file*, :func:`external_reference_ids
    <wsi_ai.knowledge.index_refs.external_reference_ids>` (the Phase 14
    hook) and the *keep* newest completed indexes (T-11-78).

    With *clean_tmp*, ``.tmp-idx_*`` dirs older than *min_age_hours* and
    ``.lock-*`` files whose flock is free (probed on existing files only)
    are listed in ``tmp_removed`` (and deleted with *apply*).  Pattern-named
    entries that are not completed indexes (``verifying`` or corrupt
    manifests) are listed in ``invalid`` and deleted only when
    *remove_invalid* and *apply* are both given.
    """
    root = Path(indexes_dir)
    completed = list_indexes(root)
    completed_ids = [manifest.index_id for manifest in completed]
    if isinstance(protect, str):
        protect = (protect,)
    shielded: set[str] = set(protect or ())
    if protect_file is not None:
        shielded |= _read_protect_file(protect_file)
    shielded |= external_reference_ids(settings)
    pinned = getattr(settings, "pinned_index_id", None)
    if pinned is not None:
        shielded.add(pinned)
    # A malformed active.json propagates (fail closed): pruning without knowing
    # the active index could delete it (T-11-78).  Absent active.json gives None.
    active = read_active_index(root)
    if active is not None:
        shielded.add(active)
    shielded |= set(completed_ids[: max(0, keep)])

    removal = sorted(index_id for index_id in completed_ids if index_id not in shielded)
    kept = sorted(index_id for index_id in completed_ids if index_id in shielded)

    invalid: list[str] = []
    try:
        children = sorted(root.iterdir())
    except OSError:
        children = []
    known = set(completed_ids)
    for child in children:
        if not child.is_dir() or child.name in known:
            continue
        if INDEX_ID_PATTERN.fullmatch(child.name) is None:
            continue
        invalid.append(child.name)
    invalid.sort()

    tmp_removed: list[str] = []
    if clean_tmp:
        cutoff = time.time() - min_age_hours * 3600.0
        for child in children:
            name = child.name
            if child.is_dir() and name.startswith(".tmp-idx_"):
                try:
                    aged = child.stat().st_mtime < cutoff
                except OSError:
                    continue
                if aged:
                    tmp_removed.append(name)
                    if apply:
                        shutil.rmtree(child, ignore_errors=True)
            elif child.is_file() and name.startswith(".lock-"):
                if _lock_file_is_free(child):
                    tmp_removed.append(name)
                    if apply:
                        try:
                            child.unlink()
                        except OSError:
                            pass
    tmp_removed.sort()

    removed: list[str] = []
    if apply:
        for index_id in removal:
            shutil.rmtree(root / index_id, ignore_errors=True)
            removed.append(index_id)
        if remove_invalid:
            for name in invalid:
                shutil.rmtree(root / name, ignore_errors=True)
                removed.append(name)
        removed.sort()

    report: dict[str, Any] = {
        "kept": kept,
        "protected": sorted(shielded),
        "tmp_removed": tmp_removed,
        "invalid": invalid,
    }
    if apply:
        report["removed"] = removed
    else:
        report["would_remove"] = removal
    return report
