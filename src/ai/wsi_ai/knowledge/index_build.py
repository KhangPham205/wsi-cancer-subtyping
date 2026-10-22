"""Immutable RAG index builder: staged validation before the atomic publish (KB-05, D-37).

:func:`build_index` runs D-37 steps 1-11: it loads/validates the registry (or
the override), applies the fixture policy, verifies raws, normalises (or
reuses), chunks, computes both identities, no-ops ``already_built`` when the
published index verifies, takes the per-index lock non-blocking, embeds,
compiles the KG, writes the files with status ``verifying`` into a ``.tmp-``
directory, runs the private staged validator then the D-38 audits, rewrites
the manifest ``completed``, fsyncs, publishes with a single rename under the
held lock (never overwriting), and re-verifies publicly.

Building never writes ``active.json`` and there is no ``activate`` field
(D-37).  The only paths it writes are the normalized root and the indexes
root; the registry, raw dirs and KG YAML are read-only inputs (R-51).  Any
failure before the rename removes the tmp dir unless ``keep_failed_tmp`` is
set.

The Ollama lease is taken whenever the embedder is Ollama (D-37 step 6);
vector reuse lands in 11-25.
"""

from __future__ import annotations

import json
import os
import platform
import secrets
import shutil
import subprocess
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from wsi_ai import __version__ as _WSI_AI_VERSION
from wsi_ai.knowledge._fsio import ensure_within
from wsi_ai.knowledge._index_checks import verify_staged_index
from wsi_ai.knowledge.audits import AuditInputs, failed_audits, run_audits
from wsi_ai.knowledge.canonical import canonical_json_bytes, canonical_json_line, sha256_hex
from wsi_ai.knowledge.chunking import (
    CHUNKER_ID,
    CHUNKER_VERSION,
    ChunkerConfig,
    build_payloads,
    chunk_document,
)
from wsi_ai.knowledge.dosage import DOSAGE_RULES_VERSION
from wsi_ai.knowledge.embedders import (
    EMBEDDER_SPECS,
    FakeHashEmbedder,
    OllamaEmbedder,
    make_embedder,
)
from wsi_ai.knowledge.errors import (
    ChunkingError,
    ConfigError,
    IndexBuildError,
    IndexIncompatibleError,
    NormalizationError,
    RawIntegrityError,
    RegistryError,
    RegistryIssue,
)
from wsi_ai.knowledge.identity import IdentitySource, RagIndexIdentity, RagVectorsIdentity
from wsi_ai.knowledge.index_files import (
    CHUNKS_FILE,
    KG_FILE,
    MANIFEST_FILE,
    REPORT_FILE,
    SOURCES_FILE,
    VECTORS_FILE,
    SourcesSnapshot,
    list_indexes,
)
from wsi_ai.knowledge.index_store import verify_index, write_index_files
from wsi_ai.knowledge.kg import (
    KG_COMPILER_VERSION,
    KG_SCHEMA_VERSION,
    KgValidationError,
    compiled_kg_bytes,
    compile_kg,
    compute_kg_version,
    load_kg_file,
    validate_kg,
)
from wsi_ai.knowledge.normalizers import run as _normalize_run
from wsi_ai.knowledge.normalizers.run import _normalize_bytes, rules_fingerprint
from wsi_ai.knowledge.payload import PAYLOAD_SCHEMA
from wsi_ai.knowledge.quarantine import QUARANTINE_RULES_VERSION
from wsi_ai.knowledge.registry import Registry, is_fixture_source, load_registry, synthetic_corpus_allowed
from wsi_ai.knowledge.report import build_corpus_report, report_bytes
from wsi_ai.knowledge.settings import KnowledgeSettings
from wsi_ai.runtime.filelock import FileLock, LockBusyError
from wsi_ai.runtime.gpu_session import gpu_session
from wsi_ai.text.normalize import TEXTNORM_VERSION

#: Default embedder when neither key nor instance is given (production default).
DEFAULT_EMBEDDER_KEY = "ollama:bge-m3:567m"

#: Explicit GPU-lease wait for index builds (RESEARCH Pattern 6; never the 1800 s default).
BUILD_LEASE_WAIT_S = 60.0

#: Manifest statuses across the staging lifecycle (D-36, D-37).
STATUS_VERIFYING = "verifying"
STATUS_COMPLETED = "completed"


def _publish_checkpoint(stage: str) -> None:
    """No-op module hook called at ``files_written``, ``staged_verified``,
    ``audits_passed`` and ``completed_written`` (D-37; wired in Task 2)."""


@dataclass(frozen=True)
class BuildRequest:
    """Everything :func:`build_index` needs (D-37).  No ``activate`` field."""

    settings: KnowledgeSettings
    embedder_key: str | None = None
    embedder: Any = None
    device: str = "cpu"
    batch_size: int = 1
    registry: Any = None
    kg_path: Path | None = None
    raw_dirs: tuple[Path, ...] | None = None
    normalized_dir: Path | None = None
    indexes_dir: Path | None = None
    gpu_lease: bool = True
    reembed: bool | None = None
    environ: Mapping[str, str] | None = None
    keep_failed_tmp: bool = False

    def __post_init__(self) -> None:
        if self.raw_dirs is not None and not isinstance(self.raw_dirs, tuple):
            object.__setattr__(self, "raw_dirs", tuple(self.raw_dirs))


@dataclass(frozen=True)
class BuildResult:
    """The outcome of :func:`build_index` (D-37 steps 4/11)."""

    status: str
    index_id: str
    vectors_id: str
    summary: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class BuildPlan:
    """The ``--dry-run`` answer: identities, counts and the reuse candidate (D-37)."""

    index_id: str
    vectors_id: str
    counts: Mapping[str, int] = field(default_factory=dict)
    reuse_candidate: str | None = None


@dataclass
class _Prepared:
    """Steps 1-3, shared by :func:`plan_build` and :func:`build_index`."""

    registry: Registry
    included: tuple[Any, ...]
    skipped: tuple[dict[str, str], ...]
    docs: dict[str, Any]
    exclusions: dict[str, dict[str, Any]]
    excluded_texts: tuple[Any, ...]
    chunks: list[Any]
    snapshot: SourcesSnapshot
    snapshot_bytes: bytes
    kg: Any
    kg_bytes_sha: str
    spec: Any
    embedder: Any
    vectors_identity: RagVectorsIdentity
    index_identity: RagIndexIdentity
    vectors_id: str
    index_id: str
    raw_dirs: tuple[Path, ...]
    normalized_dir: Path
    indexes_dir: Path
    environ: Any
    config: ChunkerConfig
    compiled_kg_version: str = ""
    compiled_node_count: int = 0
    compiled_edge_count: int = 0
    compiled_quote_count: int = 0
    synthetic: bool = False


def _require_lease_config(req: BuildRequest) -> None:
    """Refuse ``gpu_lease off`` with a non-cpu device before anything else (R-26)."""
    if not req.gpu_lease and req.device != "cpu":
        raise ConfigError(
            "--gpu-lease off requires --device cpu.", reason="gpu_lease_off_requires_cpu"
        )


def _resolve_dirs(req: BuildRequest) -> tuple[tuple[Path, ...], Path, Path]:
    data_root = req.settings.knowledge_data_dir
    raw_dirs = (
        tuple(Path(part) for part in req.raw_dirs)
        if req.raw_dirs is not None
        else (data_root / "raw",)
    )
    normalized = Path(req.normalized_dir) if req.normalized_dir is not None else data_root / "normalized"
    indexes = Path(req.indexes_dir) if req.indexes_dir is not None else req.settings.indexes_dir
    return raw_dirs, normalized, indexes


def _resolve_embedder(req: BuildRequest, environ: Mapping[str, str]) -> tuple[Any, Any]:
    """The ``(spec, embedder)`` for *req* (D-34)."""
    if req.embedder is not None and req.embedder_key is not None:
        raise ConfigError("embedder_key and embedder are mutually exclusive.", reason="invalid_value")
    if req.device not in ("cpu", "gpu"):
        raise ConfigError("device must be 'cpu' or 'gpu'.", reason="invalid_value")
    if (
        not isinstance(req.batch_size, int)
        or isinstance(req.batch_size, bool)
        or req.batch_size < 1
    ):
        raise ConfigError("batch_size must be a positive integer.", reason="invalid_value")
    if req.embedder is not None:
        return req.embedder.spec, req.embedder
    key = req.embedder_key or DEFAULT_EMBEDDER_KEY
    try:
        spec = EMBEDDER_SPECS[key]
    except KeyError:
        raise ConfigError(
            f"Unknown embedder. Registered: {sorted(EMBEDDER_SPECS)}.", reason="invalid_value"
        ) from None
    if spec.provider == "fake":
        return spec, FakeHashEmbedder(spec, environ)
    options = {"num_gpu": 0} if req.device == "cpu" else None
    return spec, OllamaEmbedder(
        spec,
        host=req.settings.ollama_host,
        timeout_s=req.settings.embed_timeout_s,
        options=options,
        keep_alive="2m",
        batch_size=req.batch_size,
    )


def _load_registry_for_build(req: BuildRequest, environ: Mapping[str, str]) -> Registry:
    """Load the settings registry, mapping fixture findings to ``synthetic_refused`` (D-13)."""
    allowed = synthetic_corpus_allowed(environ)
    try:
        return load_registry(req.settings.knowledge_dir, allow_fixtures=allowed)
    except RegistryError as exc:
        if any(issue.code == "fixture_in_production" for issue in exc.issues):
            raise IndexIncompatibleError(
                "synthetic sources require WSI_ALLOW_SYNTHETIC_CORPUS=1",
                reason="synthetic_refused",
            ) from exc
        raise


def _apply_fixture_policy(registry: Registry, environ: Mapping[str, str]) -> None:
    """Refuse any fixture entry without the synthetic switch (D-13)."""
    if synthetic_corpus_allowed(environ):
        return
    for entry in registry.entries:
        if is_fixture_source(entry.source_id, entry.flags):
            raise IndexIncompatibleError(
                "synthetic sources require WSI_ALLOW_SYNTHETIC_CORPUS=1",
                reason="synthetic_refused",
            )


def _find_verified_raw(
    registry: Registry, source_id: str, raw_dirs: Sequence[Path | str]
) -> tuple[Any, Any, bytes]:
    """The ``(entry, pin, raw bytes)`` for *source_id* with the pin sha verified.

    The read-only half of :func:`normalize_source` (first match wins, same
    locate rule as :func:`normalizers.run._locate_raw <wsi_ai.knowledge.normalizers.run>`);
    used by :func:`plan_build` so a dry run never writes.
    """
    entry = registry.get(source_id)
    if entry is None:
        raise RegistryError([RegistryIssue("lock_invalid", None, f"/pins/{source_id}")])
    pin = registry.pin(source_id)
    if pin is None:
        raise RawIntegrityError(
            f"pinned raw for {source_id} is missing", reason="raw_missing", detail=source_id
        )
    target: Path | None = None
    for root in raw_dirs:
        base = Path(root)
        candidate = ensure_within(base, base / source_id / pin.source_version / pin.raw_file)
        if candidate.is_file() and not candidate.is_symlink():
            target = candidate
            break
    if target is None:
        raise RawIntegrityError(
            f"pinned raw for {source_id} is missing", reason="raw_missing", detail=source_id
        )
    raw = target.read_bytes()
    if sha256_hex(raw) != pin.sha256:
        raise RawIntegrityError(
            f"pinned raw for {source_id} changed", reason="raw_sha_mismatch", detail=source_id
        )
    return entry, pin, raw


def _prepare(req: BuildRequest, *, dry_run: bool) -> _Prepared:
    """Run D-37 steps 1-3 with no lock, tmp dir or embed call.

    With *dry_run*, normalisation runs in memory; otherwise
    :func:`normalize_source` reuses or writes the normalized docs.
    """
    _require_lease_config(req)
    environ: Mapping[str, str] = req.environ if req.environ is not None else os.environ
    raw_dirs, normalized_dir, indexes_dir = _resolve_dirs(req)
    spec, embedder = _resolve_embedder(req, environ)
    if req.registry is None:
        registry = _load_registry_for_build(req, environ)
    else:
        registry = req.registry
        _apply_fixture_policy(registry, environ)

    included = tuple(sorted(registry.active(), key=lambda item: item.source_id))
    skipped = tuple(
        {"id": entry.source_id, "status": entry.status, "reason": f"status:{entry.status}"}
        for entry in sorted(registry.entries, key=lambda item: item.source_id)
        if entry.status != "active"
    )
    if not included:
        raise IndexBuildError(
            "the registry selects no active source",
            reason="audit_failed:registry_errors",
            detail="no_active_sources",
        )

    config = ChunkerConfig()
    docs: dict[str, Any] = {}
    exclusions: dict[str, dict[str, Any]] = {}
    excluded: list[Any] = []
    chunks: list[Any] = []
    for entry in included:
        source_id = entry.source_id
        if dry_run:
            source_entry, pin, raw = _find_verified_raw(registry, source_id, raw_dirs)
            result = _normalize_bytes(
                source_entry,
                raw,
                source_id=source_id,
                source_version=pin.source_version,
                source_sha256=pin.sha256,
                fingerprint=rules_fingerprint(source_entry),
                dry_run=False,
            )
        else:
            try:
                result = _normalize_run.normalize_source(
                    registry, source_id, raw_dirs=raw_dirs, normalized_dir=normalized_dir
                )
            except (NormalizationError, RawIntegrityError, RegistryError):
                raise
            except Exception as exc:  # noqa: BLE001 - unexpected normaliser failures stay integrity errors
                raise ChunkingError(str(exc)) from exc
        docs[source_id] = result.doc
        exclusions[source_id] = dict(result.exclusions)
        excluded.extend(result.excluded_texts)
        assert result.doc is not None  # both branches above run wet semantics
        try:
            spans = chunk_document(result.doc, config=config)
            chunks.extend(
                build_payloads(
                    result.doc,
                    spans,
                    snapshot=registry.snapshot_entry(source_id),
                    registry_file=registry.file,
                    document_template=spec.document_template,
                )
            )
        except ValueError as exc:
            raise ChunkingError(str(exc)) from exc

    snapshot = SourcesSnapshot(
        corpus_id=registry.file.corpus_id,
        corpus_version=registry.file.corpus_version,
        labels=list(registry.file.labels),
        sources={
            entry.source_id: registry.snapshot_entry(entry.source_id) for entry in included
        },
    )
    snapshot_bytes = canonical_json_line(snapshot.model_dump(mode="json"))

    kg_path = (
        Path(req.kg_path)
        if req.kg_path is not None
        else registry.knowledge_dir / "kg" / f"{registry.file.corpus_id}.kg.yaml"
    )
    kg = load_kg_file(kg_path)
    kg_bytes_sha = sha256_hex(kg_path.read_bytes())
    if dry_run:
        found = validate_kg(kg, registry, allow_proposed=True)
        if found:
            raise KgValidationError(found)

    identity_rows = [
        IdentitySource(
            source_id=entry.source_id,
            source_sha256=(registry.pin(entry.source_id).sha256 if registry.pin(entry.source_id) is not None else ""),
            rules_fingerprint=docs[entry.source_id].rules_fingerprint,
            title=entry.title or "",
            language=entry.language or "",
            full_text_sha256=docs[entry.source_id].full_text_sha256,
        )
        for entry in included
    ]
    vectors_identity = RagVectorsIdentity.build(
        corpus_id=registry.file.corpus_id,
        sources=identity_rows,
        chunker_config=config,
        embedder=spec,
    )
    vectors_id = vectors_identity.vectors_id()
    index_identity = RagIndexIdentity.build(
        vectors_id=vectors_id,
        sources_json_bytes=snapshot_bytes,
        kg_version=compute_kg_version(kg),
        kg_schema_version=KG_SCHEMA_VERSION,
        kg_compiler_version=KG_COMPILER_VERSION,
        embedder=spec,
    )
    return _Prepared(
        registry=registry,
        included=included,
        skipped=skipped,
        docs=docs,
        exclusions=exclusions,
        excluded_texts=tuple(excluded),
        chunks=chunks,
        snapshot=snapshot,
        snapshot_bytes=snapshot_bytes,
        kg=kg,
        kg_bytes_sha=kg_bytes_sha,
        spec=spec,
        embedder=embedder,
        vectors_identity=vectors_identity,
        index_identity=index_identity,
        vectors_id=vectors_id,
        index_id=index_identity.index_id(),
        raw_dirs=raw_dirs,
        normalized_dir=normalized_dir,
        indexes_dir=indexes_dir,
        environ=environ,
        config=config,
    )


def _reuse_candidate(indexes_dir: Path, vectors_id: str) -> str | None:
    """The newest completed index with *vectors_id*, or None (D-37 step 6)."""
    for manifest in list_indexes(indexes_dir):
        if manifest.vectors_id == vectors_id:
            return manifest.index_id
    return None


def _chunk_list_sha(chunks: Sequence[Any]) -> str:
    """sha256 over the canonical JSON of the chunk-id list (D-37 step 6)."""
    return sha256_hex(canonical_json_bytes([chunk.chunk_id for chunk in chunks]))


def _scan_reuse_source(
    indexes_dir: Path, vectors_id: str, chunk_list_sha: str
) -> tuple[str | None, dict[str, Any] | None, str | None]:
    """The verified reuse source for *vectors_id*, or the skip reason (D-37 step 6).

    Every ``idx_*`` directory whose manifest names *vectors_id* is examined
    newest-first (corrupt entries included, unlike :func:`list_indexes`): the
    manifest's ``chunk_id_list_sha256`` must equal *chunk_list_sha* and the
    ``vectors.npy`` bytes must hash to the manifest's ``files`` entry.
    Returns ``(source_idx, source_manifest_dict, skipped_reason)``; a valid
    source gives ``(idx, manifest, None)``, otherwise ``(None, None, reason)``
    with ``reason`` naming the failed check, or ``None`` when no candidate
    names *vectors_id* at all.
    """
    root = Path(indexes_dir)
    try:
        children = sorted(
            (child for child in root.iterdir() if child.is_dir() and child.name.startswith("idx_")),
            key=lambda child: child.name,
            reverse=True,
        )
    except OSError:
        return None, None, None
    newest_reason: str | None = None
    newest_manifest: dict[str, Any] | None = None
    for child in children:
        manifest_path = child / MANIFEST_FILE
        try:
            manifest = json.loads(manifest_path.read_bytes())
        except (OSError, ValueError):
            continue
        if not isinstance(manifest, dict) or manifest.get("vectors_id") != vectors_id:
            continue
        if manifest.get("chunk_id_list_sha256") != chunk_list_sha:
            newest_reason = "chunk_id_list_mismatch"
            newest_manifest = manifest
            continue
        expected = (manifest.get("files") or {}).get("vectors.npy")
        try:
            actual = sha256_hex((child / VECTORS_FILE).read_bytes())
        except OSError:
            newest_reason = "vectors_sha_mismatch:unreadable"
            newest_manifest = manifest
            continue
        if expected != actual:
            newest_reason = "vectors_sha_mismatch"
            newest_manifest = manifest
            continue
        return child.name, manifest, None
    if newest_reason is not None:
        return None, newest_manifest, newest_reason
    return None, None, None


def plan_build(req: BuildRequest) -> BuildPlan:
    """Dry-run steps 1-3 plus the reuse-candidate lookup; creates no file (D-37)."""
    prepared = _prepare(req, dry_run=True)
    counts = {"n_sources": len(prepared.included), "n_chunks": len(prepared.chunks)}
    return BuildPlan(
        index_id=prepared.index_id,
        vectors_id=prepared.vectors_id,
        counts=counts,
        reuse_candidate=_reuse_candidate(prepared.indexes_dir, prepared.vectors_id),
    )


def _embed_text(template: str, chunk: Any) -> str:
    """The embed text for *chunk* (D-29; mirrors the audit locator)."""
    locator = " > ".join(chunk.section_path)
    merged = list(getattr(chunk, "merged_sections", ()) or ())
    if merged:
        locator += " > " + "; ".join(merged)
    return template.format(title=chunk.title, section_path=locator, text=chunk.text)


def _audit_embedder(req: BuildRequest, prepared: _Prepared, environ: Mapping[str, str]) -> Any:
    """The embedder for the re-embed audit: always CPU options for Ollama (D-38).

    A ``cpu`` build already carries ``options {"num_gpu": 0}``; a ``gpu``
    build gets a CPU-placed copy preserving the test transport so the audit
    never runs on the GPU.
    """
    if prepared.spec.provider != "ollama":
        return prepared.embedder
    current = getattr(prepared.embedder, "_options", None)
    if req.device == "cpu" and current == {"num_gpu": 0}:
        return prepared.embedder
    transport = getattr(prepared.embedder, "_transport", None)
    return make_embedder(
        prepared.spec.key,
        host=req.settings.ollama_host,
        timeout_s=req.settings.embed_timeout_s,
        device="cpu",
        environ=environ,
        transport=transport,
    )


def _embed_chunks(req: BuildRequest, prepared: _Prepared) -> tuple[Any, float, int]:
    """Verify the embedder and embed every chunk; return ``(vectors, seconds, calls)``.

    Ollama builds go through ``gpu_session(device="cpu")`` so the order is
    lease → unload Ollama → verify → embed with no CUDA initialisation in
    this process (RESEARCH Pattern 6).  The last embed request carries
    ``final_keep_alive=0`` (int) so Ollama unloads the model.
    """
    _require_lease_config(req)
    texts = [_embed_text(prepared.spec.document_template, chunk) for chunk in prepared.chunks]
    started = time.monotonic()
    if prepared.spec.provider == "ollama":
        with gpu_session(
            device="cpu",
            mode="on" if req.gpu_lease else "off",
            holder_kind="cli",
            holder_id=f"kb_index_build:{prepared.index_id}",
            purpose="kb_index_build",
            ollama_host=req.settings.ollama_host,
            wait_s=BUILD_LEASE_WAIT_S,
        ):
            prepared.embedder.verify()
            result = prepared.embedder.embed_documents(texts, final_keep_alive=0)
    else:
        prepared.embedder.verify()
        result = prepared.embedder.embed_documents(texts, final_keep_alive=0)
    seconds = time.monotonic() - started
    if result.token_counts is not None:
        if len(result.token_counts) != len(prepared.chunks):
            raise ChunkingError("embedder token counts do not match the chunk rows")
        prepared.chunks[:] = [
            chunk.model_copy(update={"token_count_embedder": int(count)})
            for chunk, count in zip(prepared.chunks, result.token_counts)
        ]
    return result.vectors, seconds, 1


def _git_commit() -> str | None:
    """The current commit, best-effort (manifest runtime provenance only)."""
    try:
        from wsi_ai.runtime.paths import repo_root

        completed = subprocess.run(
            ["git", "-C", str(repo_root()), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, ValueError):
        return None
    commit = (completed.stdout or "").strip()
    return commit or None


def _fsync_tree(root: Path, names: Sequence[str]) -> None:
    """fsync every named file then the directory itself (best-effort durability)."""
    for name in names:
        try:
            with open(root / name, "rb") as handle:
                os.fsync(handle.fileno())
        except OSError:
            continue
    try:
        fd = os.open(root, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _manifest_dict(
    prepared: _Prepared,
    req: BuildRequest,
    *,
    status: str,
    files: Mapping[str, str],
    audits: Mapping[str, Any],
    warnings: Sequence[str],
    build_seconds: float,
    embed_seconds: float,
    embed_calls: int,
    created_at: str,
    vectors_reused_from: str | None = None,
) -> dict[str, Any]:
    """The ``index-manifest/1.0`` mapping (D-36); no path field anywhere."""
    sources: dict[str, Any] = {}
    by_source: dict[str, int] = {}
    for entry in prepared.included:
        doc = prepared.docs[entry.source_id]
        own = [chunk for chunk in prepared.chunks if chunk.source_id == entry.source_id]
        pin = prepared.registry.pin(entry.source_id)
        sections = sorted({tuple(block.section_path) for block in doc.blocks})
        sources[entry.source_id] = {
            "source_version": entry.source_version,
            "source_sha256": pin.sha256 if pin is not None else doc.source_sha256,
            "doc_id": doc.doc_id,
            "normalizer_version": doc.normalizer_version,
            "full_text_sha256": doc.full_text_sha256,
            "doc_length": len(doc.full_text),
            "sections": [list(path) for path in sections],
            "n_chunks": len(own),
            "language": entry.language,
            "first_party": bool(entry.first_party),
            "synthetic": bool(own[0].flags.synthetic) if own else False,
        }
        by_source[entry.source_id] = len(own)
    by_language: dict[str, int] = {}
    by_topic: dict[str, int] = {}
    for chunk in prepared.chunks:
        by_language[chunk.language] = by_language.get(chunk.language, 0) + 1
        by_topic[chunk.topic] = by_topic.get(chunk.topic, 0) + 1
    excluded_totals: dict[str, int] = {}
    for counts in (item.get("counts", {}) for item in prepared.exclusions.values()):
        for reason, total in counts.items():
            excluded_totals[reason] = excluded_totals.get(reason, 0) + int(total)
    spec = prepared.spec
    return {
        "schema_version": "index-manifest/1.0",
        "index_format_version": "1.0",
        "index_id": prepared.index_id,
        "vectors_id": prepared.vectors_id,
        "status": status,
        "identity": prepared.index_identity.to_dict(),
        "vectors_identity": prepared.vectors_identity.to_dict(),
        "files": dict(sorted(files.items())),
        "chunk_id_list_sha256": sha256_hex(
            canonical_json_bytes([chunk.chunk_id for chunk in prepared.chunks])
        ),
        "counts": {
            "n_chunks": len(prepared.chunks),
            "n_sources": len(prepared.included),
            "n_nodes": prepared.compiled_node_count,
            "n_edges": prepared.compiled_edge_count,
            "n_quotes": prepared.compiled_quote_count,
            "by_language": dict(sorted(by_language.items())),
            "by_topic": dict(sorted(by_topic.items())),
            "by_source": dict(sorted(by_source.items())),
            "excluded_blocks_by_reason": dict(sorted(excluded_totals.items())),
            "undersized_chunks": sum(1 for chunk in prepared.chunks if chunk.flags.undersized),
        },
        "embedder": {
            "key": spec.key,
            "provider": spec.provider,
            "model": spec.model,
            "digest": spec.digest,
            "dim": spec.dim,
            "max_tokens": spec.max_tokens,
            "query_template": spec.query_template,
            "document_template": spec.document_template,
        },
        "payload_schema_version": PAYLOAD_SCHEMA,
        "kg_schema_version": KG_SCHEMA_VERSION,
        "kg_version": prepared.compiled_kg_version,
        "kg_id": prepared.registry.file.corpus_id,
        "corpus_id": prepared.registry.file.corpus_id,
        "corpus_version": prepared.registry.file.corpus_version,
        "content_fingerprint": prepared.vectors_identity.content_fingerprint,
        "payload_fingerprint": prepared.index_identity.payload_fingerprint,
        "labels": list(prepared.registry.file.labels),
        "topics": sorted({chunk.topic for chunk in prepared.chunks}),
        "sources": sources,
        "skipped_sources": list(prepared.skipped),
        "synthetic": prepared.synthetic,
        "textnorm_version": TEXTNORM_VERSION,
        "chunker": {
            "id": CHUNKER_ID,
            "version": CHUNKER_VERSION,
            "config": prepared.config.model_dump(mode="json"),
            "config_fingerprint": prepared.config.config_fingerprint(),
        },
        "chunker_config_fingerprint": prepared.config.config_fingerprint(),
        "dosage_rules_version": DOSAGE_RULES_VERSION,
        "quarantine_rules_version": QUARANTINE_RULES_VERSION,
        "audits": dict(audits),
        "warnings": list(warnings),
        "runtime": {
            "created_at": created_at,
            "build_seconds": build_seconds,
            "embed_seconds": embed_seconds,
            "embed_calls": embed_calls,
            "vectors_reused_from": vectors_reused_from,
            "ollama_version": None,
            "device": req.device,
            "batch_size": req.batch_size,
            "python": platform.python_version(),
            "wsi_ai_version": _WSI_AI_VERSION,
            "git_commit": _git_commit(),
        },
    }


def _write_manifest(tmp: Path, mapping: Mapping[str, Any]) -> None:
    (tmp / MANIFEST_FILE).write_bytes(
        (json.dumps(dict(mapping), indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode(
            "utf-8"
        )
    )


def build_index(req: BuildRequest) -> BuildResult:
    """Run D-37 steps 1-11; return the build result."""
    started = time.monotonic()
    created_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    prepared = _prepare(req, dry_run=False)
    environ = prepared.environ
    final = prepared.indexes_dir / prepared.index_id

    if final.exists() or final.is_symlink():
        report = verify_index(
            final, knowledge_dir=prepared.registry.knowledge_dir, environ=environ
        )
        if report.ok:
            return BuildResult(
                status="already_built",
                index_id=prepared.index_id,
                vectors_id=prepared.vectors_id,
                summary={
                    "index_id": prepared.index_id,
                    "vectors_id": prepared.vectors_id,
                    "status": "already_built",
                    "published_verified": True,
                },
            )
        raise IndexBuildError(
            f"index {prepared.index_id} exists but is invalid",
            reason="index_exists_invalid",
            detail="existing_index_invalid",
        )

    lock = FileLock(prepared.indexes_dir / f".lock-{prepared.index_id}")
    try:
        lock.acquire()
    except LockBusyError:
        raise IndexBuildError(
            f"index {prepared.index_id} is locked", reason="lock_busy", detail="lock_held"
        ) from None
    tmp = prepared.indexes_dir / f".tmp-{prepared.index_id}-{secrets.token_hex(4)}"
    tmp.mkdir(parents=True)
    published = False
    reuse_from: str | None = None
    reuse_manifest: dict[str, Any] | None = None
    reuse_skipped_reason: str | None = None
    try:
        current_chunk_sha = _chunk_list_sha(prepared.chunks)
        candidate, candidate_manifest, skip_reason = _scan_reuse_source(
            prepared.indexes_dir, prepared.vectors_id, current_chunk_sha
        )
        if candidate is not None and candidate_manifest is not None:
            import numpy as _np

            vectors = _np.load(prepared.indexes_dir / candidate / VECTORS_FILE, allow_pickle=False)
            vectors = _np.ascontiguousarray(vectors, dtype="<f4")
            embed_seconds, embed_calls = 0.0, 0
            reuse_from, reuse_manifest = candidate, candidate_manifest
        else:
            reuse_skipped_reason = skip_reason
            vectors, embed_seconds, embed_calls = _embed_chunks(req, prepared)

        compiled = compile_kg(
            prepared.kg,
            prepared.registry,
            prepared.docs,
            prepared.chunks,
            excluded_texts=list(prepared.excluded_texts),
            source_yaml_sha256=prepared.kg_bytes_sha,
        )
        counts = compiled.counts
        prepared.compiled_kg_version = compiled.kg_version
        prepared.compiled_node_count = counts.nodes
        prepared.compiled_edge_count = counts.edges_active
        prepared.compiled_quote_count = counts.quotes
        prepared.synthetic = prepared.spec.provider == "fake" or any(
            is_fixture_source(chunk.source_id) or bool(chunk.flags.synthetic)
            for chunk in prepared.chunks
        )

        files = write_index_files(
            tmp,
            chunks=prepared.chunks,
            vectors=vectors,
            kg_bytes=compiled_kg_bytes(compiled),
            sources_bytes=prepared.snapshot_bytes,
        )

        _write_manifest(
            tmp,
            _manifest_dict(
                prepared,
                req,
                status=STATUS_VERIFYING,
                files=files,
                audits={},
                warnings=list(compiled.warnings),
                build_seconds=0.0,
                embed_seconds=embed_seconds,
                embed_calls=embed_calls,
                created_at=created_at,
                vectors_reused_from=reuse_from,
            ),
        )
        _publish_checkpoint("files_written")

        staged = verify_staged_index(
            tmp,
            prepared.index_id,
            registry=prepared.registry,
            embedder_spec=prepared.spec,
            environ=environ,
        )
        if not staged.ok:
            first = staged.errors[0]
            raise IndexBuildError(
                f"staged validation failed: {first.reason}",
                reason=f"staged_verify_failed:{first.reason}",
                detail=first.detail,
            )
        _publish_checkpoint("staged_verified")

        inputs = AuditInputs(
            index_id=prepared.index_id,
            docs=dict(prepared.docs),
            chunks=list(prepared.chunks),
            vectors=vectors,
            compiled_kg=compiled,
            snapshot=prepared.snapshot,
            synthetic=bool(prepared.synthetic),
            embedder=_audit_embedder(req, prepared, environ),
            document_template=prepared.spec.document_template,
            reembed_skipped_reason=(
                f"vectors_reused_from:{reuse_from}"
                if reuse_from is not None and not req.reembed
                else None
            ),
        )
        audit_results = run_audits(inputs) if req.reembed is not False else run_audits(inputs, reembed=False)
        if reuse_from is not None and reuse_manifest is not None and not req.reembed:
            source_reembed = (reuse_manifest.get("audits") or {}).get("reembed")
            if isinstance(source_reembed, dict):
                from wsi_ai.knowledge.audits import ReembedResult

                copied_reembed = ReembedResult.model_validate(
                    {**source_reembed, "skipped_reason": f"vectors_reused_from:{reuse_from}"}
                )
                audit_results = audit_results.model_copy(
                    update={"reembed": copied_reembed}
                )
        audit_mapping = audit_results.model_dump(mode="json")
        failed = failed_audits(audit_results)
        if failed:
            raise IndexBuildError(
                f"post-build audit failed: {failed[0]}",
                reason=f"audit_failed:{failed[0]}",
                detail=failed[0],
            )
        _publish_checkpoint("audits_passed")

        corpus_report = build_corpus_report(
            sources_snapshot=prepared.snapshot,
            docs=prepared.docs,
            exclusions=prepared.exclusions,
            chunks=prepared.chunks,
            compiled_kg=compiled,
            audits=audit_results,
            skipped_sources=prepared.skipped,
            synthetic=bool(prepared.synthetic),
            embedder_digest=prepared.spec.digest,
        )
        (tmp / REPORT_FILE).write_bytes(report_bytes(corpus_report))
        files[REPORT_FILE] = sha256_hex((tmp / REPORT_FILE).read_bytes())

        build_seconds = time.monotonic() - started
        _write_manifest(
            tmp,
            _manifest_dict(
                prepared,
                req,
                status=STATUS_COMPLETED,
                files=files,
                audits=audit_mapping,
                warnings=list(compiled.warnings),
                build_seconds=build_seconds,
                embed_seconds=embed_seconds,
                embed_calls=embed_calls,
                created_at=created_at,
                vectors_reused_from=reuse_from,
            ),
        )
        _publish_checkpoint("completed_written")
        ordered = (CHUNKS_FILE, VECTORS_FILE, KG_FILE, SOURCES_FILE, REPORT_FILE, MANIFEST_FILE)
        _fsync_tree(tmp, ordered)
        if final.exists() or final.is_symlink():
            raise IndexBuildError(
                f"index {prepared.index_id} exists but is invalid",
                reason="index_exists_invalid",
                detail="publish_race",
            )
        os.rename(tmp, final)
        published = True
        _fsync_tree(prepared.indexes_dir, (prepared.index_id,))

        public = verify_index(
            final, knowledge_dir=prepared.registry.knowledge_dir, environ=environ
        )
        if not public.ok:
            reasons = ",".join(sorted({failure.reason for failure in public.errors}))
            raise RuntimeError(f"post-publish verification failed: {reasons}")
    except BaseException:
        if not published and not req.keep_failed_tmp:
            shutil.rmtree(tmp, ignore_errors=True)
        raise
    finally:
        lock.release()

    summary = {
        "index_id": prepared.index_id,
        "vectors_id": prepared.vectors_id,
        "status": "built",
        "n_chunks": len(prepared.chunks),
        "n_sources": len(prepared.included),
        "synthetic": bool(prepared.synthetic),
        "audits": {"passed": True, "failed": []},
        "warnings": list(compiled.warnings),
        "published_verified": True,
        "vectors_reused_from": reuse_from,
        "embed_calls": embed_calls,
        "reuse_skipped_reason": reuse_skipped_reason,
    }
    return BuildResult(
        status="built",
        index_id=prepared.index_id,
        vectors_id=prepared.vectors_id,
        summary=summary,
    )
