"""The ``kg-schema/1.0`` knowledge graph: models and the D-31 validator (KG-01).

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

import re
from collections import Counter
from collections.abc import Mapping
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
from wsi_ai.knowledge.errors import KgValidationError, RegistryError, RegistryIssue
from wsi_ai.knowledge.registry import (
    AI_APPROVER_DENYLIST,
    is_fixture_source,
)
from wsi_ai.text.normalize import alias_keys, nfc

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
