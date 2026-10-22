"""Honest metric records and eval-only configuration fingerprints (Phase 17; D-01, D-03, D-49, D-50).

Torch-free: only the standard library, ``pydantic`` and the Phase 5 honesty vocabulary.

* **Honesty vocabulary (R-23, R-38).** A metric value cannot be built without its metric family, honesty level,
  confidence-interval method (when it carries an interval) and, when it is undefined, the reason. The honesty levels
  are the single Phase 5 vocabulary ``run_manifest.HONESTY_LEVELS``; nothing here defines a second list.
* **One fingerprint implementation (D-01).** ``config_fingerprint(prefix, obj)`` is
  ``prefix + sha256(canonical_json(obj))[:16]`` with ``ensure_ascii=False``, so a Vietnamese payload hashes over its
  UTF-8 text. It is deliberately *not* imported from ``test_lock.canonical_json``, which keeps the default
  ``ensure_ascii=True`` (a Phase 16 consume-only module; F-21).
* **One metrics envelope.** Every metrics JSON of Phase 17 is ``{schema: "metric-records/1.0", records: [...],
  ...family blocks}`` written through :func:`write_metrics_file`, which validates each row first and writes
  atomically.

Fingerprints and records are evaluation-only artefacts: the API never exposes them.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from wsi_ai.evaluation.run_manifest import HONESTY_LEVELS

METRIC_RECORD_SCHEMA = "metric-record/1.0"
METRICS_FILE_SCHEMA = "metric-records/1.0"
METRIC_FAMILIES = ("retrieval", "generation_quality", "safety", "audit", "systems")
FINGERPRINT_PREFIXES = ("rcfg_", "gcfg_", "scfg_")
FINGERPRINT_PATTERN = re.compile(r"^(rcfg|gcfg|scfg)_[0-9a-f]{16}$")

_RESERVED_ENVELOPE_KEYS = frozenset({"schema", "records"})


def canonical_json(obj: object) -> str:
    """Canonical JSON text of *obj* (D-01): sorted keys, compact separators, non-ASCII kept as is (F-21)."""
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def config_fingerprint(prefix: str, obj: object) -> str:
    """Return ``prefix + sha256(canonical_json(obj))[:16]`` for one of ``rcfg_``, ``gcfg_``, ``scfg_`` (D-01)."""
    if prefix not in FINGERPRINT_PREFIXES:
        raise ValueError(f"unknown fingerprint prefix {prefix!r}; expected one of {list(FINGERPRINT_PREFIXES)}")
    digest = hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()
    return prefix + digest[:16]


class MetricRecord(BaseModel):
    """One published number with everything a reader needs to judge it (``metric-record/1.0``, D-49).

    All 19 fields are required; the nullable ones are explicit ``None`` values, never omissions.
    """

    model_config = ConfigDict(extra="forbid")

    metric: str = Field(min_length=1)
    metric_family: str
    value: float | None = Field(allow_inf_nan=False)
    reason: str | None
    ci95: tuple[float, float] | None
    ci_method: str | None
    n_items: int | None = Field(ge=0)
    n_groups: int | None = Field(ge=0)
    unit: str = Field(min_length=1)
    split: str = Field(min_length=1)
    lang: str | None
    system_or_condition: str | None
    intent: str | None
    category: str | None
    evaluator: str | None
    honesty_level: str
    honesty_note: str | None
    m1_provenance: str | None
    test_access_count: int = Field(ge=0)

    @field_validator("metric_family")
    @classmethod
    def _family_known(cls, value: str) -> str:
        if value not in METRIC_FAMILIES:
            raise ValueError(f"metric_family must be one of {list(METRIC_FAMILIES)}, got {value!r}")
        return value

    @field_validator("honesty_level")
    @classmethod
    def _honesty_known(cls, value: str) -> str:
        if value not in HONESTY_LEVELS:
            raise ValueError(f"honesty_level must be one of {list(HONESTY_LEVELS)}, got {value!r}")
        return value

    @field_validator("ci95")
    @classmethod
    def _ci_finite_and_ordered(cls, value: tuple[float, float] | None) -> tuple[float, float] | None:
        if value is None:
            return None
        low, high = value
        if not (_finite(low) and _finite(high)):
            raise ValueError("ci95 bounds must be finite")
        if low > high:
            raise ValueError("ci95 lower bound exceeds the upper bound")
        return value

    @model_validator(mode="after")
    def _undefined_values_carry_a_reason(self) -> "MetricRecord":
        if self.value is None and not (self.reason and self.reason.strip()):
            raise ValueError("a record with value None requires a non-empty reason")
        if self.ci95 is not None and not (self.ci_method and self.ci_method.strip()):
            raise ValueError("a record with ci95 requires a ci_method")
        return self


def _finite(number: float) -> bool:
    return number == number and number not in (float("inf"), float("-inf"))


def metric_record(**fields: Any) -> dict[str, Any]:
    """Validate *fields* and return the JSON-ready ``metric-record/1.0`` row (``schema`` included)."""
    return _row(validate_metric_record(fields))


def validate_metric_record(mapping: Mapping[str, Any]) -> MetricRecord:
    """Return the :class:`MetricRecord` for *mapping*; ``schema`` may be present and must match."""
    data = dict(mapping)
    schema = data.pop("schema", METRIC_RECORD_SCHEMA)
    if schema != METRIC_RECORD_SCHEMA:
        raise ValueError(f"unsupported metric record schema {schema!r}; expected {METRIC_RECORD_SCHEMA!r}")
    return MetricRecord.model_validate(data)


def _row(record: MetricRecord) -> dict[str, Any]:
    row: dict[str, Any] = {"schema": METRIC_RECORD_SCHEMA}
    row.update(record.model_dump(mode="json"))
    return row


def write_metrics_file(path: Path | str, records: Iterable[Mapping[str, Any] | MetricRecord], **blocks: Any) -> Path:
    """Write the one Phase 17 metrics envelope to *path* atomically and return the path.

    Every row is validated first; one invalid row writes nothing. ``blocks`` are family blocks such as
    ``language_adherence`` or ``comparisons`` and may not shadow ``schema`` or ``records``.
    """
    clash = sorted(_RESERVED_ENVELOPE_KEYS & set(blocks))
    if clash:
        raise ValueError(f"family blocks may not use the reserved keys {clash}")
    rows = [
        _row(item if isinstance(item, MetricRecord) else validate_metric_record(item)) for item in records
    ]
    payload: dict[str, Any] = {"schema": METRICS_FILE_SCHEMA, "records": rows}
    payload.update(blocks)
    text = json.dumps(payload, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=target.name + ".", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, target)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass
        raise
    return target


def read_metrics_file(path: Path | str) -> list[MetricRecord]:
    """Return the validated rows of a metrics file; a wrong envelope or an invalid row raises ``ValueError``."""
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"metrics file is not valid JSON: {exc}") from exc
    if not isinstance(payload, dict) or payload.get("schema") != METRICS_FILE_SCHEMA:
        raise ValueError(f"metrics file schema must be {METRICS_FILE_SCHEMA!r}")
    rows = payload.get("records")
    if not isinstance(rows, list):
        raise ValueError("metrics file has no 'records' list")
    try:
        return [validate_metric_record(row) for row in rows]
    except ValidationError as exc:
        raise ValueError(f"invalid metric record: {exc}") from exc
