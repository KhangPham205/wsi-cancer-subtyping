"""Torch probes for the XAI-06 attention checks (D-47): cascade randomisation and attention extraction.

Worker / experiments use only: ``torch`` is imported at module top, so the API process must not import
this module (the numerics live in the torch-free ``wsi_ai.evaluation.attention_checks``).

The library is split-agnostic and holds no lock (R-49). It takes models, bags and arrays; it never sees
slide lists, label tables or split names. Callers decide which bags are probed.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass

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


@dataclass(frozen=True)
class DeletionRecord:
    """Probability drops of the target class after removing patches; tuples are aligned with ``qs``.

    A q whose ``k_q >= n_patches`` is not evaluated and is recorded as ``None`` (never 0), including its flip
    entries. ``flip_top[i]`` says whether the argmax class of the bag after removing the top-attended patches
    differs from the originally predicted class; ``flip_random_rate[i]`` is the share of the ``n_random`` random
    removals that flip it. Both default to ``None`` (not recorded) so records built before 16-04 stay valid.
    """

    qs: tuple[int, ...]
    base_prob: float
    drop_top: tuple[float | None, ...]
    drop_random: tuple[float | None, ...]
    n_patches: int
    flip_top: tuple[bool | None, ...] | None = None
    flip_random_rate: tuple[float | None, ...] | None = None


def _score(model: nn.Module, bag: torch.Tensor, target_index: int, chunk: int | None) -> tuple[float, int]:
    """One forward: raw softmax probability of ``target_index`` (never a calibrated temperature) and the argmax class."""
    with torch.inference_mode():
        logits = model(bag, instance_chunk_size=chunk).logits
        probability = float(torch.softmax(logits.to(torch.float64), dim=0)[target_index])
        return probability, int(torch.argmax(logits))


def _target_prob(model: nn.Module, bag: torch.Tensor, target_index: int, chunk: int | None) -> float:
    """Raw softmax probability of ``target_index`` (never a calibrated temperature)."""
    return _score(model, bag, target_index, chunk)[0]


def deletion_probe(
    model: nn.Module,
    bag: torch.Tensor,
    attention: np.ndarray,
    target_index: int,
    qs: tuple[int, ...] = (1, 5, 10, 20),
    n_random: int = 20,
    seed: int = 1337,
    *,
    chunk: int | None = None,
) -> DeletionRecord:
    """Drop in the target class probability after removing the top-attended vs random patches.

    For each ``q`` (percent), ``k_q = max(1, ceil(N * q / 100))`` rows are removed: the ``k_q`` highest
    attention rows (ties go to the lower index) for ``drop_top``, and the mean over ``n_random`` seeded
    random subsets of the same size for ``drop_random``. Each drop is ``base_prob - prob_after_removal``
    in the raw softmax probability of ``target_index``. ``chunk`` is forwarded to the model for large bags.

    The same forward passes give the flip fields: the argmax class after each removal against the argmax class of
    the full bag (``flip_top`` per q, ``flip_random_rate`` = share of the random removals that flip it).
    """
    attention = np.asarray(attention, dtype=np.float64)
    n = int(bag.shape[0])
    if attention.shape != (n,):
        raise ValueError(f"attention must have shape ({n},), got {attention.shape}.")
    num_classes = int(model.config.num_classes) if hasattr(model, "config") else None
    if target_index < 0 or (num_classes is not None and target_index >= num_classes):
        raise ValueError(f"target_index {target_index} is out of range for {num_classes} classes.")
    if n_random < 1:
        raise ValueError("n_random must be >= 1.")
    if any(q < 1 or q > 100 for q in qs):
        raise ValueError(f"qs must be percentages in 1..100, got {qs}.")

    was_training = model.training
    model.eval()
    try:
        base, base_class = _score(model, bag, target_index, chunk)
        order = np.lexsort((np.arange(n), -attention))  # attention descending, ties by lower index
        drop_top: list[float | None] = []
        drop_random: list[float | None] = []
        flip_top: list[bool | None] = []
        flip_random_rate: list[float | None] = []
        for q in qs:
            k = max(1, math.ceil(n * q / 100))
            if k >= n:
                drop_top.append(None)
                drop_random.append(None)
                flip_top.append(None)
                flip_random_rate.append(None)
                continue
            keep = torch.ones(n, dtype=torch.bool, device=bag.device)
            keep[torch.as_tensor(order[:k], device=bag.device)] = False
            prob_top, class_top = _score(model, bag[keep], target_index, chunk)
            drop_top.append(base - prob_top)
            flip_top.append(class_top != base_class)
            rng = np.random.default_rng((seed, int(q)))
            drops = []
            flips = 0
            for _ in range(n_random):
                keep = torch.ones(n, dtype=torch.bool, device=bag.device)
                keep[torch.as_tensor(rng.choice(n, size=k, replace=False), device=bag.device)] = False
                prob_random, class_random = _score(model, bag[keep], target_index, chunk)
                drops.append(base - prob_random)
                flips += int(class_random != base_class)
            drop_random.append(float(np.mean(drops)))
            flip_random_rate.append(flips / n_random)
    finally:
        model.train(was_training)
    return DeletionRecord(
        qs=tuple(int(q) for q in qs), base_prob=base,
        drop_top=tuple(drop_top), drop_random=tuple(drop_random), n_patches=n,
        flip_top=tuple(flip_top), flip_random_rate=tuple(flip_random_rate),
    )
