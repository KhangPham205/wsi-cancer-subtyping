"""Model factory: the single place a checkpoint's architecture becomes a module.

``load_checkpoint`` builds every model through :func:`build_model`, so a new
architecture only needs to be registered here (``register_architecture``) and
listed in ``checkpoint.SUPPORTED_ARCHITECTURES`` -- no change to the loader.

Targets are stored as ``"module:Class"`` strings and imported lazily inside
:func:`build_model`. That keeps this module (and ``wsi_ai.models``) free of
PyTorch, which only arrives through the model module at build time, and it
makes the registry an allow-list: only registered targets are ever imported,
never a name taken from ``checkpoint.json``.
"""

from __future__ import annotations

import importlib
from collections.abc import Mapping
from typing import Any

from wsi_ai.models.checkpoint import CheckpointError

# architecture name -> (model class target, config class target), each "module:Class".
ARCHITECTURES: dict[str, tuple[str, str]] = {
    "abmil": ("wsi_ai.models.abmil:ABMIL", "wsi_ai.models.abmil:ABMILConfig"),
    "dual_path_abmil": ("wsi_ai.models.dual_path:DualPathABMIL", "wsi_ai.models.dual_path:DualPathABMILConfig"),
    "context_mil": ("wsi_ai.models.context_mil:ContextMIL", "wsi_ai.models.context_mil:ContextMILConfig"),
    "context_mil_stub": ("wsi_ai.models.context_mil_stub:ContextMILStub", "wsi_ai.models.context_mil_stub:ContextMILStubConfig"),
}


def register_architecture(name: str, model_target: str, config_target: str) -> None:
    """Register an architecture without importing its targets.

    Registering the same targets again is a no-op; registering different
    targets under an existing name raises ``ValueError``.
    """
    targets = (model_target, config_target)
    existing = ARCHITECTURES.get(name)
    if existing is not None:
        if existing == targets:
            return
        raise ValueError(f"Architecture '{name}' is already registered with different targets.")
    ARCHITECTURES[name] = targets


def supported_architectures() -> tuple[str, ...]:
    return tuple(ARCHITECTURES)


def _resolve(target: str) -> Any:
    module_name, _, attribute = target.partition(":")
    return getattr(importlib.import_module(module_name), attribute)


def build_model(architecture: str, model_config: Mapping[str, Any]):
    """Construct an (untrained) module for ``architecture`` from its config dict."""
    entry = ARCHITECTURES.get(architecture)
    if entry is None:
        raise CheckpointError(f"Unsupported architecture '{architecture}'.")
    model_target, config_target = entry
    config = _resolve(config_target).from_dict(dict(model_config))
    return _resolve(model_target)(config)
