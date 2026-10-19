"""Torch probes for the XAI-06 attention checks (D-47): cascade randomisation and attention extraction.

Worker / experiments use only: ``torch`` is imported at module top, so the API process must not import
this module (the numerics live in the torch-free ``wsi_ai.evaluation.attention_checks``).

The library is split-agnostic and holds no lock (R-49). It takes models, bags and arrays; it never sees
slide lists, label tables or split names. Callers decide which bags are probed.
"""

from __future__ import annotations

import copy

import numpy as np
import torch
from torch import nn

from wsi_ai.evaluation.attention_checks import CASCADE_STAGES


def attention_for_bag(model: nn.Module, bag: torch.Tensor, chunk: int | None) -> np.ndarray:
    """Attention weights ``[N]`` of ``model`` on ``bag`` as float64 NumPy (eval mode, no gradients)."""
    was_training = model.training
    model.eval()
    try:
        with torch.inference_mode():
            output = model(bag, instance_chunk_size=chunk)
        return output.attention.detach().cpu().to(torch.float64).numpy()
    finally:
        model.train(was_training)


def _stage_modules(model: nn.Module, stage: str) -> list[nn.Module]:
    if stage == "classifier":
        return [model.classifier]
    if stage == "attention_w":
        return [model.attention_w]
    if stage == "attention_uv":
        modules = [model.attention_v]
        if getattr(model, "attention_u", None) is not None:
            modules.insert(0, model.attention_u)
        return modules
    if stage == "instance_encoder":
        return [model.instance_encoder]
    raise ValueError(f"Unknown cascade stage {stage!r}; expected one of {CASCADE_STAGES}.")


def randomize_cascade(model: nn.Module, stage: str, seed: int) -> nn.Module:
    """Deep copy of ``model`` with every stage up to and including ``stage`` re-initialised.

    Stages run cumulatively in ``CASCADE_STAGES`` order (classifier, attention_w, attention_u and
    attention_v, instance_encoder); each stage draws under ``torch.manual_seed(seed + stage index)``.
    ``reset_parameters`` is called on every submodule that has it. The caller's model is untouched and
    the global RNG state is restored afterwards.
    """
    if stage not in CASCADE_STAGES:
        raise ValueError(f"Unknown cascade stage {stage!r}; expected one of {CASCADE_STAGES}.")
    clone = copy.deepcopy(model)
    last = CASCADE_STAGES.index(stage)
    cuda_devices = sorted({p.device.index or 0 for p in clone.parameters() if p.device.type == "cuda"})
    with torch.random.fork_rng(devices=cuda_devices):
        for index, name in enumerate(CASCADE_STAGES[: last + 1]):
            torch.manual_seed(seed + index)
            for module in _stage_modules(clone, name):
                for sub in module.modules():
                    reset = getattr(sub, "reset_parameters", None)
                    if callable(reset):
                        reset()
    return clone
