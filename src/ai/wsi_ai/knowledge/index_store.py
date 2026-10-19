"""Published RAG index writer and public verifier (KB-05, D-36, D-39).

:func:`write_index_files` writes the four content files into a staging
directory; the builder adds ``corpus_report.json`` and the manifest.  Publication
is a single rename owned by :mod:`wsi_ai.knowledge.index_build` — never here.

:func:`verify_index` is the public collecting verifier: checks 1-2
(publication state), then the same :data:`SHARED_CHECKS
<wsi_ai.knowledge._index_checks.SHARED_CHECKS>` function objects the staged
validator runs, then 11 (live registry) and the live half of 12 (only when an
embedder is given).  Given a ``.tmp-*`` path or a ``verifying`` manifest it
reports check 1 or 2 and never ``ok`` (D-39).

``VerifyReport`` is defined in :mod:`wsi_ai.knowledge._index_checks` and
re-exported here; ``verify_staged_index`` is deliberately absent (R-46).
"""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any

import numpy as np

from wsi_ai.knowledge import _index_checks as _checks
from wsi_ai.knowledge._index_checks import SHARED_CHECKS, CheckFailure, VerifyReport
from wsi_ai.knowledge.audits import AuditInputs, run_audits
from wsi_ai.knowledge.canonical import canonical_json_line, sha256_hex
from wsi_ai.knowledge.errors import EmbedderUnavailableError, IndexIncompatibleError, IndexUnavailableError
from wsi_ai.knowledge.ids import INDEX_ID_PATTERN
from wsi_ai.knowledge.index_files import (
    CHUNKS_FILE,
    KG_FILE,
    SOURCES_FILE,
    VECTORS_FILE,
    IndexManifest,
    SourcesSnapshot,
    load_vectors as _load_vectors,
    read_active_index,
    read_index_manifest,
)
from wsi_ai.knowledge.kg import CompiledKG
from wsi_ai.knowledge.payload import ChunkPayload
from wsi_ai.knowledge.registry import Registry, load_registry, synthetic_corpus_allowed

__all__ = [
    "INDEX_ID_PATTERN",
    "SHARED_CHECKS",
    "OpenedRagIndex",
    "VerifyReport",
    "open_verified_index",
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
