"""The ``kg-schema/1.0`` knowledge graph: models, the D-31 validator and the D-32 compiler (KG-01).

Every edge carries verbatim evidence quotes that compile (11-20) resolves to
chunk spans; a bad edge, an unreviewed edge or a colliding alias fails here,
before compile or curation (11-30) can rely on it.  There is deliberately no
exception field on nodes (R-48, D-08): the node model uses ``extra="forbid"``,
so any such key is a ``kg_invalid`` schema error, and every collision fails
the build instead of linking several nodes at runtime.

stdlib, pydantic, :mod:`wsi_ai.text.normalize` and the Phase 11 foundation
(:mod:`wsi_ai.knowledge._yaml`, :mod:`wsi_ai.knowledge.registry`,
:mod:`wsi_ai.knowledge.errors`) only; torch-free (D-01).  The ``next_step``
acyclicity uses Kahn's algorithm over the standard library (no networkx).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Annotated, Any, Literal, NamedTuple, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from wsi_ai.knowledge._yaml import load_strict
from wsi_ai.knowledge.canonical import canonical_json_bytes, canonical_json_line, sha256_hex
from wsi_ai.knowledge.errors import KgValidationError, RegistryError, RegistryIssue
from wsi_ai.knowledge.ids import KG_VERSION_PATTERN
from wsi_ai.knowledge.registry import (
    AI_APPROVER_DENYLIST,
    is_fixture_source,
)
from wsi_ai.text.normalize import TEXTNORM_VERSION, alias_key, alias_keys, nfc

#: The KG file schema tag (D-30).
KG_SCHEMA_VERSION = "1.0"

#: Node types of the D-30 schema.
NODE_TYPES: tuple[str, ...] = (
    "Subtype",
    "HistologicFeature",
    "IHCMarker",
    "MolecularTest",
    "DiagnosticProcedure",
    "SpecialistRole",
    "CarePathwayStep",
)

#: The id prefix each node type requires; the suffix is ``[a-z0-9_]{2,48}``.
ID_PREFIXES: dict[str, str] = {
    "Subtype": "subtype:",
    "HistologicFeature": "feature:",
    "IHCMarker": "marker:",
    "MolecularTest": "test:",
    "DiagnosticProcedure": "procedure:",
    "SpecialistRole": "role:",
    "CarePathwayStep": "step:",
}

#: ``{relation: (domains, ranges, priority)}`` per the D-30 table (priorities
#: equal the Phase 12 retrieval priorities).
RELATIONS: dict[str, tuple[tuple[str, ...], tuple[str, ...], int]] = {
    "is_a": (("Subtype",), ("Subtype",), 1),
    "has_feature": (("Subtype",), ("HistologicFeature",), 2),
    "marker_positive": (("Subtype",), ("IHCMarker",), 2),
    "marker_negative": (("Subtype",), ("IHCMarker",), 4),
    "confirmed_by": (("Subtype",), ("DiagnosticProcedure",), 1),
    "typically_tested_for": (("Subtype",), ("MolecularTest",), 2),
    "referred_to": (
        ("Subtype", "CarePathwayStep", "DiagnosticProcedure"),
        ("SpecialistRole",),
        3,
    ),
    "next_step": (("CarePathwayStep",), ("CarePathwayStep",), 3),
}

NodeType = Literal[
    "Subtype",
    "HistologicFeature",
    "IHCMarker",
    "MolecularTest",
    "DiagnosticProcedure",
    "SpecialistRole",
    "CarePathwayStep",
]
Relation = Literal[
    "is_a",
    "has_feature",
    "marker_positive",
    "marker_negative",
    "confirmed_by",
    "typically_tested_for",
    "referred_to",
    "next_step",
]
EdgeStatus = Literal["proposed", "active", "retired"]
ViReviewStatus = Literal["UNVERIFIED", "STUDENT_REVIEWED", "CLINICIAN_REVIEWED"]

_NODE_SUFFIX_RE = re.compile(r"^[a-z0-9_]{2,48}$")
#: 11-01 row Q2 (``q2-evs``): the EVS version recorded at curation time.
_NCIT_VERSION_RE = re.compile(r"^\d{2}\.\d{2}[a-z]$")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

#: Task ids the validator accepts: the production task, plus the fixture task
#: (with its two labels) for registries that hold fixture sources.
PRODUCTION_TASK_ID = "tcga_nsclc_luad_lusc"
FIXTURE_TASK_ID = "synthetic_task"
FIXTURE_TASK_LABELS: tuple[str, str] = ("synthetic_a", "synthetic_b")

#: ``v1_size`` bounds (D-31): 40-70 nodes, 80-140 active edges.
V1_MIN_NODES, V1_MAX_NODES = 40, 70
V1_MIN_ACTIVE_EDGES, V1_MAX_ACTIVE_EDGES = 80, 140


def _check_iso_date(value: str) -> str:
    if _ISO_DATE_RE.fullmatch(value) is None:
        raise ValueError("expected YYYY-MM-DD")
    return value


IsoDate = Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]


class KgIssue(RegistryIssue):
    """One KG finding: ``(code, ref, detail)``; ``ref`` names the node, edge or file slot."""

    __slots__ = ()

    @property
    def ref(self) -> str | None:
        return self.source_id


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NodeName(_Model):
    en: Annotated[str, Field(min_length=1, max_length=300)]
    vi: Annotated[str, Field(min_length=1, max_length=300)]


class NodeAliases(_Model):
    en: list[Annotated[str, Field(min_length=1, max_length=300)]] = Field(
        default_factory=list
    )
    vi: list[Annotated[str, Field(min_length=1, max_length=300)]] = Field(
        default_factory=list
    )


class NodeCodes(_Model):
    ncit: str | None = None
    ncit_note: str | None = None


class Node(_Model):
    id: str
    type: NodeType
    name: NodeName
    aliases: NodeAliases = Field(default_factory=NodeAliases)
    task_labels: dict[str, str] = Field(default_factory=dict)
    codes: NodeCodes = Field(default_factory=NodeCodes)

    @model_validator(mode="after")
    def _check_task_labels_scope(self) -> Node:
        if self.type != "Subtype" and self.task_labels:
            raise ValueError("task_labels is Subtype-only")
        return self


class Evidence(_Model):
    source_id: str
    section: str | None = None
    quote: str

    @field_validator("quote")
    @classmethod
    def _check_quote(cls, value: str) -> str:
        if value != nfc(value):
            raise ValueError("quote must equal its NFC form")
        if not 20 <= len(value) <= 300:
            raise ValueError("quote must be 20-300 Unicode code points")
        if len(value.split()) < 4:
            raise ValueError("quote must hold at least 4 words")
        return value


class Qualifier(_Model):
    en: Annotated[str, Field(min_length=1, max_length=200)]


class Edge(_Model):
    id: str
    source: str
    relation: Relation
    target: str
    qualifier: Qualifier | None = None
    priority: int | None = None
    evidence: list[Evidence] = Field(min_length=1)
    curated_by: Annotated[str, Field(min_length=1)]
    reviewed_by: str | None = None
    reviewed_at: IsoDate | None = None
    status: EdgeStatus = "proposed"


class ViReview(_Model):
    status: ViReviewStatus
    reviewer: Annotated[str, Field(min_length=1)]
    reviewed_at: IsoDate


class KnowledgeGraphFile(_Model):
    kg_schema_version: Literal["1.0"] = KG_SCHEMA_VERSION
    kg_id: Annotated[str, Field(pattern=r"^[a-z0-9_]{3,64}$")]
    kg_label: Annotated[str, Field(min_length=1)]
    ncit_version: str
    vi_review: ViReview
    nodes: list[Node] = Field(default_factory=list)
    edges: list[Edge] = Field(default_factory=list)


# --------------------------------------------------------------------------- load


def load_kg_file(path: Path | str) -> KnowledgeGraphFile:
    """Strict-load one ``*.kg.yaml`` file; schema failures raise :class:`KgValidationError`."""
    target = Path(path)
    try:
        raw = target.read_bytes()
    except OSError:
        raise KgValidationError([KgIssue("schema_invalid", target.name, "")]) from None
    try:
        data = load_strict(raw, origin=target.name)
    except RegistryError as exc:
        raise KgValidationError(
            [KgIssue("schema_invalid", issue.detail, "") for issue in exc.issues]
        ) from None
    try:
        return KnowledgeGraphFile.model_validate(data)
    except ValidationError as exc:
        raise KgValidationError(
            [
                KgIssue(
                    "schema_invalid",
                    "/" + "/".join(str(part) for part in err["loc"]),
                    "",
                )
                for err in exc.errors()
            ]
        ) from None


# --------------------------------------------------------------------------- alias keys


def node_alias_keys(node: Node) -> dict[str, list[str]]:
    """``{en, vi, vi_stripped}`` collision keys from the node's names and aliases."""
    en = sorted({alias_keys(text, "en").exact for text in [node.name.en, *node.aliases.en]})
    vi = sorted({alias_keys(text, "vi").exact for text in [node.name.vi, *node.aliases.vi]})
    stripped = sorted(
        {
            keys.stripped
            for text in [node.name.vi, *node.aliases.vi]
            for keys in [alias_keys(text, "vi")]
            if keys.stripped is not None
        }
    )
    return {"en": en, "vi": vi, "vi_stripped": stripped}


def _pair_collision(
    first: Mapping[str, list[str]], second: Mapping[str, list[str]]
) -> tuple[str, str] | None:
    """The D-08 category and key shared by two key sets, or None when disjoint."""
    first_en, first_vi = set(first["en"]), set(first["vi"])
    second_en, second_vi = set(second["en"]), set(second["vi"])
    for key in sorted(first_en & second_en | first_vi & second_vi):
        return ("same_language", key)
    for key in sorted(first_en & second_vi | first_vi & second_en):
        return ("cross_language", key)
    first_stripped, second_stripped = set(first["vi_stripped"]), set(
        second["vi_stripped"]
    )
    candidates = sorted(
        (first_stripped | first_en | first_vi) & second_stripped
        | first_stripped & (second_en | second_vi | second_stripped)
    )
    if candidates:
        return ("stripped", candidates[0])
    return None


def alias_collisions(
    nodes: list[Node],
) -> tuple[list[KgIssue], list[KgIssue]]:
    """D-08 collisions: ``(issues, warnings)`` over the nodes' alias keys.

    Two different nodes sharing (a) an exact key in one language, (b) an exact
    key across languages, or (c) a stripped VI key equal to any key of another
    node fail with ``alias_collision`` (both node ids and the category are
    reported; never a free-text alias beyond the normalized key).  Duplicate
    keys inside one node give only the warning ``redundant_alias``.
    """
    keys = {node.id: node_alias_keys(node) for node in nodes}
    warnings: list[KgIssue] = []
    for node in nodes:
        for lang, texts in (
            ("en", [node.name.en, *node.aliases.en]),
            ("vi", [node.name.vi, *node.aliases.vi]),
        ):
            counts = Counter(alias_keys(text, lang).exact for text in texts)
            for key in sorted(k for k, n in counts.items() if n > 1):
                warnings.append(KgIssue("redundant_alias", node.id, f"{lang}:{key}"))
    issues: list[KgIssue] = []
    ids = [node.id for node in nodes]
    for pos, first_id in enumerate(ids):
        for second_id in ids[pos + 1 :]:
            hit = _pair_collision(keys[first_id], keys[second_id])
            if hit is not None:
                category, key = hit
                issues.append(
                    KgIssue("alias_collision", f"{first_id} {second_id}", f"{category}:{key}")
                )
    return issues, warnings


# --------------------------------------------------------------------------- validate


def _is_ai_name(name: str | None) -> bool:
    if name is None:
        return False
    return re.sub(r"[\s_]+", "-", name.strip().casefold()) in AI_APPROVER_DENYLIST


def _split_id(node_id: str) -> tuple[str, str] | None:
    head, sep, tail = node_id.partition(":")
    if not sep or ":" in tail:
        return None
    return head, tail


def _check_node_ids(kg: KnowledgeGraphFile) -> list[KgIssue]:
    issues: list[KgIssue] = []
    for node_id, count in Counter(node.id for node in kg.nodes).items():
        if count > 1:
            issues.append(KgIssue("duplicate_node_id", node_id, ""))
    for node in kg.nodes:
        prefix = ID_PREFIXES[node.type]
        suffix = node.id[len(prefix) :] if node.id.startswith(prefix) else None
        if suffix is None or _NODE_SUFFIX_RE.fullmatch(suffix) is None:
            issues.append(KgIssue("node_id_prefix", node.id, f"expected {prefix}"))
    for edge_id, count in Counter(edge.id for edge in kg.edges).items():
        if count > 1:
            issues.append(KgIssue("duplicate_edge_id", edge_id, ""))
    for edge in kg.edges:
        source = _split_id(edge.source)
        target = _split_id(edge.target)
        if source is None or target is None:
            issues.append(KgIssue("edge_id_format", edge.id, ""))
            continue
        expected = f"e:{source[1]}.{edge.relation}.{target[1]}"
        if edge.id != expected:
            issues.append(KgIssue("edge_id_format", edge.id, f"expected {expected}"))
    return issues


def _check_edges(
    kg: KnowledgeGraphFile, by_id: dict[str, Node]
) -> list[KgIssue]:
    issues: list[KgIssue] = []
    for edge in kg.edges:
        source = by_id.get(edge.source)
        target = by_id.get(edge.target)
        if source is None or target is None:
            missing = edge.source if source is None else edge.target
            issues.append(KgIssue("unknown_node", edge.id, missing))
            continue
        domains, ranges, _ = RELATIONS[edge.relation]
        if source.type not in domains or target.type not in ranges:
            issues.append(
                KgIssue(
                    "domain_range",
                    edge.id,
                    f"{source.type}.{edge.relation}.{target.type}",
                )
            )
        if edge.source == edge.target:
            issues.append(KgIssue("self_loop", edge.id, ""))
    return issues


def _active(kg: KnowledgeGraphFile) -> list[Edge]:
    return [edge for edge in kg.edges if edge.status == "active"]


def _check_triples(kg: KnowledgeGraphFile) -> list[KgIssue]:
    issues: list[KgIssue] = []
    seen: set[tuple[str, str, str]] = set()
    for edge in _active(kg):
        triple = (edge.source, edge.relation, edge.target)
        if triple in seen:
            issues.append(
                KgIssue(
                    "duplicate_triple",
                    edge.id,
                    f"{edge.source} {edge.relation} {edge.target}",
                )
            )
        else:
            seen.add(triple)
    return issues


def _check_orphans(kg: KnowledgeGraphFile) -> list[KgIssue]:
    linked: set[str] = set()
    for edge in _active(kg):
        linked.add(edge.source)
        linked.add(edge.target)
    return [
        KgIssue("orphan_node", node.id, "")
        for node in kg.nodes
        if node.type != "Subtype" and node.id not in linked
    ]


def _check_next_step_dag(kg: KnowledgeGraphFile) -> list[KgIssue]:
    successors: dict[str, set[str]] = {}
    indegree: dict[str, int] = {}
    for edge in _active(kg):
        if edge.relation != "next_step":
            continue
        successors.setdefault(edge.source, set()).add(edge.target)
        indegree.setdefault(edge.source, 0)
        indegree[edge.target] = indegree.get(edge.target, 0) + 1
    queue = sorted(node for node, degree in indegree.items() if degree == 0)
    visited = 0
    while queue:
        node = queue.pop(0)
        visited += 1
        for nxt in sorted(successors.get(node, ())):
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)
    if visited != len(indegree):
        return [KgIssue("next_step_cycle", "next_step", "")]
    return []


def _expected_tasks(registry: Any) -> dict[str, tuple[str, ...]]:
    labels = list(registry.labels)
    expected: dict[str, tuple[str, ...]] = {}
    if any(is_fixture_source(entry.source_id, entry.flags) for entry in registry.entries):
        expected[FIXTURE_TASK_ID] = FIXTURE_TASK_LABELS
        production = tuple(label for label in labels if label not in FIXTURE_TASK_LABELS)
    else:
        production = tuple(labels)
    expected[PRODUCTION_TASK_ID] = production
    return expected


def _check_task_labels(kg: KnowledgeGraphFile, registry: Any) -> list[KgIssue]:
    issues: list[KgIssue] = []
    expected = _expected_tasks(registry)
    for node in kg.nodes:
        if node.type != "Subtype" and node.task_labels:
            issues.append(KgIssue("task_label_mapping", node.id, "task_labels on non-Subtype"))
        for task_id, label in node.task_labels.items():
            if task_id not in expected or label not in expected[task_id]:
                issues.append(
                    KgIssue("task_label_mapping", node.id, f"{task_id}:{label}")
                )
    for task_id, labels in expected.items():
        for label in labels:
            holders = [
                node.id
                for node in kg.nodes
                if node.type == "Subtype" and node.task_labels.get(task_id) == label
            ]
            if len(holders) != 1:
                issues.append(
                    KgIssue(
                        "task_label_mapping",
                        f"{task_id}:{label}",
                        f"mapped by {len(holders)} Subtype node(s)",
                    )
                )
    return issues


def _check_reviews(kg: KnowledgeGraphFile) -> list[KgIssue]:
    issues: list[KgIssue] = []
    for edge in _active(kg):
        if not edge.reviewed_by or not edge.reviewed_at:
            issues.append(KgIssue("unreviewed_active", edge.id, ""))
        elif _is_ai_name(edge.reviewed_by):
            issues.append(KgIssue("ai_reviewer", edge.id, ""))
    return issues


def _evidence_allowed(entry: Any) -> bool:
    if entry is None or entry.status != "active":
        return False
    if entry.first_party:
        return False
    if entry.display_allowed is not True:
        return False
    permissions = entry.licence.permissions if entry.licence else None
    return bool(permissions is not None and permissions.quote_in_repo)


def _check_evidence_sources(kg: KnowledgeGraphFile, registry: Any) -> list[KgIssue]:
    issues: list[KgIssue] = []
    for edge in kg.edges:
        for pos, item in enumerate(edge.evidence):
            if not _evidence_allowed(registry.get(item.source_id)):
                issues.append(
                    KgIssue("evidence_source_not_allowed", edge.id, f"evidence[{pos}]")
                )
    return issues


def validate_kg(
    kg: KnowledgeGraphFile,
    registry: Any,
    *,
    v1_size: bool = False,
    allow_proposed: bool = False,
) -> list[KgIssue]:
    """Every D-31 finding for *kg* against *registry*, sorted by ``(code, ref)``.

    ``[]`` means the graph is structurally valid, reviewed and quotable.
    Proposed edges are rejected unless *allow_proposed*; the ``v1_size`` gate
    (40-70 nodes, 80-140 active edges) applies only when asked.  Orphan, size
    and triple checks count active edges only.
    """
    issues: list[KgIssue] = []
    issues.extend(_check_node_ids(kg))
    by_id = {node.id: node for node in kg.nodes}
    issues.extend(_check_edges(kg, by_id))
    issues.extend(_check_triples(kg))
    issues.extend(_check_orphans(kg))
    issues.extend(_check_next_step_dag(kg))
    issues.extend(_check_task_labels(kg, registry))
    issues.extend(_check_reviews(kg))
    issues.extend(_check_evidence_sources(kg, registry))
    collisions, _ = alias_collisions(kg.nodes)
    issues.extend(collisions)
    if _NCIT_VERSION_RE.fullmatch(kg.ncit_version) is None:
        issues.append(KgIssue("ncit_version_invalid", "ncit_version", ""))
    if not allow_proposed:
        issues.extend(
            KgIssue("proposed_edge", edge.id, "")
            for edge in kg.edges
            if edge.status == "proposed"
        )
    if v1_size:
        if not V1_MIN_NODES <= len(kg.nodes) <= V1_MAX_NODES:
            issues.append(
                KgIssue("size_out_of_range", "nodes", f"nodes={len(kg.nodes)}")
            )
        active_edges = len(_active(kg))
        if not V1_MIN_ACTIVE_EDGES <= active_edges <= V1_MAX_ACTIVE_EDGES:
            issues.append(
                KgIssue(
                    "size_out_of_range", "active_edges", f"active_edges={active_edges}"
                )
            )
    return sorted(issues, key=lambda i: (i.code, i.ref or "", i.detail))


def validate_kg_tree(knowledge_dir: Path | str, registry: Any) -> list[KgIssue]:
    """Validate every ``knowledge/kg/*.kg.yaml`` with proposed edges allowed.

    Returns ``[]`` when the ``kg`` directory is absent (11-05 lazy hook: the
    ``sources validate`` KG summary then reports ``ok``).  Schema failures
    become ``schema_invalid`` issues; nothing is raised.
    """
    root = Path(knowledge_dir) / "kg"
    if not root.is_dir():
        return []
    issues: list[KgIssue] = []
    for path in sorted(root.glob("*.kg.yaml")):
        try:
            graph = load_kg_file(path)
        except KgValidationError as exc:
            issues.extend(exc.issues)
            continue
        issues.extend(
            validate_kg(graph, registry, allow_proposed=True, v1_size=False)
        )
    return sorted(issues, key=lambda i: (i.code, i.ref or "", i.detail))


# --------------------------------------------------------------------------- compile


#: The KG compiler generation (D-32); stored on every ``kg.json``.
KG_COMPILER_VERSION = "kgc-1.0.0"

#: The compiled artifact schema tag (D-32 step 5).
COMPILED_SCHEMA = "kg-compiled/1.0"


class CompiledAliasKeys(_Model):
    """Per-node collision keys stored on every compiled node (D-08, D-32)."""

    en: list[str] = Field(default_factory=list)
    vi: list[str] = Field(default_factory=list)
    vi_stripped: list[str] = Field(default_factory=list)


class CompiledNode(Node):
    """A validated node with its stored ``alias_keys`` (Phase 12 compares these)."""

    alias_keys: CompiledAliasKeys


class CompiledSpan(_Model):
    """The ``[start, end)`` offsets of a resolved quote in ``full_text``."""

    start: int = Field(ge=0)
    end: int = Field(gt=0)

    @model_validator(mode="after")
    def _check_span(self) -> CompiledSpan:
        if not self.start < self.end:
            raise ValueError("start must be below end")
        return self


class CompiledEvidence(_Model):
    """One resolved evidence quote with its chunk mapping (D-32 step 5)."""

    source_id: str
    source_version: str
    section: str | None = None
    quote: str
    quote_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    span: CompiledSpan
    chunk_ids: list[str] = Field(min_length=1)
    chunk_ids_full: list[str] = Field(default_factory=list)


class CompiledEdge(_Model):
    """An active or retired edge; proposed edges are never compiled (D-31)."""

    id: str
    source: str
    relation: Relation
    target: str
    qualifier: Qualifier | None = None
    priority: int | None = None
    status: EdgeStatus
    curated_by: str
    reviewed_by: str | None = None
    reviewed_at: IsoDate | None = None
    evidence: list[CompiledEvidence] = Field(default_factory=list)
    evidence_chunk_ids: list[str] = Field(default_factory=list)


class CompiledAliasEntry(_Model):
    """One alias-index row: exactly one node per key (R-48)."""

    node_id: str
    langs: list[str] = Field(min_length=1)
    kind: Literal["exact", "stripped"]


class CompiledRelation(_Model):
    """One ``relations`` entry: the domain/range table with its priority (D-30)."""

    domain: list[str] = Field(min_length=1)
    range: list[str] = Field(min_length=1)
    priority: int


class CompiledCounts(_Model):
    """The ``counts`` block of ``kg.json`` (D-32 step 5)."""

    nodes: int = Field(ge=0)
    edges_active: int = Field(ge=0)
    edges_retired: int = Field(ge=0)
    quotes: int = Field(ge=0)
    resolved: int = Field(ge=0)
    by_relation: dict[str, int] = Field(default_factory=dict)


class CompiledKG(_Model):
    """The canonical ``kg-compiled/1.0`` artifact (D-32 step 5)."""

    schema_version: Literal["kg-compiled/1.0"] = COMPILED_SCHEMA
    kg_schema_version: Literal["1.0"] = KG_SCHEMA_VERSION
    kg_compiler_version: str
    textnorm_version: str
    kg_id: str
    kg_version: str = Field(pattern=r"^kg_[0-9a-f]{16}$")
    source_yaml_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    relations: dict[str, CompiledRelation]
    nodes: list[CompiledNode] = Field(default_factory=list)
    edges: list[CompiledEdge] = Field(default_factory=list)
    alias_index: dict[str, CompiledAliasEntry] = Field(default_factory=dict)
    counts: CompiledCounts
    warnings: list[str] = Field(default_factory=list)


def _nfc_json(value: Any) -> Any:
    """Recursively NFC-normalise every string in a JSON-shaped value."""
    if isinstance(value, str):
        return nfc(value)
    if isinstance(value, list):
        return [_nfc_json(item) for item in value]
    if isinstance(value, dict):
        return {key: _nfc_json(item) for key, item in value.items()}
    return value


def compute_kg_version(kg: KnowledgeGraphFile) -> str:
    """``kg_`` + sha256 over the canonical validated-model bytes (D-32 step 4).

    The input is the validated model dump in NFC, so YAML comments, key order
    and indentation never change the version, while any qualifier, quote or
    review change does.
    """
    payload = _nfc_json(kg.model_dump(mode="json"))
    return "kg_" + sha256_hex(canonical_json_bytes(payload))[:16]


def _coerce_excluded(
    excluded_texts: Iterable[str | tuple[tuple[str, ...], str]] | None,
) -> list[str]:
    """Plain dropped texts from ``excluded_texts`` (bare strings pass through).

    :func:`~wsi_ai.knowledge.normalizers.run.normalize_source` reports
    ``((section_path, text))`` pairs in :attr:`NormalizeResult.excluded_texts`;
    callers may pass those pairs or bare strings.
    """
    out: list[str] = []
    for item in excluded_texts or ():
        if isinstance(item, str):
            out.append(item)
        else:
            out.append(item[1])
    return out


def compile_kg(
    kg: KnowledgeGraphFile,
    registry: Any,
    docs: Mapping[str, Any],
    chunks: Sequence[Any],
    *,
    excluded_texts: Iterable[str | tuple[tuple[str, ...], str]] | None = None,
    source_yaml_sha256: str | None = None,
) -> CompiledKG:
    """Compile the validated graph to its canonical form (D-32).

    Validation runs with proposed edges allowed but they are never compiled:
    they are skipped and recorded as the warning
    ``kg_unreviewed_edges:<n>``.  Every active evidence quote must resolve
    exactly once in its source's ``NormalizedDoc`` (``docs`` keyed by
    ``source_id``; ``chunks`` a list of ``ChunkPayload``) and map to at least
    one chunk: ``chunk_ids`` lists every overlapping chunk ordered by
    ``(source_id, chunk_ordinal)``, ``chunk_ids_full`` the chunks containing
    the whole span.  Retired edges compile with their status and empty
    ``evidence_chunk_ids``.  Nodes sort by id, edges by id, evidence keeps
    YAML order, and the alias index and every mapping sort by key, so two runs
    (and two processes) give byte-identical ``kg.json`` bytes.
    """
    from wsi_ai.knowledge.quotes import (
        QuoteAmbiguousError,
        QuoteUnresolvedError,
        resolve_quote,
    )

    found = validate_kg(kg, registry, allow_proposed=True)
    if found:
        raise KgValidationError(found)
    excluded = _coerce_excluded(excluded_texts)
    by_source: dict[str, list[Any]] = {}
    for chunk in chunks:
        by_source.setdefault(chunk.source_id, []).append(chunk)
    for listing in by_source.values():
        listing.sort(key=lambda item: (item.source_id, item.chunk_ordinal))

    warnings: list[str] = []
    proposed = [edge for edge in kg.edges if edge.status == "proposed"]
    if proposed:
        warnings.append(f"kg_unreviewed_edges:{len(proposed)}")

    compiled_edges: list[CompiledEdge] = []
    total_quotes = 0
    for edge in sorted(
        (item for item in kg.edges if item.status != "proposed"),
        key=lambda item: item.id,
    ):
        if edge.status == "retired":
            compiled_edges.append(
                CompiledEdge(
                    id=edge.id,
                    source=edge.source,
                    relation=edge.relation,
                    target=edge.target,
                    qualifier=edge.qualifier,
                    priority=edge.priority,
                    status=edge.status,
                    curated_by=edge.curated_by,
                    reviewed_by=edge.reviewed_by,
                    reviewed_at=edge.reviewed_at,
                    evidence=[],
                    evidence_chunk_ids=[],
                )
            )
            continue
        items: list[CompiledEvidence] = []
        union: dict[str, tuple[str, int]] = {}
        for pos, item in enumerate(edge.evidence):
            doc = docs.get(item.source_id)
            if doc is None:
                raise QuoteUnresolvedError(
                    [
                        RegistryIssue(
                            "unresolved_evidence", edge.id, f"evidence[{pos}] unknown_source"
                        )
                    ]
                )
            try:
                span = resolve_quote(doc, item.quote, excluded_texts=excluded)
            except (QuoteUnresolvedError, QuoteAmbiguousError) as exc:
                raise type(exc)(
                    [
                        RegistryIssue(issue.code, edge.id, f"evidence[{pos}] {issue.detail}")
                        for issue in exc.issues
                    ],
                    hint=exc.hint,
                ) from exc
            source_chunks = by_source.get(item.source_id, ())
            overlapping = [
                chunk
                for chunk in source_chunks
                if chunk.char_start < span.end and span.start < chunk.char_end
            ]
            if not overlapping:
                raise QuoteUnresolvedError(
                    [
                        RegistryIssue(
                            "unresolved_evidence", edge.id, f"evidence[{pos}] matches=1 chunks=0"
                        )
                    ]
                )
            full = {
                chunk.chunk_id
                for chunk in overlapping
                if chunk.char_start <= span.start and span.end <= chunk.char_end
            }
            items.append(
                CompiledEvidence(
                    source_id=item.source_id,
                    source_version=doc.source_version,
                    section=item.section,
                    quote=item.quote,
                    quote_sha256=sha256_hex(item.quote.encode("utf-8")),
                    span=CompiledSpan(start=span.start, end=span.end),
                    chunk_ids=[chunk.chunk_id for chunk in overlapping],
                    chunk_ids_full=[
                        chunk.chunk_id for chunk in overlapping if chunk.chunk_id in full
                    ],
                )
            )
            for chunk in overlapping:
                union[chunk.chunk_id] = (chunk.source_id, chunk.chunk_ordinal)
            total_quotes += 1
        compiled_edges.append(
            CompiledEdge(
                id=edge.id,
                source=edge.source,
                relation=edge.relation,
                target=edge.target,
                qualifier=edge.qualifier,
                priority=edge.priority,
                status=edge.status,
                curated_by=edge.curated_by,
                reviewed_by=edge.reviewed_by,
                reviewed_at=edge.reviewed_at,
                evidence=items,
                evidence_chunk_ids=[
                    chunk_id
                    for chunk_id, _ in sorted(union.items(), key=lambda kv: kv[1])
                ],
            )
        )

    compiled_nodes: list[CompiledNode] = []
    for node in sorted(kg.nodes, key=lambda item: item.id):
        keys = node_alias_keys(node)
        compiled_nodes.append(
            CompiledNode(
                **node.model_dump(),
                alias_keys=CompiledAliasKeys(
                    en=keys["en"], vi=keys["vi"], vi_stripped=keys["vi_stripped"]
                ),
            )
        )

    alias_index: dict[str, CompiledAliasEntry] = {}
    for node in sorted(kg.nodes, key=lambda item: item.id):
        keys = node_alias_keys(node)
        merged: dict[str, dict[str, Any]] = {}
        for key in keys["en"]:
            slot = merged.setdefault(key, {"langs": set(), "exact": False})
            slot["langs"].add("en")
            slot["exact"] = True
        for key in keys["vi"]:
            slot = merged.setdefault(key, {"langs": set(), "exact": False})
            slot["langs"].add("vi")
            slot["exact"] = True
        for key in keys["vi_stripped"]:
            slot = merged.setdefault(key, {"langs": set(), "exact": False})
            slot["langs"].add("vi")
        for key in sorted(merged):
            slot = merged[key]
            alias_index[key] = CompiledAliasEntry(
                node_id=node.id,
                langs=sorted(slot["langs"]),
                kind="exact" if slot["exact"] else "stripped",
            )

    active_edges = [edge for edge in compiled_edges if edge.status == "active"]
    by_relation: dict[str, int] = {}
    for edge in active_edges:
        by_relation[edge.relation] = by_relation.get(edge.relation, 0) + 1
    counts = CompiledCounts(
        nodes=len(compiled_nodes),
        edges_active=len(active_edges),
        edges_retired=len(compiled_edges) - len(active_edges),
        quotes=total_quotes,
        resolved=total_quotes,
        by_relation=dict(sorted(by_relation.items())),
    )
    model_bytes = canonical_json_bytes(_nfc_json(kg.model_dump(mode="json")))
    return CompiledKG(
        kg_compiler_version=KG_COMPILER_VERSION,
        textnorm_version=TEXTNORM_VERSION,
        kg_id=kg.kg_id,
        kg_version=compute_kg_version(kg),
        source_yaml_sha256=(
            source_yaml_sha256 if source_yaml_sha256 is not None else sha256_hex(model_bytes)
        ),
        relations={
            name: CompiledRelation(domain=list(domains), range=list(ranges), priority=priority)
            for name, (domains, ranges, priority) in sorted(RELATIONS.items())
        },
        nodes=compiled_nodes,
        edges=compiled_edges,
        alias_index=alias_index,
        counts=counts,
        warnings=warnings,
    )


def compiled_kg_bytes(compiled: CompiledKG) -> bytes:
    """One canonical JSON line for ``kg.json`` (byte-identical across runs)."""
    return canonical_json_line(compiled.model_dump(mode="json"))


def load_compiled_kg(path: Path | str) -> CompiledKG:
    """Strict-load one ``kg.json``; schema failures raise :class:`KgValidationError`."""
    from pydantic import ValidationError

    target = Path(path)
    try:
        raw = target.read_bytes()
    except OSError:
        raise KgValidationError([KgIssue("schema_invalid", target.name, "")]) from None
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise KgValidationError([KgIssue("schema_invalid", target.name, "")]) from None
    try:
        return CompiledKG.model_validate(data)
    except ValidationError as exc:
        raise KgValidationError(
            [
                KgIssue(
                    "schema_invalid",
                    "/" + "/".join(str(part) for part in err["loc"]),
                    "",
                )
                for err in exc.errors()
            ]
        ) from None


def validate_compiled_kg(compiled: CompiledKG, chunk_ids: Collection[str]) -> list[KgIssue]:
    """Re-check a compiled graph at index-open time (D-32, 11-23 check 8).

    Verifies the ``kg_version`` shape, that every evidence chunk id exists in
    *chunk_ids*, and recomputes the alias keys with the running ``alias_key``
    over all three D-08 categories.  Returns ``[]`` when the artifact is sound.
    """
    issues: list[KgIssue] = []
    if KG_VERSION_PATTERN.fullmatch(compiled.kg_version) is None:
        issues.append(KgIssue("kg_version_mismatch", "kg_version", compiled.kg_version))
    known = set(chunk_ids)
    for edge in compiled.edges:
        for item in edge.evidence:
            for chunk_id in (*item.chunk_ids, *item.chunk_ids_full):
                if chunk_id not in known:
                    issues.append(KgIssue("unresolved_evidence", edge.id, chunk_id))
    key_sets = {node.id: node_alias_keys(node) for node in compiled.nodes}
    ids = sorted(key_sets)
    for pos, first_id in enumerate(ids):
        for second_id in ids[pos + 1 :]:
            hit = _pair_collision(key_sets[first_id], key_sets[second_id])
            if hit is not None:
                category, key = hit
                issues.append(
                    KgIssue("alias_collision", f"{first_id} {second_id}", f"{category}:{key}")
                )
    return sorted(issues, key=lambda i: (i.code, i.ref or "", i.detail))


def glossary_vi_warnings(kg: KnowledgeGraphFile, glossary: Any) -> list[KgIssue]:
    """Warn when a glossary VI translation is missing from its KG node (D-16).

    For every glossary term whose ``alias_key`` equals a node's ``name.en``
    key, the term's ``vi`` must appear among that node's VI names and aliases;
    otherwise a ``glossary_vi_missing`` warning names the node and the term.
    """
    warnings: list[KgIssue] = []
    for term in glossary.terms:
        term_key = alias_key(term.en)
        for node in kg.nodes:
            if alias_key(node.name.en) != term_key:
                continue
            if term.vi not in [node.name.vi, *node.aliases.vi]:
                warnings.append(KgIssue("glossary_vi_missing", node.id, term.id))
    return sorted(warnings, key=lambda i: (i.code, i.ref or "", i.detail))


def glossary_vi_warnings(kg: KnowledgeGraphFile, glossary: Any) -> list[KgIssue]:
    """Warn when a glossary VI translation is missing from its KG node (D-16).

    For every glossary term whose ``alias_key`` equals a node's ``name.en``
    key, the term's ``vi`` must appear among that node's VI names and aliases;
    otherwise a ``glossary_vi_missing`` warning names the node and the term.
    """
    warnings: list[KgIssue] = []
    for term in glossary.terms:
        term_key = alias_key(term.en)
        for node in kg.nodes:
            if alias_key(node.name.en) != term_key:
                continue
            if term.vi not in [node.name.vi, *node.aliases.vi]:
                warnings.append(KgIssue("glossary_vi_missing", node.id, term.id))
    return sorted(warnings, key=lambda i: (i.code, i.ref or "", i.detail))


# --------------------------------------------------------------------------- CLI


class _KgParser(argparse.ArgumentParser):
    """An argparse parser whose usage errors are one stdout JSON object, exit 2."""

    def error(self, message: str) -> Any:
        payload = {
            "ok": False,
            "command": "kg",
            "error": {"code": "usage", "reason": None, "message": message},
            "paths": {},
        }
        sys.stdout.write(json.dumps(payload, sort_keys=True, ensure_ascii=False) + "\n")
        sys.stdout.flush()
        raise SystemExit(2)


def add_kg_commands(sub: Any) -> None:
    """Attach the ``validate`` and ``find-quote`` commands to *sub* (one flag definition).

    Both ``build_kg_parser`` and the umbrella ``cli`` parser use this, so the
    flags exist once and ``cli kg --help`` lists the sub-commands.
    """
    validate = sub.add_parser(
        "validate", help="validate a KG file and optionally resolve it to chunks"
    )
    validate.add_argument(
        "--kg",
        default=None,
        help="KG YAML path; default knowledge_dir/kg/<corpus_id>.kg.yaml "
        "(relative resolves against the repo root, never the CWD)",
    )
    validate.add_argument(
        "--knowledge-dir",
        default=None,
        help="knowledge directory; relative resolves against the repo root, never the CWD",
    )
    validate.add_argument(
        "--knowledge-data-dir",
        default=None,
        help="knowledge data directory holding normalized/ (default from settings)",
    )
    validate.add_argument(
        "--indexes-dir",
        default=None,
        help="RAG indexes directory (only for --compiled; default from settings)",
    )
    validate.add_argument(
        "--resolve",
        action="store_true",
        help="load every active source's NormalizedDoc, chunk it and run compile_kg",
    )
    validate.add_argument(
        "--v1-size",
        action="store_true",
        help="apply the v1 size gate (40-70 nodes, 80-140 active edges)",
    )
    validate.add_argument(
        "--allow-proposed",
        action="store_true",
        help="accept proposed edges in validation (they are still never compiled)",
    )
    validate.add_argument(
        "--compiled",
        default=None,
        metavar="IDX_ID",
        help="validate the kg.json of published index IDX_ID instead of a YAML file",
    )

    find_quote = sub.add_parser(
        "find-quote", help="list every occurrence of a quote in one normalized source"
    )
    find_quote.add_argument("--source-id", required=True, help="registry source_id")
    find_quote.add_argument("--text", required=True, help="quote text to locate")
    find_quote.add_argument(
        "--knowledge-dir",
        default=None,
        help="knowledge directory; relative resolves against the repo root, never the CWD",
    )
    find_quote.add_argument(
        "--knowledge-data-dir",
        default=None,
        help="knowledge data directory holding normalized/ (default from settings)",
    )
    return sub


def build_kg_parser() -> argparse.ArgumentParser:
    """The standalone ``kg`` parser (``python -m wsi_ai.knowledge.kg …``)."""
    parser = _KgParser(
        prog="python -m wsi_ai.knowledge.kg",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    add_kg_commands(parser.add_subparsers(dest="command", required=True))
    return parser


def _issue_dicts(issues: Iterable[RegistryIssue]) -> list[dict[str, Any]]:
    return [
        {"code": issue.code, "source_id": issue.source_id, "detail": issue.detail}
        for issue in issues
    ]


def _raise_with_payload(issues: Iterable[RegistryIssue], extra: dict[str, Any]) -> Any:
    """Raise the issues as :class:`KgValidationError` carrying the CLI payload."""
    exc = KgValidationError(tuple(issues))
    exc.payload_extra = extra  # type: ignore[attr-defined]
    raise exc


def _glossary_warnings(
    knowledge_dir: Path, graph: KnowledgeGraphFile
) -> tuple[list[KgIssue], list[KgIssue]]:
    """``(warnings, errors)`` for the glossary/KG VI check (D-16).

    A missing glossary file gives no warning; an invalid one gives
    ``glossary_invalid`` errors (exit 3, keeping the 0-or-3 contract).
    """
    from wsi_ai.knowledge import glossary as glossary_mod
    from wsi_ai.knowledge.errors import RegistryError

    target = knowledge_dir / "glossary" / "nsclc_terms.en-vi.yaml"
    if not target.is_file():
        return [], []
    try:
        loaded = glossary_mod.load_glossary_file(target)
    except RegistryError as exc:
        return [], [RegistryIssue("glossary_invalid", None, issue.detail) for issue in exc.issues]
    return glossary_vi_warnings(graph, loaded), []


def _yaml_counts(graph: KnowledgeGraphFile) -> dict[str, int]:
    by_status: Counter[str] = Counter(edge.status for edge in graph.edges)
    return {
        "nodes": len(graph.nodes),
        "edges": len(graph.edges),
        "edges_active": by_status.get("active", 0),
        "edges_retired": by_status.get("retired", 0),
        "edges_proposed": by_status.get("proposed", 0),
    }


def _cmd_kg_validate(args: argparse.Namespace) -> dict[str, Any]:
    from wsi_ai.knowledge import registry as registry_mod
    from wsi_ai.knowledge.errors import ConfigError
    from wsi_ai.knowledge.registry import synthetic_corpus_allowed
    from wsi_ai.knowledge.settings import KnowledgeSettings, resolve_dir_flag

    settings = KnowledgeSettings.from_env()
    knowledge_dir = (
        resolve_dir_flag(args.knowledge_dir)
        if args.knowledge_dir is not None
        else settings.knowledge_dir
    )
    knowledge_data_dir = (
        resolve_dir_flag(args.knowledge_data_dir)
        if args.knowledge_data_dir is not None
        else settings.knowledge_data_dir
    )
    indexes_dir = (
        resolve_dir_flag(args.indexes_dir)
        if args.indexes_dir is not None
        else settings.indexes_dir
    )
    loaded = registry_mod.load_registry(
        knowledge_dir, allow_fixtures=synthetic_corpus_allowed(settings.environ)
    )
    if args.compiled is not None:
        if args.kg is not None:
            raise ConfigError(
                "--kg and --compiled are mutually exclusive.", reason="invalid_value"
            )
        return _cmd_kg_validate_compiled(args, loaded, knowledge_dir, indexes_dir)

    kg_path = (
        resolve_dir_flag(args.kg)
        if args.kg is not None
        else knowledge_dir / "kg" / f"{loaded.file.corpus_id}.kg.yaml"
    )
    if not kg_path.is_file():
        raise ConfigError(
            "The KG file for the corpus is missing.", reason="invalid_value"
        )
    try:
        graph = load_kg_file(kg_path)
    except KgValidationError as exc:
        _raise_with_payload(
            exc.issues,
            {
                "paths": {"knowledge_dir": knowledge_dir, "kg": kg_path},
                "kg_id": None,
                "issues": _issue_dicts(exc.issues),
                "warnings": [],
                "counts": {},
            },
        )
        raise AssertionError("unreachable")  # pragma: no cover

    issues = validate_kg(
        graph, loaded, v1_size=bool(args.v1_size), allow_proposed=bool(args.allow_proposed)
    )
    glossary_warnings, glossary_errors = _glossary_warnings(knowledge_dir, graph)
    issues = [*issues, *glossary_errors]
    warnings = list(glossary_warnings)
    proposed = [edge for edge in graph.edges if edge.status == "proposed"]
    if proposed and not any(issue.code == "proposed_edge" for issue in issues):
        warnings.append(
            KgIssue("kg_unreviewed_edges", None, f"proposed={len(proposed)}")
        )

    extra: dict[str, Any] = {
        "paths": {"knowledge_dir": knowledge_dir, "kg": kg_path},
        "kg_id": graph.kg_id,
        "kg_version": compute_kg_version(graph),
        "issues": _issue_dicts(issues),
        "warnings": _issue_dicts(warnings),
        "counts": _yaml_counts(graph),
    }
    if bool(args.resolve) and not issues:
        resolved = _resolve_graph(graph, loaded, knowledge_data_dir, kg_path)
        extra.update(resolved)
        extra["paths"] = {**extra["paths"], "knowledge_data_dir": knowledge_data_dir}
        extra["warnings"] = _issue_dicts(warnings)
    if issues:
        _raise_with_payload(issues, extra)
    return extra


def _resolve_graph(
    graph: KnowledgeGraphFile,
    loaded: Any,
    knowledge_data_dir: Path,
    kg_path: Path,
) -> dict[str, Any]:
    """Chunk every active source and compile *graph*; the resolve payload."""
    from wsi_ai.knowledge.chunking import ChunkerConfig, build_payloads, chunk_document
    from wsi_ai.knowledge.embedders import EMBEDDER_SPECS
    from wsi_ai.knowledge.normalizers.model import load_normalized_doc

    template = EMBEDDER_SPECS["ollama:bge-m3:567m"].document_template
    docs: dict[str, Any] = {}
    chunks: list[Any] = []
    for entry in sorted(loaded.active(), key=lambda item: item.source_id):
        doc = load_normalized_doc(
            knowledge_data_dir, entry.source_id, entry.source_version
        )
        docs[entry.source_id] = doc
        spans = chunk_document(doc, config=ChunkerConfig())
        chunks.extend(
            build_payloads(
                doc,
                spans,
                snapshot=loaded.snapshot_entry(entry.source_id),
                registry_file=loaded.file,
                document_template=template,
            )
        )
    compiled = compile_kg(
        graph, loaded, docs, chunks, source_yaml_sha256=sha256_hex(kg_path.read_bytes())
    )
    quotes = compiled.counts.quotes
    return {
        "kg_version": compiled.kg_version,
        "counts": {**_yaml_counts(graph), "quotes": quotes, "resolved": compiled.counts.resolved},
        "resolution_rate": (compiled.counts.resolved / quotes) if quotes else 1.0,
    }


def _cmd_kg_validate_compiled(
    args: argparse.Namespace,
    loaded: Any,
    knowledge_dir: Path,
    indexes_dir: Path,
) -> dict[str, Any]:
    from wsi_ai.knowledge import index_files as index_files_mod
    from wsi_ai.knowledge.errors import IndexUnavailableError

    manifest = index_files_mod.read_index_manifest(indexes_dir, args.compiled)
    index_dir = Path(indexes_dir) / args.compiled
    try:
        compiled = load_compiled_kg(index_dir / index_files_mod.KG_FILE)
    except KgValidationError as exc:
        raise IndexUnavailableError(
            "The compiled KG of the index is not readable.",
            reason="index_corrupt",
            detail="kg_invalid",
        ) from exc
    chunk_ids = [row.chunk_id for row in index_files_mod.iter_chunk_rows(index_dir)]
    issues = validate_compiled_kg(compiled, chunk_ids)
    extra: dict[str, Any] = {
        "paths": {"knowledge_dir": knowledge_dir, "indexes_dir": indexes_dir},
        "index_id": manifest.index_id,
        "kg_id": compiled.kg_id,
        "kg_version": compiled.kg_version,
        "issues": _issue_dicts(issues),
        "warnings": [],
        "counts": dict(compiled.counts.model_dump(mode="json")),
    }
    if issues:
        exc = IndexUnavailableError(
            "The compiled KG of the index failed validation.",
            reason="index_corrupt",
            detail="kg_evidence_invalid",
        )
        exc.payload_extra = extra  # type: ignore[attr-defined]
        raise exc
    return extra


def _cmd_kg_find_quote(args: argparse.Namespace) -> dict[str, Any]:
    from wsi_ai.knowledge import registry as registry_mod
    from wsi_ai.knowledge.errors import RegistryError
    from wsi_ai.knowledge.normalizers.model import load_normalized_doc
    from wsi_ai.knowledge.registry import synthetic_corpus_allowed
    from wsi_ai.knowledge.settings import KnowledgeSettings, resolve_dir_flag
    from wsi_ai.text.normalize import clean_text

    settings = KnowledgeSettings.from_env()
    knowledge_dir = (
        resolve_dir_flag(args.knowledge_dir)
        if args.knowledge_dir is not None
        else settings.knowledge_dir
    )
    knowledge_data_dir = (
        resolve_dir_flag(args.knowledge_data_dir)
        if args.knowledge_data_dir is not None
        else settings.knowledge_data_dir
    )
    loaded = registry_mod.load_registry(
        knowledge_dir, allow_fixtures=synthetic_corpus_allowed(settings.environ)
    )
    entry = loaded.get(args.source_id)
    if entry is None:
        raise RegistryError([RegistryIssue("unknown_source", args.source_id, "")])
    doc = load_normalized_doc(knowledge_data_dir, entry.source_id, entry.source_version)

    needle = clean_text(args.text)
    matches: list[dict[str, Any]] = []
    if needle:
        start = doc.full_text.find(needle)
        while start >= 0:
            end = start + len(needle)
            section_path: list[str] = []
            for block in doc.blocks:
                if block.char_start <= start < block.char_end:
                    section_path = list(block.section_path)
                    break
            else:
                past = [block for block in doc.blocks if block.char_start <= start]
                if past:
                    section_path = list(past[-1].section_path)
            matches.append(
                {
                    "start": start,
                    "end": end,
                    "section_path": section_path,
                    "context_before": doc.full_text[max(0, start - 80) : start],
                    "context_after": doc.full_text[end : end + 80],
                }
            )
            start = doc.full_text.find(needle, end)
    for match in matches:
        sys.stderr.write(
            f"{entry.source_id}: [{match['start']}:{match['end']}] "
            f"{' > '.join(match['section_path'])}\n"
            f"...{match['context_before'][-80:]}"
            f"<<<{doc.full_text[match['start'] : match['end']][:160]}>>>"
            f"{match['context_after'][:80]}...\n"
        )
    sys.stderr.write(f"{entry.source_id}: {len(matches)} occurrence(s)\n")
    sys.stderr.flush()
    return {
        "paths": {"knowledge_dir": knowledge_dir, "knowledge_data_dir": knowledge_data_dir},
        "source_id": entry.source_id,
        "count": len(matches),
        "matches": matches,
    }


def run_kg_command(args: argparse.Namespace) -> int:
    """Run a parsed ``kg`` command through ``run_cli`` (shared by both entry points)."""
    from wsi_ai.knowledge.errors import run_cli

    command = f"kg {args.command}"
    if args.command == "validate":
        return run_cli(command, lambda: _cmd_kg_validate(args))
    if args.command == "find-quote":
        return run_cli(command, lambda: _cmd_kg_find_quote(args))
    raise AssertionError("unreachable")  # pragma: no cover


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point: parse *argv* and run the ``kg`` sub-command through ``run_cli``."""
    return run_kg_command(build_kg_parser().parse_args(argv))


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
