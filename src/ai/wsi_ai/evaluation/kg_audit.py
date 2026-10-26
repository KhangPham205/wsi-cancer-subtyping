"""Read-only KG validity audit (Phase 17, D-43).

Structural checks reuse the Phase 11 validator and compiler against the frozen
index. Semantic labels remain human judgments: no filter or model judges its
own graph. Imports stay torch-free; this module never builds an index.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from wsi_ai.evaluation.rag_config import EvalError, atomic_write_text

KG_VALIDITY_SCHEMA = "kg-validity/1.0"
LIMITATIONS = ("curator audits their own edges",)


def _absolute(path: Path | str) -> Path:
    from wsi_ai.runtime.paths import repo_root

    value = Path(path).expanduser()
    return value if value.is_absolute() else repo_root() / value


def structural_audit(
    kg_json: Path | str,
    *,
    registry: Any,
    index_dir: Path | str,
    knowledge_dir: Path | str,
    normalized_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Re-prove the frozen graph; findings raise exit 3 with ``exc.result``.

    ``normalized_dir`` is the directory containing source/version document
    folders (defaults to ``runtime.paths.knowledge_data_dir()/normalized``).
    Retired edges have no compiled evidence by Phase 11 design; evidence
    requirements apply to active edges. The source tree is still validated
    in full, including the source evidence of retired edges.
    """
    from pydantic import ValidationError

    from wsi_ai.knowledge import kg as kg_mod
    from wsi_ai.knowledge.errors import KnowledgeError
    from wsi_ai.knowledge.normalizers.model import load_normalized_doc
    from wsi_ai.knowledge.payload import ChunkPayload
    from wsi_ai.runtime.paths import knowledge_data_dir

    checks: dict[str, dict[str, Any]] = {}
    errors: list[dict[str, str]] = []
    result: dict[str, Any] = {"checks": checks, "errors": errors, "errors_total": 0}

    def record(name: str, checked: int, findings: Sequence[Any]) -> None:
        checks[name] = {"checked": checked, "errors": len(findings), "status": "checked"}
        for issue in findings:
            errors.append({"check": name, "code": str(getattr(issue, "code", issue))})

    def finish() -> dict[str, Any]:
        result["errors_total"] = len(errors)
        if errors:
            exc = EvalError("kg_structural_errors", "KG structural audit found errors")
            exc.result = result
            raise exc
        return result

    try:
        frozen = kg_mod.load_compiled_kg(_absolute(kg_json))
        record("schema", 1, [])
    except KnowledgeError as exc:
        record("schema", 1, getattr(exc, "issues", [exc.error_code]))
        return finish()

    root = _absolute(knowledge_dir)
    try:
        record("source_tree", 1, kg_mod.validate_kg_tree(root, registry))
        sources = [kg_mod.load_kg_file(path) for path in sorted((root / "kg").glob("*.kg.yaml"))]
        matching = [source for source in sources if source.kg_id == frozen.kg_id]
        if len(matching) != 1:
            record("source_graph", 1, ["source_graph_missing_or_ambiguous"])
            return finish()
        source = matching[0]
        record("source_graph", 1, kg_mod.validate_kg(source, registry))
    except KnowledgeError as exc:
        record("source_graph", 1, getattr(exc, "issues", [exc.error_code]))
        return finish()

    try:
        rows = [json.loads(line) for line in (_absolute(index_dir) / "chunks.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
        chunks = [ChunkPayload.model_validate(row) for row in rows]
    except (OSError, ValueError, ValidationError):
        record("index_chunks", 1, ["chunks_unreadable"])
        return finish()
    by_id = {chunk.chunk_id: chunk for chunk in chunks}
    record("compiled_graph", 1, kg_mod.validate_compiled_kg(frozen, set(by_id)))
    active = [edge for edge in frozen.edges if edge.status == "active"]
    evidence_errors: list[str] = []
    for edge in active:
        if not edge.evidence or not edge.evidence_chunk_ids:
            evidence_errors.append("active_edge_without_evidence")
        evidence_ids = {chunk_id for evidence in edge.evidence for chunk_id in evidence.chunk_ids}
        if set(edge.evidence_chunk_ids) != evidence_ids:
            evidence_errors.append("edge_evidence_union_mismatch")
        for evidence in edge.evidence:
            entry = registry.get(evidence.source_id)
            if entry is None or entry.source_version != evidence.source_version:
                evidence_errors.append("evidence_source_version_missing")
            for chunk_id in (*evidence.chunk_ids, *evidence.chunk_ids_full):
                chunk = by_id.get(chunk_id)
                if chunk is None or (chunk.source_id, chunk.source_version) != (evidence.source_id, evidence.source_version):
                    evidence_errors.append("evidence_chunk_missing_or_wrong_source")
    record("evidence_chunks", len(active), evidence_errors)

    # Loading only the sources used by this graph avoids depending on unrelated
    # normalized documents; the compiler validates every evidence quote/span.
    norm = _absolute(normalized_dir) if normalized_dir is not None else knowledge_data_dir() / "normalized"
    try:
        docs = {
            source_id: load_normalized_doc(norm.parent, source_id, registry.get(source_id).source_version)
            for source_id in sorted({item.source_id for edge in source.edges if edge.status == "active" for item in edge.evidence})
            if registry.get(source_id) is not None
        }
        first = kg_mod.compile_kg(source, registry, docs, chunks, source_yaml_sha256=frozen.source_yaml_sha256)
        second = kg_mod.compile_kg(source, registry, docs, chunks, source_yaml_sha256=frozen.source_yaml_sha256)
        first_bytes, second_bytes = kg_mod.compiled_kg_bytes(first), kg_mod.compiled_kg_bytes(second)
        digests = [hashlib.sha256(value).hexdigest() for value in (first_bytes, second_bytes)]
        result["compile_sha256"] = digests
        record("compile_determinism", 2, [] if first_bytes == second_bytes else ["kg_compile_nondeterministic"])
        record("frozen_matches_compile", 1, [] if first_bytes == kg_mod.compiled_kg_bytes(frozen) else ["kg_frozen_mismatch"])
    except (KnowledgeError, OSError, ValueError, AttributeError) as exc:
        record("compile_determinism", 1, getattr(exc, "issues", ["kg_compile_failed"]))
    return finish()


def write_kg_outputs(
    run_dir: Path | str,
    structural: Mapping[str, Any],
    *,
    sample: Sequence[Mapping[str, Any]] = (),
    semantic: Mapping[str, Any] | None = None,
    reachability: Mapping[str, Any] | None = None,
) -> Path:
    """Write local validity and annotation metadata, with no chunk text.

    A failed structural result is written first, then raises the release gate.
    Unlabelled semantic precision/reaudit and unmeasured reachability stay null.
    Only the allowlisted sample columns are persisted.
    """
    root = _absolute(run_dir) / "kg"
    root.mkdir(parents=True, exist_ok=True)
    data = {
        "schema": KG_VALIDITY_SCHEMA,
        "structural": dict(structural),
        "semantic": dict(semantic) if semantic is not None else {
            "precision": {"value": None, "ci95": None, "ci_method": "Wilson", "n": 0},
            "partial": 0, "reaudit_kappa": None,
        },
        "reachability": dict(reachability) if reachability is not None else None,
        "limitations": list(LIMITATIONS),
    }
    columns = ("item_id", "edge_id", "subject", "relation", "object", "evidence")
    safe = [{key: row[key] for key in columns if key in row} for row in sample]
    atomic_write_text(root / "audit_sample.jsonl", "".join(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n" for row in safe))
    target = root / "validity.json"
    atomic_write_text(target, json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n")
    if structural.get("errors_total", 0):
        raise EvalError("kg_structural_errors", "KG structural audit found errors")
    return target
