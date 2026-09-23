"""Leakage-free train / validation / test splitting.

All slides of one group (patient, or slide when the task documents one slide
per patient) always land in the same partition. Two strategies:

* ``stratified_group`` — deterministic, seeded assignment of whole groups,
  stratified by the group's label.
* ``predefined`` — use the dataset's ``split`` column (e.g. an official
  split); it is still checked for group leakage.

The validation partition is used for model selection and early stopping. The
test partition is only evaluated once, after the checkpoint is selected.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from wsi_ai.tasks.labels import LabeledDataset


class SplitError(ValueError):
    """A split cannot be created or is invalid."""


class PatientLeakageError(SplitError):
    """Slides of one patient/group appear in more than one partition."""


@dataclass(frozen=True)
class SplitConfig:
    strategy: str = "stratified_group"
    val_fraction: float = 0.15
    test_fraction: float = 0.15
    seed: int = 1337

    def __post_init__(self) -> None:
        if self.strategy not in ("stratified_group", "predefined"):
            raise SplitError(f"Unknown split strategy '{self.strategy}'.")
        if not (0 < self.val_fraction < 1) or not (0 <= self.test_fraction < 1):
            raise SplitError("val_fraction must be in (0, 1) and test_fraction in [0, 1).")
        if self.val_fraction + self.test_fraction >= 1:
            raise SplitError("val_fraction + test_fraction must be < 1.")


@dataclass
class DatasetSplit:
    train: list[str]
    val: list[str]
    test: list[str]
    strategy: str
    seed: int | None
    grouping: str
    warnings: list[str] = field(default_factory=list)

    def partition_of(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for name in ("train", "val", "test"):
            for sid in getattr(self, name):
                out[sid] = name
        return out

    def describe(self, dataset: LabeledDataset) -> dict[str, Any]:
        """Per-partition slide, group, and per-class counts."""
        info: dict[str, Any] = {
            "strategy": self.strategy,
            "seed": self.seed,
            "grouping": self.grouping,
            "dataset_sha256": dataset.sha256,
            "warnings": list(self.warnings),
            "partitions": {},
        }
        by_id = dataset.by_slide_id()
        for name in ("train", "val", "test"):
            ids = getattr(self, name)
            info["partitions"][name] = {
                "num_slides": len(ids),
                "num_groups": len({dataset.group_id(by_id[s]) for s in ids}),
                "class_counts": dataset.class_counts(ids),
                "slide_ids": sorted(ids),
            }
        return info


def make_split(dataset: LabeledDataset, config: SplitConfig) -> DatasetSplit:
    if config.strategy == "predefined":
        split = _predefined_split(dataset)
    else:
        split = _stratified_group_split(dataset, config)
    assert_no_group_leakage(split, dataset)
    if not split.train:
        raise SplitError("Training partition is empty.")
    if not split.val:
        raise SplitError("Validation partition is empty; it is required for model selection.")
    if not split.test and config.strategy == "predefined":
        split.warnings.append("Test partition is empty: no held-out evaluation is possible.")
    return split


def assert_no_group_leakage(split: DatasetSplit, dataset: LabeledDataset) -> None:
    by_id = dataset.by_slide_id()
    group_partitions: dict[str, set[str]] = defaultdict(set)
    seen: set[str] = set()
    for name in ("train", "val", "test"):
        for sid in getattr(split, name):
            if sid in seen:
                raise PatientLeakageError(f"Slide {sid} is assigned to more than one partition.")
            seen.add(sid)
            if sid not in by_id:
                raise SplitError(f"Slide {sid} is not in the labeled dataset.")
            group_partitions[dataset.group_id(by_id[sid])].add(name)
    leaking = sorted(g for g, parts in group_partitions.items() if len(parts) > 1)
    if leaking:
        raise PatientLeakageError(
            f"{len(leaking)} group(s) span multiple partitions, e.g. {leaking[:5]}."
        )


def _predefined_split(dataset: LabeledDataset) -> DatasetSplit:
    missing = [s.slide_id for s in dataset.samples if s.split is None]
    if missing:
        raise SplitError(f"Predefined split requested but {len(missing)} slide(s) have no split value.")
    parts: dict[str, list[str]] = {"train": [], "val": [], "test": []}
    for s in dataset.samples:
        parts[s.split].append(s.slide_id)  # type: ignore[index]
    return DatasetSplit(
        train=sorted(parts["train"]),
        val=sorted(parts["val"]),
        test=sorted(parts["test"]),
        strategy="predefined",
        seed=None,
        grouping=dataset.task.grouping.value,
    )


def _stratified_group_split(dataset: LabeledDataset, config: SplitConfig) -> DatasetSplit:
    groups: dict[str, list[str]] = defaultdict(list)
    group_labels: dict[str, Counter] = defaultdict(Counter)
    for s in dataset.samples:
        g = dataset.group_id(s)
        groups[g].append(s.slide_id)
        group_labels[g][s.label_index] += 1

    # Stratify on each group's majority label (ties -> smallest label index).
    by_class: dict[int, list[str]] = defaultdict(list)
    for g in sorted(groups):
        counts = group_labels[g]
        top = max(counts.values())
        label = min(idx for idx, c in counts.items() if c == top)
        by_class[label].append(g)

    rng = np.random.default_rng(config.seed)
    assign: dict[str, str] = {}
    warnings: list[str] = []
    names = dataset.task.class_names
    for label in sorted(by_class):
        members = by_class[label]
        order = [members[i] for i in rng.permutation(len(members))]
        n = len(order)
        n_test = int(round(n * config.test_fraction))
        n_val = int(round(n * config.val_fraction))
        if n >= 3:
            n_val = max(1, n_val)
            n_test = max(1, n_test) if config.test_fraction > 0 else 0
            if n - n_val - n_test < 1:
                n_test = max(0, n - n_val - 1)
        else:
            warnings.append(
                f"Class '{names[label]}' has only {n} group(s); it cannot be represented in every partition."
            )
            n_val = 1 if n == 2 else 0
            n_test = 0
        for i, g in enumerate(order):
            if i < n_test:
                assign[g] = "test"
            elif i < n_test + n_val:
                assign[g] = "val"
            else:
                assign[g] = "train"

    parts: dict[str, list[str]] = {"train": [], "val": [], "test": []}
    for g, part in assign.items():
        parts[part].extend(groups[g])
    return DatasetSplit(
        train=sorted(parts["train"]),
        val=sorted(parts["val"]),
        test=sorted(parts["test"]),
        strategy="stratified_group",
        seed=config.seed,
        grouping=dataset.task.grouping.value,
        warnings=warnings,
    )
