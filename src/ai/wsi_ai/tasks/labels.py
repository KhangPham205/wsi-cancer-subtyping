"""Validated labeled-dataset manifest (CSV).

Each supervised sample links an opaque ``slide_id`` to its registered file
reference and to an explicit ``class_label``. Labels are never inferred from
slide appearance, folder names, or filenames: a row without a valid label is a
validation error, not an implicit class.

Required columns
----------------
slide_id      Opaque slide ID (``slide_`` + 16 hex chars), as produced by the
              slide registry for ``slide_ref``.
slide_ref     Path of the slide file relative to the slide data root.
class_label   Class name; must be a key of the task's ``label_mapping``.
patient_id    Required when the task groups by patient (the default).

Optional columns
----------------
split         ``train`` / ``val`` / ``test`` for a predefined (e.g. official)
              split.
site_id       Acquisition site (ASCII, see ``SITE_ID_PATTERN``); required when the
              task groups by site.
fold          Integer 0..99 cross-validation fold of a development row; not allowed
              on ``split == test`` rows. Any other column is preserved as metadata.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from wsi_ai.slide_identity import compute_slide_id, is_valid_slide_id
from wsi_ai.tasks.task_config import TASK_ID_PATTERN, GroupingStrategy, PredictionUnit, TaskConfig

REQUIRED_COLUMNS = ("slide_id", "slide_ref", "class_label")
VALID_SPLITS = ("train", "val", "test")
SITE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,63}$")
PATIENT_KEY_PATTERN = re.compile(r"^pat_[0-9a-f]{16}$")
FOLD_RANGE = (0, 99)
_FOLD_TEXT = re.compile(r"-?[0-9]+")


def patient_key(task_id: str, patient_id: str) -> str:
    """Pseudonymous patient key: the only patient identifier allowed in outputs.

    Hashes the exact UTF-8 bytes of ``f"{task_id}|{patient_id}"`` (no Unicode normalisation).
    """
    if not TASK_ID_PATTERN.fullmatch(task_id or ""):
        raise ValueError(f"task_id {task_id!r} must match {TASK_ID_PATTERN.pattern}.")
    if not (patient_id or "").strip():
        raise ValueError("patient_id must be a non-empty string.")
    digest = hashlib.sha256(f"{task_id}|{patient_id}".encode("utf-8")).hexdigest()
    return "pat_" + digest[:16]


class LabelValidationError(ValueError):
    """The labeled dataset manifest failed validation."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        preview = "; ".join(errors[:10])
        more = f" (+{len(errors) - 10} more)" if len(errors) > 10 else ""
        super().__init__(f"Labeled dataset is invalid: {preview}{more}")


@dataclass(frozen=True)
class LabeledSample:
    slide_id: str
    slide_ref: str
    class_label: str
    label_index: int
    patient_id: str | None = None
    split: str | None = None
    extra: dict[str, str] = field(default_factory=dict)
    site_id: str | None = None
    fold: int | None = None


@dataclass
class LabeledDataset:
    task: TaskConfig
    samples: list[LabeledSample]
    source_name: str
    sha256: str
    warnings: list[str] = field(default_factory=list)

    def group_id(self, sample: LabeledSample) -> str:
        """Leakage-prevention group: the patient, the site, or the slide when documented."""
        if self.task.grouping == GroupingStrategy.PATIENT:
            assert sample.patient_id is not None
            return sample.patient_id
        if self.task.grouping == GroupingStrategy.SITE:
            assert sample.site_id is not None
            return sample.site_id
        return sample.slide_id

    def patient_group_id(self, sample: LabeledSample) -> str:
        """Patient identity for counting: the patient, or the slide under ``grouping: slide``."""
        if sample.patient_id is not None:
            return sample.patient_id
        if self.task.grouping == GroupingStrategy.SLIDE:
            return sample.slide_id
        raise ValueError(f"Sample {sample.slide_id} has no patient_id.")

    def patient_key(self, sample: LabeledSample) -> str:
        """Pseudonymous key of the sample's patient (``pat_`` + 16 hex)."""
        return patient_key(self.task.task_id, sample.patient_id or "")

    def by_slide_id(self) -> dict[str, LabeledSample]:
        return {s.slide_id: s for s in self.samples}

    def class_counts(self, slide_ids: list[str] | None = None) -> dict[str, int]:
        wanted = set(slide_ids) if slide_ids is not None else None
        counts = Counter(s.class_label for s in self.samples if wanted is None or s.slide_id in wanted)
        return {name: counts.get(name, 0) for name in self.task.class_names}

    def summary(self) -> dict[str, Any]:
        return {
            "source": self.source_name,
            "sha256": self.sha256,
            "num_slides": len(self.samples),
            "num_groups": len({self.group_id(s) for s in self.samples}),
            "num_patients": len({self.patient_group_id(s) for s in self.samples}),
            "num_sites": len({s.site_id for s in self.samples if s.site_id is not None}),
            "grouping": self.task.grouping.value,
            "class_counts": self.class_counts(),
            "warnings": list(self.warnings),
        }


def load_labeled_dataset(
    csv_path: str | Path,
    task: TaskConfig,
    *,
    data_dir: Path | None = None,
    require_files: bool = False,
) -> LabeledDataset:
    """Load and validate a labeled dataset CSV against ``task``.

    If ``data_dir`` is given, each ``slide_id`` must equal the registry ID
    derived from ``slide_ref`` (proving the sample links to that file). With
    ``require_files`` the referenced file must also exist.
    """
    csv_path = Path(csv_path)
    raw = csv_path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline="")))
    columns = set(rows[0].keys()) if rows else set()

    errors: list[str] = []
    warnings: list[str] = []
    if not rows:
        raise LabelValidationError(["Dataset manifest has no rows."])

    need = list(REQUIRED_COLUMNS)
    if task.grouping in (GroupingStrategy.PATIENT, GroupingStrategy.SITE):
        need.append("patient_id")
    if task.grouping == GroupingStrategy.SITE:
        need.append("site_id")
    missing_cols = [c for c in need if c not in columns]
    if missing_cols:
        raise LabelValidationError([f"Missing required columns: {missing_cols}."])

    samples: list[LabeledSample] = []
    seen_ids: dict[str, int] = {}
    seen_refs: dict[str, int] = {}
    known_cols = set(REQUIRED_COLUMNS) | {"patient_id", "split", "site_id", "fold"}

    for line_no, row in enumerate(rows, start=2):  # header is line 1
        where = f"line {line_no}"
        slide_id = (row.get("slide_id") or "").strip()
        slide_ref = (row.get("slide_ref") or "").strip()
        label = (row.get("class_label") or "").strip()
        patient = (row.get("patient_id") or "").strip() or None
        split = (row.get("split") or "").strip().lower() or None
        site_id = (row.get("site_id") or "").strip() or None
        fold_text = (row.get("fold") or "").strip()
        fold: int | None = None

        if not is_valid_slide_id(slide_id):
            errors.append(f"{where}: invalid slide_id {slide_id!r}.")
        if not slide_ref:
            errors.append(f"{where}: empty slide_ref.")
        else:
            ref = PurePosixPath(slide_ref)
            if ref.is_absolute() or ".." in ref.parts or "\\" in slide_ref:
                errors.append(f"{where}: slide_ref must be a relative path inside the data root.")
        if not label:
            errors.append(f"{where}: missing class_label (unlabeled slides are not allowed).")
        elif label not in task.label_mapping:
            errors.append(
                f"{where}: class_label {label!r} is not in label_mapping {sorted(task.label_mapping)}."
            )
        if task.grouping in (GroupingStrategy.PATIENT, GroupingStrategy.SITE) and not patient:
            errors.append(f"{where}: missing patient_id (task groups by {task.grouping.value}).")
        if site_id is not None and not SITE_ID_PATTERN.fullmatch(site_id):
            errors.append(f"{where}: invalid site_id {site_id!r} (must match {SITE_ID_PATTERN.pattern}).")
        if task.grouping == GroupingStrategy.SITE and site_id is None:
            errors.append(f"{where}: missing site_id (task groups by site).")
        if fold_text:
            if _FOLD_TEXT.fullmatch(fold_text) and FOLD_RANGE[0] <= int(fold_text) <= FOLD_RANGE[1]:
                fold = int(fold_text)
            else:
                errors.append(
                    f"{where}: fold must be an integer in {FOLD_RANGE[0]}..{FOLD_RANGE[1]}, got {fold_text!r}."
                )
            if split == "test":
                errors.append(f"{where}: fold must be empty on a split == test row.")
        if split is not None and split not in VALID_SPLITS:
            errors.append(f"{where}: split must be one of {VALID_SPLITS}, got {split!r}.")

        if slide_id in seen_ids:
            errors.append(f"{where}: duplicate slide_id {slide_id} (first at line {seen_ids[slide_id]}).")
        seen_ids.setdefault(slide_id, line_no)
        if slide_ref in seen_refs:
            errors.append(f"{where}: duplicate slide_ref (first at line {seen_refs[slide_ref]}).")
        seen_refs.setdefault(slide_ref, line_no)

        if data_dir is not None and slide_ref and is_valid_slide_id(slide_id):
            try:
                expected = compute_slide_id(PurePosixPath(slide_ref))
            except ValueError:
                expected = None
            if expected != slide_id:
                errors.append(f"{where}: slide_id does not match the registry ID of slide_ref.")
            if require_files and not (data_dir / slide_ref).is_file():
                errors.append(f"{where}: referenced slide file does not exist.")

        if label in task.label_mapping:
            samples.append(
                LabeledSample(
                    slide_id=slide_id,
                    slide_ref=slide_ref,
                    class_label=label,
                    label_index=task.label_mapping[label],
                    patient_id=patient,
                    split=split,
                    extra={k: v for k, v in row.items() if k not in known_cols and k is not None},
                    site_id=site_id,
                    fold=fold,
                )
            )

    # One site and one fold per patient. Messages name patient keys, never raw ids.
    sites_by_patient: dict[str, set[str]] = defaultdict(set)
    folds_by_patient: dict[str, set[int]] = defaultdict(set)
    for s in samples:
        if s.patient_id:
            if s.site_id is not None:
                sites_by_patient[s.patient_id].add(s.site_id)
            if s.fold is not None:
                folds_by_patient[s.patient_id].add(s.fold)
    for pid in sorted(sites_by_patient, key=lambda p: patient_key(task.task_id, p)):
        if len(sites_by_patient[pid]) > 1:
            errors.append(
                f"patient {patient_key(task.task_id, pid)} has more than one site_id "
                "(one site per patient)."
            )
    for pid in sorted(folds_by_patient, key=lambda p: patient_key(task.task_id, p)):
        if len(folds_by_patient[pid]) > 1:
            errors.append(f"patient {patient_key(task.task_id, pid)} has more than one fold value.")

    # Patient-level label consistency.
    if task.grouping == GroupingStrategy.PATIENT:
        labels_by_patient: dict[str, set[str]] = defaultdict(set)
        for s in samples:
            if s.patient_id:
                labels_by_patient[s.patient_id].add(s.class_label)
        conflicting_keys = sorted(
            patient_key(task.task_id, p) for p, labels in labels_by_patient.items() if len(labels) > 1
        )
        if conflicting_keys:
            msg = (
                f"{len(conflicting_keys)} patient(s) have slides with different labels: "
                f"{conflicting_keys[:5]}"
            )
            if task.prediction_unit == PredictionUnit.PATIENT:
                errors.append(msg + " (not allowed for patient-level prediction).")
            else:
                warnings.append(msg + ".")

    if errors:
        raise LabelValidationError(errors)

    counts = Counter(s.class_label for s in samples)
    empty = [c for c in task.class_names if counts.get(c, 0) == 0]
    if empty:
        warnings.append(f"Classes with no samples: {empty}.")
    small = [c for c in task.class_names if 0 < counts.get(c, 0) < 10]
    if small:
        warnings.append(f"Classes with fewer than 10 slides (small-sample risk): {small}.")

    return LabeledDataset(
        task=task,
        samples=samples,
        source_name=csv_path.name,
        sha256=sha,
        warnings=warnings,
    )
