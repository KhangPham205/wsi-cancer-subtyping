"""Frozen site-preserved CV split of the Phase 7 baseline (BAS-02; D-13, R-41, XR-02).

Torch-free. Phase 7 builds no split of its own: :func:`build_frozen_split` makes exactly ONE Phase 5
split call over the FULL labeled dataset (the ``split == test`` rows included) with the configuration
the frozen evaluation protocol names, and everything a run needs comes out of that call:

* repeat 0 is read from the label table's ``fold`` column, repeats 1-2 are seeded ``seed + r``;
* the inner (patient-grouped, stratified) splits and the refit split;
* the held-out set, whose ``test.slide_ids_sha256`` is the lock key of the evaluation.

The Phase 7 additions (cohort id, input shas, per-slide extraction pins) travel only in the owner
schema's ``extra`` object. The split file is written by Phase 5's ``write_cv_split`` and verified by
comparing its bytes with Phase 5's canonical serialiser output; this module has no serialiser of its
own. ``created_at`` and the provenance of a freeze belong in a run manifest, never in the split file.

Errors name rules and counts, never slide ids, patient ids or file names.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from wsi_ai.datasets.cohort_batch import is_real_cohort
from wsi_ai.tasks.labels import LabeledDataset
from wsi_ai.tasks.splits import (
    PATIENT_SENSITIVITY_CV_5X3,
    SITE_CV_5X3,
    CrossValidationSplit,
    CVConfig,
    SplitError,
    assert_partitions_disjoint,
    cv_split_canonical_bytes,
    load_cv_split,
    make_cv_split,
)
from wsi_ai.tasks.splits import test_set_sha256 as set_sha256

__all__ = [
    "EXTRA_KEYS",
    "FrozenSplitConfigError",
    "FrozenSplitIntegrityError",
    "assert_frozen_split",
    "build_frozen_split",
    "extraction_pins",
    "frozen_split_config",
    "verify_frozen_split",
]

#: The Phase 7 keys under the owner schema's ``extra`` object (D-13), and nothing else.
EXTRA_KEYS = (
    "cohort_id",
    "label_csv_sha256",
    "eval_protocol_sha256",
    "cohort_extractions_sha256",
    "repeat_index_base",
    "extraction_ids",
)
#: Repeat indices in every Phase 7 artifact start at 0 (``repeats[0]`` is the column-defined repeat).
REPEAT_INDEX_BASE = 0
#: D-13 re-assertion tolerances: per-fold class spread and fold-size deviation from the mean.
MAX_CLASS_SPREAD = 2
MAX_SIZE_DEVIATION = 0.25

_SHA256 = re.compile(r"[0-9a-f]{64}")
_EPS = 1e-12


class FrozenSplitConfigError(ValueError):
    """The protocol's ``cv`` block does not describe the frozen configuration (exit 2)."""


class FrozenSplitIntegrityError(RuntimeError):
    """A frozen split, or an input it is pinned to, violates a D-13 rule (exit 3)."""


# --------------------------------------------------------------------------- configuration
def _config_differences(got: CVConfig, want: CVConfig) -> list[str]:
    left, right = got.to_dict(), want.to_dict()
    return [f"{key}: {left[key]!r} != {right[key]!r}" for key in right if left[key] != right[key]]


def frozen_split_config(protocol: Mapping[str, Any], task: Any, *, sensitivity: bool = False) -> CVConfig:
    """The ``CVConfig`` of the frozen protocol (``CVConfig.from_protocol_cv``); a real cohort is pinned to R-41.

    A real cohort (:func:`is_real_cohort`) requires exactly ``SITE_CV_5X3`` (``PATIENT_SENSITIVITY_CV_5X3``
    with ``sensitivity=True``); any drift raises :class:`FrozenSplitConfigError`. Synthetic fixtures may use
    a reduced configuration.
    """
    cv_block = protocol.get("cv") if isinstance(protocol, Mapping) else None
    if not isinstance(cv_block, Mapping):
        raise FrozenSplitConfigError("the protocol has no cv block")
    try:
        config = CVConfig.from_protocol_cv(cv_block, sensitivity=sensitivity)
    except SplitError as exc:
        raise FrozenSplitConfigError(f"the protocol cv block is not a valid CV configuration: {exc}") from exc
    if is_real_cohort(task):
        want = PATIENT_SENSITIVITY_CV_5X3 if sensitivity else SITE_CV_5X3
        differences = _config_differences(config, want)
        if differences:
            raise FrozenSplitConfigError(
                "the protocol cv block drifted from the frozen configuration (R-41): " + "; ".join(differences)
            )
    return config


# --------------------------------------------------------------------------- pins and input checks
def extraction_pins(extractions: Mapping[str, Any]) -> dict[str, str]:
    """``{slide_id: extraction_id}`` of a ``cohort-extractions/1.0`` registry (duplicates are an error)."""
    slides = extractions.get("slides") if isinstance(extractions, Mapping) else None
    if not isinstance(slides, Sequence) or isinstance(slides, (str, bytes)):
        raise FrozenSplitIntegrityError("the extraction registry has no slides list")
    pins: dict[str, str] = {}
    malformed = 0
    for entry in slides:
        slide_id = entry.get("slide_id") if isinstance(entry, Mapping) else None
        extraction_id = entry.get("extraction_id") if isinstance(entry, Mapping) else None
        if not (isinstance(slide_id, str) and slide_id and isinstance(extraction_id, str) and extraction_id):
            malformed += 1
        elif slide_id in pins:
            raise FrozenSplitIntegrityError("the extraction registry lists a slide more than once")
        else:
            pins[slide_id] = extraction_id
    if malformed:
        raise FrozenSplitIntegrityError(f"{malformed} registry slide entr(ies) lack a slide_id or extraction_id")
    return pins


def _check_inputs(
    dataset: LabeledDataset,
    protocol: Mapping[str, Any],
    extractions: Mapping[str, Any],
    *,
    protocol_sha256: str,
    extractions_sha256: str,
) -> dict[str, str]:
    """Cross-check the three inputs of a freeze (RESEARCH Pitfall 5) and return the registry pins."""
    for name, value in (("protocol_sha256", protocol_sha256), ("extractions_sha256", extractions_sha256)):
        if not isinstance(value, str) or _SHA256.fullmatch(value) is None:
            raise ValueError(f"{name} must be 64 lowercase hex characters")
    problems: list[str] = []
    task = dataset.task
    if protocol.get("task_id") != task.task_id:
        problems.append("the protocol task_id differs from the dataset task")
    if protocol.get("label_csv_sha256") != dataset.sha256:
        problems.append("the protocol label_csv_sha256 differs from the label table")
    declared = (task.extra.get("dataset") or {}).get("label_csv_sha256") if isinstance(task.extra, Mapping) else None
    if declared is not None and declared != dataset.sha256:
        problems.append("the task label_csv_sha256 differs from the label table (replaced after the freeze?)")
    if extractions.get("task_id") != task.task_id:
        problems.append("the registry task_id differs from the dataset task")
    if extractions.get("dataset_sha256") != dataset.sha256:
        problems.append("the registry dataset_sha256 differs from the label table")
    if extractions.get("label_csv_sha256") != dataset.sha256:
        problems.append("the registry label_csv_sha256 differs from the label table")
    if extractions.get("cohort_id") != protocol.get("cohort_id"):
        problems.append("the registry cohort_id differs from the protocol cohort_id")
    pins = extraction_pins(extractions)
    wanted = {s.slide_id for s in dataset.samples}
    missing, unknown = len(wanted - set(pins)), len(set(pins) - wanted)
    if missing or unknown:
        problems.append(f"the registry and the label table disagree: {missing} unpinned slide(s), {unknown} unknown")
    test_ids = {s.slide_id for s in dataset.samples if s.split == "test"}
    mislabelled = 0
    for entry in extractions.get("slides") or []:
        partition, slide_id = entry.get("partition"), entry.get("slide_id")
        if slide_id in wanted and partition in ("dev", "test") and (partition == "test") != (slide_id in test_ids):
            mislabelled += 1
    if mislabelled:
        problems.append(f"{mislabelled} registry slide(s) carry a partition that contradicts the label table")
    if problems:
        raise FrozenSplitIntegrityError("; ".join(problems))
    return pins


# --------------------------------------------------------------------------- build
def build_frozen_split(
    full_dataset: LabeledDataset,
    protocol: Mapping[str, Any],
    extractions: Mapping[str, Any],
    *,
    protocol_sha256: str,
    extractions_sha256: str,
    sensitivity: bool = False,
    extra_fields: Mapping[str, Any] | None = None,
) -> tuple[CrossValidationSplit, dict[str, Any]]:
    """The frozen split and its ``extra`` object, from exactly one Phase 5 call (D-13).

    ``full_dataset`` is the whole labeled dataset including the ``split == test`` rows. ``protocol_sha256`` is
    the sha256 of the protocol FILE bytes and ``extractions_sha256`` that of the registry file, both computed
    by the caller. ``sensitivity=True`` is the Phase 9 hook: the patient-grouped configuration, same call.
    ``extra_fields`` (Phase 9, DR-05) are additive keys merged into ``extra`` after the Phase 7 keys; a key
    that already exists raises :class:`FrozenSplitConfigError`. With ``None`` the result is as before.
    """
    if extra_fields is not None:
        taken = sorted(str(key) for key in extra_fields if key in EXTRA_KEYS)
        if taken:
            raise FrozenSplitConfigError(f"extra_fields may not replace the frozen extra key(s) {taken}")
    config = frozen_split_config(protocol, full_dataset.task, sensitivity=sensitivity)
    pins = _check_inputs(
        full_dataset, protocol, extractions, protocol_sha256=protocol_sha256, extractions_sha256=extractions_sha256
    )
    split = make_cv_split(full_dataset, config)
    extra: dict[str, Any] = {
        "cohort_id": protocol["cohort_id"],
        "label_csv_sha256": protocol["label_csv_sha256"],
        "eval_protocol_sha256": protocol_sha256,
        "cohort_extractions_sha256": extractions_sha256,
        "repeat_index_base": REPEAT_INDEX_BASE,
        "extraction_ids": {slide_id: pins[slide_id] for slide_id in sorted(pins)},
    }
    if extra_fields:
        extra.update(extra_fields)
    return split, extra


# --------------------------------------------------------------------------- re-assertions
def _fail(rule: str, detail: str) -> None:
    raise FrozenSplitIntegrityError(f"{rule}: {detail}")


def _disjoint(
    rule: str, label: str, partitions: Mapping[str, Sequence[str]], dataset: LabeledDataset, *, check_sites: bool
) -> None:
    try:
        assert_partitions_disjoint(partitions, dataset, check_sites=check_sites)
    except SplitError as exc:  # Phase 5 messages are not echoed: counts and the rule name only
        _fail(rule, f"{label} ({type(exc).__name__})")


def assert_frozen_split(
    split: CrossValidationSplit,
    dataset: LabeledDataset,
    extractions: Mapping[str, Any],
    *,
    expected_folds: int,
) -> None:
    """Re-assert every D-13 rule on a (loaded) split; raise :class:`FrozenSplitIntegrityError` naming the rule.

    Patient- and site-disjoint outer train / outer val / test, no test id in any fold, inner_val inside the
    outer train, both classes in every val fold with a spread of at most 2, fold sizes within 25 % of the
    mean, every development slide exactly once as outer val per repeat, ``expected_folds`` outer folds
    (15 for the real cohort), one refit split, one test hash and a pinned extraction_id for every slide.
    """
    cfg = split.config
    all_ids = {s.slide_id for s in dataset.samples}
    held_out = sorted(s.slide_id for s in dataset.samples if s.split == "test")
    test = set(split.test)
    if split.dataset_sha256 != dataset.sha256:
        _fail("dataset sha", "the split was built for another label table")
    if cfg.test_strategy != "predefined" or not held_out or sorted(test) != held_out:
        _fail("held-out membership", "the split test set is not the set of split == test rows")
    if split.test_set_sha256 != set_sha256(held_out):
        _fail("test hash", "test.slide_ids_sha256 does not identify the held-out rows")
    dev = all_ids - test
    if not dev:
        _fail("development set", "empty")
    if cfg.n_folds * cfg.n_repeats != expected_folds or len(split.folds) != expected_folds:
        _fail("outer folds", f"expected {expected_folds}, found {len(split.folds)}")
    refit_train, refit_inner = set(split.refit.train), set(split.refit.inner_val)
    if (
        refit_train & refit_inner
        or (refit_train | refit_inner) != dev
        or not refit_inner
        or split.refit.seed != cfg.seed
    ):
        _fail("refit split", "the refit split is not one seeded partition of the development set")
    _disjoint(
        "patient-disjointness",
        "refit split vs test",
        {"train": split.refit.train, "inner_val": split.refit.inner_val, "test": split.test},
        dataset,
        check_sites=False,
    )

    site_level = cfg.grouping == "site"
    label_of = {s.slide_id: s.class_label for s in dataset.samples}
    dev_classes = sorted({label_of[sid] for sid in dev})
    for r in range(cfg.n_repeats):
        repeat = split.repeat(r)
        if [f.fold for f in repeat] != list(range(cfg.n_folds)):
            _fail("outer folds", f"repeat {r} does not hold folds 0..{cfg.n_folds - 1} in order")
        for f in repeat:
            where = f"repeat {r} fold {f.fold}"
            train, inner, val = set(f.train), set(f.inner_val), set(f.val)
            leaked = (train | inner | val) & test
            if leaked:
                _fail("test slides inside a fold", f"{where}: {len(leaked)} test slide(s)")
            if not train or not inner or not val:
                _fail("empty partition", f"{where}: train, inner_val and val must be non-empty")
            if train & inner or (train | inner) != dev - val:
                _fail("inner_val outside outer train", f"{where}: train + inner_val must equal development minus val")
            _disjoint(
                "patient-disjointness",
                where,
                {"train": f.train, "inner_val": f.inner_val, "val": f.val, "test": split.test},
                dataset,
                check_sites=False,
            )
            counts = Counter(label_of[sid] for sid in f.val)
            per_class = [counts.get(name, 0) for name in dev_classes]
            if min(per_class) == 0:
                _fail("class balance", f"{where}: a class is missing from the val fold (counts {per_class})")
            if max(per_class) - min(per_class) > MAX_CLASS_SPREAD:
                _fail("class balance", f"{where}: val class spread {max(per_class) - min(per_class)} > {MAX_CLASS_SPREAD}")
            if site_level:
                _disjoint(
                    "site-disjointness",
                    where,
                    {"train+inner_val": (*f.train, *f.inner_val), "val": f.val, "test": split.test},
                    dataset,
                    check_sites=True,
                )
        val_counts = Counter(sid for f in repeat for sid in f.val)
        if set(val_counts) != dev or any(n > 1 for n in val_counts.values()):
            _fail("dev slide exactly once as outer val", f"repeat {r}: the val folds do not partition the development set")
        sizes = [len(f.val) for f in repeat]
        mean = sum(sizes) / len(sizes)
        deviation = max(abs(n - mean) for n in sizes) / mean
        if deviation > MAX_SIZE_DEVIATION + _EPS:
            _fail("fold sizes", f"repeat {r}: sizes {sizes} deviate {deviation:.3f} from the mean (> {MAX_SIZE_DEVIATION})")

    pins = extraction_pins(extractions)
    unpinned = len(all_ids - set(pins))
    if unpinned:
        _fail("extraction pin", f"{unpinned} slide(s) without a pinned extraction_id")


# --------------------------------------------------------------------------- verify
def verify_frozen_split(
    path: Path | str,
    full_dataset: LabeledDataset,
    protocol: Mapping[str, Any],
    extractions: Mapping[str, Any],
    *,
    protocol_sha256: str,
    extractions_sha256: str,
    sensitivity: bool = False,
    extra_fields: Mapping[str, Any] | None = None,
) -> bool:
    """True iff ``path`` holds exactly the bytes a fresh freeze of these inputs would write.

    The file is loaded through Phase 5 (:class:`~wsi_ai.tasks.splits.CVSplitError` if it is not a valid split of
    this dataset), re-asserted with :func:`assert_frozen_split` (raises on a violated rule), rebuilt with
    :func:`build_frozen_split` and compared byte for byte with Phase 5's canonical bytes. A structurally valid
    file with any other byte difference returns False. ``extra_fields`` must be the ones the freeze was written
    with (:func:`build_frozen_split`).
    """
    target = Path(path)
    config = frozen_split_config(protocol, full_dataset.task, sensitivity=sensitivity)
    loaded = load_cv_split(target, full_dataset)
    assert_frozen_split(loaded, full_dataset, extractions, expected_folds=config.n_folds * config.n_repeats)
    rebuilt, extra = build_frozen_split(
        full_dataset,
        protocol,
        extractions,
        protocol_sha256=protocol_sha256,
        extractions_sha256=extractions_sha256,
        sensitivity=sensitivity,
        extra_fields=extra_fields,
    )
    return cv_split_canonical_bytes(rebuilt, full_dataset, extra=extra) == target.read_bytes()
