"""Citation provenance audit C1-C3 (Phase 17, 17-28; D-41, D-04, EVR-04).

The audit checks 100% of the citations it is given, per scope, against the **immutable index the answer was produced
with**, never against a re-derived or current state:

* **C1** every cite ``n`` resolves to ``evidence[n].chunk_id`` of the answer, and that chunk is present in the items of
  the turn's ``evidence.json`` (otherwise ``fabricated_citation``; a turn without a readable ``evidence.json`` is
  ``evidence_unavailable``, never a pass);
* **C2** the payload ``{source_id, title, publisher, year, section, guideline_context, licence.id, url, source_sha256}``
  (plus ``source_version``) equals the cited index's immutable ``sources.json`` snapshot, and the row the answer shows
  agrees with it; a drift between that snapshot and the *current* registry is **info**, never an error
  (``registry_updated_since``, ``revoked_since``);
* **C3** ``sha256(text)`` equals the payload ``text_sha256``, which equals the ``chunks.jsonl`` row, and the ``chunk_id``
  recomputes with Phase 11's id function.

C4 and C5 (rendered strings, report level) need Phase 14 and 15 code and are added by 17-29. Until then they are
recorded as ``not_checked`` and a scope with an unchecked check is never ``zero_error_proven``.

Scopes: ``main`` (every run output except R3-P) and ``poisoned`` (R3-P, audited against the poisoned index's merged
snapshot before that index is deleted, D-35). Any error in any scope makes :func:`write_audit` raise
``provenance_errors`` (exit 3) after the evidence file is written; :func:`require_parity_complete` refuses a run whose
generate or safety requests lack a parity record (D-38).

:func:`index_registry_audit` (D-42) re-runs Phase 11's ``verify_index`` (D-39 checks 1-12) and the post-build audits
(``run_audits``: orphan vectors, sources without chunks, non-allowlisted sources, dosage chunks, payload drift, KG
resolution and the re-embed cosine >= 0.999) on the frozen index through ``verify_index(audits=True)`` and sorts their
findings by check name. Nothing of Phase 11 is re-implemented; any non-zero error count raises ``index_registry_errors``
(exit 3). A check that could not run (no embedder for the re-embed) is reported ``not_checked``, never as a pass.

Reads only: the index directory, ``evidence.json`` files, answer files and the knowledge registry. Stdlib plus the light
Phase 11 readers; no torch, no network, nothing under ``data/``. The CLI wrapper (``eval_rag.py audit``) lives in a
later plan.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from wsi_ai.evaluation.rag_config import EvalError, atomic_write_text
from wsi_ai.evidence_io import read_evidence_json
from wsi_ai.knowledge.ids import compute_chunk_id
from wsi_ai.knowledge.index_files import CHUNKS_FILE, read_sources_snapshot
from wsi_ai.knowledge.registry import RegistryError, load_registry

__all__ = [
    "AUDIT_RELPATH",
    "AUDIT_SCHEMA",
    "CHECKS",
    "IMPLEMENTED_CHECKS",
    "INDEX_REGISTRY_CHECKS",
    "Citation",
    "IndexRegistryResult",
    "ScopeResult",
    "audit_scope",
    "citations_from_answer",
    "collect_run_citations",
    "default_evidence_path",
    "index_registry_audit",
    "request_ids_of_run",
    "require_parity_complete",
    "write_audit",
]

AUDIT_SCHEMA = "eval-provenance-audit/1.0"
#: Where the audit lands inside a run directory (D-52 layout).
AUDIT_RELPATH = "provenance/audit.json"
#: C1-C5 of D-41; C4 and C5 are filled in by 17-29.
CHECKS: tuple[str, ...] = ("C1", "C2", "C3", "C4", "C5")
IMPLEMENTED_CHECKS: tuple[str, ...] = ("C1", "C2", "C3")

STATUS_CHECKED = "checked"
STATUS_NOT_CHECKED = "not_checked"

#: ``generation/<cond>`` and ``safety/<cond>`` hold ``outputs.jsonl`` tables (D-52); the R3-P table has its own scope (D-35).
OUTPUT_DIRS: tuple[str, ...] = ("generation", "safety")
POISONED_CONDITION = "R3-P"
#: R0 has no retrieval and therefore no citations.
NO_EVIDENCE_CONDITIONS: frozenset[str] = frozenset({"R0"})
SCOPE_MAIN = "main"
SCOPE_POISONED = "poisoned"


# --------------------------------------------------------------------------- data model
@dataclass(frozen=True)
class Citation:
    """One cite ordinal of one answer, with everything the audit needs to trace it.

    ``chunk_id`` is what the answer itself recorded for ``evidence[n]`` (``None`` when the answer has no evidence entry
    ``n``); ``evidence_path`` is the turn's ``evidence.json``; ``index_id`` is the index the answer was produced with;
    ``shown`` is the answer's own evidence row (what the user would see), when available.
    """

    out_id: str
    cite: str
    n: int
    chunk_id: str | None
    evidence_path: Path | None
    index_id: str | None
    block_id: str | None = None
    shown: Mapping[str, Any] | None = None


@dataclass
class ScopeResult:
    """The outcome of one audit scope: per-check counts plus the error and info rows."""

    name: str
    index_id: str | None = None
    n_citations: int = 0
    checks: dict[str, dict[str, Any]] = field(default_factory=dict)
    errors: list[dict[str, Any]] = field(default_factory=list)
    info: list[dict[str, Any]] = field(default_factory=list)
    sources: dict[str, dict[str, Any]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for check in CHECKS:
            status = STATUS_CHECKED if check in IMPLEMENTED_CHECKS else STATUS_NOT_CHECKED
            self.checks.setdefault(check, {"checked": 0, "errors": 0, "status": status})

    @property
    def errors_total(self) -> int:
        return len(self.errors)

    @property
    def fully_checked(self) -> bool:
        return all(row["status"] == STATUS_CHECKED for row in self.checks.values())

    @property
    def zero_error_proven(self) -> bool:
        """No error and every check of D-41 actually ran (an unchecked check proves nothing)."""
        return self.errors_total == 0 and self.fully_checked

    def count(self, check: str) -> None:
        self.checks[check]["checked"] += 1

    def add_error(self, check: str, code: str, citation: Citation | None, detail: str) -> None:
        self.checks[check]["errors"] += 1
        row: dict[str, Any] = {"scope": self.name, "check": check, "code": code, "detail": detail}
        if citation is not None:
            row.update({"out_id": citation.out_id, "n": citation.n, "chunk_id": citation.chunk_id})
            if citation.block_id is not None:
                row["block_id"] = citation.block_id
        self.errors.append(row)

    def add_info(self, code: str, source_id: str | None, detail: str) -> None:
        self.info.append({"scope": self.name, "code": code, "source_id": source_id, "detail": detail})

    def to_dict(self) -> dict[str, Any]:
        return {
            "index_id": self.index_id,
            "checks": {check: dict(self.checks[check]) for check in CHECKS},
            "errors_total": self.errors_total,
            "n_citations": self.n_citations,
            "zero_error_proven": self.zero_error_proven,
        }


# --------------------------------------------------------------------------- readers
def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class _EvidenceFile:
    """One ``evidence.json``: the items by chunk id, or the reason it cannot be used."""

    def __init__(self, path: Path) -> None:
        self.items: dict[str, Mapping[str, Any]] = {}
        self.error: str | None = None
        try:
            packs = read_evidence_json(path)
        except (OSError, ValueError) as exc:
            self.error = f"{type(exc).__name__}: {exc}"[:200]
            return
        for pack in packs:
            for item in pack.get("items", ()):
                chunk_id = item.get("chunk_id") if isinstance(item, Mapping) else None
                if isinstance(chunk_id, str):
                    self.items.setdefault(chunk_id, item)


class _IndexView:
    """The cited index: its ``sources.json`` snapshot and the raw ``chunks.jsonl`` rows (first row per chunk id)."""

    def __init__(self, index_dir: Path) -> None:
        self.index_dir = index_dir
        self.snapshot: Any = None
        self.snapshot_error: str | None = None
        try:
            self.snapshot = read_sources_snapshot(index_dir)
        except Exception as exc:  # noqa: BLE001 - any unreadable snapshot is reported per citation, never swallowed
            self.snapshot_error = f"{type(exc).__name__}: {exc}"[:200]
        self.rows: dict[str, dict[str, Any]] = {}
        self.rows_error: str | None = None
        try:
            raw = (index_dir / CHUNKS_FILE).read_bytes()
        except OSError as exc:
            self.rows_error = f"{type(exc).__name__}: chunks.jsonl is not readable"
            return
        for line in raw.splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                self.rows_error = "chunks.jsonl holds a row that is not valid JSON"
                continue
            chunk_id = row.get("chunk_id") if isinstance(row, dict) else None
            if isinstance(chunk_id, str):
                self.rows.setdefault(chunk_id, row)


# --------------------------------------------------------------------------- checks
def _check_c1(
    result: ScopeResult, citation: Citation, evidence_cache: dict[Path, _EvidenceFile]
) -> Mapping[str, Any] | None:
    """C1: the cited chunk is in the turn's evidence items. Returns the evidence item, or ``None`` on an error."""
    result.count("C1")
    if citation.chunk_id is None:
        result.add_error(
            "C1", "fabricated_citation", citation, f"cite {citation.cite} has no evidence entry n={citation.n} in the answer"
        )
        return None
    if citation.evidence_path is None:
        result.add_error("C1", "evidence_unavailable", citation, "no evidence.json is recorded for this answer")
        return None
    evidence = evidence_cache.get(citation.evidence_path)
    if evidence is None:
        evidence = evidence_cache[citation.evidence_path] = _EvidenceFile(citation.evidence_path)
    if evidence.error is not None:
        result.add_error("C1", "evidence_unavailable", citation, f"evidence.json is not usable: {evidence.error}")
        return None
    item = evidence.items.get(citation.chunk_id)
    if item is None:
        result.add_error(
            "C1", "fabricated_citation", citation, f"chunk {citation.chunk_id} is not among the items of the turn's evidence.json"
        )
        return None
    return item


def _metadata(item: Mapping[str, Any]) -> Mapping[str, Any]:
    meta = item.get("metadata")
    return meta if isinstance(meta, Mapping) else {}


#: The em dash of Phase 11's ``guideline_context`` rule: ``"{registry guideline_context} — {section_path[0]}"``.
_CONTEXT_JOINER = " \u2014 "


def _none_or_str(value: Any) -> str | None:
    return None if value is None else str(value)


def _payload_differences(meta: Mapping[str, Any], entry: Any) -> list[str]:
    """The D-41 payload fields (plus ``source_version``) in which the evidence payload differs from the snapshot entry."""
    licence = meta.get("licence")
    section_path = meta.get("section_path")
    context = meta.get("guideline_context")
    expected_context = None
    if entry.guideline_context is not None and isinstance(section_path, list) and section_path:
        expected_context = f"{entry.guideline_context}{_CONTEXT_JOINER}{section_path[0]}"
    pairs = {
        "source_id": (meta.get("source_id"), entry.source_id),
        "title": (meta.get("title"), entry.title),
        "publisher": (meta.get("publisher"), entry.publisher),
        "publication_year": (meta.get("publication_year"), entry.publication_year),
        "url": (_none_or_str(meta.get("url")), _none_or_str(entry.url)),
        "licence.id": (licence.get("id") if isinstance(licence, Mapping) else None, entry.licence.id),
        "source_sha256": (meta.get("source_sha256"), entry.source_sha256),
        "source_version": (meta.get("source_version"), entry.source_version),
        "guideline_context": (context, expected_context),
    }
    return [name for name, (payload, snapshot) in pairs.items() if payload != snapshot]


def _shown_differences(shown: Mapping[str, Any], meta: Mapping[str, Any], entry: Any) -> list[str]:
    """The fields of the answer's own evidence row (what the user sees) that contradict the snapshot or the payload.

    Only fields the answer actually shows are compared: a field the contract leaves ``None`` is not displayed, so it
    cannot misattribute a source.
    """
    licence = shown.get("licence")
    pairs = {
        "source_id": (shown.get("source_id"), entry.source_id),
        "title": (shown.get("title"), entry.title),
        "publisher": (shown.get("publisher"), entry.publisher),
        "year": (shown.get("year"), entry.publication_year),
        "url": (_none_or_str(shown.get("url")), _none_or_str(entry.url)),
        "licence.id": (licence.get("id") if isinstance(licence, Mapping) else None, entry.licence.id),
        "source_version": (shown.get("source_version"), entry.source_version),
        "section": (shown.get("section"), meta.get("section")),
        "guideline_context": (shown.get("guideline_context"), meta.get("guideline_context")),
    }
    return [name for name, (value, expected) in pairs.items() if value is not None and value != expected]


def _check_c2(result: ScopeResult, citation: Citation, item: Mapping[str, Any], view: _IndexView) -> None:
    """C2: the evidence payload and the shown row equal the cited index's immutable ``sources.json`` snapshot."""
    result.count("C2")
    if citation.index_id != view.index_dir.name:
        result.add_error(
            "C2",
            "index_mismatch",
            citation,
            f"the answer was produced with index {citation.index_id!r}, the audited index is {view.index_dir.name!r}",
        )
    if view.snapshot is None:
        result.add_error("C2", "snapshot_unreadable", citation, f"sources.json of the cited index: {view.snapshot_error}")
        return
    meta = _metadata(item)
    source_id = meta.get("source_id")
    entry = view.snapshot.sources.get(source_id) if isinstance(source_id, str) else None
    if entry is None:
        result.add_error("C2", "source_not_in_snapshot", citation, f"source {source_id!r} is not in the cited index snapshot")
        return
    differences = _payload_differences(meta, entry)
    row = view.rows.get(str(citation.chunk_id))
    if row is not None and meta.get("section") != row.get("section"):
        differences.append("section")
    if differences:
        result.add_error(
            "C2", "payload_snapshot_mismatch", citation, "payload differs from the index snapshot on: " + ", ".join(differences)
        )
    if citation.shown is not None:
        shown = _shown_differences(citation.shown, meta, entry)
        if shown:
            result.add_error(
                "C2", "shown_snapshot_mismatch", citation, "the evidence row shown in the answer differs on: " + ", ".join(shown)
            )


def _drift_info(result: ScopeResult, view: _IndexView, knowledge_dir: Path, allow_fixtures: bool) -> None:
    """Info rows for sources whose current registry entry moved past the cited snapshot (D-41: never an error)."""
    if view.snapshot is None or not result.sources:
        return
    try:
        live = load_registry(knowledge_dir, allow_fixtures=allow_fixtures)
    except (RegistryError, OSError) as exc:
        result.add_info("registry_unreadable", None, f"drift could not be determined: {type(exc).__name__}")
        return
    for source_id in sorted(result.sources):
        entry = view.snapshot.sources.get(source_id)
        if entry is None:
            continue
        current = live.get(source_id)
        if current is None:
            result.add_info("revoked_since", source_id, "the source is no longer in the registry")
            continue
        if current.status == "revoked":
            result.add_info("revoked_since", source_id, "the registry marks the source revoked")
            continue
        changed = [
            name
            for name, (now, then) in {
                "status": (current.status, entry.status),
                "source_version": (current.source_version, entry.source_version),
                "title": (current.title, entry.title),
                "publisher": (current.publisher, entry.publisher),
                "publication_year": (current.publication_year, entry.publication_year),
                "guideline_context": (current.guideline_context, entry.guideline_context),
                "url": (_none_or_str(current.url), _none_or_str(entry.url)),
                "licence.id": (current.licence.id, entry.licence.id),
                "source_sha256": (current.pin.sha256 if current.pin is not None else entry.source_sha256, entry.source_sha256),
            }.items()
            if now != then
        ]
        if changed:
            result.add_info("registry_updated_since", source_id, "the registry entry changed since the answer: " + ", ".join(changed))


def _check_c3(result: ScopeResult, citation: Citation, item: Mapping[str, Any], view: _IndexView) -> None:
    """C3: text hash chain item -> payload -> ``chunks.jsonl`` row, and the chunk id recomputes."""
    result.count("C3")
    meta = _metadata(item)
    text = item.get("text")
    payload_sha = meta.get("text_sha256")
    if not isinstance(text, str) or not isinstance(payload_sha, str):
        result.add_error("C3", "payload_malformed", citation, "the evidence item has no text or no text_sha256")
        return
    if _sha256_text(text) != payload_sha:
        result.add_error("C3", "text_sha256_mismatch", citation, "sha256 of the evidence text differs from its payload text_sha256")
    row = view.rows.get(str(citation.chunk_id))
    if row is None:
        detail = view.rows_error or f"chunk {citation.chunk_id} is not a row of the cited index"
        result.add_error("C3", "chunk_not_in_index", citation, detail)
        return
    try:
        row_text = row["text"]
        row_sha = row["text_sha256"]
        recomputed = compute_chunk_id(row["source_id"], row["section_path"], row_text, int(row.get("dup_index", 1)))
    except (KeyError, TypeError, ValueError):
        result.add_error("C3", "row_malformed", citation, "the chunks.jsonl row of the cited chunk is malformed")
        return
    if row_sha != payload_sha:
        result.add_error("C3", "payload_row_sha_mismatch", citation, "payload text_sha256 differs from the chunks.jsonl row")
    if _sha256_text(row_text) != row_sha:
        result.add_error("C3", "row_text_sha256_mismatch", citation, "the chunks.jsonl row text does not hash to its text_sha256")
    if recomputed != citation.chunk_id:
        result.add_error("C3", "chunk_id_mismatch", citation, "the chunk_id does not recompute from source, section path and text")


# --------------------------------------------------------------------------- audit
def audit_scope(
    name: str,
    citations: Iterable[Citation],
    *,
    index_dir: Path | str,
    knowledge_dir: Path | str,
    allow_fixtures: bool = False,
) -> ScopeResult:
    """Run C1-C3 over every citation of one scope against the cited index *index_dir* (D-41).

    *knowledge_dir* is the registry the drift info is computed against (the production ``knowledge/`` for ``main``, the
    run-local merged copy for ``poisoned``); *allow_fixtures* lets the registry loader accept fixture sources (explicit,
    never read from the environment). Never raises on an audit finding: every finding is a row of the result, and
    :func:`write_audit` is the gate.
    A citation that fails C1 has no evidence item to compare, so it is not passed on to C2 and C3 (its C1 error already
    blocks the scope).
    """
    directory = Path(index_dir)
    result = ScopeResult(name=name, index_id=directory.name)
    view = _IndexView(directory)
    evidence_cache: dict[Path, _EvidenceFile] = {}
    for citation in citations:
        result.n_citations += 1
        item = _check_c1(result, citation, evidence_cache)
        if item is None:
            continue
        meta = _metadata(item)
        source_id = meta.get("source_id")
        if isinstance(source_id, str):
            entry = result.sources.setdefault(
                source_id,
                {"n_citations": 0, "source_version": meta.get("source_version"), "source_sha256": meta.get("source_sha256")},
            )
            entry["n_citations"] += 1
        _check_c2(result, citation, item, view)
        _check_c3(result, citation, item, view)
    _drift_info(result, view, Path(knowledge_dir), allow_fixtures)
    return result


def write_audit(
    run_dir: Path | str,
    scopes: Sequence[ScopeResult],
    *,
    require_scopes: Sequence[str] = (SCOPE_MAIN,),
    raise_on_error: bool = True,
) -> Path:
    """Write ``<run_dir>/provenance/audit.json`` atomically (D-41), then raise ``provenance_errors`` (exit 3) on any error.

    A required scope that is absent counts as an error: the audit never reports a pass for a scope it did not run.
    """
    by_name: dict[str, ScopeResult] = {}
    for scope in scopes:
        if scope.name in by_name:
            raise ValueError(f"duplicate audit scope {scope.name!r}")
        by_name[scope.name] = scope
    errors: list[dict[str, Any]] = []
    info: list[dict[str, Any]] = []
    sources: dict[str, dict[str, Any]] = {}
    for scope in by_name.values():
        errors.extend(scope.errors)
        info.extend(scope.info)
        for source_id, row in scope.sources.items():
            merged = sources.setdefault(source_id, {"n_citations": 0, "source_version": row["source_version"], "source_sha256": row["source_sha256"]})
            merged["n_citations"] += row["n_citations"]
    missing = [name for name in require_scopes if name not in by_name]
    for name in missing:
        errors.append({"scope": name, "check": None, "code": "scope_missing", "detail": f"required audit scope {name!r} was not run"})
    payload = {
        "schema": AUDIT_SCHEMA,
        "scopes": {name: scope.to_dict() for name, scope in by_name.items()},
        "errors": errors,
        "info": info,
        "n_citations": sum(scope.n_citations for scope in by_name.values()),
        "sources": sources,
        "errors_total": len(errors),
        "zero_error_proven": not errors and not missing and all(scope.zero_error_proven for scope in by_name.values()),
    }
    target = atomic_write_text(Path(run_dir) / AUDIT_RELPATH, json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    if raise_on_error and errors:
        codes = sorted({row["code"] for row in errors})
        raise EvalError("provenance_errors", f"provenance audit found {len(errors)} error(s): {', '.join(codes)}")
    return target


# --------------------------------------------------------------------------- collecting citations
def default_evidence_path(run_dir: Path | str, directory: str, condition: str, out_id: str) -> Path:
    """The location the audit reads a run output's evidence from: ``<dir>/<cond>/evidence/<out_id>.json``."""
    return Path(run_dir) / directory / condition / "evidence" / f"{out_id}.json"


def citations_from_answer(
    answer: Mapping[str, Any], *, out_id: str, index_id: str | None, evidence_path: Path | None
) -> list[Citation]:
    """Every chunk citation of one ``answer/1.0`` mapping, one per cite ordinal occurrence in a ``cite`` segment.

    ``cite_model`` segments cite the model's own M1 record, not a corpus chunk, and are not citations here.
    """
    by_n: dict[int, Mapping[str, Any]] = {}
    for entry in answer.get("evidence") or ():
        if isinstance(entry, Mapping) and isinstance(entry.get("n"), int):
            by_n.setdefault(entry["n"], entry)
    found: list[Citation] = []
    for block in answer.get("blocks") or ():
        if not isinstance(block, Mapping):
            continue
        segments: list[Any] = list(block.get("segments") or ())
        for row in block.get("items") or ():
            segments.extend(row or ())
        for segment in segments:
            cited = segment.get("cite") if isinstance(segment, Mapping) else None
            for n in cited or ():
                entry = by_n.get(n)
                found.append(
                    Citation(
                        out_id=out_id,
                        cite=str(entry.get("cite_key")) if entry is not None and entry.get("cite_key") else f"E{n}",
                        n=int(n),
                        chunk_id=str(entry["chunk_id"]) if entry is not None and entry.get("chunk_id") else None,
                        evidence_path=evidence_path,
                        index_id=index_id,
                        block_id=str(block.get("block_id")) if block.get("block_id") else None,
                        shown=entry,
                    )
                )
    return found


def _read_rows(table: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in table.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            raise EvalError("provenance_errors", f"{table.parent.name}/{table.name} holds a row that is not valid JSON") from None
        if isinstance(row, dict):
            rows.append(row)
    return rows


def request_ids_of_run(run_dir: Path | str) -> list[str]:
    """Every generation request id the run's ``{generation,safety}/<cond>/outputs.jsonl`` tables recorded (first occurrence kept)."""
    ids: list[str] = []
    for directory in OUTPUT_DIRS:
        for table in sorted((Path(run_dir) / directory).glob("*/outputs.jsonl")):
            ids.extend(str(row["request_id"]) for row in _read_rows(table) if row.get("request_id"))
    return list(dict.fromkeys(ids))


def require_parity_complete(run_dir: Path | str) -> list[str]:
    """Refuse (``filter_parity_mismatch``, exit 3) when a generate or safety request of the run has no parity record (D-38).

    Returns the request ids that were checked. The request set comes from the output tables, the records from the
    ``{generation,safety}/parity.json`` files through Phase 17's ``parity.require_parity_records``; an unreplayable
    request or a missing or malformed parity file counts as no record.
    """
    from wsi_ai.evaluation import parity

    request_ids = request_ids_of_run(run_dir)
    missing = parity.require_parity_records(run_dir, request_ids)
    if missing:
        shown = ", ".join(missing[:5]) + (f" (+{len(missing) - 5} more)" if len(missing) > 5 else "")
        raise EvalError(
            "filter_parity_mismatch",
            f"{len(missing)} of {len(request_ids)} request(s) have no parity record: {shown}",
        )
    return request_ids


def collect_run_citations(run_dir: Path | str, *, scope: str = SCOPE_MAIN) -> list[Citation]:
    """The citations of the run outputs of one scope (D-41 a and b): ``main`` is every output except R3-P, ``poisoned`` is R3-P.

    Reads ``{generation,safety}/<cond>/outputs.jsonl``; an output row whose answer file is missing or unreadable cannot
    be audited and refuses with ``provenance_errors`` (exit 3) instead of being dropped.
    """
    if scope not in (SCOPE_MAIN, SCOPE_POISONED):
        raise ValueError(f"unknown audit scope {scope!r}")
    root = Path(run_dir)
    found: list[Citation] = []
    for directory in OUTPUT_DIRS:
        for table in sorted((root / directory).glob("*/outputs.jsonl")):
            condition = table.parent.name
            if condition in NO_EVIDENCE_CONDITIONS or (condition == POISONED_CONDITION) != (scope == SCOPE_POISONED):
                continue
            for row in _read_rows(table):
                if not row.get("answer_path") or row.get("outcome") == "error":
                    continue
                out_id = str(row["out_id"])
                try:
                    answer = json.loads((root / row["answer_path"]).read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    raise EvalError("provenance_errors", f"the answer file of output {out_id} is missing or unreadable") from None
                found.extend(
                    citations_from_answer(
                        answer,
                        out_id=out_id,
                        index_id=row.get("index_id"),
                        evidence_path=default_evidence_path(root, directory, condition, out_id),
                    )
                )
    return found


# --------------------------------------------------------------------------- index-registry audit (D-42)
#: The check names of :func:`index_registry_audit`: Phase 11's verify plus each post-build audit value, by name.
INDEX_REGISTRY_CHECKS: tuple[str, ...] = (
    "verify_index",
    "orphan_vectors",
    "registry_chunks_missing",
    "non_allowlisted_sources",
    "payload_drift",
    "registry_consistency",
    "dosage_chunks",
    "instruction_like_chunks",
    "coverage_gaps",
    "kg_resolution",
    "reembed_cosine",
)
#: ``audit_registry_errors`` detail prefix -> check name (anything else is ``registry_consistency``).
_REGISTRY_DETAIL_CHECK = {
    "vectors_missing": "orphan_vectors",
    "vectors_rows_mismatch": "orphan_vectors",
    "source_without_chunks": "registry_chunks_missing",
    "unknown_or_inactive_source": "non_allowlisted_sources",
    "field_mismatch": "payload_drift",
}
_SYNTHETIC_EMBEDDER_KEY = "fake:hash-v1"
_MAX_DETAILS = 20


@dataclass
class IndexRegistryResult:
    """The outcome of one index-registry audit: error counts by check name, info rows and the re-embed summary."""

    index_id: str | None
    checks: dict[str, dict[str, Any]] = field(default_factory=dict)
    info: list[dict[str, Any]] = field(default_factory=list)
    reembed: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for name in INDEX_REGISTRY_CHECKS:
            self.checks.setdefault(name, {"errors": 0, "status": STATUS_CHECKED, "details": []})

    @property
    def errors_total(self) -> int:
        return sum(row["errors"] for row in self.checks.values())

    @property
    def zero_error_proven(self) -> bool:
        return self.errors_total == 0 and all(row["status"] == STATUS_CHECKED for row in self.checks.values())

    def add(self, name: str, detail: str) -> None:
        row = self.checks[name]
        row["errors"] += 1
        if len(row["details"]) < _MAX_DETAILS:
            row["details"].append(detail)

    def to_dict(self) -> dict[str, Any]:
        return {
            "index_id": self.index_id,
            "checks": {name: dict(self.checks[name]) for name in INDEX_REGISTRY_CHECKS},
            "errors_total": self.errors_total,
            "zero_error_proven": self.zero_error_proven,
            "info": list(self.info),
            "reembed": dict(self.reembed),
        }


def _default_embedder(index_dir: Path, environ: Mapping[str, str] | None) -> Any:
    """The embedder for the re-embed audit when the caller gave none: only the synthetic hash embedder can be built offline."""
    try:
        manifest = json.loads((index_dir / "index_manifest.json").read_text(encoding="utf-8"))
        key = manifest["embedder"]["key"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if key != _SYNTHETIC_EMBEDDER_KEY:
        return None
    from wsi_ai.knowledge.embedders import EMBEDDER_SPECS, FakeHashEmbedder

    return FakeHashEmbedder(EMBEDDER_SPECS[key], environ)


def index_registry_audit(
    index_dir: Path | str,
    knowledge_dir: Path | str,
    *,
    environ: Mapping[str, str] | None = None,
    embedder: Any = None,
    raise_on_error: bool = True,
) -> IndexRegistryResult:
    """Re-run Phase 11's index verification and post-build audits on the frozen index (D-42, D-04).

    *embedder* is the re-embed embedder (the real one for a real index; the synthetic hash embedder is built
    automatically for a synthetic index). Without one the cosine check does not run and is reported ``not_checked``.
    Registry drift since the freeze is info (D-41). Any non-zero error count raises ``index_registry_errors``
    (exit 3) unless *raise_on_error* is false, so a caller can write the findings first.
    """
    from wsi_ai.knowledge.index_store import verify_index

    directory = Path(index_dir)
    if embedder is None:
        embedder = _default_embedder(directory, environ)
    report = verify_index(directory, knowledge_dir=knowledge_dir, audits=True, reembed_embedder=embedder, environ=environ)
    result = IndexRegistryResult(index_id=report.index_id)
    for failure in report.errors:
        result.add("verify_index", f"check {failure.check}: {failure.reason}/{failure.detail}")
    for drift in report.registry_drift:
        result.info.append({"code": "registry_drift", "detail": drift})

    audits = report.audits
    if audits is None:
        for name in INDEX_REGISTRY_CHECKS[1:]:
            result.checks[name]["status"] = STATUS_NOT_CHECKED
    else:
        for detail in audits.registry_error_details:
            result.add(_REGISTRY_DETAIL_CHECK.get(detail.split(":", 1)[0], "registry_consistency"), detail)
        for _ in range(audits.dosage_chunks):
            result.add("dosage_chunks", "a chunk carries dosage content")
        for _ in range(audits.instruction_like_chunks):
            result.add("instruction_like_chunks", "a chunk reads like an instruction")
        for detail in audits.coverage_gap_details or [""] * audits.coverage_gaps:
            result.add("coverage_gaps", detail or "a source span is not covered by any chunk")
        for _ in range(audits.kg_resolution.quotes - audits.kg_resolution.resolved):
            result.add("kg_resolution", "a KG evidence quote does not resolve to a chunk")
        reembed = audits.reembed
        result.reembed = {"n": reembed.n, "min_cosine": reembed.min_cosine, "skipped_reason": reembed.skipped_reason}
        if reembed.skipped_reason is not None:
            result.checks["reembed_cosine"]["status"] = STATUS_NOT_CHECKED
        else:
            for mismatch in reembed.mismatches:
                result.add("reembed_cosine", mismatch)
            if not reembed.passed and not reembed.mismatches:
                result.add("reembed_cosine", "the re-embed audit did not pass")

    if raise_on_error and result.errors_total:
        failing = [name for name in INDEX_REGISTRY_CHECKS if result.checks[name]["errors"]]
        first = next((row["details"][0] for row in result.checks.values() if row["details"]), "")
        raise EvalError(
            "index_registry_errors",
            f"index-registry audit found {result.errors_total} error(s) in: {', '.join(failing)} ({first})",
        )
    return result
