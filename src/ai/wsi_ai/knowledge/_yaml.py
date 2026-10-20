"""Strict loader for the curated YAML files (RESEARCH Pattern 1, Pitfall 1).

``yaml.safe_load`` implements YAML 1.1: ``NO`` and ``off`` become ``False``, an
unquoted ``2025-05-15`` becomes a ``date``, and a duplicate key silently overwrites
the first.  :class:`StrictLoader` keeps the safe constructors but drops the timestamp
resolver, accepts only ``true`` / ``false`` as booleans and rejects duplicate mapping
keys.  Floats such as ``26.08`` still need quoting in the curated files.

Every failure is a :class:`~wsi_ai.knowledge.errors.RegistryError` with one
``yaml_invalid`` issue whose detail is ``<origin>:<line>``; the PyYAML message (which
quotes the offending text) is never chained or echoed.
"""

from __future__ import annotations

import re
from typing import Any

import yaml

from wsi_ai.knowledge.errors import RegistryError, RegistryIssue

_DROPPED_TAGS = ("tag:yaml.org,2002:timestamp", "tag:yaml.org,2002:bool")


class StrictLoader(yaml.SafeLoader):
    """``SafeLoader`` without timestamp/YAML 1.1 bool coercion and with unique keys."""


StrictLoader.yaml_implicit_resolvers = {
    first: [(tag, rx) for tag, rx in resolvers if tag not in _DROPPED_TAGS]
    for first, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
StrictLoader.add_implicit_resolver(
    "tag:yaml.org,2002:bool", re.compile(r"^(?:true|false)$"), list("tf")
)


def _unique_mapping(
    loader: StrictLoader, node: yaml.MappingNode, deep: bool = False
) -> dict[Any, Any]:
    seen: set[Any] = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in seen:
            raise yaml.constructor.ConstructorError(
                None, None, "duplicate mapping key", key_node.start_mark
            )
        seen.add(key)
    return yaml.SafeLoader.construct_mapping(loader, node, deep=deep)


StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping)


def _invalid(origin: str, line: int) -> RegistryError:
    return RegistryError([RegistryIssue("yaml_invalid", None, f"{origin}:{line}")])


def load_strict(data: str | bytes, *, origin: str) -> Any:
    """Parse one YAML document with :class:`StrictLoader`; *origin* labels errors."""
    if isinstance(data, bytes):
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            line = data[: exc.start].count(b"\n") + 1
            raise _invalid(origin, line) from None
    else:
        text = data
    try:
        return yaml.load(text, Loader=StrictLoader)  # noqa: S506 - StrictLoader is a SafeLoader
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None) or getattr(exc, "context_mark", None)
        line = mark.line + 1 if mark is not None else 1
        raise _invalid(origin, line) from None
