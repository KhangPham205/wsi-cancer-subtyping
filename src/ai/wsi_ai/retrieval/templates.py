"""Strict validation of ``knowledge/queries/templates.yaml`` (D-15, RET-01).

:class:`QueryTemplates` loads the file and rejects it with
:exc:`~wsi_ai.retrieval.errors.QueryFormulationError` when the schema or
``qf_version`` is wrong, a topic/relation is unknown, a placeholder is
unknown, or a label override is malformed.  Label overrides apply by facet
id (add or replace).

The allowed topics and relation names are passed in by the caller (the
12-05 wrapper passes the manifest topics and the Phase 11 KG relations;
the CLI passes the payload topics and relations), so this module imports
only stdlib, PyYAML and :mod:`wsi_ai.text.normalize` (D-02) — never
``wsi_ai.knowledge``.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from wsi_ai.evidence_io import canonical_json_bytes
from wsi_ai.retrieval.canonical import sha256_hex
from wsi_ai.retrieval.errors import QueryFormulationError

__all__ = [
    "SCHEMA_VERSION",
    "KNOWN_PLACEHOLDERS",
    "QueryTemplates",
    "validate_placeholders",
]

#: The only templates schema this package understands (D-15).
SCHEMA_VERSION = "query-templates/1.0"

#: Placeholders that need no KG relation (D-15, D-16).
KNOWN_PLACEHOLDERS = frozenset({"label_en", "other_labels_en", "linked_entities_en"})

#: ``{name}`` spans in facet text.
_PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_.]*)\}")


def _fail(detail: str, message: str) -> QueryFormulationError:
    return QueryFormulationError(message, reason="invalid_templates", detail=detail)


def validate_placeholders(text: str, relation_names: Collection[str]) -> None:
    """Reject unknown ``{placeholder}`` spans in *text* (D-15, D-16).

    Known: ``label_en``, ``other_labels_en``, ``linked_entities_en`` and
    ``kg.<relation>`` for a relation in *relation_names*.  Anything else —
    including a bare ``{kg}`` or ``{kg.unknown}`` — raises
    :exc:`QueryFormulationError`.
    """
    relations = set(relation_names)
    for match in _PLACEHOLDER.finditer(text):
        name = match.group(1)
        if name in KNOWN_PLACEHOLDERS:
            continue
        if name.startswith("kg."):
            relation = name[3:]
            if relation and relation in relations:
                continue
            raise _fail(f"unknown_placeholder:{name}", f"unknown template placeholder {{{name}}}.")
        raise _fail(f"unknown_placeholder:{name}", f"unknown template placeholder {{{name}}}.")


def _require_mapping(value: Any, what: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise _fail("templates_invalid", f"{what} must be a mapping.")
    return value


@dataclass(frozen=True)
class QueryTemplates:
    """Validated query templates with their content hash (D-15, D-19).

    ``sha256`` is the sha256 over the canonical bytes of the loaded mapping,
    so identical content hashes identically across processes.  Use
    :meth:`facets_for` to get the effective facet list for a label × intent
    with ``label_overrides`` applied by facet id.
    """

    data: Mapping[str, Any] = field(repr=False)
    sha256: str

    @property
    def schema_version(self) -> str:
        """The templates schema version (always ``query-templates/1.0``)."""
        return str(self.data["schema_version"])

    @property
    def qf_version(self) -> str:
        """The formulation version (always ``qf-1.0.0`` here)."""
        return str(self.data["qf_version"])

    @property
    def relation_priority(self) -> Mapping[str, int]:
        """Fallback edge order per KG relation (D-15, D-16)."""
        return self.data["relation_priority"]  # type: ignore[return-value]

    @property
    def intents(self) -> Mapping[str, Any]:
        """The per-intent facet/relation/topic table (D-15)."""
        return self.data["intents"]  # type: ignore[return-value]

    @property
    def label_overrides(self) -> Mapping[str, Any]:
        """Per-label × intent facet add/replace table (D-15)."""
        return self.data.get("label_overrides", {})  # type: ignore[return-value]

    @property
    def confidence(self) -> Mapping[str, Any]:
        """The confidence block (D-15, D-17)."""
        return self.data["confidence"]  # type: ignore[return-value]

    @classmethod
    def from_mapping(
        cls,
        data: Mapping[str, Any],
        *,
        topics: Collection[str],
        relation_names: Collection[str],
        supported_qf_versions: Collection[str] = ("qf-1.0.0",),
    ) -> QueryTemplates:
        """Validate *data* and return the templates (D-15).

        *topics* is the allowed topic set (Phase 11 payload ``TOPICS``);
        *relation_names* the allowed KG relations.  Every violation raises
        :exc:`QueryFormulationError`.
        """
        mapping = _require_mapping(data, "templates")
        if mapping.get("schema_version") != SCHEMA_VERSION:
            raise _fail("schema_unsupported", f"templates schema must be {SCHEMA_VERSION!r}.")
        if mapping.get("qf_version") not in set(supported_qf_versions):
            raise _fail("qf_version_unsupported", "templates need an unsupported formulation version.")
        priorities = _require_mapping(mapping.get("relation_priority"), "relation_priority")
        allowed_relations = set(relation_names)
        for name, priority in priorities.items():
            if name not in allowed_relations:
                raise _fail(f"unknown_relation:{name}", f"unknown relation in relation_priority: {name!r}.")
            if not isinstance(priority, int) or isinstance(priority, bool) or priority < 1:
                raise _fail(f"bad_priority:{name}", f"relation priority for {name!r} must be a positive int.")
        allowed_topics = set(topics)
        intents = _require_mapping(mapping.get("intents"), "intents")
        if not intents:
            raise _fail("templates_invalid", "templates carry no intents.")
        for intent_name, intent in intents.items():
            cls._check_intent(intent_name, intent, allowed_topics, allowed_relations)
        overrides = mapping.get("label_overrides", {})
        _require_mapping(overrides, "label_overrides")
        for label, per_intent in overrides.items():
            per_intent_map = _require_mapping(per_intent, f"label_overrides[{label}]")
            for intent_name, override in per_intent_map.items():
                if intent_name not in intents:
                    raise _fail(
                        f"unknown_intent:{intent_name}",
                        f"label_overrides[{label}] names an unknown intent {intent_name!r}.",
                    )
                override_map = _require_mapping(override, f"label_overrides[{label}][{intent_name}]")
                facets = override_map.get("facets")
                if not isinstance(facets, list) or not facets:
                    raise _fail(
                        "templates_invalid",
                        f"label_overrides[{label}][{intent_name}] needs a non-empty facets list.",
                    )
                for facet in facets:
                    cls._check_facet(facet, f"label_overrides[{label}][{intent_name}]", allowed_relations)
        confidence = _require_mapping(mapping.get("confidence"), "confidence")
        if confidence.get("use") != "only_if_calibrated":
            raise _fail("templates_invalid", "confidence.use must be 'only_if_calibrated'.")
        low_max = confidence.get("low_band_max")
        if not isinstance(low_max, (int, float)) or isinstance(low_max, bool):
            raise _fail("templates_invalid", "confidence.low_band_max must be a number.")
        if not 0.0 < float(low_max) < 1.0:
            raise _fail("templates_invalid", "confidence.low_band_max must lie in (0, 1).")
        facet = _require_mapping(confidence.get("low_band_facet"), "confidence.low_band_facet")
        cls._check_facet(facet, "confidence.low_band_facet", allowed_relations)
        facet_intents = facet.get("intents")
        if (
            not isinstance(facet_intents, list)
            or not facet_intents
            or any(name not in intents for name in facet_intents)
        ):
            raise _fail("templates_invalid", "confidence.low_band_facet.intents must name known intents.")
        return cls(data=dict(mapping), sha256=sha256_hex(canonical_json_bytes(dict(mapping))))

    @staticmethod
    def _check_facet(facet: Any, where: str, allowed_relations: Collection[str]) -> None:
        if not isinstance(facet, Mapping):
            raise _fail("templates_invalid", f"{where} facet must be a mapping.")
        if not isinstance(facet.get("id"), str) or not facet["id"]:
            raise _fail("templates_invalid", f"{where} facet needs a non-empty string id.")
        weight = facet.get("w")
        if not isinstance(weight, (int, float)) or isinstance(weight, bool):
            raise _fail("templates_invalid", f"{where} facet {facet.get('id')!r} needs a numeric weight.")
        text = facet.get("t")
        if not isinstance(text, str) or not text:
            raise _fail("templates_invalid", f"{where} facet {facet.get('id')!r} needs non-empty text.")
        validate_placeholders(text, allowed_relations)
        requires = facet.get("requires")
        if requires is not None and requires != "linked_entities":
            raise _fail("templates_invalid", f"{where} facet {facet.get('id')!r} has an unknown requires rule.")

    @classmethod
    def _check_intent(
        cls,
        intent_name: str,
        intent: Any,
        allowed_topics: Collection[str],
        allowed_relations: Collection[str],
    ) -> None:
        intent_map = _require_mapping(intent, f"intents[{intent_name}]")
        intent_topics = intent_map.get("topics")
        if intent_topics != "*":
            if (
                not isinstance(intent_topics, list)
                or not intent_topics
                or any(not isinstance(item, str) for item in intent_topics)
            ):
                raise _fail("templates_invalid", f"intents[{intent_name}] needs a topics list or '*'.")
            for topic in intent_topics:
                if topic not in allowed_topics:
                    raise _fail(f"unknown_topic:{topic}", f"intents[{intent_name}] names an unknown topic {topic!r}.")
        relations = _require_mapping(intent_map.get("relations"), f"intents[{intent_name}].relations")
        if not relations:
            raise _fail("templates_invalid", f"intents[{intent_name}] needs a non-empty relations mapping.")
        for relation, hops in relations.items():
            if relation != "*" and relation not in allowed_relations:
                raise _fail(
                    f"unknown_relation:{relation}",
                    f"intents[{intent_name}] names an unknown relation {relation!r}.",
                )
            if not isinstance(hops, int) or isinstance(hops, bool) or hops < 1:
                raise _fail(
                    "templates_invalid", f"intents[{intent_name}] relation {relation!r} needs a positive int hop."
                )
        if not isinstance(intent_map.get("pathway_roots"), bool):
            raise _fail("templates_invalid", f"intents[{intent_name}] pathway_roots must be a bool.")
        facets = intent_map.get("facets")
        if not isinstance(facets, list) or not facets:
            raise _fail("templates_invalid", f"intents[{intent_name}] needs a non-empty facets list.")
        for facet in facets:
            cls._check_facet(facet, f"intents[{intent_name}]", allowed_relations)

    @classmethod
    def load(
        cls,
        path: str | Path,
        *,
        topics: Collection[str],
        relation_names: Collection[str],
        supported_qf_versions: Collection[str] = ("qf-1.0.0",),
    ) -> QueryTemplates:
        """Strict-load and validate the templates file at *path* (D-15)."""
        try:
            raw = Path(path).read_bytes()
        except OSError:
            raise _fail("templates_missing", "the query templates are not readable.") from None
        try:
            data = yaml.safe_load(raw)
        except yaml.YAMLError:
            raise _fail("templates_unparsable", "the query templates are not valid YAML.") from None
        return cls.from_mapping(
            data,
            topics=topics,
            relation_names=relation_names,
            supported_qf_versions=supported_qf_versions,
        )

    def facets_for(self, intent: str, label: str | None = None) -> list[Mapping[str, Any]]:
        """Effective facets for *intent*, with *label* overrides applied by id (D-15).

        An override facet with a known id replaces the base facet in place;
        an unknown id is appended.  Raises :exc:`KeyError` for an unknown
        intent.
        """
        base = [dict(facet) for facet in self.intents[intent]["facets"]]
        if label is not None:
            per_intent = self.label_overrides.get(label, {})
            override = (per_intent or {}).get(intent)
            if override:
                for replacement in override["facets"]:
                    for pos, current in enumerate(base):
                        if current["id"] == replacement["id"]:
                            base[pos] = dict(replacement)
                            break
                    else:
                        base.append(dict(replacement))
        return base
