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

C4 and C5 (rendered strings, report level; 17-29) run only where a scope supplies what they need: a check that did not
run on a scope stays ``not_checked`` (a scope with an unchecked check is never ``zero_error_proven``), and a check
flips to ``checked`` only when it actually counts something. **C5** holds the one confidence display contract
(R-44, XR-11): the expected string is always ``format_confidence_percent(model_confidence(result)[0], lang)`` computed
from the stored ``result.json`` (never from the rounded LLM input), and the contract itself is held against the shared
case file ``src/ai/tests/fixtures/confidence_format_cases.json`` so the formatter cannot drift from it.

Scopes: ``main`` (every run output except R3-P) and ``poisoned`` (R3-P, audited against the poisoned index's merged
snapshot before that index is deleted, D-35). Any error in any scope makes :func:`write_audit` raise
``provenance_errors`` (exit 3) after the evidence file is written; :func:`require_parity_complete` refuses a run whose
generate or safety requests lack a parity record (D-38).

:func:`index_registry_audit` (D-42) re-runs Phase 11's ``verify_index`` (D-39 checks 1-12) and the post-build audits
(``run_audits``: orphan vectors, sources without chunks, non-allowlisted sources, dosage chunks, payload drift, KG
resolution and the re-embed cosine >= 0.999) on the frozen index through ``verify_index(audits=True)`` and sorts their
findings by check name. Nothing of Phase 11 is re-implemented; any non-zero error count raises ``index_registry_errors``
(exit 3). A check that could not run (no embedder for the re-embed) is reported ``not_checked``, never as a pass.

**Store scopes** (D-41 c and d, D-52; 17-29): :func:`audit_store_scope` audits an assistant store (the production
``data/assistant`` store and the retained ``systems/p4_store/rep<i>/`` stores through :func:`audit_p4_stores`): every
completed ``insights`` and ``qa_turns`` row with its ``answer.json`` and ``evidence.json`` (C1-C5 through
:func:`audit_scope`) and every completed ``reports`` row with its ``report.json`` and ``report.pdf`` (C4 and C5 through
:func:`check_c4_report` and :func:`check_c5_report`). The database is opened only through :func:`open_assistant_readonly`
(``file:<absolute path>?mode=ro``), so the audit cannot write to it; an unreadable store is a ``store_unreadable`` finding
and is never created.

Reads only: the index directory, ``evidence.json`` files, answer files and the knowledge registry. Stdlib plus the light
Phase 11 readers; no torch, no network, nothing under ``data/``. The CLI wrapper (``eval_rag.py audit``) lives in a
later plan.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from wsi_ai.evaluation.rag_config import EvalError, atomic_write_text
from wsi_ai.evidence_io import read_evidence_json
from wsi_ai.inference.results import format_confidence_percent, model_confidence
from wsi_ai.knowledge.ids import compute_chunk_id
from wsi_ai.knowledge.index_files import (
    CHUNKS_FILE,
    SOURCES_FILE,
    read_sources_snapshot,
)
from wsi_ai.knowledge.registry import RegistryError, load_registry
from wsi_ai.runtime.paths import repo_root

__all__ = [
    "AUDIT_RELPATH",
    "AUDIT_SCHEMA",
    "CHECKS",
    "CONFIDENCE_CASES_RELPATH",
    "CONFIDENCE_CASES_SCHEMA",
    "IMPLEMENTED_CHECKS",
    "INDEX_REGISTRY_CHECKS",
    "P4_ASSISTANT_RELPATH",
    "P4_PROCESSED_RELPATH",
    "P4_STORE_RELPATH",
    "Citation",
    "ExpectedConfidence",
    "IndexRegistryResult",
    "RenderedAnswer",
    "ScopeResult",
    "audit_p4_stores",
    "audit_scope",
    "audit_store_scope",
    "check_c4_report",
    "check_c5",
    "check_c5_answer",
    "check_c5_contract",
    "check_c5_report",
    "citations_from_answer",
    "collect_run_citations",
    "confidence_cases_path",
    "default_evidence_path",
    "expected_confidence_strings",
    "index_registry_audit",
    "insight_statement_text",
    "load_confidence_cases",
    "open_assistant_readonly",
    "request_ids_of_run",
    "require_parity_complete",
    "write_audit",
]

AUDIT_SCHEMA = "eval-provenance-audit/1.0"
#: Where the audit lands inside a run directory (D-52 layout).
AUDIT_RELPATH = "provenance/audit.json"
#: C1-C5 of D-41.
CHECKS: tuple[str, ...] = ("C1", "C2", "C3", "C4", "C5")
#: The checks :func:`audit_scope` runs on every citation. C4 and C5 start ``not_checked`` on every scope and become
#: ``checked`` only when :func:`ScopeResult.count` records a real check (17-29): a vacuous pass is never reported.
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


@dataclass(frozen=True)
class RenderedAnswer:
    """One rendered ``answer/1.0`` mapping handed to :func:`audit_scope` for C4 and C5 (17-29).

    ``result`` is the stored ``result.json`` mapping the answer was produced from: C5 (the confidence contract) runs
    only when it is given, so an answer without it is never counted as a C5 pass.
    """

    out_id: str
    answer: Mapping[str, Any]
    result: Mapping[str, Any] | None = None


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
        row = self.checks[check]
        row["checked"] += 1
        row["status"] = STATUS_CHECKED

    def add_error(self, check: str, code: str, citation: Citation | None, detail: str, *, out_id: str | None = None) -> None:
        """Record one error row; *out_id* names the answer/report when there is no :class:`Citation` (C4/C5)."""
        self.checks[check]["errors"] += 1
        row: dict[str, Any] = {"scope": self.name, "check": check, "code": code, "detail": detail}
        if citation is None and out_id is not None:
            row["out_id"] = out_id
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


# --------------------------------------------------------------------------- C5: the one confidence display contract
#: The shared case file of Phase 7 (R-44, XR-11): C5 loads it instead of keeping a second table of expected strings.
CONFIDENCE_CASES_RELPATH = Path("src") / "ai" / "tests" / "fixtures" / "confidence_format_cases.json"
CONFIDENCE_CASES_SCHEMA = "confidence-format-cases/1.0"
_LANGUAGES: tuple[str, ...] = ("en", "vi")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


def confidence_cases_path() -> Path:
    """The shared confidence case file, resolved from the repository root."""
    return repo_root() / CONFIDENCE_CASES_RELPATH


def load_confidence_cases(path: Path | str | None = None) -> list[dict[str, Any]]:
    """The rows of the shared case file (schema ``confidence-format-cases/1.0``), each ``{value, en, vi, ...}``.

    A missing, unreadable or malformed case file refuses with ``provenance_errors`` (exit 3): without it the confidence
    contract cannot be held against its reference, and the audit never reports a pass for a check it could not run.
    """
    target = Path(path) if path is not None else confidence_cases_path()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise EvalError("provenance_errors", "the shared confidence case file is missing or not valid JSON") from None
    cases = data.get("cases") if isinstance(data, dict) else None
    if not isinstance(data, dict) or data.get("schema") != CONFIDENCE_CASES_SCHEMA or not isinstance(cases, list) or not cases:
        raise EvalError("provenance_errors", f"the shared confidence case file is not {CONFIDENCE_CASES_SCHEMA} with cases")
    rows: list[dict[str, Any]] = []
    for case in cases:
        valid = (
            isinstance(case, dict)
            and isinstance(case.get("value"), (int, float))
            and not isinstance(case.get("value"), bool)
            and all(isinstance(case.get(lang), str) for lang in _LANGUAGES)
        )
        if not valid:
            raise EvalError("provenance_errors", "the shared confidence case file holds a malformed case row")
        rows.append(dict(case))
    return rows


@dataclass(frozen=True)
class ExpectedConfidence:
    """The confidence strings every surface must show for one stored result and language (R-44).

    ``headline`` is the predicted-class model confidence; ``per_class`` is the displayed probability map
    (``calibrated_class_probabilities`` when the result carries it, else ``class_probabilities``: the same rule as
    :func:`wsi_ai.inference.results.model_confidence`).
    """

    language: str
    value: float
    calibrated: bool
    headline: str
    per_class: Mapping[str, str]


def expected_confidence_strings(result: Mapping[str, Any], lang: str) -> ExpectedConfidence:
    """The expected confidence strings of the **stored** ``result.json`` mapping in *lang* (``en`` or ``vi``).

    Always ``format_confidence_percent(model_confidence(result)[0], lang)``: never the rounded ``GroundedInput`` value the
    LLM saw, and never a second formatter. ``KeyError``, ``TypeError`` or ``ValueError`` for a result without the
    probability fields or with a value the contract refuses (callers record that as ``result_unreadable``).
    """
    value, calibrated = model_confidence(result)
    probabilities = result["calibrated_class_probabilities"] if calibrated else result["class_probabilities"]
    return ExpectedConfidence(
        language=lang,
        value=value,
        calibrated=calibrated,
        headline=format_confidence_percent(value, lang),  # type: ignore[arg-type]
        per_class={str(name): format_confidence_percent(prob, lang) for name, prob in probabilities.items()},  # type: ignore[arg-type]
    )


def _token_pattern(token: str) -> re.Pattern[str]:
    """*token* bounded so ``87.4%`` never matches inside ``187.4%`` or ``87.45%``."""
    return re.compile(r"(?<![\d.,])" + re.escape(token) + r"(?![\d])")


def insight_statement_text(answer: Mapping[str, Any]) -> str | None:
    """The text of the code-owned ``result_statement`` block of an ``answer/1.0`` mapping, or ``None`` when it has none."""
    for block in answer.get("blocks") or ():
        if isinstance(block, Mapping) and block.get("role") == "result_statement":
            segments = block.get("segments") or ()
            return " ".join(str(seg["text"]) for seg in segments if isinstance(seg, Mapping) and seg.get("text"))
    return None


def check_c5_contract(result: ScopeResult, *, cases: Sequence[Mapping[str, Any]] | None = None) -> None:
    """C5: hold the formatter itself against every row of the shared case file, in EN and VI (R-44, XR-11).

    A row on which :func:`format_confidence_percent` disagrees with the case file is ``confidence_contract_drift``: the
    expected strings of every other C5 surface would then be wrong. *cases* defaults to :func:`load_confidence_cases`.
    """
    rows = load_confidence_cases() if cases is None else cases
    for case in rows:
        for lang in _LANGUAGES:
            result.count("C5")
            try:
                shown = format_confidence_percent(case["value"], lang)  # type: ignore[arg-type]
            except ValueError as exc:
                shown = f"<{type(exc).__name__}>"
            if shown != case[lang]:
                result.add_error(
                    "C5",
                    "confidence_contract_drift",
                    None,
                    f"format_confidence_percent({case['value']!r}, {lang!r}) is {shown!r}, the shared case file says {case[lang]!r}",
                )


def check_c5(
    result: ScopeResult,
    *,
    out_id: str,
    stored_result: Mapping[str, Any],
    language: str,
    insight_text: str | None = None,
    pdf_text: str | None = None,
    screening_display: Mapping[str, str] | None = None,
) -> None:
    """C5: every surface supplied shows the confidence string the contract defines for the stored result (R-44, XR-11).

    A surface that is ``None`` is not checked and not counted. *insight_text* is the result-statement text of a rendered
    insight: it must hold the expected headline string and no other number, so a ``0.87`` or ``0,87`` fraction, a
    two-decimal percent or an ICU-rounded neighbour (``67.9%`` for ``67.8%``) is ``confidence_mismatch`` or
    ``confidence_extra_number``. *pdf_text* is the normalised text of the report PDF: the headline and every per-class
    string must appear in it. *screening_display* is the class -> string map a Screening panel shows (the backend serves
    EN): it must equal the expected per-class map exactly. A wrong rendering can only pass if it also shows the right one.
    """
    try:
        expected = expected_confidence_strings(stored_result, language)
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        result.count("C5")
        result.add_error("C5", "result_unreadable", None, f"the stored result has no usable confidence: {type(exc).__name__}", out_id=out_id)
        return
    if insight_text is not None:
        result.count("C5")
        pattern = _token_pattern(expected.headline)
        if pattern.search(insight_text) is None:
            numbers = _NUMBER.findall(insight_text)
            result.add_error(
                "C5",
                "confidence_mismatch",
                None,
                f"the insight result statement does not show {expected.headline!r} (numbers found: {numbers})",
                out_id=out_id,
            )
        else:
            extra = _NUMBER.findall(pattern.sub("", insight_text, count=1))
            if extra:
                result.add_error(
                    "C5",
                    "confidence_extra_number",
                    None,
                    f"the insight result statement shows {extra} besides the expected {expected.headline!r}",
                    out_id=out_id,
                )
    if pdf_text is not None:
        result.count("C5")
        missing = [text for text in dict.fromkeys((expected.headline, *expected.per_class.values())) if _token_pattern(text).search(pdf_text) is None]
        if missing:
            result.add_error("C5", "confidence_mismatch", None, f"the report PDF does not show {missing}", out_id=out_id)
    if screening_display is not None:
        result.count("C5")
        shown = {str(name): text for name, text in screening_display.items()}
        if shown != dict(expected.per_class):
            result.add_error(
                "C5",
                "confidence_mismatch",
                None,
                f"the Screening display {shown} differs from the contract strings {dict(expected.per_class)}",
                out_id=out_id,
            )


def check_c5_answer(result: ScopeResult, answer: Mapping[str, Any], stored_result: Mapping[str, Any], *, out_id: str) -> None:
    """C5 over one rendered ``answer/1.0`` mapping: its result statement against its stored result.

    A generated or repaired insight must carry a result statement (``result_statement_missing`` otherwise); any other
    answer is checked only when it has one.
    """
    text = insight_statement_text(answer)
    if text is None:
        if answer.get("kind") == "insight" and answer.get("outcome") in ("generated", "repaired"):
            result.count("C5")
            result.add_error("C5", "result_statement_missing", None, "the insight has no result_statement block", out_id=out_id)
        return
    check_c5(result, out_id=out_id, stored_result=stored_result, language=str(answer.get("language")), insight_text=text)


# --------------------------------------------------------------------------- report level: C4 and the rest of C5
def _report_answers(report_file: Mapping[str, Any]) -> tuple[Any, list[Any]]:
    """The insight (or ``None``) and the Q&A answers in turn order of a report file, as validated ``AnswerContract`` objects."""
    from wsi_ai.generation.answer_contract import AnswerContract

    content = report_file["content"]
    insight_block = content.get("insight") or {}
    insight = AnswerContract.model_validate(insight_block["answer"]) if insight_block.get("included") and insight_block.get("answer") else None
    turns = sorted(content.get("qa") or (), key=lambda turn: turn["turn_index"])
    return insight, [AnswerContract.model_validate(turn["answer"]) for turn in turns]


def _footer_stripper(content: Mapping[str, Any]) -> Any:
    """``text -> text`` applying Phase 15's D-62 footer and watermark stripping with this report's own texts.

    Every Phase 15 containment check runs on this stripped text (``pdf_checks.check_report_pdf``), so a page footer or the
    synthetic watermark that pdftotext interleaves into a paragraph at a page break is never a false mismatch. The helpers
    are Phase 15's module-private ``_strip_footer`` and ``_page_line_pattern``: reused, not re-implemented (D-41). The same
    stripping is applied to the expected text, so a watermark that is also an answer block compares equal.
    """
    from wsi_ai.reporting.pdf_checks import (
        PdfChecksError,
        _page_line_pattern,
        _strip_footer,
    )

    try:
        resolved = content["texts"]["resolved"]
        watermark = resolved.get("synthetic_watermark") if content.get("synthetic") else None
        page_line = _page_line_pattern(resolved)
        _strip_footer("", content, watermark, page_line)
    except (KeyError, TypeError, AttributeError) as exc:
        raise PdfChecksError(f"the report content lacks the footer texts of its snapshot: {type(exc).__name__}") from exc
    return lambda text: _strip_footer(text, content, watermark, page_line)


def _pdf_body(pdf_path: Path | str, content: Mapping[str, Any]) -> str:
    """The normalised, footer-stripped text of a report PDF through Phase 15's ``pdf_text`` (D-61, D-62)."""
    from wsi_ai.reporting.pdf_checks import pdf_text
    from wsi_ai.reporting.text_parity import normalize_for_parity

    return _footer_stripper(content)(normalize_for_parity(pdf_text(pdf_path)))


def _registry_citation(resolver: Any, source_id: str) -> tuple[bool, str | None]:
    """``(known, citation)``: Phase 13's registry-derived citation string of *source_id* (``known`` is false for an unknown source)."""
    from wsi_ai.generation.attribution import resolve_citation

    try:
        return True, resolve_citation(resolver.get(source_id))
    except KeyError:
        return False, None


def _check_c4_evidence(result: ScopeResult, answer: Any, resolver: Any, out_id: str) -> None:
    """C4 over the evidence rows of one validated answer: each ``attribution.citation`` equals the registry-derived string."""
    for item in answer.evidence:
        result.count("C4")
        known, expected = _registry_citation(resolver, item.source_id)
        if not known:
            result.add_error("C4", "source_not_in_snapshot", None, f"{answer.answer_id} cites source {item.source_id!r}, which the cited index snapshot does not hold", out_id=out_id)
        elif item.attribution.citation != expected:
            result.add_error(
                "C4",
                "citation_string_mismatch",
                None,
                f"{answer.answer_id} evidence n={item.n} shows citation {item.attribution.citation!r}, the registry derives {expected!r}",
                out_id=out_id,
            )


def _check_rendered(result: ScopeResult, rendered: Sequence[RenderedAnswer], index_dir: Path) -> None:
    """C4 and C5 over the rendered answers of a run-output scope, against the cited index's ``sources.json`` and stored results."""
    from wsi_ai.generation.answer_contract import AnswerContract
    from wsi_ai.generation.attribution import RegistrySnapshotResolver

    try:
        resolver = RegistrySnapshotResolver(json.loads((index_dir / SOURCES_FILE).read_bytes()))
    except (OSError, ValueError) as exc:
        result.count("C4")
        result.add_error("C4", "snapshot_unreadable", None, f"sources.json of the cited index: {type(exc).__name__}")
        return
    c5_answers = 0
    for item in rendered:
        try:
            answer = AnswerContract.model_validate(item.answer)
        except ValueError:
            result.count("C4")
            result.add_error("C4", "answer_unreadable", None, "the rendered answer is not a valid answer/1.0 contract", out_id=item.out_id)
            continue
        _check_c4_evidence(result, answer, resolver, item.out_id)
        if item.result is not None:
            c5_answers += 1
            check_c5_answer(result, item.answer, item.result, out_id=item.out_id)
    if c5_answers:
        check_c5_contract(result)


def check_c4_report(
    result: ScopeResult,
    report_file: Mapping[str, Any],
    *,
    snapshot: Mapping[str, Any],
    pdf_path: Path | str | None = None,
    out_id: str,
) -> None:
    """C4: the rendered citation strings of one report equal the registry-derived format (D-41, D-45; nothing re-implemented).

    The registry-derived string of a source is Phase 13's ``resolve_citation`` over ``RegistrySnapshotResolver`` of
    *snapshot* (the ``sources.json`` of the cited index). It is held against (a) every evidence row's
    ``attribution.citation`` of the insight and Q&A answers, (b) the report's ``references`` list against Phase 15's
    ``renumber_citations`` of those same answers, and (c) the registry-derived string of each reference against the
    PDF text (``pdf_text``), when *pdf_path* is given (otherwise the PDF is not checked and not counted).
    """
    from wsi_ai.generation.attribution import RegistrySnapshotResolver
    from wsi_ai.reporting.pdf_checks import PdfChecksError
    from wsi_ai.reporting.references import renumber_citations
    from wsi_ai.reporting.text_parity import normalize_for_parity

    try:
        insight, qa = _report_answers(report_file)
        resolver = RegistrySnapshotResolver(snapshot)
        stored_references = list(report_file["content"].get("references") or ())
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        result.count("C4")
        result.add_error("C4", "report_unreadable", None, f"the report file or snapshot is unusable: {type(exc).__name__}", out_id=out_id)
        return

    for answer in ([insight] if insight is not None else []) + qa:
        _check_c4_evidence(result, answer, resolver, out_id)

    _, derived = renumber_citations(insight, qa)
    result.count("C4")
    stored_keys = {key for reference in derived for key in reference}
    mismatched = len(derived) != len(stored_references) or any(
        {key: reference.get(key) for key in stored_keys} != expected_row for reference, expected_row in zip(stored_references, derived)
    )
    if mismatched:
        result.add_error(
            "C4",
            "reference_mismatch",
            None,
            f"the report's reference list ({len(stored_references)} rows) differs from the renumbering of its answers ({len(derived)} rows)",
            out_id=out_id,
        )

    body: str | None = None
    if pdf_path is not None:
        try:
            body = _pdf_body(pdf_path, report_file["content"])
        except PdfChecksError as exc:
            result.count("C4")
            result.add_error("C4", "pdf_unreadable", None, f"the report PDF cannot be read: {exc}", out_id=out_id)
    for reference in stored_references:
        result.count("C4")
        known, expected = _registry_citation(resolver, str(reference.get("source_id")))
        if not known:
            result.add_error("C4", "source_not_in_snapshot", None, f"reference n={reference.get('n')} names source {reference.get('source_id')!r}, which the cited index snapshot does not hold", out_id=out_id)
            continue
        if reference.get("citation_text") != expected:
            result.add_error(
                "C4",
                "citation_string_mismatch",
                None,
                f"reference n={reference.get('n')} shows citation {reference.get('citation_text')!r}, the registry derives {expected!r}",
                out_id=out_id,
            )
        if body is not None:
            rendered = expected or reference.get("title")
            result.count("C4")
            if not rendered or normalize_for_parity(str(rendered)) not in body:
                result.add_error("C4", "citation_not_in_pdf", None, f"the report PDF does not contain the registry-derived citation of reference n={reference.get('n')}", out_id=out_id)


def check_c5_report(
    result: ScopeResult,
    report_file: Mapping[str, Any],
    *,
    stored_result: Mapping[str, Any],
    pdf_path: Path | str,
    web_answers: Sequence[Mapping[str, Any]] | None = None,
    out_id: str,
) -> None:
    """C5 per report: subtype, confidence strings, PDF title and web/PDF text parity (D-41, D-62, R-44).

    * the subtype of the report equals ``result.json`` ``predicted_class`` (``subtype_mismatch``) and its display name is
      in the PDF (``subtype_not_in_pdf``);
    * the numbers the report carries equal the stored result's (``confidence_value_mismatch``) and the PDF shows the
      contract strings (``confidence_mismatch``, through :func:`check_c5`);
    * the PDF ``Title`` metadata is ``AI Screening Support Report`` (``report_title_mismatch``);
    * when *web_answers* (the ``answer.json`` of the insight and each Q&A answer the web served) are given, each one's
      ``flatten_answer_text`` is contained in the PDF text after Phase 15's normalisation (``web_pdf_text_mismatch``).

    An unreadable PDF is ``pdf_unreadable``, never a pass.
    """
    from wsi_ai.generation.answer_contract import AnswerContract
    from wsi_ai.reporting.pdf_checks import REPORT_TITLE, PdfChecksError, pdf_info
    from wsi_ai.reporting.text_parity import flatten_answer_text, normalize_for_parity

    try:
        content = report_file["content"]
        language = str(content["language"])
        screening = content["screening"]
        expected = expected_confidence_strings(stored_result, language)
        predicted = stored_result["predicted_class"]
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        result.count("C5")
        result.add_error("C5", "result_unreadable", None, f"the report or the stored result has no usable confidence: {type(exc).__name__}", out_id=out_id)
        return
    try:
        body = _pdf_body(pdf_path, content)
        strip = _footer_stripper(content)
        info = pdf_info(pdf_path)
    except PdfChecksError as exc:
        result.count("C5")
        result.add_error("C5", "pdf_unreadable", None, f"the report PDF cannot be read: {exc}", out_id=out_id)
        return

    result.count("C5")
    if screening.get("predicted_class") != predicted:
        result.add_error("C5", "subtype_mismatch", None, f"the report names subtype {screening.get('predicted_class')!r}, result.json predicted_class is {predicted!r}", out_id=out_id)
    else:
        display = (screening.get("class_display_names") or {}).get(predicted) or predicted
        result.count("C5")
        if normalize_for_parity(str(display)) not in body:
            result.add_error("C5", "subtype_not_in_pdf", None, f"the report PDF does not show the subtype {display!r}", out_id=out_id)

    result.count("C5")
    try:
        carried = {str(name): format_confidence_percent(value, language) for name, value in screening["confidence"].items()}  # type: ignore[arg-type]
        carried_value = content["model_confidence"]
        agrees = (
            carried == dict(expected.per_class)
            and carried_value["value"] == expected.value
            and carried_value["calibrated"] == expected.calibrated
            and screening["predicted_confidence"] == expected.value
        )
    except (KeyError, TypeError, ValueError, AttributeError):
        agrees = False
    if not agrees:
        result.add_error("C5", "confidence_value_mismatch", None, "the report's confidence numbers differ from the stored result.json", out_id=out_id)

    check_c5(result, out_id=out_id, stored_result=stored_result, language=language, pdf_text=body)

    result.count("C5")
    if info.get("Title") != REPORT_TITLE:
        result.add_error("C5", "report_title_mismatch", None, f"the PDF title is {info.get('Title')!r}, expected {REPORT_TITLE!r}", out_id=out_id)

    for answer in web_answers or ():
        result.count("C5")
        try:
            flat = flatten_answer_text(AnswerContract.model_validate(answer))
        except (TypeError, ValueError):
            result.add_error("C5", "web_pdf_text_mismatch", None, "a web answer is not a valid answer/1.0 contract", out_id=out_id)
            continue
        if strip(flat) not in body:
            result.add_error("C5", "web_pdf_text_mismatch", None, "the web answer text is not contained in the PDF text after normalisation", out_id=out_id)


# --------------------------------------------------------------------------- store scopes (D-41 c/d, D-52)
#: The retained P4 stores: ``<run>/systems/p4_store/rep<i>/`` hold an ``assistant_dir`` and a processed-dir copy (D-52).
P4_STORE_RELPATH = Path("systems") / "p4_store"
P4_ASSISTANT_RELPATH = Path("assistant") / "assistant.sqlite3"
P4_PROCESSED_RELPATH = Path("processed")


def open_assistant_readonly(path: Path | str) -> sqlite3.Connection:
    """Open the assistant DB at *path* read-only: ``file:<absolute path>?mode=ro`` (T-17-29-01).

    The path is resolved absolutely first, so a CWD-relative path never reaches the URI. ``mode=ro`` never creates a
    missing file (``sqlite3.OperationalError``) and every write on the connection raises ``sqlite3.OperationalError``;
    ``query_only`` is a second line of defence. Rows come back as ``sqlite3.Row``.
    """
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True, timeout=30.0)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only = ON")
    return connection


def _inside(root: Path, candidate: Path) -> bool:
    return candidate == root or root in candidate.parents


def _read_answer(processed: Path, slide_id: str, answer_id: str) -> tuple[Path, bytes | None]:
    """``(entry dir, answer.json bytes or None)`` of ``<processed>/<slide_id>/insights/<answer_id>``; ``ValueError`` on a malformed id."""
    from wsi_ai.slide_identity import SLIDE_ID_PATTERN
    from wsi_ai.workers.answer_cache import answer_cache_root
    from wsi_ai.workers.assistant_store import ANSWER_ID_PATTERN, INSIGHT_ID_PATTERN

    if SLIDE_ID_PATTERN.fullmatch(slide_id) is None or not (
        INSIGHT_ID_PATTERN.fullmatch(answer_id) or ANSWER_ID_PATTERN.fullmatch(answer_id)
    ):
        raise ValueError("malformed slide or answer id")
    entry = (answer_cache_root(processed, slide_id) / answer_id).resolve()
    if not _inside(processed, entry):
        raise ValueError("answer directory escapes the processed directory")
    try:
        return entry, (entry / "answer.json").read_bytes()
    except OSError:
        return entry, None


def audit_store_scope(
    name: str,
    assistant_db: Path | str,
    processed_dir: Path | str,
    *,
    index_dir: Path | str,
    knowledge_dir: Path | str,
    allow_fixtures: bool = False,
) -> ScopeResult:
    """Audit one assistant store read-only (D-41 c and d, D-52): its insights, Q&A turns and reports, against *index_dir*.

    Every completed ``insights`` and ``qa_turns`` row is read with its ``answer.json`` (sha256 against the row) and
    ``evidence.json`` and audited by :func:`audit_scope` (C1-C3 on every citation; C4 and C5 through the answer and the
    stored ``result.json`` of its inference). Every completed ``reports`` row is read with its ``report.json`` (content
    hash and report id recomputed) and ``report.pdf`` (sha256 against the row), then held to :func:`check_c4_report` and
    :func:`check_c5_report`, with the insight and Q&A ``answer.json`` as the web side of the text parity. A row whose
    artefacts are missing or tampered is an error row, never skipped; rows that are not ``completed`` are ``info``.

    The database is opened only through :func:`open_assistant_readonly`; both paths are resolved absolutely; nothing is
    written anywhere. Never raises on a finding (an unreadable store is ``store_unreadable``); :func:`write_audit` is the gate.
    """
    directory = Path(index_dir)
    processed = Path(processed_dir).resolve()
    notes: list[tuple[str, str, str | None, str]] = []

    def note(check: str, code: str, out_id: str | None, detail: str) -> None:
        notes.append((check, code, out_id, detail))

    def finish(scope: ScopeResult) -> ScopeResult:
        for check, code, out_id, detail in notes:
            scope.count(check)
            scope.add_error(check, code, None, detail, out_id=out_id)
        return scope

    try:
        connection = open_assistant_readonly(assistant_db)
    except sqlite3.Error as exc:
        note("C1", "store_unreadable", None, f"the assistant store cannot be opened read-only: {type(exc).__name__}")
        return finish(ScopeResult(name=name, index_id=directory.name))
    reports: list[sqlite3.Row] = []
    try:
        insights = connection.execute(
            "SELECT insight_id, inference_id, slide_id, index_id, status, answer_sha256 FROM insights ORDER BY insight_id"
        ).fetchall()
        turns = connection.execute(
            "SELECT t.qa_id, t.answer_id, t.index_id, t.status, t.answer_sha256, c.inference_id, c.slide_id "
            "FROM qa_turns t JOIN conversations c ON c.conversation_id = t.conversation_id ORDER BY t.qa_id"
        ).fetchall()
        reports_missing = False
        try:
            reports = connection.execute(
                "SELECT report_id, inference_id, slide_id, status, content_sha256, pdf_sha256 FROM reports ORDER BY report_id"
            ).fetchall()
        except sqlite3.OperationalError:
            reports_missing = True  # a schema-v1 store has no reports table
    except sqlite3.Error as exc:
        note("C1", "store_unreadable", None, f"the assistant store cannot be read: {type(exc).__name__}")
        return finish(ScopeResult(name=name, index_id=directory.name))
    finally:
        connection.close()

    citations: list[Citation] = []
    rendered: list[RenderedAnswer] = []
    seen: set[str] = set()
    not_completed = 0
    answer_rows = [(r["insight_id"], r["insight_id"], r["inference_id"], r["slide_id"], r["index_id"], r["status"], r["answer_sha256"]) for r in insights]
    answer_rows += [(r["qa_id"], r["answer_id"], r["inference_id"], r["slide_id"], r["index_id"], r["status"], r["answer_sha256"]) for r in turns]
    for out_id, answer_id, inference_id, slide_id, index_id, status, expected_sha in answer_rows:
        if status != "completed":
            not_completed += 1
            continue
        if answer_id in seen:
            continue  # a cached answer is shared by the turns that asked the same question
        seen.add(answer_id)
        try:
            entry, raw = _read_answer(processed, slide_id, answer_id)
        except ValueError:
            note("C1", "row_invalid_id", out_id, "the row carries a malformed slide or answer id")
            continue
        try:
            answer = json.loads(raw) if raw is not None else None
        except ValueError:
            answer = None
        if not isinstance(answer, dict):
            note("C1", "answer_unavailable", out_id, "answer.json of the row is missing or not valid JSON")
            continue
        if _sha256_bytes(raw or b"") != expected_sha:
            note("C1", "answer_sha256_mismatch", out_id, "sha256 of answer.json differs from the row's answer_sha256")
        citations.extend(citations_from_answer(answer, out_id=out_id, index_id=index_id, evidence_path=entry / "evidence.json"))
        stored = _stored_result(processed, slide_id, inference_id)
        if stored is None:
            note("C5", "result_unavailable", out_id, "the stored result.json of the row's inference is missing or not completed")
        rendered.append(RenderedAnswer(out_id, answer, stored))

    scope = audit_scope(name, citations, index_dir=directory, knowledge_dir=knowledge_dir, allow_fixtures=allow_fixtures, rendered=rendered)
    if reports_missing:
        scope.add_info("reports_table_absent", None, "the store has no reports table (schema v1); no reports were audited")
    not_completed += sum(1 for r in reports if r["status"] != "completed")
    if not_completed:
        scope.add_info("rows_not_completed", None, f"{not_completed} insight, Q&A or report row(s) are not completed and were not audited")

    _audit_reports(scope, [r for r in reports if r["status"] == "completed"], processed, directory, note)
    scope = finish(scope)
    # Use the exact rows already audited, never a later query of a changed DB.
    # No-content checks retain honest zero counts and explicit applicability.
    completed_count = sum(row[5] == "completed" for row in answer_rows) + sum(row["status"] == "completed" for row in reports)
    if not scope.errors and completed_count == 0:
        for check in ("C4", "C5"):
            scope.checks[check].update(status=STATUS_CHECKED, applicability="no_completed_records")
        scope.add_info("no_completed_records", None, "the audited rows contain no completed insights, Q&A turns or reports")
    elif not scope.errors and scope.n_citations == 0:
        scope.checks["C4"].update(status=STATUS_CHECKED, applicability="no_rendered_citations")
    return scope


def _sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _stored_result(processed: Path, slide_id: str, inference_id: str) -> dict[str, Any] | None:
    """The completed ``result.json`` of an inference, or ``None`` (also for a malformed slide id)."""
    from wsi_ai.inference.results import load_inference_result
    from wsi_ai.slide_identity import SLIDE_ID_PATTERN

    if SLIDE_ID_PATTERN.fullmatch(slide_id) is None:
        return None
    return load_inference_result(processed, slide_id, inference_id)


def _audit_reports(
    scope: ScopeResult,
    rows: Sequence[sqlite3.Row],
    processed: Path,
    index_dir: Path,
    note: Any,
) -> None:
    """C4 and C5 over the completed ``reports`` rows of a store (artefact hashes, citations, confidence, title, parity)."""
    from pydantic import ValidationError

    from wsi_ai.reporting.paths import report_json_path, report_pdf_path
    from wsi_ai.reporting.snapshot import (
        ReportSnapshot,
        content_sha256,
        derive_report_id,
    )

    if not rows:
        return
    try:
        snapshot: Mapping[str, Any] | None = json.loads((index_dir / SOURCES_FILE).read_bytes())
    except (OSError, ValueError):
        snapshot = None
    for row in rows:
        report_id = row["report_id"]
        try:
            report_path = report_json_path(processed, row["slide_id"], report_id)
            pdf_path = report_pdf_path(processed, row["slide_id"], report_id)
        except ValueError:
            note("C5", "row_invalid_id", report_id, "the report row carries a malformed slide or report id")
            continue
        try:
            report_file = json.loads(report_path.read_bytes())
            pdf_bytes = pdf_path.read_bytes()
        except (OSError, ValueError):
            note("C5", "report_unavailable", report_id, "report.json or report.pdf of the row is missing or unreadable")
            continue
        if not isinstance(report_file, dict):
            note("C5", "report_unavailable", report_id, "report.json is not an object")
            continue
        try:
            recomputed = content_sha256(ReportSnapshot.model_validate(report_file["content"]))
            consistent = (
                recomputed == report_file.get("content_sha256") == row["content_sha256"]
                and derive_report_id(recomputed) == report_id == report_file.get("report_id")
            )
        except (KeyError, ValidationError, ValueError):
            note("C5", "report_unavailable", report_id, "report.json does not hold a valid report snapshot")
            continue
        if not consistent:
            note("C5", "report_content_sha256_mismatch", report_id, "the report content hash or id differs from the row or from the recomputation")
        if _sha256_bytes(pdf_bytes) != row["pdf_sha256"]:
            note("C5", "pdf_sha256_mismatch", report_id, "sha256 of report.pdf differs from the row's pdf_sha256")

        if snapshot is None:
            note("C4", "snapshot_unreadable", report_id, "sources.json of the cited index is not readable")
        else:
            check_c4_report(scope, report_file, snapshot=snapshot, pdf_path=pdf_path, out_id=report_id)

        stored = _stored_result(processed, row["slide_id"], row["inference_id"])
        if stored is None:
            note("C5", "result_unavailable", report_id, "the stored result.json of the report's inference is missing or not completed")
            continue
        web: list[Any] = []
        content = report_file["content"]
        ids = [content["insight"]["insight_id"]] if (content.get("insight") or {}).get("included") else []
        ids += [turn["answer"]["answer_id"] for turn in sorted(content.get("qa") or (), key=lambda turn: turn["turn_index"])]
        for answer_id in ids:
            try:
                _, raw = _read_answer(processed, row["slide_id"], str(answer_id))
                web.append(json.loads(raw) if raw is not None else None)
            except ValueError:
                web.append(None)
        if any(answer is None for answer in web):
            note("C5", "answer_unavailable", report_id, "an answer.json the web served for the report is missing or unreadable")
            web = [answer for answer in web if answer is not None]
        check_c5_report(scope, report_file, stored_result=stored, pdf_path=pdf_path, web_answers=web, out_id=report_id)


def audit_p4_stores(
    run_dir: Path | str,
    *,
    index_dir: Path | str,
    knowledge_dir: Path | str,
    allow_fixtures: bool = False,
) -> list[ScopeResult]:
    """One :func:`audit_store_scope` per retained ``<run>/systems/p4_store/rep<i>/`` store, named ``p4_store/rep<i>`` (D-41 d).

    Empty when the run retained no P4 store; a caller that requires the scope passes it to :func:`write_audit`, which
    counts it missing (exit 3) rather than reporting a pass.
    """
    root = Path(run_dir).resolve() / P4_STORE_RELPATH
    scopes: list[ScopeResult] = []
    for store in sorted(path for path in root.glob("rep*") if path.is_dir()):
        scopes.append(
            audit_store_scope(
                f"p4_store/{store.name}",
                store / P4_ASSISTANT_RELPATH,
                store / P4_PROCESSED_RELPATH,
                index_dir=index_dir,
                knowledge_dir=knowledge_dir,
                allow_fixtures=allow_fixtures,
            )
        )
    return scopes


# --------------------------------------------------------------------------- audit
def audit_scope(
    name: str,
    citations: Iterable[Citation],
    *,
    index_dir: Path | str,
    knowledge_dir: Path | str,
    allow_fixtures: bool = False,
    rendered: Iterable[RenderedAnswer] | None = None,
) -> ScopeResult:
    """Run C1-C3 over every citation of one scope against the cited index *index_dir* (D-41).

    *rendered* (17-29, optional) adds C4 (each evidence row's citation string against the registry-derived string of the
    cited index snapshot) and, for answers that carry their stored result, C5 (the confidence contract). Without it C4 and
    C5 stay ``not_checked`` on the scope.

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
    if rendered is not None:
        _check_rendered(result, list(rendered), directory)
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
