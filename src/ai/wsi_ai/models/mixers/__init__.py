"""Allowlisted, lazy mixer registry for the single ``context_mil`` architecture.

Each mixer module registers its own class when imported. A checkpoint can only
name one of the known mixer modules; it cannot supply an import path.
"""

from __future__ import annotations

import importlib

ALLOWED_MIXERS = ("identity", "transmil", "transmil_orig", "mamba")
_REGISTRY: dict[str, type] = {}


def register_mixer(name: str, mixer_class: type) -> None:
    if name not in ALLOWED_MIXERS:
        raise ValueError(f"Unsupported context mixer '{name}'.")
    existing = _REGISTRY.get(name)
    if existing is not None and existing is not mixer_class:
        raise ValueError(f"Context mixer '{name}' is already registered.")
    _REGISTRY[name] = mixer_class


def mixer_class(name: str) -> type:
    if name not in ALLOWED_MIXERS:
        raise ValueError(f"Unsupported context mixer '{name}'.")
    if name not in _REGISTRY:
        importlib.import_module(f"wsi_ai.models.mixers.{name}")
    if name not in _REGISTRY:
        raise ValueError(f"Context mixer '{name}' did not register itself.")
    return _REGISTRY[name]


def registered_mixers() -> tuple[str, ...]:
    """Names of mixer modules available in this checkout, without importing torch."""
    from importlib.util import find_spec

    return tuple(name for name in ALLOWED_MIXERS if find_spec(f"wsi_ai.models.mixers.{name}") is not None)
