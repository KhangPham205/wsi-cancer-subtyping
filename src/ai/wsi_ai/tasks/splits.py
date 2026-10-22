"""Leakage-free train / validation / test splitting.

All slides of one group (patient, or slide when the task documents one slide
per patient) always land in the same partition. Two strategies:

* ``stratified_group`` — deterministic, seeded assignment of whole groups,
  stratified by the group's label.
* ``predefined`` — use the dataset's ``split`` column (e.g. an official
  split); it is still checked for group leakage.

The validation partition is used for model selection and early stopping. The
test partition is only evaluated once, after the checkpoint is selected.

Repeated cross-validation
-------------------------
``make_cv_split`` builds, in one call, the held-out test set, ``n_repeats`` x
``n_folds`` outer folds, one patient-grouped inner (early-stopping) split per
outer fold, and one refit split over all development slides. The result is
serialised only by ``cv_split_canonical_bytes`` / ``write_cv_split`` and read
only by ``load_cv_split`` (schema ``cv-split/1.0``). Patient identity leaves
this module only as a ``pat_`` key, never as a raw patient id.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import math
import os
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any

import numpy as np

from wsi_ai.tasks.labels import LabeledDataset, patient_key
from wsi_ai.tasks.task_config import GroupingStrategy


class SplitError(ValueError):
    """A split cannot be created or is invalid."""


class PatientLeakageError(SplitError):
    """Slides of one patient/group appear in more than one partition."""


class CVSplitError(SplitError):
    """A cross-validation split cannot be created, written, or loaded."""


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
    """Slides and patients (and sites, for a site-grouped task) must stay in one partition.

    The patient-level check always runs, so a task that groups by site or slide cannot split a
    patient either. Messages list patient keys, never raw patient ids.
    """
    partitions = {name: getattr(split, name) for name in ("train", "val", "test")}
    assert_partitions_disjoint(
        partitions, dataset, check_sites=dataset.task.grouping == GroupingStrategy.SITE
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


# ---------------------------------------------------------------------------
# Repeated cross-validation (CV-01, CV-03)
# ---------------------------------------------------------------------------

CV_SPLIT_SCHEMA = "cv-split/1.0"
_GROUPINGS = ("patient", "site")
_TEST_STRATEGIES = ("predefined", "stratified_group", "none")
_MISSING_CLASS_MODES = ("fail", "warn")
_LEGACY_CV_KEYS = {
    "strategy": "grouping / test_strategy",
    "fold_column": "fold_columns",
    "inner_fraction": "inner_val_fraction",
}


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


@dataclass(frozen=True)
class CVConfig:
    """Repeated, grouped cross-validation configuration (D-10).

    Repeat seed = ``seed + r``; unit seed = ``seed + 100 * r + k``; refit seed = ``seed``.
    There is deliberately no ``strategy``, ``fold_column`` or ``inner_fraction`` field.
    """

    n_folds: int = 5
    n_repeats: int = 3
    grouping: str = "patient"
    test_strategy: str = "predefined"
    test_fraction: float = 0.2
    fold_columns: tuple[str | None, ...] | None = None
    inner_val_fraction: float = 0.15
    seed: int = 1337
    on_missing_class: str = "fail"
    fold_class_balance_tolerance: int | None = None
    fold_size_tolerance: float | None = None

    def __post_init__(self) -> None:
        if not _is_int(self.n_folds) or self.n_folds < 2:
            raise CVSplitError(f"n_folds must be an integer >= 2, got {self.n_folds!r}.")
        if not _is_int(self.n_repeats) or self.n_repeats < 1:
            raise CVSplitError(f"n_repeats must be an integer >= 1, got {self.n_repeats!r}.")
        if not _is_int(self.seed):
            raise CVSplitError(f"seed must be an integer, got {self.seed!r}.")
        if self.grouping not in _GROUPINGS:
            raise CVSplitError(f"grouping must be one of {_GROUPINGS}, got {self.grouping!r}.")
        if self.test_strategy not in _TEST_STRATEGIES:
            raise CVSplitError(f"test_strategy must be one of {_TEST_STRATEGIES}, got {self.test_strategy!r}.")
        if self.on_missing_class not in _MISSING_CLASS_MODES:
            raise CVSplitError(
                f"on_missing_class must be one of {_MISSING_CLASS_MODES}, got {self.on_missing_class!r}."
            )
        if not _is_number(self.inner_val_fraction) or not (0 < self.inner_val_fraction <= 0.5):
            raise CVSplitError(f"inner_val_fraction must be in (0, 0.5], got {self.inner_val_fraction!r}.")
        if not _is_number(self.test_fraction) or not (0 < self.test_fraction < 0.5):
            raise CVSplitError(f"test_fraction must be in (0, 0.5), got {self.test_fraction!r}.")
        for name in ("fold_class_balance_tolerance", "fold_size_tolerance"):
            value = getattr(self, name)
            if value is not None and (not _is_number(value) or value < 0):
                raise CVSplitError(f"{name} must be a non-negative number or None, got {value!r}.")
        if self.fold_columns is not None:
            if isinstance(self.fold_columns, (str, bytes)) or not isinstance(self.fold_columns, (list, tuple)):
                raise CVSplitError("fold_columns must be a list/tuple of column names (or null) or None.")
            columns = tuple(self.fold_columns)
            for column in columns:
                if column is not None and (not isinstance(column, str) or not column.strip()):
                    raise CVSplitError(f"fold_columns entries must be non-empty strings or None, got {column!r}.")
            if len(columns) != self.n_repeats:
                raise CVSplitError(
                    f"fold_columns has {len(columns)} entries but n_repeats is {self.n_repeats}."
                )
            object.__setattr__(self, "fold_columns", columns)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for f in dataclasses.fields(self):
            value = getattr(self, f.name)
            out[f.name] = list(value) if f.name == "fold_columns" and value is not None else value
        return out

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> CVConfig:
        if not isinstance(data, Mapping):
            raise CVSplitError("CVConfig.from_dict expects a mapping.")
        for legacy, canonical in _LEGACY_CV_KEYS.items():
            if legacy in data:
                raise CVSplitError(
                    f"CVConfig has no '{legacy}' field; use '{canonical}' (fields: "
                    f"{[f.name for f in dataclasses.fields(cls)]})."
                )
        known = {f.name for f in dataclasses.fields(cls)}
        unknown = sorted(str(k) for k in data if k not in known)
        if unknown:
            raise CVSplitError(f"Unknown CVConfig key(s): {unknown}.")
        return cls(**dict(data))

    @classmethod
    def from_protocol_cv(cls, cv_block: Mapping[str, Any], *, sensitivity: bool = False) -> CVConfig:
        """Map the ``cv`` block of the evaluation protocol (D-37) onto a ``CVConfig`` (D-36, SF-3).

        Only the allow-listed keys are read; ``inner_split.fraction`` becomes ``inner_val_fraction``.
        The documentation-only keys must carry their fixed values (a changed value raises) and are
        otherwise ignored, as is ``sensitivity.variants``. With ``sensitivity=True`` the block's
        ``sensitivity`` overlay (grouping, test_strategy, fold_columns) is applied on top.
        """
        if not isinstance(cv_block, Mapping):
            raise CVSplitError("The protocol cv block must be a mapping.")
        unknown = sorted(
            str(k) for k in cv_block if k not in _PROTOCOL_CV_KEYS and k not in _PROTOCOL_DOC_KEYS
        )
        if unknown:
            raise CVSplitError(f"Unknown protocol cv key(s): {unknown}.")
        defaults = {f.name: f.default for f in dataclasses.fields(cls)}
        values: dict[str, Any] = {k: cv_block[k] for k in _PROTOCOL_CV_KEYS if k in cv_block}

        def block(name: str) -> Mapping[str, Any] | None:
            sub = cv_block.get(name)
            if sub is not None and not isinstance(sub, Mapping):
                raise CVSplitError(f"cv.{name} must be a mapping.")
            return sub

        def fixed(where: str, found: Mapping[str, Any], key: str, want: Any) -> None:
            if key in found and found[key] != want:
                raise CVSplitError(f"cv.{where}.{key} must be {want!r}, got {found[key]!r}.")

        inner = block("inner_split")
        if inner is not None:
            fixed("inner_split", inner, "grouping", "patient")
            fixed("inner_split", inner, "stratified", True)
            fixed("inner_split", inner, "seed_rule", _SEED_RULE)
            if "fraction" not in inner:
                raise CVSplitError("cv.inner_split.fraction is required.")
            values["inner_val_fraction"] = inner["fraction"]
        if "unit_seed_rule" in cv_block and cv_block["unit_seed_rule"] != _SEED_RULE:
            raise CVSplitError(f"cv.unit_seed_rule must be {_SEED_RULE!r}, got {cv_block['unit_seed_rule']!r}.")
        refit = block("refit")
        if refit is not None:
            fixed("refit", refit, "seed", values.get("seed", defaults["seed"]))
            fixed(
                "refit",
                refit,
                "inner_val_fraction",
                values.get("inner_val_fraction", defaults["inner_val_fraction"]),
            )
        overlay = block("sensitivity")
        if overlay is not None:
            bad = sorted(str(k) for k in overlay if k not in _SENSITIVITY_KEYS and k != "variants")
            if bad:
                raise CVSplitError(f"Unknown cv.sensitivity key(s): {bad}.")
        if sensitivity:
            if overlay is None:
                raise CVSplitError("cv.sensitivity is required when sensitivity=True.")
            for key in _SENSITIVITY_KEYS:
                if key in overlay:
                    values[key] = overlay[key]
        return cls.from_dict(values)


_PROTOCOL_CV_KEYS = (
    "grouping",
    "n_folds",
    "n_repeats",
    "test_strategy",
    "fold_columns",
    "seed",
    "fold_class_balance_tolerance",
    "fold_size_tolerance",
)
_PROTOCOL_DOC_KEYS = ("inner_split", "unit_seed_rule", "refit", "sensitivity")
_SENSITIVITY_KEYS = ("grouping", "test_strategy", "fold_columns")
_SEED_RULE = "seed+100*r+k"

# The two protocol configurations (R-41). Phases 7, 9 and 16 derive every split from ONE call,
# ``make_cv_split(full_dataset, SITE_CV_5X3)`` (never one call per repeat); the patient-grouped
# sensitivity split is the explicit second config. fold_columns=None there is deliberate: the
# label table's ``fold`` column is site-preserved, so reading it would make repeat 0 site-grouped.
SITE_CV_5X3 = CVConfig(
    grouping="site",
    n_folds=5,
    n_repeats=3,
    fold_columns=("fold", None, None),
    inner_val_fraction=0.15,
    seed=1337,
    fold_class_balance_tolerance=2,
    fold_size_tolerance=0.25,
)
PATIENT_SENSITIVITY_CV_5X3 = dataclasses.replace(
    SITE_CV_5X3, grouping="patient", test_strategy="predefined", fold_columns=None
)


@dataclass(frozen=True)
class OuterFold:
    fold: int
    train: tuple[str, ...]
    val: tuple[str, ...]


@dataclass(frozen=True)
class CVFold:
    repeat: int
    fold: int
    unit_seed: int
    fold_source: str  # "column:<name>" | "assigned"
    train: tuple[str, ...]
    inner_val: tuple[str, ...]
    val: tuple[str, ...]


@dataclass(frozen=True)
class RefitSplit:
    seed: int
    train: tuple[str, ...]
    inner_val: tuple[str, ...]


def test_set_sha256(slide_ids: Iterable[str]) -> str:
    """Identity of a held-out set: sha256 of the sorted slide ids joined by newlines."""
    return hashlib.sha256("\n".join(sorted(slide_ids)).encode("utf-8")).hexdigest()


test_set_sha256.__test__ = False  # type: ignore[attr-defined]


@dataclass
class CrossValidationSplit:
    task_id: str
    dataset_sha256: str
    config: CVConfig
    test: tuple[str, ...]
    folds: tuple[CVFold, ...]  # ordered (repeat, fold)
    refit: RefitSplit
    warnings: list[str]
    extra: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))

    def repeat(self, r: int) -> list[CVFold]:
        return [f for f in self.folds if f.repeat == r]

    def fold(self, r: int, k: int) -> CVFold:
        for f in self.folds:
            if f.repeat == r and f.fold == k:
                return f
        raise CVSplitError(f"No fold for repeat {r}, fold {k}.")

    @property
    def test_set_sha256(self) -> str:
        return test_set_sha256(self.test)

    def to_dict(self, dataset: LabeledDataset, *, extra: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """The exact ``cv-split/1.0`` layout (D-16). Patient identity is ``pat_`` keys only."""
        stats = _SplitStats(dataset)
        cfg = self.config
        test_ids = list(self.test)
        repeats: list[dict[str, Any]] = []
        for r in range(cfg.n_repeats):
            rep = self.repeat(r)
            folds_out = []
            for f in rep:
                folds_out.append(
                    {
                        "fold": f.fold,
                        "unit_seed": f.unit_seed,
                        "train_slide_ids": list(f.train),
                        "inner_val_slide_ids": list(f.inner_val),
                        "val_slide_ids": list(f.val),
                        "val_site_ids": stats.sites(f.val),
                        "class_counts": {
                            "train": stats.class_counts(f.train),
                            "inner_val": stats.class_counts(f.inner_val),
                            "val": stats.class_counts(f.val),
                        },
                        "n_patients": {
                            "train": stats.n_patients(f.train),
                            "inner_val": stats.n_patients(f.inner_val),
                            "val": stats.n_patients(f.val),
                        },
                    }
                )
            repeats.append(
                {
                    "repeat": r,
                    "seed": cfg.seed + r,
                    "fold_source": rep[0].fold_source if rep else None,
                    "folds": folds_out,
                }
            )
        payload_extra = _plain(self.extra if extra is None else extra)
        return {
            "schema": CV_SPLIT_SCHEMA,
            "task_id": self.task_id,
            "dataset_sha256": self.dataset_sha256,
            "config": cfg.to_dict(),
            "grouping": cfg.grouping,
            "n_folds": cfg.n_folds,
            "n_repeats": cfg.n_repeats,
            "test": {
                "strategy": cfg.test_strategy,
                "slide_ids": test_ids,
                "patient_keys": stats.patient_keys(test_ids),
                "n_slides": len(test_ids),
                "n_patients": stats.n_patients(test_ids),
                "site_ids": stats.sites(test_ids),
                "class_counts": stats.class_counts(test_ids),
                "slide_ids_sha256": self.test_set_sha256,
            },
            "repeats": repeats,
            "refit": {
                "seed": self.refit.seed,
                "train_slide_ids": list(self.refit.train),
                "inner_val_slide_ids": list(self.refit.inner_val),
                "class_counts": {
                    "train": stats.class_counts(self.refit.train),
                    "inner_val": stats.class_counts(self.refit.inner_val),
                },
            },
            "warnings": list(self.warnings),
            "extra": payload_extra,
        }

    def describe(self, dataset: LabeledDataset) -> dict[str, Any]:
        """Counts only: no slide ids, no patient identifiers."""
        stats = _SplitStats(dataset)
        folds = []
        for f in self.folds:
            folds.append(
                {
                    "repeat": f.repeat,
                    "fold": f.fold,
                    "fold_source": f.fold_source,
                    "n_slides": {"train": len(f.train), "inner_val": len(f.inner_val), "val": len(f.val)},
                    "n_patients": {
                        "train": stats.n_patients(f.train),
                        "inner_val": stats.n_patients(f.inner_val),
                        "val": stats.n_patients(f.val),
                    },
                    "class_counts": {
                        "train": stats.class_counts(f.train),
                        "inner_val": stats.class_counts(f.inner_val),
                        "val": stats.class_counts(f.val),
                    },
                }
            )
        return {
            "task_id": self.task_id,
            "dataset_sha256": self.dataset_sha256,
            "grouping": self.config.grouping,
            "n_folds": self.config.n_folds,
            "n_repeats": self.config.n_repeats,
            "test": {
                "n_slides": len(self.test),
                "n_patients": stats.n_patients(self.test),
                "class_counts": stats.class_counts(self.test),
            },
            "folds": folds,
            "refit": {
                "seed": self.refit.seed,
                "n_slides": {"train": len(self.refit.train), "inner_val": len(self.refit.inner_val)},
                "class_counts": {
                    "train": stats.class_counts(self.refit.train),
                    "inner_val": stats.class_counts(self.refit.inner_val),
                },
            },
            "warnings": list(self.warnings),
        }


class _SplitStats:
    """Per-call lookup helpers shared by ``to_dict`` and ``describe``."""

    def __init__(self, dataset: LabeledDataset) -> None:
        self.dataset = dataset
        self.by_id = dataset.by_slide_id()
        self.class_names = list(dataset.task.class_names)

    def _sample(self, sid: str):
        try:
            return self.by_id[sid]
        except KeyError:
            raise CVSplitError(f"Slide {sid} is not in the labeled dataset.") from None

    def class_counts(self, ids: Iterable[str]) -> dict[str, int]:
        counts = Counter(self._sample(s).class_label for s in ids)
        return {name: counts.get(name, 0) for name in self.class_names}

    def n_patients(self, ids: Iterable[str]) -> int:
        return len({self.dataset.patient_group_id(self._sample(s)) for s in ids})

    def patient_keys(self, ids: Iterable[str]) -> list[str]:
        task_id = self.dataset.task.task_id
        return sorted({patient_key(task_id, self.dataset.patient_group_id(self._sample(s))) for s in ids})

    def sites(self, ids: Iterable[str]) -> list[str]:
        return sorted({self._sample(s).site_id for s in ids if self._sample(s).site_id is not None})


# -- grouping helpers -------------------------------------------------------


def _majority_label(counts: Counter) -> int:
    top = max(counts.values())
    return min(idx for idx, c in counts.items() if c == top)


def _patient_groups(
    dataset: LabeledDataset, by_id: Mapping[str, Any], slide_ids: Iterable[str]
) -> tuple[dict[str, list[str]], dict[str, int]]:
    """Patient -> slide ids, and patient -> majority label index (ties: smallest index)."""
    slides: dict[str, list[str]] = defaultdict(list)
    labels: dict[str, Counter] = defaultdict(Counter)
    for sid in slide_ids:
        sample = by_id[sid]
        pid = dataset.patient_group_id(sample)
        slides[pid].append(sid)
        labels[pid][sample.label_index] += 1
    return slides, {pid: _majority_label(c) for pid, c in labels.items()}


def _stratified_holdout(
    dataset: LabeledDataset,
    by_id: Mapping[str, Any],
    slide_ids: Iterable[str],
    fraction: float,
    seed: int,
) -> tuple[tuple[str, ...], tuple[str, ...], list[str]]:
    """Patient-grouped, class-stratified holdout. Returns (train, holdout, warnings).

    A class with >= 3 patients gets ``max(1, floor(fraction * n + 0.5))`` held-out patients
    (always leaving one in train); a class with fewer gets none and a warning.
    """
    slides, majority = _patient_groups(dataset, by_id, slide_ids)
    by_class: dict[int, list[str]] = defaultdict(list)
    for pid in sorted(slides):
        by_class[majority[pid]].append(pid)
    rng = np.random.default_rng(seed)
    names = dataset.task.class_names
    held: set[str] = set()
    warnings: list[str] = []
    for label in sorted(by_class):
        members = by_class[label]
        n = len(members)
        order = [members[i] for i in rng.permutation(n)]
        if n >= 3:
            n_in = min(max(1, math.floor(fraction * n + 0.5)), n - 1)
        else:
            n_in = 0
            warnings.append(
                f"class '{names[label]}' has only {n} patient(s); no inner validation patient is held out for it"
            )
        held.update(order[:n_in])
    if not held:
        warnings.append("no inner validation patient could be selected")
    holdout = sorted(sid for pid in held for sid in slides[pid])
    holdout_set = set(holdout)
    train = sorted(sid for pid in slides for sid in slides[pid] if sid not in holdout_set)
    return tuple(train), tuple(holdout), warnings


def _assign_patient_folds(
    dataset: LabeledDataset,
    by_id: Mapping[str, Any],
    dev_ids: Sequence[str],
    n_folds: int,
    seed: int,
) -> dict[str, int]:
    """Slide -> fold: patients dealt round-robin per majority class from a seeded permutation.

    The pointer carries across classes, so fold totals balance as well as the classes do.
    """
    slides, majority = _patient_groups(dataset, by_id, dev_ids)
    by_class: dict[int, list[str]] = defaultdict(list)
    for pid in sorted(slides):
        by_class[majority[pid]].append(pid)
    rng = np.random.default_rng(seed)
    slide_fold: dict[str, int] = {}
    pointer = 0
    for label in sorted(by_class):
        members = by_class[label]
        for i in rng.permutation(len(members)):
            fold = pointer % n_folds
            pointer += 1
            for sid in slides[members[i]]:
                slide_fold[sid] = fold
    return slide_fold


def _outer_folds_from_assignment(
    dev_ids: Sequence[str], slide_fold: Mapping[str, int], n_folds: int, what: str
) -> list[OuterFold]:
    val: dict[int, list[str]] = {k: [] for k in range(n_folds)}
    for sid in dev_ids:
        val[slide_fold[sid]].append(sid)
    empty = [k for k in range(n_folds) if not val[k]]
    if empty:
        raise CVSplitError(
            f"Fold(s) {empty} would be empty: {what} cannot fill {n_folds} folds (reduce n_folds)."
        )
    folds = []
    for k in range(n_folds):
        v = tuple(sorted(val[k]))
        v_set = set(v)
        folds.append(OuterFold(fold=k, train=tuple(sorted(s for s in dev_ids if s not in v_set)), val=v))
    return folds


def _select_test(
    dataset: LabeledDataset, by_id: Mapping[str, Any], config: CVConfig, warnings: list[str]
) -> list[str]:
    if config.test_strategy == "predefined":
        ids = sorted(s.slide_id for s in dataset.samples if s.split == "test")
        if not ids:
            raise CVSplitError("test_strategy='predefined' needs rows with split == 'test'; none were found.")
        return ids
    marked = sum(1 for s in dataset.samples if s.split == "test")
    if marked:
        warnings.append(
            f"{marked} slide(s) have split == 'test' but test_strategy='{config.test_strategy}' "
            "treats them as development data."
        )
    if config.test_strategy == "none":
        warnings.append("test_strategy='none': the held-out test set is empty.")
        return []
    return _carve_out_test(dataset, config, warnings)


def _group_of(dataset: LabeledDataset, sample: Any, grouping: str) -> str:
    """The CV grouping unit of a sample: its site, or its patient."""
    if grouping == "site":
        return sample.site_id
    return dataset.patient_group_id(sample)


def _carve_out_test(dataset: LabeledDataset, config: CVConfig, warnings: list[str]) -> list[str]:
    """Seeded carve-out of whole groups per class, with ``_stratified_group_split`` semantics."""
    groups: dict[str, list[str]] = defaultdict(list)
    labels: dict[str, Counter] = defaultdict(Counter)
    for s in dataset.samples:
        g = _group_of(dataset, s, config.grouping)
        groups[g].append(s.slide_id)
        labels[g][s.label_index] += 1
    by_class: dict[int, list[str]] = defaultdict(list)
    for g in sorted(groups):
        by_class[_majority_label(labels[g])].append(g)
    rng = np.random.default_rng(config.seed)
    names = dataset.task.class_names
    chosen: list[str] = []
    for label in sorted(by_class):
        members = by_class[label]
        n = len(members)
        order = [members[i] for i in rng.permutation(n)]
        if n >= 3:
            n_test = min(max(1, round(n * config.test_fraction)), n - 1)
        else:
            n_test = 0
            warnings.append(
                f"class '{names[label]}' has only {n} group(s); no test group is carved out for it."
            )
        chosen.extend(order[:n_test])
    ids = sorted(sid for g in chosen for sid in groups[g])
    if not ids:
        warnings.append("test_strategy='stratified_group' selected no test slide.")
    return ids


def _assign_site_folds(
    dataset: LabeledDataset,
    by_id: Mapping[str, Any],
    dev_ids: Sequence[str],
    n_folds: int,
    seed: int,
) -> dict[str, int]:
    """Slide -> fold for whole sites (SF-1: total-squared-deviation greedy).

    Sites are placed in order of (-size, seeded rank); each goes to the fold that minimises the
    squared deviation of every fold's class counts from N_c / K after the tentative placement
    (compared as ``round(total, 9)``). Ties go to the smaller fold, then the lower index, so a fold
    is never left empty while another is overfilled.
    """
    n_classes = len(dataset.task.class_names)
    site_slides: dict[str, list[str]] = defaultdict(list)
    site_counts: dict[str, np.ndarray] = {}
    for sid in dev_ids:
        sample = by_id[sid]
        site_slides[sample.site_id].append(sid)
        site_counts.setdefault(sample.site_id, np.zeros(n_classes))[sample.label_index] += 1
    sites = sorted(site_slides)
    perm = np.random.default_rng(seed).permutation(len(sites))
    rank = {site: int(perm[i]) for i, site in enumerate(sites)}
    order = sorted(sites, key=lambda site: (-int(site_counts[site].sum()), rank[site]))
    target = sum(site_counts.values()) / n_folds
    loads = [np.zeros(n_classes) for _ in range(n_folds)]
    sizes = [0] * n_folds
    slide_fold: dict[str, int] = {}
    for site in order:
        counts = site_counts[site]
        base = [float(np.sum((load - target) ** 2)) for load in loads]
        scores = []
        for f in range(n_folds):
            placed = float(np.sum((loads[f] + counts - target) ** 2))
            scores.append((round(sum(base) - base[f] + placed, 9), sizes[f], f))
        chosen = min(scores)[2]
        loads[chosen] += counts
        sizes[chosen] += int(counts.sum())
        for sid in site_slides[site]:
            slide_fold[sid] = chosen
    return slide_fold


_FOLD_TEXT = re.compile(r"-?[0-9]+")


def _read_fold_column(
    dataset: LabeledDataset,
    by_id: Mapping[str, Any],
    dev_ids: Sequence[str],
    fold_column: str,
    n_folds: int | None,
    *,
    require_site: bool,
) -> list[OuterFold]:
    """Folds read from the first-class ``fold`` column or from ``extra[fold_column]`` (D-13)."""
    samples = [by_id[sid] for sid in dev_ids]
    if fold_column != "fold" and not any(fold_column in s.extra for s in samples):
        raise CVSplitError(f"Fold column '{fold_column}' is not present in the labeled dataset.")
    values: dict[str, int] = {}
    for s in samples:
        if require_site and s.site_id is None:
            raise CVSplitError(f"Slide {s.slide_id} has no site_id; site-preserved folds need one per row.")
        if fold_column == "fold":
            raw = s.fold
        else:
            text = (s.extra.get(fold_column) or "").strip()
            if text and not _FOLD_TEXT.fullmatch(text):
                raise CVSplitError(f"Slide {s.slide_id}: fold column '{fold_column}' must hold integers.")
            raw = int(text) if text else None
        if raw is None:
            raise CVSplitError(f"Slide {s.slide_id} has no value in fold column '{fold_column}'.")
        values[s.slide_id] = raw
    k_total = n_folds if n_folds is not None else max(values.values()) + 1
    if k_total < 2:
        raise CVSplitError(f"Fold column '{fold_column}' defines {k_total} fold(s); at least 2 are needed.")
    out_of_range = sorted(sid for sid, v in values.items() if not 0 <= v < k_total)
    if out_of_range:
        raise CVSplitError(
            f"Fold column '{fold_column}' must hold integers in 0..{k_total - 1}; "
            f"{len(out_of_range)} slide(s) are outside it, e.g. {out_of_range[:3]}."
        )
    present = set(values.values())
    empty = [k for k in range(k_total) if k not in present]
    if empty:
        raise CVSplitError(f"Fold(s) {empty} of column '{fold_column}' are empty.")

    task_id = dataset.task.task_id
    patient_folds: dict[str, set[int]] = defaultdict(set)
    site_folds: dict[str, set[int]] = defaultdict(set)
    for s in samples:
        if s.patient_id:
            patient_folds[s.patient_id].add(values[s.slide_id])
        if s.site_id is not None:
            site_folds[s.site_id].add(values[s.slide_id])
    split_patients = sorted(patient_key(task_id, p) for p, ks in patient_folds.items() if len(ks) > 1)
    if split_patients:
        raise CVSplitError(
            f"{len(split_patients)} patient(s) span more than one fold in column '{fold_column}', "
            f"e.g. {split_patients[:5]}."
        )
    split_sites = sorted(site for site, ks in site_folds.items() if len(ks) > 1)
    if split_sites:
        raise CVSplitError(
            f"{len(split_sites)} site(s) span more than one fold in column '{fold_column}', "
            f"e.g. {split_sites[:5]}."
        )
    return _outer_folds_from_assignment(dev_ids, values, k_total, f"column '{fold_column}'")


def site_preserved_kfold(
    dataset: LabeledDataset, *, fold_column: str = "fold", n_folds: int | None = None
) -> list[OuterFold]:
    """Outer folds read from the label table, with whole sites (and patients) per fold (CV-03, D-13).

    Every non-test row needs a ``site_id`` and an integer fold in ``0..K-1`` (K = ``n_folds`` or
    max + 1); no fold may be empty, and no site or patient may span two folds.
    """
    by_id = dataset.by_slide_id()
    dev_ids = sorted(s.slide_id for s in dataset.samples if s.split != "test")
    if not dev_ids:
        raise CVSplitError("The development set is empty.")
    return _read_fold_column(dataset, by_id, dev_ids, fold_column, n_folds, require_site=True)


def _repeat_outer_folds(
    dataset: LabeledDataset,
    by_id: Mapping[str, Any],
    config: CVConfig,
    r: int,
    dev_ids: Sequence[str],
) -> tuple[list[OuterFold], str]:
    column = config.fold_columns[r] if config.fold_columns is not None else None
    if column is not None:
        folds = _read_fold_column(
            dataset, by_id, dev_ids, column, config.n_folds, require_site=config.grouping == "site"
        )
        return folds, f"column:{column}"
    if config.grouping == "site":
        slide_fold = _assign_site_folds(dataset, by_id, dev_ids, config.n_folds, config.seed + r)
        what = "the development sites"
    else:
        slide_fold = _assign_patient_folds(dataset, by_id, dev_ids, config.n_folds, config.seed + r)
        what = "the development patients"
    return _outer_folds_from_assignment(dev_ids, slide_fold, config.n_folds, what), "assigned"


def _check_quality(
    dataset: LabeledDataset,
    config: CVConfig,
    folds: Sequence[CVFold],
    dev_ids: Sequence[str],
    warnings: list[str],
) -> None:
    """D-15: class coverage of every val fold and train set, then the SF-2 tolerances."""
    stats = _SplitStats(dataset)
    dev_counts = stats.class_counts(dev_ids)
    dev_classes = [c for c in stats.class_names if dev_counts[c] > 0]
    problems: list[str] = []
    val_counts: dict[tuple[int, int], dict[str, int]] = {}
    for f in folds:
        val_c = stats.class_counts(f.val)
        train_c = stats.class_counts((*f.train, *f.inner_val))
        val_counts[(f.repeat, f.fold)] = val_c
        parts = []
        missing_val = [c for c in dev_classes if val_c[c] == 0]
        missing_train = [c for c in dev_classes if train_c[c] == 0]
        if missing_val:
            parts.append(f"val is missing {missing_val}")
        if missing_train:
            parts.append(f"train is missing {missing_train}")
        if parts:
            problems.append(
                f"repeat {f.repeat} fold {f.fold}: {', '.join(parts)} "
                f"(val class counts {val_c}; train class counts {train_c})"
            )
    if problems:
        if config.on_missing_class == "fail":
            raise CVSplitError(
                "A development class is missing from a val fold or train set "
                f"(on_missing_class='fail'): {'; '.join(problems)}"
            )
        warnings.extend(f"class coverage: {p}" for p in problems)

    violations: list[str] = []
    balance_tol = config.fold_class_balance_tolerance
    if balance_tol is not None:
        for (r, k), val_c in sorted(val_counts.items()):
            spread = max(val_c[c] for c in dev_classes) - min(val_c[c] for c in dev_classes)
            if spread > balance_tol + 1e-12:
                violations.append(
                    f"repeat {r} fold {k}: val class spread {spread} exceeds "
                    f"fold_class_balance_tolerance {balance_tol} (val class counts {val_c})"
                )
    size_tol = config.fold_size_tolerance
    if size_tol is not None:
        for r in range(config.n_repeats):
            sizes = [len(f.val) for f in folds if f.repeat == r]
            mean = sum(sizes) / len(sizes)
            deviation = max(abs(n - mean) for n in sizes) / mean
            if deviation > size_tol + 1e-12:
                violations.append(
                    f"repeat {r}: val fold sizes {sizes} deviate from their mean by {deviation:.4f}, "
                    f"above fold_size_tolerance {size_tol}"
                )
    if violations:
        raise CVSplitError(f"Fold tolerance violated: {'; '.join(violations)}")


def make_cv_split(dataset: LabeledDataset, config: CVConfig) -> CrossValidationSplit:
    """One call -> test set, ``n_repeats`` x ``n_folds`` outer folds, inner splits, refit split (D-11)."""
    if not isinstance(config, CVConfig):
        raise CVSplitError("make_cv_split expects a CVConfig.")
    by_id = dataset.by_slide_id()
    warnings: list[str] = []
    if config.grouping == "site":
        no_site = sum(1 for s in dataset.samples if s.site_id is None)
        if no_site:
            raise CVSplitError(
                f"grouping='site' needs a site_id on every sample; {no_site} slide(s) have none."
            )
    test_ids = _select_test(dataset, by_id, config, warnings)
    test_set = set(test_ids)
    dev_ids = sorted(s.slide_id for s in dataset.samples if s.slide_id not in test_set)
    if not dev_ids:
        raise CVSplitError("The development set is empty.")

    folds: list[CVFold] = []
    for r in range(config.n_repeats):
        outer, source = _repeat_outer_folds(dataset, by_id, config, r, dev_ids)
        for of in outer:
            unit_seed = config.seed + 100 * r + of.fold
            train, inner_val, inner_warnings = _stratified_holdout(
                dataset, by_id, of.train, config.inner_val_fraction, unit_seed
            )
            warnings.extend(f"repeat {r} fold {of.fold} inner split: {w}" for w in inner_warnings)
            folds.append(
                CVFold(
                    repeat=r,
                    fold=of.fold,
                    unit_seed=unit_seed,
                    fold_source=source,
                    train=train,
                    inner_val=inner_val,
                    val=of.val,
                )
            )
    r_train, r_inner, r_warnings = _stratified_holdout(
        dataset, by_id, dev_ids, config.inner_val_fraction, config.seed
    )
    warnings.extend(f"refit inner split: {w}" for w in r_warnings)
    split = CrossValidationSplit(
        task_id=dataset.task.task_id,
        dataset_sha256=dataset.sha256,
        config=config,
        test=tuple(test_ids),
        folds=tuple(folds),
        refit=RefitSplit(seed=config.seed, train=r_train, inner_val=r_inner),
        warnings=warnings,
    )
    assert_cv_leakage_free(split, dataset)
    _check_quality(dataset, config, split.folds, dev_ids, split.warnings)
    return split


# -- leakage checks ---------------------------------------------------------


def assert_partitions_disjoint(
    partitions: Mapping[str, Sequence[str]], dataset: LabeledDataset, *, check_sites: bool
) -> None:
    """Slides, patients (and, with ``check_sites``, sites) must not span two partitions.

    Messages list patient KEYS (``pat_...``) or site ids, never raw patient ids.
    """
    by_id = dataset.by_slide_id()
    seen: dict[str, str] = {}
    patient_parts: dict[str, set[str]] = defaultdict(set)
    site_parts: dict[str, set[str]] = defaultdict(set)
    for name, ids in partitions.items():
        for sid in ids:
            if sid in seen:
                raise PatientLeakageError(
                    f"Slide {sid} is assigned to more than one partition ({seen[sid]}, {name})."
                )
            seen[sid] = name
            sample = by_id.get(sid)
            if sample is None:
                raise SplitError(f"Slide {sid} is not in the labeled dataset.")
            patient_parts[dataset.patient_group_id(sample)].add(name)
            if check_sites:
                if sample.site_id is None:
                    raise CVSplitError(f"Slide {sid} has no site_id; site-level leakage cannot be checked.")
                site_parts[sample.site_id].add(name)
    leaking = sorted(
        patient_key(dataset.task.task_id, g) for g, parts in patient_parts.items() if len(parts) > 1
    )
    if leaking:
        raise PatientLeakageError(
            f"{len(leaking)} patient(s) span multiple partitions, e.g. {leaking[:5]}."
        )
    leaking_sites = sorted(s for s, parts in site_parts.items() if len(parts) > 1)
    if leaking_sites:
        raise PatientLeakageError(
            f"{len(leaking_sites)} site(s) span multiple partitions, e.g. {leaking_sites[:5]}."
        )


def assert_cv_leakage_free(split: CrossValidationSplit, dataset: LabeledDataset) -> None:
    """All D-14 rules; always run by ``make_cv_split`` and ``load_cv_split``."""
    cfg = split.config
    site_level = cfg.grouping == "site"
    test = tuple(split.test)
    all_ids = {s.slide_id for s in dataset.samples}
    dev = all_ids - set(test)

    for f in split.folds:
        assert_partitions_disjoint(
            {"train": f.train, "inner_val": f.inner_val, "val": f.val, "test": test},
            dataset,
            check_sites=False,
        )
        if site_level:
            assert_partitions_disjoint(
                {"train+inner_val": tuple(f.train) + tuple(f.inner_val), "val": f.val, "test": test},
                dataset,
                check_sites=True,
            )
    assert_partitions_disjoint(
        {"train": split.refit.train, "inner_val": split.refit.inner_val, "test": test},
        dataset,
        check_sites=False,
    )
    if site_level:
        assert_partitions_disjoint(
            {"train+inner_val": tuple(split.refit.train) + tuple(split.refit.inner_val), "test": test},
            dataset,
            check_sites=True,
        )

    expected = cfg.n_folds * cfg.n_repeats
    if len(split.folds) != expected:
        raise CVSplitError(f"Expected {expected} outer folds, found {len(split.folds)}.")
    for r in range(cfg.n_repeats):
        rep = split.repeat(r)
        if [f.fold for f in rep] != list(range(cfg.n_folds)):
            raise CVSplitError(f"Repeat {r} must hold folds 0..{cfg.n_folds - 1} in order.")
        val_counts = Counter(sid for f in rep for sid in f.val)
        repeated = [sid for sid, n in val_counts.items() if n > 1]
        if repeated or set(val_counts) != dev:
            raise CVSplitError(f"Repeat {r}: every development slide must be in exactly one val fold.")
        for f in rep:
            members = set(f.train) | set(f.inner_val) | set(f.val)
            if members != dev:
                raise CVSplitError(
                    f"Repeat {r} fold {f.fold}: train, inner_val and val must cover the development set."
                )
    refit_members = set(split.refit.train) | set(split.refit.inner_val)
    if refit_members != dev:
        raise CVSplitError("The refit split must cover exactly the development set.")


# -- cv-split/1.0 serialisation ---------------------------------------------


def _plain(value: Any) -> Any:
    """JSON-safe plain copy of ``value`` (mappings -> dict, tuples -> list)."""
    if isinstance(value, Mapping):
        out: dict[str, Any] = {}
        for k, v in value.items():
            if not isinstance(k, str):
                raise CVSplitError(f"extra keys must be strings, got {k!r}.")
            out[k] = _plain(v)
        return out
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    raise CVSplitError(f"extra must be JSON-safe; got {type(value).__name__}.")


def _collect_strings(value: Any, out: list[str]) -> None:
    if isinstance(value, Mapping):
        for k, v in value.items():
            out.append(str(k))
            _collect_strings(v, out)
    elif isinstance(value, (list, tuple)):
        for v in value:
            _collect_strings(v, out)
    elif isinstance(value, str):
        out.append(value)


def _assert_no_raw_patient_ids(payload: Mapping[str, Any], dataset: LabeledDataset) -> None:
    """A raw patient id must not occur as a delimited token in any key or string value."""
    ids = {s.patient_id for s in dataset.samples if s.patient_id and s.patient_id.strip()}
    if not ids:
        return
    strings: list[str] = []
    for key, value in payload.items():
        strings.append(str(key))
        if key == "schema":
            continue  # the fixed schema string is not data
        _collect_strings(value, strings)
    pattern = re.compile(
        "(?<![A-Za-z0-9])(?:"
        + "|".join(re.escape(i) for i in sorted(ids, key=lambda i: (-len(i), i)))
        + ")(?![A-Za-z0-9])"
    )
    hits = {m.group(0) for m in pattern.finditer("\n".join(strings))}
    if hits:
        keys = sorted(patient_key(dataset.task.task_id, h) for h in hits)
        raise CVSplitError(
            f"A raw patient id appears in the split payload (patients {keys[:5]}); "
            "only pat_ keys may be written."
        )


def cv_split_canonical_bytes(
    split: CrossValidationSplit, dataset: LabeledDataset, *, extra: Mapping[str, Any] | None = None
) -> bytes:
    """The one serialiser of ``cv-split/1.0``: sorted keys, 2-space indent, ASCII, LF, no timestamps."""
    payload = split.to_dict(dataset, extra=extra)
    _assert_no_raw_patient_ids(payload, dataset)
    try:
        text = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=True, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise CVSplitError(f"The split payload is not JSON-serialisable: {exc}") from exc
    return (text + "\n").encode("ascii")


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def write_cv_split(
    path: str | Path,
    split: CrossValidationSplit,
    dataset: LabeledDataset,
    *,
    extra: Mapping[str, Any] | None = None,
    overwrite: bool = False,
    sha256_sidecar: bool = True,
) -> str:
    """Write the canonical bytes atomically (plus a ``<path>.sha256`` sidecar); return the file sha256."""
    path = Path(path)
    if path.exists() and not overwrite:
        raise FileExistsError(f"{path} already exists; pass overwrite=True to replace it.")
    data = cv_split_canonical_bytes(split, dataset, extra=extra)
    sha = hashlib.sha256(data).hexdigest()
    path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write_bytes(path, data)
    if sha256_sidecar:
        sidecar = path.with_name(path.name + ".sha256")
        _atomic_write_bytes(sidecar, f"{sha}  {path.name}\n".encode())
    return sha


def _recompute_test_ids(dataset: LabeledDataset, config: CVConfig) -> list[str]:
    by_id = dataset.by_slide_id()
    return _select_test(dataset, by_id, config, [])


def load_cv_split(path: str | Path, dataset: LabeledDataset) -> CrossValidationSplit:
    """Read a ``cv-split/1.0`` file and verify it against ``dataset`` (D-16)."""
    path = Path(path)
    try:
        doc = json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CVSplitError(f"Cannot read cv split {path.name}: {exc}") from exc
    if not isinstance(doc, dict) or doc.get("schema") != CV_SPLIT_SCHEMA:
        raise CVSplitError(f"{path.name} is not a '{CV_SPLIT_SCHEMA}' file.")
    if doc.get("dataset_sha256") != dataset.sha256:
        raise CVSplitError(
            f"{path.name} was built for dataset {doc.get('dataset_sha256')!r}, "
            f"not the supplied dataset {dataset.sha256!r}."
        )
    try:
        config = CVConfig.from_dict(doc["config"])
        test_block = doc["test"]
        if test_block.get("strategy") != config.test_strategy:
            raise CVSplitError("test.strategy does not match config.test_strategy.")
        file_test = list(test_block["slide_ids"])
        expected_test = _recompute_test_ids(dataset, config)
        if sorted(file_test) != expected_test:
            raise CVSplitError(
                "The held-out slide ids in the file differ from the ids derived from the dataset "
                f"({len(file_test)} in file, {len(expected_test)} derived)."
            )
        if test_block["slide_ids_sha256"] != test_set_sha256(expected_test):
            raise CVSplitError("test.slide_ids_sha256 does not match the held-out slide ids.")
        repeats = doc["repeats"]
        if len(repeats) != config.n_repeats:
            raise CVSplitError("The number of repeats in the file does not match the config.")
        folds: list[CVFold] = []
        for r, rep in enumerate(repeats):
            if rep["repeat"] != r or rep["seed"] != config.seed + r:
                raise CVSplitError(f"Repeat {r} has an unexpected index or seed.")
            if len(rep["folds"]) != config.n_folds:
                raise CVSplitError(f"Repeat {r} does not hold {config.n_folds} folds.")
            for k, fd in enumerate(rep["folds"]):
                if fd["fold"] != k or fd["unit_seed"] != config.seed + 100 * r + k:
                    raise CVSplitError(f"Repeat {r} fold {k} has an unexpected index or unit seed.")
                folds.append(
                    CVFold(
                        repeat=r,
                        fold=k,
                        unit_seed=fd["unit_seed"],
                        fold_source=rep["fold_source"],
                        train=tuple(fd["train_slide_ids"]),
                        inner_val=tuple(fd["inner_val_slide_ids"]),
                        val=tuple(fd["val_slide_ids"]),
                    )
                )
        refit_doc = doc["refit"]
        refit = RefitSplit(
            seed=refit_doc["seed"],
            train=tuple(refit_doc["train_slide_ids"]),
            inner_val=tuple(refit_doc["inner_val_slide_ids"]),
        )
        split = CrossValidationSplit(
            task_id=doc["task_id"],
            dataset_sha256=doc["dataset_sha256"],
            config=config,
            test=tuple(expected_test),
            folds=tuple(folds),
            refit=refit,
            warnings=list(doc["warnings"]),
            extra=MappingProxyType(dict(doc["extra"])),
        )
    except CVSplitError:
        raise
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise CVSplitError(f"{path.name} is malformed: {type(exc).__name__}: {exc}") from exc
    if split.task_id != dataset.task.task_id:
        raise CVSplitError("The split file belongs to a different task_id.")
    assert_cv_leakage_free(split, dataset)
    return split
