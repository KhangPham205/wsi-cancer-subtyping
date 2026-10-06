"""Classification task contract.

The project is not hardcoded to any cancer type, subtype scheme, or number of
classes. Every supervised experiment and every trained checkpoint refers to an
explicit ``TaskConfig`` that states the label mapping, the prediction unit,
how samples are grouped for leakage-free splitting, and where the labels come
from.

Example (YAML)::

    task_id: my_subtyping_task
    task_name: Histological subtype (example)
    label_mapping: {class_a: 0, class_b: 1}
    prediction_unit: slide
    grouping: patient
    dataset_manifest: labels.csv        # relative to this config file
    label_source: "Pathology reports, reviewed by ..."
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

TASK_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_\-]{1,63}$")


class TaskConfigError(ValueError):
    """The task configuration is invalid."""


class PredictionUnit(str, Enum):
    SLIDE = "slide"
    PATIENT = "patient"


class GroupingStrategy(str, Enum):
    PATIENT = "patient"
    """Group by the explicit ``patient_id`` column (required)."""
    SLIDE = "slide"
    """Each slide is its own group. Only valid when the dataset guarantees one
    slide per patient; ``grouping_justification`` must document why."""
    SITE = "site"
    """Group by the explicit ``site_id`` column (required); ``patient_id`` is also required
    so patient-level consistency can still be checked."""


@dataclass(frozen=True)
class TaskConfig:
    task_id: str
    task_name: str
    label_mapping: dict[str, int]
    prediction_unit: PredictionUnit = PredictionUnit.SLIDE
    grouping: GroupingStrategy = GroupingStrategy.PATIENT
    grouping_justification: str | None = None
    dataset_manifest: Path | None = None
    label_source: str | None = None
    description: str | None = None
    model_id: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        errors = validate_task_fields(
            self.task_id, self.label_mapping, self.grouping, self.grouping_justification
        )
        if errors:
            raise TaskConfigError("; ".join(errors))

    @property
    def num_classes(self) -> int:
        return len(self.label_mapping)

    @property
    def class_names(self) -> list[str]:
        """Class names ordered by their integer label."""
        return [name for name, _ in sorted(self.label_mapping.items(), key=lambda kv: kv[1])]

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "task_name": self.task_name,
            "label_mapping": dict(self.label_mapping),
            "num_classes": self.num_classes,
            "prediction_unit": self.prediction_unit.value,
            "grouping": self.grouping.value,
            "grouping_justification": self.grouping_justification,
            "dataset_manifest": str(self.dataset_manifest) if self.dataset_manifest else None,
            "label_source": self.label_source,
            "description": self.description,
            "model_id": self.model_id,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], base_dir: Path | None = None) -> TaskConfig:
        missing = [k for k in ("task_id", "task_name", "label_mapping") if k not in data]
        if missing:
            raise TaskConfigError(f"Task config is missing keys: {missing}.")
        mapping = data["label_mapping"]
        if not isinstance(mapping, dict):
            raise TaskConfigError("label_mapping must be a mapping of class name -> integer.")
        declared = data.get("num_classes")
        if declared is not None and int(declared) != len(mapping):
            raise TaskConfigError(
                f"num_classes={declared} does not match label_mapping size {len(mapping)}."
            )
        try:
            unit = PredictionUnit(data.get("prediction_unit", "slide"))
            grouping = GroupingStrategy(data.get("grouping", "patient"))
        except ValueError as exc:
            raise TaskConfigError(str(exc)) from exc

        manifest = data.get("dataset_manifest")
        manifest_path: Path | None = None
        if manifest:
            manifest_path = Path(manifest)
            if not manifest_path.is_absolute() and base_dir is not None:
                manifest_path = (base_dir / manifest_path).resolve()

        known = {
            "task_id", "task_name", "label_mapping", "num_classes", "prediction_unit",
            "grouping", "grouping_justification", "dataset_manifest", "label_source",
            "description", "model_id",
        }
        return cls(
            task_id=str(data["task_id"]),
            task_name=str(data["task_name"]),
            label_mapping={str(k): _as_int(v) for k, v in mapping.items()},
            prediction_unit=unit,
            grouping=grouping,
            grouping_justification=data.get("grouping_justification"),
            dataset_manifest=manifest_path,
            label_source=data.get("label_source"),
            description=data.get("description"),
            model_id=data.get("model_id"),
            extra={k: v for k, v in data.items() if k not in known},
        )


def validate_task_fields(
    task_id: str,
    label_mapping: dict[str, int],
    grouping: GroupingStrategy,
    grouping_justification: str | None,
) -> list[str]:
    errors: list[str] = []
    if not TASK_ID_PATTERN.match(task_id or ""):
        errors.append(f"task_id '{task_id}' must match {TASK_ID_PATTERN.pattern}.")
    errors.extend(validate_label_mapping(label_mapping))
    if grouping == GroupingStrategy.SLIDE and not (grouping_justification or "").strip():
        errors.append(
            "grouping=slide requires grouping_justification documenting that each "
            "patient contributes exactly one slide."
        )
    return errors


def validate_label_mapping(label_mapping: dict[str, int]) -> list[str]:
    """Label indices must be exactly 0..C-1 with unique, non-empty class names."""
    errors: list[str] = []
    if len(label_mapping) < 2:
        errors.append("label_mapping must define at least 2 classes.")
    for name in label_mapping:
        if not isinstance(name, str) or not name.strip() or name != name.strip():
            errors.append(f"Invalid class name {name!r} (empty or surrounding whitespace).")
    values = list(label_mapping.values())
    if any(not isinstance(v, int) or isinstance(v, bool) for v in values):
        errors.append("label_mapping values must be integers.")
    elif sorted(values) != list(range(len(values))):
        errors.append(f"label_mapping values must be exactly 0..{len(values) - 1}, got {sorted(values)}.")
    return errors


def load_task_config(path: str | Path) -> TaskConfig:
    """Load a task config from YAML (``.yaml``/``.yml``) or JSON."""
    path = Path(path)
    text = path.read_text()
    if path.suffix.lower() in (".yaml", ".yml"):
        import yaml

        data = yaml.safe_load(text)
    else:
        data = json.loads(text)
    if not isinstance(data, dict):
        raise TaskConfigError(f"Task config '{path.name}' must be a mapping.")
    return TaskConfig.from_dict(data, base_dir=path.parent)


def _as_int(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TaskConfigError(f"label index {value!r} is not an integer.")
    return value
