"""Shared staged/public index checks and the private staged validator (KB-05, D-39, R-46).

This module is **private**: only :mod:`wsi_ai.knowledge.index_store` (the public
collector :func:`~wsi_ai.knowledge.index_store.verify_index`) and
:mod:`wsi_ai.knowledge.index_build` (the builder, the only caller of
:func:`verify_staged_index`) import from it.  An AST test enforces that
boundary, and neither ``index_store`` nor ``wsi_ai.knowledge`` exposes
``verify_staged_index``.

Checks 3-10 and the spec half of check 12 are module-level functions in the
ordered tuple :data:`SHARED_CHECKS`; the staged validator and the public
verifier run the same function objects over the same :class:`_Ctx`, so staged
and public checks can never diverge (T-11-67).  Checks 1-2 (publication state)
exist only on the public path; the staged path replaces them with the
staging-lifecycle check (a ``.tmp-`` name, a ``verifying`` manifest).  Check 11
(live registry) and the live half of 12 (``embedder.verify()``) need the live
environment, so only the public verifier runs them.

Every check returns ``None`` on success or a :class:`CheckFailure`
``(check, reason, detail)`; callers collect.  Nothing here raises for content
reasons.  The classes and reasons are D-39's; the ``.detail`` strings are
diagnostic only.

numpy is imported lazily inside the vectors check only, so this module stays
light (D-01).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from wsi_ai.knowledge.canonical import canonical_json_bytes, sha256_hex
from wsi_ai.knowledge.index_files import (
    CHUNKS_FILE,
    KG_FILE,
    MANIFEST_FILE,
    REPORT_FILE,
    SOURCES_FILE,
    VECTORS_FILE,
    IndexManifest,
    SourcesSnapshot,
)
from wsi_ai.knowledge.kg import (
    KG_SCHEMA_VERSION,
    KgValidationError,
    load_compiled_kg,
    validate_compiled_kg,
)
from wsi_ai.knowledge.payload import PAYLOAD_SCHEMA, ChunkPayload
from wsi_ai.knowledge.registry import is_fixture_source, synthetic_corpus_allowed
from wsi_ai.text.normalize import TEXTNORM_VERSION

#: The on-disk index format every check accepts (D-36).
INDEX_FORMAT_VERSION = "1.0"

#: Staging directories look like ``.tmp-idx_<16hex>-<8hex>`` (D-36, D-37).
STAGING_NAME_RE = re.compile(r"^\.tmp-(idx_[0-9a-f]{16})-[0-9a-f]{8}$")

#: The five files every manifest pins (D-36).
INDEX_FILES: tuple[str, ...] = (CHUNKS_FILE, VECTORS_FILE, KG_FILE, SOURCES_FILE, REPORT_FILE)

#: Manifest embedder fields the spec half of check 12 compares (D-39).
_SPEC_FIELDS: tuple[str, ...] = (
    "key",
    "provider",
    "model",
    "digest",
    "dim",
    "max_tokens",
    "query_template",
    "document_template",
)

#: Tolerance of the stored-row norm around 1.0 (D-39 check 7).
_VECTOR_NORM_TOLERANCE = 1e-3


@dataclass(frozen=True)
class CheckFailure:
    """One failed check: its D-39 number, reason and diagnostic detail."""

    check: int
    reason: str
    detail: str

    def to_dict(self) -> dict[str, Any]:
        """``{check, reason, detail}`` for reports and CLI payloads."""
        return {"check": self.check, "reason": self.reason, "detail": self.detail}


@dataclass(frozen=True)
class VerifyReport:
    """The outcome of :func:`verify_staged_index` and ``verify_index`` (D-39)."""

    ok: bool
    index_id: str | None
    errors: tuple[CheckFailure, ...] = ()
    audits: Any = None
    registry_drift: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """A JSON-safe mapping (audits are dumped when they support it)."""
        audits: Any = None
        if self.audits is not None:
            dumped = getattr(self.audits, "model_dump", None)
            audits = dumped(mode="json") if callable(dumped) else self.audits
        return {
            "ok": self.ok,
            "index_id": self.index_id,
            "errors": [failure.to_dict() for failure in self.errors],
            "audits": audits,
            "registry_drift": list(self.registry_drift),
        }


@dataclass(frozen=True)
class _Ctx:
    """Everything the shared checks read: best-effort loads, never raising."""

    index_dir: Path
    manifest: IndexManifest
    file_bytes: Mapping[str, bytes] = field(default_factory=dict)
    missing_files: tuple[str, ...] = ()
    chunks: tuple[ChunkPayload, ...] | None = None
    chunks_error: str | None = None
    vectors: Any = None
    vectors_error: str | None = None
    kg: Any = None
    kg_error: str | None = None
    snapshot: SourcesSnapshot | None = None
    snapshot_error: str | None = None
    environ: Mapping[str, str] | None = None
    embedder_spec: Any = None


def _read_bytes(path: Path) -> bytes | None:
    try:
        if path.is_symlink():
            return None
        return path.read_bytes()
    except OSError:
        return None


def _load_context(
    index_dir: Path,
    manifest: IndexManifest,
    *,
    environ: Mapping[str, str] | None = None,
    embedder_spec: Any = None,
) -> _Ctx:
    """Read the five files best-effort; every failure is recorded, never raised."""
    directory = Path(index_dir)
    raw: dict[str, bytes] = {}
    missing: list[str] = []
    for name in INDEX_FILES:
        data = _read_bytes(directory / name)
        if data is None:
            missing.append(name)
        else:
            raw[name] = data

    chunks: tuple[ChunkPayload, ...] | None = None
    chunks_error: str | None = None
    if CHUNKS_FILE in raw:
        try:
            rows: list[ChunkPayload] = []
            for line in raw[CHUNKS_FILE].splitlines():
                if line.strip():
                    rows.append(ChunkPayload.model_validate(json.loads(line)))
            chunks = tuple(rows)
        except (ValueError, TypeError):
            chunks_error = "chunk_row_invalid"

    vectors: Any = None
    vectors_error: str | None = None
    if VECTORS_FILE in raw:
        try:
            import io

            import numpy as np

            vectors = np.load(io.BytesIO(raw[VECTORS_FILE]), allow_pickle=False)
        except Exception:  # noqa: BLE001 - any unreadable payload is a check failure
            vectors_error = "vectors_unloadable"

    compiled: Any = None
    kg_error: str | None = None
    if KG_FILE in raw or (directory / KG_FILE).exists():
        try:
            compiled = load_compiled_kg(directory / KG_FILE)
        except KgValidationError:
            kg_error = "kg_invalid"

    snapshot: SourcesSnapshot | None = None
    snapshot_error: str | None = None
    if SOURCES_FILE in raw:
        try:
            snapshot = SourcesSnapshot.model_validate(json.loads(raw[SOURCES_FILE]))
        except (ValueError, TypeError):
            snapshot_error = "sources_invalid"

    return _Ctx(
        index_dir=directory,
        manifest=manifest,
        file_bytes=raw,
        missing_files=tuple(missing),
        chunks=chunks,
        chunks_error=chunks_error,
        vectors=vectors,
        vectors_error=vectors_error,
        kg=compiled,
        kg_error=kg_error,
        snapshot=snapshot,
        snapshot_error=snapshot_error,
        environ=environ,
        embedder_spec=embedder_spec,
    )


def check_identities(ctx: _Ctx) -> CheckFailure | None:
    """Check 3: both identities recompute to ``index_id``/``vectors_id`` (D-39)."""
    manifest = ctx.manifest
    vectors_id = "vec_" + sha256_hex(canonical_json_bytes(manifest.vectors_identity))[:16]
    if vectors_id != manifest.vectors_id:
        return CheckFailure(3, "index_corrupt", "vectors_id_mismatch")
    index_id = "idx_" + sha256_hex(canonical_json_bytes(manifest.identity))[:16]
    if index_id != manifest.index_id:
        return CheckFailure(3, "index_corrupt", "index_id_mismatch")
    if manifest.identity.get("vectors_id") != manifest.vectors_id:
        return CheckFailure(3, "index_corrupt", "identity_vectors_link")
    return None


def check_formats(ctx: _Ctx) -> CheckFailure | None:
    """Check 4: supported payload/KG/index versions and the running textnorm (D-39)."""
    manifest = ctx.manifest
    if manifest.index_format_version != INDEX_FORMAT_VERSION:
        return CheckFailure(4, "schema_unsupported", "index_format_version")
    if manifest.payload_schema_version != PAYLOAD_SCHEMA:
        return CheckFailure(4, "schema_unsupported", "payload_schema_version")
    if manifest.kg_schema_version != KG_SCHEMA_VERSION:
        return CheckFailure(4, "schema_unsupported", "kg_schema_version")
    if manifest.textnorm_version != TEXTNORM_VERSION:
        return CheckFailure(4, "schema_unsupported", "textnorm_version")
    return None


def check_file_shas(ctx: _Ctx) -> CheckFailure | None:
    """Check 5: every file sha256 matches the manifest (D-39)."""
    for name in sorted(ctx.manifest.files):
        if name in ctx.missing_files or name not in ctx.file_bytes:
            return CheckFailure(5, "index_corrupt", f"missing:{name}")
        if sha256_hex(ctx.file_bytes[name]) != ctx.manifest.files[name]:
            return CheckFailure(5, "index_corrupt", f"sha_mismatch:{name}")
    return None


def check_chunks(ctx: _Ctx) -> CheckFailure | None:
    """Check 6: chunk rows validate, count, unique ids and the list sha (D-39)."""
    if ctx.chunks is None:
        return CheckFailure(6, "index_corrupt", ctx.chunks_error or "chunks_unreadable")
    expected = ctx.manifest.counts.get("n_chunks")
    if expected != len(ctx.chunks):
        return CheckFailure(6, "index_corrupt", "chunk_count_mismatch")
    seen: set[str] = set()
    for chunk in ctx.chunks:
        if chunk.chunk_id in seen:
            return CheckFailure(6, "index_corrupt", "duplicate_chunk_id")
        seen.add(chunk.chunk_id)
    listed = sha256_hex(canonical_json_bytes([chunk.chunk_id for chunk in ctx.chunks]))
    if listed != ctx.manifest.chunk_id_list_sha256:
        return CheckFailure(6, "index_corrupt", "chunk_id_list_mismatch")
    return None


def check_vectors(ctx: _Ctx) -> CheckFailure | None:
    """Check 7: ``<f4`` ``(n, dim)`` vectors, all finite, norms 1 ± 1e-3 (D-39)."""
    if ctx.vectors is None:
        return CheckFailure(7, "index_corrupt", ctx.vectors_error or "vectors_unreadable")
    import numpy as np

    array = ctx.vectors
    if not isinstance(array, np.ndarray) or array.dtype.kind != "f" or array.dtype.itemsize != 4:
        return CheckFailure(7, "index_corrupt", "vectors_dtype")
    expected_n = ctx.manifest.counts.get("n_chunks")
    expected_d = ctx.manifest.embedder.get("dim")
    if (
        not isinstance(expected_n, int)
        or not isinstance(expected_d, int)
        or array.ndim != 2
        or tuple(array.shape) != (expected_n, expected_d)
    ):
        return CheckFailure(7, "index_corrupt", "vectors_shape")
    if not bool(np.all(np.isfinite(array))):
        return CheckFailure(7, "index_corrupt", "vectors_non_finite")
    norms = np.linalg.norm(array.astype(np.float64), axis=1)
    if bool(np.any(np.abs(norms - 1.0) > _VECTOR_NORM_TOLERANCE)):
        return CheckFailure(7, "index_corrupt", "vectors_bad_norm")
    return None


def check_kg(ctx: _Ctx) -> CheckFailure | None:
    """Check 8: ``kg_version`` matches, evidence chunks exist, no alias collision (D-39)."""
    if ctx.kg is None:
        return CheckFailure(8, "index_corrupt", ctx.kg_error or "kg_unreadable")
    if ctx.kg.kg_version != ctx.manifest.kg_version:
        return CheckFailure(8, "index_corrupt", "kg_version_mismatch")
    chunk_ids = {chunk.chunk_id for chunk in ctx.chunks} if ctx.chunks is not None else set()
    issues = validate_compiled_kg(ctx.kg, chunk_ids)
    for issue in issues:
        if issue.code == "alias_collision":
            return CheckFailure(8, "alias_collision", issue.detail)
    if issues:
        first = issues[0]
        return CheckFailure(8, "index_corrupt", first.detail or first.code)
    return None


def check_sources(ctx: _Ctx) -> CheckFailure | None:
    """Check 9: ``sources.json`` parses and ``corpus_version`` matches (D-39)."""
    if ctx.snapshot is None:
        return CheckFailure(9, "index_corrupt", ctx.snapshot_error or "sources_unreadable")
    if ctx.snapshot.corpus_version != ctx.manifest.corpus_version:
        return CheckFailure(9, "index_corrupt", "sources_version_mismatch")
    return None


def check_synthetic(ctx: _Ctx) -> CheckFailure | None:
    """Check 10: synthetic content requires the ``WSI_ALLOW_SYNTHETIC_CORPUS=1`` switch (D-39)."""
    rows = ctx.chunks or ()
    synthetic = (
        bool(ctx.manifest.synthetic)
        or any(chunk.flags.synthetic for chunk in rows)
        or any(is_fixture_source(chunk.source_id) for chunk in rows)
    )
    if synthetic and not synthetic_corpus_allowed(ctx.environ):
        return CheckFailure(10, "synthetic_refused", "synthetic_without_switch")
    return None


def check_embedder_spec(ctx: _Ctx) -> CheckFailure | None:
    """Check 12 (spec half): the given embedder spec equals the manifest embedder (D-39)."""
    spec = ctx.embedder_spec
    if spec is None:
        return None
    for name in _SPEC_FIELDS:
        if ctx.manifest.embedder.get(name) != getattr(spec, name, None):
            return CheckFailure(12, "embedder_mismatch", f"embedder_field:{name}")
    return None


#: Checks 3-10 and the spec half of 12, in D-39 order: the one tuple both the
#: staged validator and the public verifier iterate (T-11-67).
SHARED_CHECKS: tuple[Callable[[_Ctx], CheckFailure | None], ...] = (
    check_identities,
    check_formats,
    check_file_shas,
    check_chunks,
    check_vectors,
    check_kg,
    check_sources,
    check_synthetic,
    check_embedder_spec,
)


def _read_staged_manifest(directory: Path) -> tuple[IndexManifest | None, str | None]:
    """The staged manifest, or ``(None, <detail>)`` when it is unreadable."""
    try:
        raw = (directory / MANIFEST_FILE).read_bytes()
    except OSError:
        return None, "manifest_unreadable"
    try:
        data = json.loads(raw)
    except ValueError:
        return None, "manifest_unparsable"
    try:
        return IndexManifest.model_validate(data), None
    except (ValueError, TypeError):
        return None, "manifest_invalid"


def verify_staged_index(
    staging_dir: Path | str,
    expected_index_id: str,
    *,
    registry: Any,
    embedder_spec: Any,
    environ: Mapping[str, str] | None = None,
) -> VerifyReport:
    """Run the private staged validator over a ``.tmp-`` build directory (D-39, R-46).

    The staging-lifecycle check replaces public checks 1-2: the directory name
    must match ``^\\.tmp-(idx_[0-9a-f]{16})-[0-9a-f]{8}$`` with group 1 equal to
    *expected_index_id*, the manifest must parse with ``status == "verifying"``
    and ``manifest.index_id == expected_index_id``.  A ``completed`` manifest is
    never accepted here.  Checks 3-10 and the spec half of 12 then run through
    :data:`SHARED_CHECKS`; 11 and the live half of 12 are skipped because the
    build already validated its *registry* (kept for signature symmetry) and
    verified the embedder.
    """
    directory = Path(staging_dir)
    match = STAGING_NAME_RE.fullmatch(directory.name)
    if match is None or match.group(1) != expected_index_id:
        return VerifyReport(
            ok=False,
            index_id=None,
            errors=(CheckFailure(1, "index_corrupt", "staging_state"),),
        )
    manifest, problem = _read_staged_manifest(directory)
    if manifest is None:
        return VerifyReport(
            ok=False,
            index_id=None,
            errors=(CheckFailure(2, "index_corrupt", problem or "manifest_invalid"),),
        )
    if manifest.status != "verifying" or manifest.index_id != expected_index_id:
        return VerifyReport(
            ok=False,
            index_id=None,
            errors=(CheckFailure(2, "index_corrupt", "staging_state"),),
        )
    ctx = _load_context(directory, manifest, environ=environ, embedder_spec=embedder_spec)
    errors = [hit for hit in (fn(ctx) for fn in SHARED_CHECKS) if hit is not None]
    return VerifyReport(ok=not errors, index_id=expected_index_id, errors=tuple(errors))
