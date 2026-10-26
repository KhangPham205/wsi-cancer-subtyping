"""Read-only KG validity audit (Phase 17, D-43).

Structural checks reuse the Phase 11 validator and compiler against the frozen
index. Semantic labels remain human judgments: no filter or model judges its
own graph. Imports stay torch-free; this module never builds an index.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
from collections import Counter, deque
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from wsi_ai.evaluation.rag_config import EvalError, atomic_write_text

KG_VALIDITY_SCHEMA = "kg-validity/1.0"
LIMITATIONS = ("curator audits their own edges",)
SEMANTIC_ALL_EDGES_BELOW = 200

__all__ = [
    "KG_VALIDITY_SCHEMA",
    "LIMITATIONS",
    "SEMANTIC_ALL_EDGES_BELOW",
    "SemanticSample",
    "edge_precision",
    "nugget_reachability",
    "reaudit_sample",
    "semantic_sample",
    "structural_audit",
    "write_kg_outputs",
]


def _absolute(path: Path | str) -> Path:
    from wsi_ai.runtime.paths import repo_root

    value = Path(path).expanduser()
    return value if value.is_absolute() else repo_root() / value


def _field(value: Any, name: str, default: Any = None) -> Any:
    return value.get(name, default) if isinstance(value, Mapping) else getattr(value, name, default)


def _edge_id(edge: Any) -> str:
    value = _field(edge, "id", _field(edge, "edge_id"))
    if not isinstance(value, str) or not value:
        raise ValueError("edge needs an id")
    return value


def _ordered_edges(edges: Iterable[Any]) -> list[Any]:
    rows = sorted(edges, key=_edge_id)
    if len({_edge_id(row) for row in rows}) != len(rows):
        raise ValueError("edge ids must be unique")
    return rows


def _sample_item(edge: Any) -> dict[str, Any]:
    """Annotation metadata from an edge; never copy a chunk's full text."""
    evidence = []
    for item in _field(edge, "evidence", ()):
        entry = {
            key: _field(item, key)
            for key in ("source_id", "source_version", "quote", "chunk_id", "chunk_ids")
            if _field(item, key) is not None
        }
        span = _field(item, "span")
        if span is not None:
            entry["span"] = {key: _field(span, key) for key in ("start", "end")}
        evidence.append(entry)
    edge_id = _edge_id(edge)
    return {
        "item_id": _field(edge, "item_id", edge_id),
        "edge_id": edge_id,
        "subject": _field(edge, "subject", _field(edge, "source")),
        "relation": _field(edge, "relation"),
        "object": _field(edge, "object", _field(edge, "target")),
        "evidence": evidence,
    }


@dataclass
class SemanticSample(Sequence[dict[str, Any]]):
    """A sequence of annotation items and any explicitly requested cap deviation."""

    items: list[dict[str, Any]]
    deviations: list[dict[str, Any]]

    def __len__(self) -> int:
        return len(self.items)

    def __getitem__(self, index: int | slice) -> Any:
        return self.items[index]


def semantic_sample(edges: Iterable[Any], *, cap: int | None = None, seed: int = 1337) -> SemanticSample:
    """Every supplied edge up to 200; a cap above 200 records a deviation.

    There is no implicit cap, nor any silently discarded edge. Callers choose
    the graph's edge universe (normally its active edges) before sampling.
    Quotes and chunk identifiers are retained for local human annotation.
    """
    rows = _ordered_edges(edges)
    deviations: list[dict[str, Any]] = []
    if cap is not None:
        if isinstance(cap, bool) or not isinstance(cap, int) or cap < 1:
            raise ValueError("cap must be a positive integer")
        if cap < len(rows):
            if len(rows) <= SEMANTIC_ALL_EDGES_BELOW:
                raise ValueError("cannot cap a graph at or below 200 edges")
            deviations.append({"kind": "kg_semantic_sample_capped", "total_edges": len(rows), "cap": cap, "seed": seed})
            rows = _ordered_edges(random.Random(seed).sample(rows, cap))
    return SemanticSample([_sample_item(row) for row in rows], deviations)


def edge_precision(labels: Iterable[str | Mapping[str, Any]]) -> dict[str, Any]:
    """Human supported / all judged, with partial separately and Phase 5 Wilson CI."""
    from wsi_ai.evaluation.rag_stats import wilson95

    values = [row if isinstance(row, str) else row.get("label") for row in labels]
    if any(value not in ("supported", "partial", "unsupported") for value in values):
        raise ValueError("unknown KG semantic label")
    counts = Counter(values)
    n = len(values)
    ci, reason = wilson95(counts["supported"], n)
    return {
        "precision": {
            "value": counts["supported"] / n if n else None,
            "ci95": list(ci) if ci is not None else None,
            "ci_method": "Wilson", "n": n, "reason": reason,
        },
        "supported": counts["supported"], "partial": counts["partial"], "unsupported": counts["unsupported"],
        "reaudit_kappa": None,
    }


def reaudit_sample(edges: Iterable[Any], *, frac: float = 0.2, seed: int = 1337) -> list[Any]:
    """Stable relation-stratified draw of ceil(frac * n) edges without replacement.

    Largest-remainder allocation keeps the global sample size exact for uneven
    strata, rather than rounding up each relation and inflating the re-audit.
    """
    if isinstance(frac, bool) or not isinstance(frac, (int, float)) or not math.isfinite(frac) or not 0 <= frac <= 1:
        raise ValueError("frac must be in [0, 1]")
    rows = _ordered_edges(edges)
    strata: dict[str, list[Any]] = {}
    for edge in rows:
        relation = _field(edge, "relation")
        if not isinstance(relation, str) or not relation:
            raise ValueError("edge needs a relation")
        strata.setdefault(relation, []).append(edge)
    target = math.ceil(len(rows) * frac)
    allocations = {relation: math.floor(len(group) * frac) for relation, group in strata.items()}
    remainder_order = sorted(strata, key=lambda relation: (-(len(strata[relation]) * frac - allocations[relation]), relation))
    for relation in remainder_order[:target - sum(allocations.values())]:
        allocations[relation] += 1
    rng = random.Random(seed)
    chosen = [edge for relation in sorted(strata) for edge in rng.sample(strata[relation], allocations[relation])]
    return _ordered_edges(chosen)


def nugget_reachability(
    gold_items: Iterable[Any],
    kg: Any,
    relevant_by_nugget: Mapping[Any, Any],
    *,
    hops: int = 2,
) -> dict[str, Any]:
    """Share of unique group/nuggets reached by evidence on an edge within hops.

    Uses active directed edges, matching the Phase 12 MultiDiGraph. A first
    edge costs one hop; an edge leaving a two-hop node is three hops away.
    Parallel languages/paraphrases count a group's nugget once. Relevance is
    the span-derived ``{group_id: {nid: chunk_ids}}`` from Phase 17 relevance;
    ``{(group_id, nid): chunk_ids}`` is accepted too. Missing matches count as
    unreachable, including an absent label node, rather than leaving n.
    """
    if isinstance(hops, bool) or not isinstance(hops, int) or hops < 0:
        raise ValueError("hops must be a non-negative integer")
    graph = kg
    if isinstance(graph, (str, Path)):
        from wsi_ai.knowledge.kg import load_compiled_kg
        graph = load_compiled_kg(_absolute(graph))
    nodes = _field(graph, "nodes", ())
    edges = [edge for edge in _field(graph, "edges", ()) if _field(edge, "status", "active") == "active"]
    label_nodes: dict[str, set[str]] = {}
    for node in nodes:
        for label in _field(node, "task_labels", {}).values():
            label_nodes.setdefault(label, set()).add(_field(node, "id"))
    outgoing: dict[str, list[Any]] = {}
    for edge in edges:
        outgoing.setdefault(_field(edge, "source"), []).append(edge)
    reachable_chunks: dict[str, set[str]] = {}
    for label, starts in label_nodes.items():
        distance = dict.fromkeys(starts, 0)
        pending = deque(sorted(starts))
        found: set[str] = set()
        while pending:
            source = pending.popleft()
            if distance[source] >= hops:
                continue
            for edge in outgoing.get(source, ()):
                found.update(_field(edge, "evidence_chunk_ids", ()))
                target = _field(edge, "target")
                if target not in distance:
                    distance[target] = distance[source] + 1
                    pending.append(target)
        reachable_chunks[label] = found
    seen: dict[tuple[str, str], tuple[str, bool]] = {}
    for item in gold_items:
        group, label = _field(item, "group_id"), _field(item, "label")
        for nugget in _field(item, "nuggets", ()):
            nid = _field(nugget, "nid")
            relevant = relevant_by_nugget.get((group, nid))
            if relevant is None:
                relevant = relevant_by_nugget.get(group, {}).get(nid, ())
            hit = bool(set(relevant) & reachable_chunks.get(label, set()))
            key = (group, nid)
            if key in seen and seen[key] != (label, hit):
                raise ValueError("inconsistent group nugget relevance")
            seen[key] = (label, hit)
    n = len(seen)
    reached = sum(hit for _, hit in seen.values())
    return {"value": reached / n if n else None, "reachable": reached, "n": n, "hops": hops, "reason": None if n else "no_nuggets"}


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
        "deviations": list(sample.deviations) if isinstance(sample, SemanticSample) else [],
    }
    safe = [_sample_item(row) for row in sample]
    atomic_write_text(root / "audit_sample.jsonl", "".join(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n" for row in safe))
    target = root / "validity.json"
    atomic_write_text(target, json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n")
    if structural.get("errors_total", 0):
        raise EvalError("kg_structural_errors", "KG structural audit found errors")
    return target
