"""The 10 provenance checks with reason codes (D-26).

Every fused candidate runs the checks in D-26 order; the first failure sends
it to ``dropped`` at stage ``provenance`` with its single reason.  Check 10
is special: it strips the invalid KG signals instead of dropping outright —
a candidate that keeps a vector route (or another valid KG signal) survives
with the reduced route, exactly as D-26's "the chunk leaves the KG list"
requires.  Only a candidate with no valid route left is dropped with
``kg_evidence_invalid``.  Provenance never rescores: fused scores are frozen
at fusion time.

Check 2 validates the store payload as a Phase 11 ``ChunkPayload`` through
the seam, but defers hash/id failures to check 3 and dosage-flag failures to
check 9, so every reason code stays reachable in order.

The context is duck-typed: the snapshot maps source ids to objects with the
``SnapshotEntry`` attributes, the live registry answers ``.get(source_id)``
with an object carrying ``.status``, the manifest sources map source ids to
``{"sections": [...], "doc_length": ...}`` mappings, and the KG edges map
edge ids to objects with ``.evidence_chunk_ids`` / ``.evidence``.  The live
registry is read on every call, so revocation applies with no rebuild.

Stdlib plus the seam (no direct ``wsi_ai.knowledge`` import, D-01).  Pure
apart from the live-registry read: no writes, no randomness.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from collections.abc import Collection, Mapping, Sequence

from pydantic import ValidationError

from wsi_ai.evidence_io import canonical_json_bytes
from wsi_ai.retrieval import knowledge_io
from wsi_ai.retrieval.canonical import sha256_hex
from wsi_ai.retrieval.fusion import Dropped, FusedCandidate

__all__ = [
    "ALL_REASONS",
    "NON_PROVENANCE_REASONS",
    "REASON_CODES",
    "STAGE_PROVENANCE",
    "ProvenanceContext",
    "apply_provenance",
    "check_provenance",
]

#: The 11 D-26 reason codes, in check order (check 1 has two).
REASON_CODES: tuple[str, ...] = (
    "source_not_allowlisted",
    "source_revoked",
    "missing_metadata",
    "snippet_hash_mismatch",
    "metadata_inconsistent",
    "section_inconsistent",
    "payload_drift",
    "label_mismatch",
    "topic_not_allowed",
    "dosage_content",
    "kg_evidence_invalid",
)

#: The 6 non-provenance drop reasons (floor, dedup and budget stages).
NON_PROVENANCE_REASONS: tuple[str, ...] = (
    "below_similarity_floor",
    "duplicate_span_overlap",
    "duplicate_near_vector",
    "budget_items",
    "budget_tokens",
    "per_source_cap",
)

#: Every reason this phase can emit.
ALL_REASONS: tuple[str, ...] = REASON_CODES + NON_PROVENANCE_REASONS

#: The drop stage owned by this module (D-33).
STAGE_PROVENANCE = "provenance"

#: The 8 snapshot metadata fields of check 4 (D-26).
_METADATA_FIELDS: tuple[str, ...] = (
    "source_sha256",
    "source_version",
    "publication_year",
    "language",
    "title",
    "publisher",
)



@dataclass(frozen=True)
class ProvenanceContext:
    """Everything the 10 checks read (D-26)."""

    snapshot: Mapping[str, Any] = field(default_factory=dict)
    live_registry: Any = None
    manifest_sources: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    predicted_label: str = ""
    allowed_topics: Collection[str] | None = None
    question_linked_seeds: Collection[str] = frozenset()
    kg_edges: Mapping[str, Any] = field(default_factory=dict)
    payloads: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    rows: Mapping[str, Any] = field(default_factory=dict)


def _payload_of(ctx: ProvenanceContext, chunk_id: str) -> dict[str, Any] | None:
    payload = ctx.payloads.get(chunk_id)
    if isinstance(payload, Mapping):
        return dict(payload)
    return None


def _row_dump_of(ctx: ProvenanceContext, chunk_id: str) -> dict[str, Any] | None:
    row = ctx.rows.get(chunk_id)
    if row is None:
        return None
    if isinstance(row, Mapping):
        return dict(row)
    dump = getattr(row, "model_dump", None)
    if callable(dump):
        dumped = dump(mode="json")
        return dict(dumped) if isinstance(dumped, Mapping) else None
    return None


def _check_allowlist(payload: Mapping[str, Any], ctx: ProvenanceContext) -> str | None:
    """Check 1: snapshot allowlist plus the live-registry read (D-26)."""
    source_id = payload.get("source_id")
    entry = ctx.snapshot.get(source_id) if isinstance(source_id, str) else None
    if entry is None or getattr(entry, "status", None) != "active":
        return "source_not_allowlisted"
    permissions = getattr(getattr(entry, "licence", None), "permissions", None)
    if permissions is None or not getattr(permissions, "ground_llm", False):
        return "source_not_allowlisted"
    live = ctx.live_registry.get(source_id) if ctx.live_registry is not None else None
    if live is None or getattr(live, "status", None) != "active":
        return "source_revoked"
    return None


def _check_metadata_shape(payload: Mapping[str, Any]) -> str | None:
    """Check 2: the payload validates as a ``ChunkPayload`` (D-26).

    Hash/id defects defer to check 3 and dosage-flag defects to check 9, so
    every reason code stays reachable in order.  Implemented by
    patch-and-revalidate: when validation fails, a copy with recomputed
    ``text_sha256`` / ``chunk_id`` and a cleared dosage flag is validated
    again.  If the patched copy passes, the defects were confined to the
    deferred fields; otherwise the payload is structurally unusable.
    """
    try:
        knowledge_io.validate_chunk_payload(dict(payload))
        return None
    except ValidationError:
        pass
    patched = dict(payload)
    text = patched.get("text")
    if isinstance(text, str):
        patched["text_sha256"] = sha256_hex(text.encode("utf-8"))
        try:
            patched["chunk_id"] = knowledge_io.compute_chunk_id(
                patched.get("source_id"),
                patched.get("section_path"),
                text,
                int(patched.get("dup_index", 1)),
            )
        except (TypeError, ValueError):
            return "missing_metadata"
    flags = patched.get("flags")
    if isinstance(flags, Mapping):
        patched["flags"] = {**flags, "contains_dosage": False}
    try:
        knowledge_io.validate_chunk_payload(patched)
    except ValidationError:
        return "missing_metadata"
    return None


def _check_hashes(payload: Mapping[str, Any]) -> str | None:
    """Check 3: text hash plus the ``dup_index``-threaded chunk id (D-26)."""
    text = payload.get("text")
    if not isinstance(text, str):
        return "snippet_hash_mismatch"
    if sha256_hex(text.encode("utf-8")) != payload.get("text_sha256"):
        return "snippet_hash_mismatch"
    try:
        dup_index = int(payload.get("dup_index", 1))
        expected = knowledge_io.compute_chunk_id(
            payload.get("source_id"), payload.get("section_path"), text, dup_index
        )
    except (TypeError, ValueError):
        return "snippet_hash_mismatch"
    if payload.get("chunk_id") != expected:
        return "snippet_hash_mismatch"
    return None


def _check_snapshot_metadata(payload: Mapping[str, Any], ctx: ProvenanceContext) -> str | None:
    """Check 4: the 8 snapshot metadata fields are equal (D-26)."""
    entry = ctx.snapshot.get(payload.get("source_id"))
    for name in _METADATA_FIELDS:
        if payload.get(name) != getattr(entry, name, None):
            return "metadata_inconsistent"
    licence = payload.get("licence")
    licence_id = licence.get("id") if isinstance(licence, Mapping) else None
    if licence_id != getattr(getattr(entry, "licence", None), "id", None):
        return "metadata_inconsistent"
    display = licence.get("display_allowed") if isinstance(licence, Mapping) else None
    if display != getattr(entry, "display_allowed", None):
        return "metadata_inconsistent"
    return None


def _check_section(payload: Mapping[str, Any], ctx: ProvenanceContext) -> str | None:
    """Check 5: section membership plus span bounds (D-26).

    ``doc_length`` comes from the manifest sources entry; ``None`` (or a
    missing key) leaves the upper bound open.
    """
    record = ctx.manifest_sources.get(payload.get("source_id"))
    if not isinstance(record, Mapping):
        return "section_inconsistent"
    sections = record.get("sections") or []
    known = [list(item) for item in sections if isinstance(item, (list, tuple))]
    section_path = payload.get("section_path")
    if not isinstance(section_path, list) or list(section_path) not in known:
        return "section_inconsistent"
    start, end = payload.get("char_start"), payload.get("char_end")
    if (
        not isinstance(start, int)
        or not isinstance(end, int)
        or isinstance(start, bool)
        or isinstance(end, bool)
        or not 0 <= start < end
    ):
        return "section_inconsistent"
    doc_length = record.get("doc_length")
    if doc_length is not None:
        try:
            if end > int(doc_length):
                return "section_inconsistent"
        except (TypeError, ValueError):
            return "section_inconsistent"
    return None


def _check_drift(chunk_id: str, payload: Mapping[str, Any], ctx: ProvenanceContext) -> str | None:
    """Check 6: the store payload hash equals the chunks-row hash (D-26)."""
    row_dump = _row_dump_of(ctx, chunk_id)
    if row_dump is None:
        return "payload_drift"
    try:
        if canonical_json_bytes(dict(payload)) != canonical_json_bytes(row_dump):
            return "payload_drift"
    except ValueError:
        return "payload_drift"
    return None


def _check_label(
    payload: Mapping[str, Any], candidate: FusedCandidate, ctx: ProvenanceContext
) -> str | None:
    """Check 7: the label applies, unless the KG route is question-linked."""
    labels = payload.get("applicable_labels") or []
    if ctx.predicted_label in labels:
        return None
    linked = set(ctx.question_linked_seeds or ())
    for signal in candidate.kg:
        if signal.seed in linked:
            return None
    return "label_mismatch"


def _check_topic(payload: Mapping[str, Any], ctx: ProvenanceContext) -> str | None:
    """Check 8: the topic is allowed for the intent (D-26)."""
    if ctx.allowed_topics is None:
        return None
    if payload.get("topic") not in set(ctx.allowed_topics):
        return "topic_not_allowed"
    return None


def _check_dosage(payload: Mapping[str, Any]) -> str | None:
    """Check 9: no dosage content (D-26)."""
    flags = payload.get("flags")
    if isinstance(flags, Mapping) and flags.get("contains_dosage"):
        return "dosage_content"
    return None


def _signal_valid(
    candidate: FusedCandidate,
    signal: Any,
    payload: Mapping[str, Any],
    text: str,
    ctx: ProvenanceContext,
) -> bool:
    """One KG signal: member chunk with the NFC quote or an overlapping span."""
    edge = ctx.kg_edges.get(signal.edge_id)
    if edge is None:
        return False
    chunk_ids = getattr(edge, "evidence_chunk_ids", None) or []
    if candidate.chunk_id not in list(chunk_ids):
        return False
    start, end = payload.get("char_start"), payload.get("char_end")
    for item in getattr(edge, "evidence", None) or []:
        if candidate.chunk_id not in list(getattr(item, "chunk_ids", None) or []):
            continue
        quote = getattr(item, "quote", "")
        if isinstance(quote, str) and quote and quote in text:
            return True
        span = getattr(item, "span", None)
        span_start, span_end = getattr(span, "start", None), getattr(span, "end", None)
        if (
            isinstance(span_start, int)
            and isinstance(span_end, int)
            and isinstance(start, int)
            and isinstance(end, int)
            and start < span_end
            and span_start < end
        ):
            return True
    return False


def check_provenance(
    candidate: FusedCandidate, ctx: ProvenanceContext
) -> tuple[str | None, tuple[Any, ...]]:
    """Run the 10 checks over one candidate; first failure wins (D-26).

    Returns ``(reason, kept_kg_signals)``: ``reason`` is ``None`` when the
    candidate survives (with check 10's invalid signals stripped), else the
    single drop reason.
    """
    payload = _payload_of(ctx, candidate.chunk_id)
    if payload is None:
        return "missing_metadata", candidate.kg
    reason = _check_allowlist(payload, ctx)
    if reason is not None:
        return reason, candidate.kg
    reason = _check_metadata_shape(payload)
    if reason is not None:
        return reason, candidate.kg
    reason = _check_hashes(payload)
    if reason is not None:
        return reason, candidate.kg
    reason = _check_snapshot_metadata(payload, ctx)
    if reason is not None:
        return reason, candidate.kg
    reason = _check_section(payload, ctx)
    if reason is not None:
        return reason, candidate.kg
    reason = _check_drift(candidate.chunk_id, payload, ctx)
    if reason is not None:
        return reason, candidate.kg
    reason = _check_label(payload, candidate, ctx)
    if reason is not None:
        return reason, candidate.kg
    reason = _check_topic(payload, ctx)
    if reason is not None:
        return reason, candidate.kg
    reason = _check_dosage(payload)
    if reason is not None:
        return reason, candidate.kg
    text = payload.get("text")
    kept = tuple(
        signal
        for signal in candidate.kg
        if isinstance(text, str) and _signal_valid(candidate, signal, payload, text, ctx)
    )
    if len(kept) != len(candidate.kg):
        vector_routes = [list_id for list_id in candidate.ranks if list_id != "kg"]
        if not vector_routes and not kept:
            return "kg_evidence_invalid", kept
    return None, kept


def apply_provenance(
    candidates: Sequence[FusedCandidate], ctx: ProvenanceContext
) -> tuple[list[FusedCandidate], list[Dropped]]:
    """Filter fused candidates through the 10 checks (D-26)."""
    from dataclasses import replace

    survivors: list[FusedCandidate] = []
    dropped: list[Dropped] = []
    for candidate in candidates:
        reason, kept = check_provenance(candidate, ctx)
        if reason is not None:
            dropped.append(
                Dropped(
                    chunk_id=candidate.chunk_id,
                    stage=STAGE_PROVENANCE,
                    reason=reason,
                    list_id=None,
                )
            )
            continue
        if len(kept) != len(candidate.kg):
            candidate = replace(candidate, kg=tuple(kept))
        survivors.append(candidate)
    return survivors, dropped
