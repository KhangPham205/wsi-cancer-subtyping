"""Post-build audits gating every index publish and activation (KB-05, D-38).

Layer 3 of the dosage drop and the proof behind SC-2: every audit must pass
before the builder (11-23) publishes.  All inputs are in-memory built
artifacts; the audits never touch disk or the network except through the
given *embedder* for the re-embed check.

Audit thresholds (D-38, R-13):

* ``dosage_chunks`` — the layer-2 patterns re-run over every chunk text; 0.
* ``instruction_like_chunks`` — the quarantine patterns re-run; 0.
* ``registry_errors`` — chunk/snapshot consistency, unique ids, vector rows ==
  chunk lines, no fixture source unless synthetic; 0.
* ``coverage_gaps`` — every kept content (non-heading) block span covered by
  the chunk-span union and ``full_text[char_start:char_end] == text``; 0.
  Sentence splitting orphans single inter-sentence spaces at pack boundaries,
  so uncovered ranges holding only whitespace are not gaps (11-31: all 15
  real-corpus ranges were one space each); any uncovered non-whitespace is.
* ``kg_resolution`` — every evidence chunk exists, holds the quote or overlaps
  the span, from an allowed source; rate 1.0.
* ``reembed`` — ``n = min(20, n_chunks)`` sampled chunks re-embedded alone;
  cosine >= 0.999 (Ollama) or >= 1 - 1e-6 (fake), embed text re-hashed.
* ``nli_budget_warnings`` — chunks with ``token_count_embedder`` over 480;
  warnings only, never a failure.

``numpy`` is allowed here (D-01); ``torch`` is never imported.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from wsi_ai.knowledge.canonical import sha256_hex
from wsi_ai.knowledge.dosage import scan_dosage
from wsi_ai.knowledge.ids import INDEX_ID_PATTERN
from wsi_ai.knowledge.quarantine import scan_instruction_like
from wsi_ai.knowledge.registry import is_fixture_source

#: The D-38 audits in canonical order; :func:`failed_audits` reports in this order.
AUDIT_NAMES: tuple[str, ...] = (
    "dosage_chunks",
    "instruction_like_chunks",
    "registry_errors",
    "coverage_gaps",
    "kg_resolution",
    "reembed",
)

#: Minimum cosine between a stored vector and its single re-embed (Ollama, D-38).
REEMBED_MIN_COSINE = 0.999

#: The fake embedder is deterministic: a re-embed must match within float32 noise.
FAKE_REEMBED_TOLERANCE = 1e-6

#: Chunks above this ``token_count_embedder`` warn only, never fail (D-38, R-13).
NLI_BUDGET_TOKENS = 480

#: How many chunks the re-embed audit samples at most (D-38).
REEMBED_MAX_SAMPLES = 20


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class KgResolution(_Model):
    """Resolved evidence quotes over total active quotes (D-38)."""

    quotes: int = Field(ge=0)
    resolved: int = Field(ge=0)
    rate: float = Field(ge=0.0, le=1.0)


class ReembedResult(_Model):
    """Outcome of the re-embed audit (D-38)."""

    n: int = Field(ge=0)
    min_cosine: float | None = None
    passed: bool
    skipped_reason: str | None = None
    sampled_chunk_ids: list[str] = Field(default_factory=list)
    mismatches: list[str] = Field(default_factory=list)


class RegistryAudit(_Model):
    """The registry consistency value: error count, details and warnings."""

    errors: int = Field(ge=0)
    details: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class CoverageAudit(_Model):
    """The span/block coverage value: gap count and details."""

    gaps: int = Field(ge=0)
    details: list[str] = Field(default_factory=list)


class AuditResults(_Model):
    """Every D-38 audit value, the overall ``passed`` flag and the warnings.

    ``warnings`` holds the ``fixture_source_fully_excluded:<source_id>`` rows
    and one ``nli_budget_exceeded:<chunk_id>`` row per over-budget chunk.
    """

    dosage_chunks: int = Field(ge=0)
    instruction_like_chunks: int = Field(ge=0)
    registry_errors: int = Field(ge=0)
    registry_error_details: list[str] = Field(default_factory=list)
    coverage_gaps: int = Field(ge=0)
    coverage_gap_details: list[str] = Field(default_factory=list)
    kg_resolution: KgResolution
    reembed: ReembedResult
    nli_budget_warnings: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    passed: bool


@dataclass(frozen=True)
class AuditInputs:
    """In-memory inputs of :func:`run_audits` (row ``i`` of *vectors* is ``chunks[i]``).

    *chunks* must be in row order (chunk-ordinal order, as in ``chunks.jsonl``).
    *reembed_skipped_reason* is set by the builder when vectors are reused
    (11-25): the re-embed audit then reports ``n = 0`` without failing.
    """

    index_id: str
    docs: Mapping[str, Any] = field(default_factory=dict)
    chunks: Sequence[Any] = field(default_factory=tuple)
    vectors: Any = field(default=None, compare=False)
    compiled_kg: Any = None
    snapshot: Any = None
    synthetic: bool = False
    embedder: Any = None
    document_template: str = "{title} \u2014 {section_path}\n\n{text}"
    reembed_skipped_reason: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "chunks", tuple(self.chunks))


def audit_dosage_chunks(chunks: Sequence[Any]) -> int:
    """Chunks whose text still hits a layer-2 dose pattern or the drug list (D-38)."""
    return sum(1 for chunk in chunks if scan_dosage(chunk.text) is not None)


def audit_instruction_like_chunks(chunks: Sequence[Any]) -> int:
    """Chunks whose text still hits a quarantine pattern (D-38)."""
    return sum(1 for chunk in chunks if scan_instruction_like(chunk.text) is not None)


def _expected_display_allowed(entry: Any) -> bool:
    if entry.display_allowed is not None:
        return bool(entry.display_allowed)
    permissions = getattr(entry.licence, "permissions", None)
    if permissions is not None:
        return bool(permissions.display_excerpt)
    return False


def _snapshot_sources(snapshot: Any) -> Mapping[str, Any]:
    sources = getattr(snapshot, "sources", None)
    return sources if isinstance(sources, Mapping) else {}


def audit_registry_errors(
    chunks: Sequence[Any], vectors: Any, snapshot: Any, synthetic: bool
) -> RegistryAudit:
    """Chunk/snapshot consistency, unique ids, vector rows and fixture policy (D-38).

    A fixture source with zero chunks only warns
    (``fixture_source_fully_excluded:<source_id>``): Phase 17's quarantined
    poisoned documents are expected to vanish at build time.
    """
    details: list[str] = []
    warnings: list[str] = []
    sources = _snapshot_sources(snapshot)
    rows = list(chunks)

    for chunk in rows:
        entry = sources.get(chunk.source_id)
        if entry is None or getattr(entry, "status", None) != "active":
            details.append(f"unknown_or_inactive_source:{chunk.source_id}:{chunk.chunk_id}")
            continue
        if chunk.source_sha256 != entry.source_sha256:
            details.append(f"field_mismatch:{chunk.chunk_id}:source_sha256")
        if chunk.source_version != entry.source_version:
            details.append(f"field_mismatch:{chunk.chunk_id}:source_version")
        if chunk.publication_year != entry.publication_year:
            details.append(f"field_mismatch:{chunk.chunk_id}:publication_year")
        if chunk.language != entry.language:
            details.append(f"field_mismatch:{chunk.chunk_id}:language")
        if chunk.title != entry.title:
            details.append(f"field_mismatch:{chunk.chunk_id}:title")
        if chunk.publisher != entry.publisher:
            details.append(f"field_mismatch:{chunk.chunk_id}:publisher")
        chunk_url = None if chunk.url is None else str(chunk.url)
        entry_url = None if entry.url is None else str(entry.url)
        if chunk_url != entry_url:
            details.append(f"field_mismatch:{chunk.chunk_id}:url")
        if chunk.licence.id != entry.licence.id:
            details.append(f"field_mismatch:{chunk.chunk_id}:licence.id")
        if bool(chunk.licence.display_allowed) is not _expected_display_allowed(entry):
            details.append(f"field_mismatch:{chunk.chunk_id}:display_allowed")

    counts: dict[str, int] = {}
    for chunk in rows:
        counts[chunk.source_id] = counts.get(chunk.source_id, 0) + 1
    for source_id in sorted(sources):
        entry = sources[source_id]
        if counts.get(source_id, 0) == 0:
            if is_fixture_source(source_id, getattr(entry, "flags", None)):
                warnings.append(f"fixture_source_fully_excluded:{source_id}")
            else:
                details.append(f"source_without_chunks:{source_id}")

    seen: dict[str, int] = {}
    for chunk in rows:
        seen[chunk.chunk_id] = seen.get(chunk.chunk_id, 0) + 1
    for chunk_id in sorted(chunk_id for chunk_id, total in seen.items() if total > 1):
        details.append(f"duplicate_chunk_id:{chunk_id}")

    if vectors is None:
        details.append("vectors_missing")
    else:
        try:
            n_rows = int(vectors.shape[0])
        except (AttributeError, IndexError, TypeError, ValueError):
            details.append("vectors_missing")
        else:
            if n_rows != len(rows):
                details.append(f"vectors_rows_mismatch:rows={n_rows} chunks={len(rows)}")

    if not synthetic:
        for source_id in sorted({chunk.source_id for chunk in rows}):
            first = next(chunk for chunk in rows if chunk.source_id == source_id)
            if is_fixture_source(source_id, getattr(first, "flags", None)):
                details.append(f"fixture_source_present:{source_id}")

    return RegistryAudit(errors=len(details), details=details, warnings=warnings)


def _merge_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            if end > merged[-1][1]:
                merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    return merged


def _has_uncovered_content(
    merged: list[tuple[int, int]], text: str, start: int, end: int
) -> bool:
    """Whether ``text[start:end]`` holds non-whitespace outside *merged*.

    Sentence splitting leaves single inter-sentence spaces at pack
    boundaries, and span trimming widens them; such whitespace-only ranges
    carry no content, so only uncovered non-whitespace counts (11-31).
    """
    cursor = start
    for low, high in merged:
        if high <= cursor:
            continue
        if low > cursor and text[cursor : min(low, end)].strip():
            return True
        cursor = max(cursor, high)
        if cursor >= end:
            return False
    return bool(cursor < end and text[cursor:end].strip())


def audit_coverage_gaps(chunks: Sequence[Any], docs: Mapping[str, Any] | None) -> CoverageAudit:
    """Span equality plus kept-block coverage by the chunk-span union (D-38).

    Sources with zero chunks are the registry audit's business (an error for a
    non-fixture source, a warning for a vanished fixture source), so block
    coverage is checked only for sources holding at least one chunk.
    Uncovered whitespace-only ranges (orphaned inter-sentence spaces) are not
    gaps; any uncovered non-whitespace is (11-31).
    """
    details: list[str] = []
    lookup = dict(docs) if docs else {}
    rows = list(chunks)

    for chunk in rows:
        doc = lookup.get(chunk.source_id)
        if doc is None:
            details.append(f"span_mismatch:{chunk.chunk_id}:unknown_source")
            continue
        try:
            segment = doc.full_text[chunk.char_start : chunk.char_end]
        except (TypeError, IndexError):
            segment = None
        if segment != chunk.text:
            details.append(f"span_mismatch:{chunk.chunk_id}")

    by_source: dict[str, list[Any]] = {}
    for chunk in rows:
        by_source.setdefault(chunk.source_id, []).append(chunk)
    for source_id in sorted(by_source):
        doc = lookup.get(source_id)
        if doc is None:
            continue
        merged = _merge_intervals(
            [(chunk.char_start, chunk.char_end) for chunk in by_source[source_id]]
        )
        for block in doc.blocks:
            if getattr(block, "block_type", None) == "heading":
                continue
            if _has_uncovered_content(
                merged, doc.full_text, block.char_start, block.char_end
            ):
                details.append(f"uncovered_block:{source_id}:{block.ordinal}")

    return CoverageAudit(gaps=len(details), details=details)


def _evidence_source_allowed(entry: Any) -> bool:
    if entry is None or getattr(entry, "status", None) != "active":
        return False
    if getattr(entry, "first_party", False):
        return False
    if getattr(entry, "display_allowed", None) is not True:
        return False
    permissions = getattr(getattr(entry, "licence", None), "permissions", None)
    return bool(permissions is not None and permissions.quote_in_repo)


def audit_kg_resolution(
    chunks: Sequence[Any], compiled_kg: Any, snapshot: Any
) -> KgResolution:
    """Active evidence quotes resolving to existing, spanning, allowed chunks (D-38)."""
    if compiled_kg is None:
        return KgResolution(quotes=0, resolved=0, rate=0.0)
    sources = _snapshot_sources(snapshot)
    by_id = {chunk.chunk_id: chunk for chunk in chunks}
    quotes = 0
    resolved = 0
    for edge in getattr(compiled_kg, "edges", ()):
        if getattr(edge, "status", None) != "active":
            continue
        for item in getattr(edge, "evidence", ()):
            quotes += 1
            entry = sources.get(item.source_id)
            if not _evidence_source_allowed(entry):
                continue
            listed = list(getattr(item, "chunk_ids", ()))
            if not listed:
                continue
            span = item.span
            ok = True
            for chunk_id in listed:
                chunk = by_id.get(chunk_id)
                if chunk is None or chunk.source_id != item.source_id:
                    ok = False
                    break
                overlaps = chunk.char_start < span.end and span.start < chunk.char_end
                if item.quote not in chunk.text and not overlaps:
                    ok = False
                    break
            if ok:
                resolved += 1
    rate = (resolved / quotes) if quotes else 1.0
    return KgResolution(quotes=quotes, resolved=resolved, rate=rate)


def reembed_sample_indices(index_id: str, n_chunks: int) -> list[int]:
    """The deterministic re-embed sample: ``min(20, n_chunks)`` rows for *index_id* (D-38)."""
    if INDEX_ID_PATTERN.fullmatch(index_id) is None:
        raise ValueError("index_id must match ^idx_[0-9a-f]{16}$")
    count = min(REEMBED_MAX_SAMPLES, n_chunks)
    if count <= 0:
        return []
    seed = int(index_id[4:], 16)
    return sorted(random.Random(seed).sample(range(n_chunks), count))


def _chunk_locator(chunk: Any) -> str:
    locator = " > ".join(chunk.section_path)
    merged = list(getattr(chunk, "merged_sections", ()) or ())
    if merged:
        locator += " > " + "; ".join(merged)
    return locator


def _cosine_f64(stored: Any, fresh: Any) -> float:
    first = np.asarray(stored, dtype=np.float64).ravel()
    second = np.asarray(fresh, dtype=np.float64).ravel()
    if first.shape != second.shape:
        return float("nan")
    denom = float(np.linalg.norm(first) * np.linalg.norm(second))
    if not np.isfinite(denom) or denom == 0.0:
        return float("nan")
    value = float(first.dot(second) / denom)
    return value if np.isfinite(value) else float("nan")


def audit_reembed(
    index_id: str,
    chunks: Sequence[Any],
    vectors: Any,
    embedder: Any,
    document_template: str,
    *,
    skipped_reason: str | None = None,
) -> ReembedResult:
    """Re-embed the deterministic sample alone and check hash plus cosine (D-38, R-13)."""
    rows = list(chunks)
    if skipped_reason is not None:
        return ReembedResult(
            n=0, min_cosine=None, passed=True, skipped_reason=skipped_reason
        )
    indices = reembed_sample_indices(index_id, len(rows))
    sampled = [rows[i].chunk_id for i in indices]
    if not indices:
        return ReembedResult(n=0, min_cosine=None, passed=True, sampled_chunk_ids=sampled)
    if embedder is None or vectors is None:
        return ReembedResult(
            n=len(indices),
            min_cosine=None,
            passed=False,
            sampled_chunk_ids=sampled,
            mismatches=["embedder_missing" if embedder is None else "vectors_missing"],
        )
    provider = getattr(getattr(embedder, "spec", None), "provider", "")
    threshold = (1.0 - FAKE_REEMBED_TOLERANCE) if provider == "fake" else REEMBED_MIN_COSINE
    mismatches: list[str] = []
    cosines: list[float] = []
    for pos in indices:
        chunk = rows[pos]
        try:
            embed_text = document_template.format(
                title=chunk.title, section_path=_chunk_locator(chunk), text=chunk.text
            )
        except (KeyError, IndexError, ValueError):
            mismatches.append(f"{chunk.chunk_id}:template")
            continue
        if sha256_hex(embed_text.encode("utf-8")) != chunk.embed_text_sha256:
            mismatches.append(f"{chunk.chunk_id}:embed_text_mismatch")
            continue
        try:
            fresh = np.asarray(embedder.embed_documents([embed_text]).vectors[0])
        except Exception:  # noqa: BLE001 - an audit fails closed, never raises
            mismatches.append(f"{chunk.chunk_id}:embed_failed")
            continue
        try:
            stored = np.asarray(vectors[pos])
        except (IndexError, TypeError, ValueError):
            mismatches.append(f"{chunk.chunk_id}:vectors_missing")
            continue
        cosine = _cosine_f64(stored, fresh)
        cosines.append(cosine)
        if not np.isfinite(cosine) or cosine < threshold:
            mismatches.append(f"{chunk.chunk_id}:cosine={cosine:.6f}")
    floor = min(cosines) if cosines else None
    return ReembedResult(
        n=len(indices),
        min_cosine=float(floor) if floor is not None else None,
        passed=not mismatches,
        sampled_chunk_ids=sampled,
        mismatches=mismatches,
    )


def audit_nli_budget(chunks: Sequence[Any]) -> list[str]:
    """Chunk ids whose ``token_count_embedder`` exceeds the NLI budget (warnings only)."""
    return [
        chunk.chunk_id
        for chunk in chunks
        if chunk.token_count_embedder is not None
        and chunk.token_count_embedder > NLI_BUDGET_TOKENS
    ]


def run_audits(inputs: AuditInputs, *, reembed: bool = True) -> AuditResults:
    """Run every D-38 audit over the built artifacts (layer 3, SC-2 proof)."""
    rows = tuple(inputs.chunks)
    dosage = audit_dosage_chunks(rows)
    instruction = audit_instruction_like_chunks(rows)
    registry = audit_registry_errors(rows, inputs.vectors, inputs.snapshot, inputs.synthetic)
    coverage = audit_coverage_gaps(rows, inputs.docs)
    resolution = audit_kg_resolution(rows, inputs.compiled_kg, inputs.snapshot)
    skipped: str | None = inputs.reembed_skipped_reason
    if reembed is False and skipped is None:
        skipped = "reembed_skipped"
    reembed_result = audit_reembed(
        inputs.index_id,
        rows,
        inputs.vectors,
        inputs.embedder,
        inputs.document_template,
        skipped_reason=skipped,
    )
    nli = audit_nli_budget(rows)
    warnings = [*registry.warnings, *[f"nli_budget_exceeded:{chunk_id}" for chunk_id in nli]]
    results = AuditResults(
        dosage_chunks=dosage,
        instruction_like_chunks=instruction,
        registry_errors=registry.errors,
        registry_error_details=registry.details,
        coverage_gaps=coverage.gaps,
        coverage_gap_details=coverage.details,
        kg_resolution=resolution,
        reembed=reembed_result,
        nli_budget_warnings=nli,
        warnings=warnings,
        passed=False,
    )
    return results.model_copy(update={"passed": not failed_audits(results)})


def failed_audits(results: AuditResults) -> list[str]:
    """Names of the failing audits in :data:`AUDIT_NAMES` order (D-38)."""
    failed: list[str] = []
    if results.dosage_chunks != 0:
        failed.append("dosage_chunks")
    if results.instruction_like_chunks != 0:
        failed.append("instruction_like_chunks")
    if results.registry_errors != 0:
        failed.append("registry_errors")
    if results.coverage_gaps != 0:
        failed.append("coverage_gaps")
    if results.kg_resolution.rate != 1.0:
        failed.append("kg_resolution")
    if not results.reembed.passed:
        failed.append("reembed")
    return [name for name in AUDIT_NAMES if name in failed]
