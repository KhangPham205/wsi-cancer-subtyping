"""Deterministic query formulation qf-1.0.0 (D-14, D-16, D-17, D-19, RET-01).

:func:`formulate` is pure: the same request over the same KG, alias index,
templates and config always yields the same :class:`QueryPlan`, including
``plan_sha256`` across processes.  Query order is template facets, then the
confidence facet, then the question, then the anchor; seeds follow the
per-intent rules of D-19.

Only retrieval-internal modules plus stdlib, pydantic, PyYAML and
:mod:`wsi_ai.text.normalize` (via :mod:`wsi_ai.retrieval.linking`) are
imported (D-02) — never ``wsi_ai.knowledge``.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from wsi_ai.evidence_io import canonical_json_bytes
from wsi_ai.retrieval.canonical import sha256_hex
from wsi_ai.retrieval.config import RetrieverConfig
from wsi_ai.retrieval.errors import QueryFormulationError, TaskUnsupportedError
from wsi_ai.retrieval.forbidden_terms import check_clean
from wsi_ai.retrieval.linking import AliasIndex, LinkedEntity, link_entities, normalize_question
from wsi_ai.retrieval.templates import KNOWN_PLACEHOLDERS, QueryTemplates

__all__ = [
    "PlannedQuery",
    "Seed",
    "QueryPlan",
    "formulate",
    "substitute_placeholders",
]

#: ``{name}`` spans in facet text (single-pass substitution, D-16).
_PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_.]*)\}")

#: Query origins in emission order (D-19).
_ORIGIN_ORDER = ("template", "confidence", "question", "anchor")


@dataclass(frozen=True)
class PlannedQuery:
    """One query of the plan: rendered text plus its provenance."""

    facet_id: str
    origin: Literal["template", "confidence", "question", "anchor"]
    text: str
    sha256: str
    weight: float
    kg_terms: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """JSON-safe mapping in D-19 field order."""
        return {
            "facet_id": self.facet_id,
            "origin": self.origin,
            "text": self.text,
            "sha256": self.sha256,
            "weight": self.weight,
            "kg_terms": list(self.kg_terms),
        }


@dataclass(frozen=True)
class Seed:
    """One KG seed node of the plan (D-19)."""

    node_id: str
    weight: float
    origin: Literal["label", "question", "pathway_root"]
    seed_rank: int

    def to_dict(self) -> dict[str, Any]:
        """JSON-safe mapping in D-19 field order."""
        return {
            "node_id": self.node_id,
            "weight": self.weight,
            "origin": self.origin,
            "seed_rank": self.seed_rank,
        }


@dataclass(frozen=True)
class QueryPlan:
    """The deterministic formulation output (D-19).

    ``plan_sha256`` is the sha256 over the canonical bytes of the plan
    without itself; identical inputs give identical hashes across processes.
    """

    qf_version: str
    templates_sha256: str
    task_id: str
    predicted_label: str
    label_node_id: str
    intent: str
    band: str | None
    queries: tuple[PlannedQuery, ...] = ()
    seeds: tuple[Seed, ...] = ()
    linked_entities: tuple[LinkedEntity, ...] = ()
    relations: Mapping[str, int] = field(default_factory=dict)
    filter: Mapping[str, Any] = field(default_factory=dict)
    plan_sha256: str = ""

    def to_dict(self) -> dict[str, Any]:
        """JSON-safe mapping in D-19 field order, without ``plan_sha256``."""
        return {
            "qf_version": self.qf_version,
            "templates_sha256": self.templates_sha256,
            "task_id": self.task_id,
            "predicted_label": self.predicted_label,
            "label_node_id": self.label_node_id,
            "intent": self.intent,
            "band": self.band,
            "queries": [query.to_dict() for query in self.queries],
            "seeds": [seed.to_dict() for seed in self.seeds],
            "linked_entities": [
                {
                    "node_id": entity.node_id,
                    "matched_key": entity.matched_key,
                    "lang": entity.lang,
                    "start": entity.start,
                    "end": entity.end,
                    "via": entity.via,
                }
                for entity in self.linked_entities
            ],
            "relations": dict(self.relations),
            "filter": {
                "source_ids": list(self.filter.get("source_ids", [])),
                "labels": list(self.filter.get("labels", [])),
                "topics": self.filter.get("topics"),
            },
        }

    def with_hash(self) -> QueryPlan:
        """Return a copy with ``plan_sha256`` computed over the plan minus itself (D-19)."""
        digest = sha256_hex(canonical_json_bytes(self.to_dict()))
        return QueryPlan(
            qf_version=self.qf_version,
            templates_sha256=self.templates_sha256,
            task_id=self.task_id,
            predicted_label=self.predicted_label,
            label_node_id=self.label_node_id,
            intent=self.intent,
            band=self.band,
            queries=self.queries,
            seeds=self.seeds,
            linked_entities=self.linked_entities,
            relations=self.relations,
            filter=self.filter,
            plan_sha256=digest,
        )


def _label_node_id(kg: Any, task_id: str, predicted_label: str) -> str:
    """The single Subtype node with ``task_labels[task_id] == predicted_label`` (D-16)."""
    matched: list[str] = []
    for node_id in sorted(kg.graph.nodes):
        node = kg.graph.nodes[node_id].get("node")
        if node is None or getattr(node, "type", None) != "Subtype":
            continue
        if dict(getattr(node, "task_labels", {}) or {}).get(task_id) == predicted_label:
            matched.append(node_id)
    if len(matched) != 1:
        raise TaskUnsupportedError(
            f"label {predicted_label!r} is not mapped for task {task_id!r}.",
            reason="kg_label_unmapped",
            detail=f"matches={len(matched)}",
        )
    return matched[0]


def _node_name_en(kg: Any, node_id: str) -> str:
    node = kg.graph.nodes[node_id].get("node")
    return str(getattr(getattr(node, "name", None), "en", node_id))


def _other_labels_en(kg: Any, task_id: str, predicted_label: str) -> str:
    """``name.en`` of the sibling labels, sorted by label and ``" or "``-joined (D-16)."""
    siblings: list[tuple[str, str]] = []
    for node_id in sorted(kg.graph.nodes):
        node = kg.graph.nodes[node_id].get("node")
        if node is None or getattr(node, "type", None) != "Subtype":
            continue
        label = dict(getattr(node, "task_labels", {}) or {}).get(task_id)
        if label is not None and label != predicted_label:
            siblings.append((label, _node_name_en(kg, node_id)))
    siblings.sort(key=lambda item: item[0])
    return " or ".join(name for _, name in siblings)


def _expand_relation(
    kg: Any, label_node_id: str, relation: str, relation_priority: Mapping[str, int], cap: int
) -> list[str]:
    """``name.en`` of the label node's out-neighbours over *relation* (D-16).

    Sorted by (edge ``priority``, else ``relation_priority``; node id),
    deduplicated, capped at *cap*.
    """
    fallback = relation_priority.get(relation, 0)
    ranked: list[tuple[int, str]] = []
    for _, target, _key, data in kg.graph.out_edges(label_node_id, data=True, keys=True):
        if data.get("relation") != relation:
            continue
        priority = data.get("priority")
        if priority is None:
            priority = fallback
        ranked.append((int(priority), target))
    ranked.sort(key=lambda item: (item[0], item[1]))
    names: list[str] = []
    seen: set[str] = set()
    for _, target in ranked:
        if target in seen:
            continue
        seen.add(target)
        names.append(_node_name_en(kg, target))
        if len(names) >= cap:
            break
    deduped: list[str] = []
    for name in names:
        if name not in deduped:
            deduped.append(name)
    return deduped


def _trim_dangling(text: str) -> str:
    """Drop separators left dangling by an empty expansion (D-16).

    ``"features on H&E: "`` trims to ``"features on H&E"``; a ``": ;"``
    left mid-text collapses to ``";"``.  Whitespace is collapsed first so
    the rules apply uniformly.
    """
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s*:\s*;", ";", text)
    text = re.sub(r"\s*[;:]\s*$", "", text)
    return text


def substitute_placeholders(
    text: str,
    values: Mapping[str, str],
    relation_names: Collection[str] | None = None,
) -> str:
    """Single-pass placeholder substitution with empty-expansion trim (D-16).

    Every ``{name}`` is replaced in one :func:`re.sub` pass from *values*;
    an unknown placeholder raises :exc:`QueryFormulationError` (templates
    are validated at load; this is the runtime backstop).
    """
    relations = set(relation_names or ())

    def _replace(match: re.Match[str]) -> str:
        name = match.group(1)
        if name in values:
            return values[name]
        if name in KNOWN_PLACEHOLDERS or (name.startswith("kg.") and name[3:] in relations):
            return ""
        raise QueryFormulationError(
            f"unknown template placeholder {{{name}}}.",
            reason="unknown_placeholder",
            detail=name,
        )

    return _trim_dangling(_PLACEHOLDER.sub(_replace, text))


def _band_of(confidence: Any, low_band_max: float) -> str | None:
    """The D-17 band: None when absent/uncalibrated, low below the max, else high."""
    if confidence is None or not confidence.calibrated:
        return None
    return "low" if float(confidence.value) < float(low_band_max) else "high"


def formulate(
    req: Any,
    kg: Any,
    alias_index: AliasIndex | None,
    templates: QueryTemplates,
    config: RetrieverConfig,
) -> QueryPlan:
    """Build the deterministic :class:`QueryPlan` for *req* (D-19).

    Pure: no I/O, no clock, no randomness.  Raises
    :exc:`TaskUnsupportedError` for an unmapped label and
    :exc:`QueryFormulationError` for a bad placeholder.  ``output_language``
    is recorded nowhere in the plan: EN and VI requests give identical
    plans.
    """
    try:
        intent_cfg = templates.intents[req.intent]
    except KeyError:
        raise QueryFormulationError(
            f"templates carry no intent {req.intent!r}.",
            reason="unknown_intent",
            detail=str(req.intent),
        ) from None
    label_node_id = _label_node_id(kg, req.task_id, req.predicted_label)
    label_en = _node_name_en(kg, label_node_id)
    other_labels_en = _other_labels_en(kg, req.task_id, req.predicted_label)
    relation_names = [name for name in intent_cfg.get("relations", {}) if name != "*"]
    expansions: dict[str, list[str]] = {
        relation: _expand_relation(
            kg, label_node_id, relation, templates.relation_priority, config.kg_terms_cap
        )
        for relation in relation_names
    }
    values: dict[str, str] = {
        "label_en": label_en,
        "other_labels_en": other_labels_en,
        "linked_entities_en": "",
    }
    for relation, terms in expansions.items():
        values[f"kg.{relation}"] = ", ".join(terms)
    relation_name_set = set(templates.relation_priority)

    linked: list[LinkedEntity] = []
    question_text: str | None = None
    if req.intent == "follow_up":
        if alias_index is None:
            raise QueryFormulationError(
                "follow_up needs an alias index to link the question.",
                reason="missing_alias_index",
            )
        question_text = normalize_question(req.question, max_chars=config.question_max_chars).text
        linked = link_entities(req.question, alias_index, max_chars=config.question_max_chars)
        linked_names = [_node_name_en(kg, entity.node_id) for entity in sorted(linked, key=lambda e: e.node_id)]
        values["linked_entities_en"] = ", ".join(linked_names[:8])

    band = _band_of(req.confidence, float(templates.confidence["low_band_max"]))

    template_queries: list[PlannedQuery] = []
    anchor_queries: list[PlannedQuery] = []
    for facet in templates.facets_for(req.intent, req.predicted_label):
        text = substitute_placeholders(str(facet["t"]), values, relation_name_set)
        query = PlannedQuery(
            facet_id=str(facet["id"]),
            origin="template",
            text=text,
            sha256=sha256_hex(text.encode("utf-8")),
            weight=float(facet["w"]),
            kg_terms=tuple(
                term
                for match in _PLACEHOLDER.finditer(str(facet["t"]))
                if match.group(1).startswith("kg.")
                for term in expansions.get(match.group(1)[3:], [])
            ),
        )
        if facet.get("requires") == "linked_entities":
            if not linked:
                continue
            anchor_queries.append(
                PlannedQuery(
                    facet_id=query.facet_id,
                    origin="anchor",
                    text=query.text,
                    sha256=query.sha256,
                    weight=query.weight,
                    kg_terms=tuple(sorted({entity.node_id for entity in linked})[:8]),
                )
            )
        else:
            template_queries.append(query)

    confidence_queries: list[PlannedQuery] = []
    low_facet = templates.confidence["low_band_facet"]
    if band == "low" and req.intent in list(low_facet.get("intents", [])):
        text = substitute_placeholders(str(low_facet["t"]), values, relation_name_set)
        confidence_queries.append(
            PlannedQuery(
                facet_id=str(low_facet["id"]),
                origin="confidence",
                text=text,
                sha256=sha256_hex(text.encode("utf-8")),
                weight=float(low_facet["w"]),
                kg_terms=(),
            )
        )

    question_queries: list[PlannedQuery] = []
    if question_text is not None:
        question_queries.append(
            PlannedQuery(
                facet_id="question",
                origin="question",
                text=question_text,
                sha256=sha256_hex(question_text.encode("utf-8")),
                weight=float(config.w_question),
                kg_terms=(),
            )
        )

    queries = tuple(template_queries + confidence_queries + question_queries + anchor_queries)

    # D-18 runtime re-check: confidence-origin facets, every label display
    # string and the band string.  Template-origin facets are never checked,
    # so the fixed next_steps staging facet stays legal.
    for query in queries:
        if query.origin == "confidence":
            check_clean(query.text, scope="confidence")
    check_clean(label_en, scope="label")
    if other_labels_en:
        check_clean(other_labels_en, scope="label")
    node = kg.graph.nodes[label_node_id].get("node")
    if node is not None:
        display = [str(getattr(getattr(node, "name", None), "en", ""))]
        display.append(str(getattr(getattr(node, "name", None), "vi", "")))
        display.extend(str(alias) for alias in list(getattr(getattr(node, "aliases", None), "en", [])))
        display.extend(str(alias) for alias in list(getattr(getattr(node, "aliases", None), "vi", [])))
        for text in display:
            if text:
                check_clean(text, scope="label")
    if band is not None:
        check_clean(band, scope="band")

    if req.intent == "follow_up":
        seeds = tuple(
            [Seed(node_id=entity.node_id, weight=0.8, origin="question", seed_rank=0)
             for entity in sorted(linked, key=lambda e: e.node_id)]
            + [Seed(node_id=label_node_id, weight=1.0, origin="label", seed_rank=1)]
        )
    else:
        seeds = (Seed(node_id=label_node_id, weight=1.0, origin="label", seed_rank=0),)
        if intent_cfg.get("pathway_roots"):
            roots = [
                node_id
                for node_id in sorted(kg.graph.nodes)
                if kg.graph.nodes[node_id].get("type") == "CarePathwayStep"
                and not any(
                    edge_data.get("relation") == "next_step"
                    for _, _, edge_data in kg.graph.in_edges(node_id, data=True)
                )
            ]
            seeds = seeds + tuple(
                Seed(node_id=root, weight=0.8, origin="pathway_root", seed_rank=2) for root in roots
            )

    intent_topics = intent_cfg.get("topics")
    plan_filter: dict[str, Any] = {
        "source_ids": [],
        "labels": [req.predicted_label],
        "topics": None if intent_topics == "*" else list(intent_topics or []),
    }
    plan = QueryPlan(
        qf_version=templates.qf_version,
        templates_sha256=templates.sha256,
        task_id=req.task_id,
        predicted_label=req.predicted_label,
        label_node_id=label_node_id,
        intent=req.intent,
        band=band,
        queries=queries,
        seeds=seeds,
        linked_entities=tuple(linked),
        relations={name: int(hops) for name, hops in intent_cfg.get("relations", {}).items()},
        filter=plan_filter,
    )
    return plan.with_hash()
