"""Report snapshot contract ``report-snapshot/1.0`` plus canonical identity (Phase 15, D-38, D-39).

API-safe: stdlib plus pydantic plus :mod:`wsi_ai.privacy` plus the torch-free
``inference.results`` (``model_confidence``), ``slide_identity`` (id pattern),
``workers.assistant_store`` (id patterns) and ``datasets.tcga_nsclc``
(acknowledgement constants) modules only. Never weasyprint, never torch.

A snapshot holds no timestamps of its own, no paths and no raw LLM output.
The ``generated at`` shown in the PDF is the reports-row ``created_at``,
which is never hashed: :func:`derive_report_id` hashes the canonical content
only.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from wsi_ai.datasets.tcga_nsclc import GDC_CITATION, TCGA_ACKNOWLEDGEMENT
from wsi_ai.generation.answer_contract import AnswerContract
from wsi_ai.inference.results import INFERENCE_ID_PATTERN, model_confidence
from wsi_ai.slide_identity import SLIDE_ID_PATTERN
from wsi_ai.workers.assistant_store import (
    INSIGHT_ID_PATTERN,
    QA_ID_PATTERN,
    REPORT_ID_PATTERN,
)

__all__ = [
    "REPORT_SNAPSHOT_SCHEMA_VERSION",
    "REPORT_ID_SEED",
    "SnapshotBuildError",
    "SnapshotTexts",
    "SnapshotSlide",
    "SnapshotInference",
    "SnapshotScreening",
    "SnapshotModelConfidence",
    "SnapshotModelCard",
    "SnapshotHeatmapStats",
    "SnapshotHeatmap",
    "SnapshotTopPatch",
    "SnapshotInsight",
    "SnapshotQA",
    "SnapshotReference",
    "SnapshotProvenance",
    "SnapshotAcknowledgements",
    "SnapshotLanguages",
    "ReportSnapshot",
    "canonical_json",
    "content_sha256",
    "derive_report_id",
    "assemble_snapshot",
]

#: The snapshot contract version carried in every snapshot and report file.
REPORT_SNAPSHOT_SCHEMA_VERSION = "report-snapshot/1.0"

#: Domain-separation seed for content-addressed ``rep_`` ids (D-39).
REPORT_ID_SEED = b"report/1.0|"

#: Languages a report can be rendered in.
SnapshotLanguages = Literal["en", "vi"]

_SLIDE_VERSION_SHORT_LEN = 12
_HEX12 = re.compile(r"^[0-9a-f]{12}$")


class SnapshotBuildError(ValueError):
    """The snapshot parts fail a cross-binding or agreement check (D-38)."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SnapshotTexts(_Strict):
    """Frozen text pins: ``<set>.<version>@<sha12>`` plus resolved-only keys."""

    safety_texts: str = Field(min_length=1)
    report_ui: str = Field(min_length=1)
    resolved: dict[str, str]


class SnapshotSlide(_Strict):
    slide_id: str = Field(pattern=SLIDE_ID_PATTERN.pattern)
    slide_version_short: str = Field(pattern=_HEX12.pattern)
    level0_width: int = Field(gt=0)
    level0_height: int = Field(gt=0)
    mpp_x: float = Field(gt=0)
    mpp_y: float = Field(gt=0)
    vendor: str = Field(min_length=1)


class SnapshotInference(_Strict):
    inference_id: str = Field(pattern=INFERENCE_ID_PATTERN.pattern)
    pipeline_version: str = Field(min_length=1)
    extraction_id: str = Field(min_length=1)
    model_id: str = Field(min_length=1)
    model_version: str | None = None
    model_weights_sha256_12: str = Field(pattern=_HEX12.pattern)
    encoder_ids: list[str] = Field(min_length=1)
    feature_cache_ids: list[str] = Field(min_length=1)
    created_at: str = Field(min_length=1)


class SnapshotScreening(_Strict):
    """The Phase 10 ``screening/1`` projection for the report language (D-38)."""

    predicted_class: str = Field(min_length=1)
    class_names: list[str] = Field(min_length=2)
    class_display_names: dict[str, str] = Field(default_factory=dict)
    confidence: dict[str, float]
    predicted_confidence: float = Field(ge=0, le=1)
    confidence_kind: Literal["calibrated", "uncalibrated"]
    scope_text: str = Field(min_length=1)
    honesty_level: str | None = None


class SnapshotModelConfidence(_Strict):
    value: float = Field(ge=0, le=1)
    calibrated: bool


class SnapshotModelCard(_Strict):
    """The Phase 10 ``model_card.summary`` fields (D-38)."""

    model_version: str | None = None
    architecture_description: str | None = None
    encoders: list[str] = Field(default_factory=list)
    held_out_test_text: str | None = None
    calibration_method: str | None = None


class SnapshotHeatmapStats(_Strict):
    effective_patches: int = Field(ge=0)
    top10_mass: float = Field(ge=0, le=1)


class SnapshotHeatmap(_Strict):
    available: bool
    layer: Literal["attention"] = "attention"
    norm: Literal["rank"] = "rank"
    top_pct: Literal[100] = 100
    renderer_version: str = Field(min_length=1)
    legend_stops: list[str] = Field(min_length=9, max_length=9)
    stats: SnapshotHeatmapStats | None = None


class SnapshotTopPatch(_Strict):
    rank: int = Field(ge=1)
    patch_index: int = Field(ge=0)
    x_level0: int = Field(ge=0)
    y_level0: int = Field(ge=0)
    width_level0: int = Field(gt=0)
    height_level0: int = Field(gt=0)
    attention: float = Field(ge=0, le=1)
    rank_pct: float = Field(ge=0, le=100)


class SnapshotInsight(_Strict):
    included: bool
    insight_id: str | None = Field(default=None, pattern=INSIGHT_ID_PATTERN.pattern)
    unavailable_reason: Literal["llm_unavailable", "index_unavailable", "not_generated"] | None = None
    answer: AnswerContract | None = None


class SnapshotQA(_Strict):
    qa_id: str = Field(pattern=QA_ID_PATTERN.pattern)
    turn_index: int = Field(ge=0)
    question_text: str = Field(min_length=1)
    suggested_key: str | None = None
    answer: AnswerContract


class SnapshotReference(_Strict):
    n: int = Field(ge=1)
    cited: bool
    fixture: bool
    chunk_id: str = Field(min_length=1)
    doc_id: str | None = None
    source_id: str = Field(min_length=1)
    source_version: str | None = None
    title: str = Field(min_length=1)
    publisher: str = Field(min_length=1)
    year: int | None = None
    section: str | None = None
    citation_text: str | None = None
    url: str | None = None
    licence_id: str = Field(min_length=1)
    licence_label: str = Field(min_length=1)
    language: str | None = None
    credit_line: str = Field(min_length=1)
    translation_notice: str | None = None
    no_endorsement: str | None = None
    as_at: str | None = None


class SnapshotProvenance(_Strict):
    llm_provider: str | None = None
    llm_model: str | None = None
    llm_model_digest: str | None = None
    prompt_set_version: str | None = None
    ruleset_version: str | None = None
    router_version: str | None = None
    glossary_version: str | None = None
    texts_versions: dict[str, str] = Field(default_factory=dict)
    index_id: str | None = None
    kg_version: str | None = None
    embedding_model: str | None = None
    renderer: Literal["weasyprint"] = "weasyprint"
    renderer_version: str | None = None
    template_sha256: str | None = None
    fonts_manifest_sha256: str | None = None
    app_version: str | None = None
    git_commit: str | None = None


class SnapshotAcknowledgements(_Strict):
    tcga_acknowledgement: str = Field(min_length=1)
    gdc_citation: str = Field(min_length=1)


class ReportSnapshot(_Strict):
    schema_version: Literal["report-snapshot/1.0"] = "report-snapshot/1.0"
    language: SnapshotLanguages
    synthetic: bool
    honesty_level: Literal["TRAINED-ON-REAL", "SYNTHETIC-TESTED"]
    model_provenance: str = Field(min_length=1)
    language_review: Literal["reviewed", "unverified"] | None = None
    texts: SnapshotTexts
    slide: SnapshotSlide
    inference: SnapshotInference
    screening: SnapshotScreening
    model_confidence: SnapshotModelConfidence
    model_card: SnapshotModelCard | None = None
    heatmap: SnapshotHeatmap
    top_patches: list[SnapshotTopPatch] = Field(default_factory=list)
    insight: SnapshotInsight
    qa: list[SnapshotQA] = Field(default_factory=list)
    references: list[SnapshotReference] = Field(default_factory=list)
    provenance: SnapshotProvenance = Field(default_factory=SnapshotProvenance)
    acknowledgements: SnapshotAcknowledgements


def _nfc(node: Any) -> Any:
    if isinstance(node, str):
        return unicodedata.normalize("NFC", node)
    if isinstance(node, Mapping):
        return {key: _nfc(value) for key, value in node.items()}
    if isinstance(node, (list, tuple)):
        return [_nfc(value) for value in node]
    return node


def canonical_json(obj: Any) -> bytes:
    """NFC canonical bytes: sorted keys, ``ensure_ascii`` off, ``(,``/``:)`` (D-39)."""
    return json.dumps(
        _nfc(obj), sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")


def content_sha256(snapshot: ReportSnapshot) -> str:
    """sha256 over the canonical snapshot bytes (D-39)."""
    return hashlib.sha256(canonical_json(snapshot.model_dump(mode="json"))).hexdigest()


def derive_report_id(content_sha: str) -> str:
    """Content-addressed ``rep_`` id: ``rep_ + sha256(seed | content)[:16]`` (D-39)."""
    if not isinstance(content_sha, str) or not re.fullmatch(r"[0-9a-f]{64}", content_sha):
        raise SnapshotBuildError("content_sha256 must be 64 hex characters.")
    report_id = "rep_" + hashlib.sha256(REPORT_ID_SEED + content_sha.encode("utf-8")).hexdigest()[:16]
    assert REPORT_ID_PATTERN.fullmatch(report_id) is not None
    return report_id


def _check_answer_binding(
    answer: AnswerContract, *, inference_id: str, language: str, where: str
) -> None:
    if answer.provenance.inference_id != inference_id:
        raise SnapshotBuildError(
            f"{where}: answer {answer.answer_id} belongs to another inference."
        )
    if answer.language != language:
        raise SnapshotBuildError(
            f"{where}: answer {answer.answer_id} is {answer.language}, not {language}."
        )


def assemble_snapshot(
    *,
    language: str,
    synthetic: bool,
    honesty_level: Literal["TRAINED-ON-REAL", "SYNTHETIC-TESTED"],
    model_provenance: str,
    language_review: Literal["reviewed", "unverified"] | None,
    texts: Mapping[str, Any],
    slide: Mapping[str, Any],
    slide_version: str,
    inference_result: Mapping[str, Any],
    inference_extra: Mapping[str, Any],
    screening: Mapping[str, Any],
    model_card: Mapping[str, Any] | None,
    heatmap: Mapping[str, Any],
    top_patches: list[Mapping[str, Any]],
    top_k: int,
    insight: Mapping[str, Any],
    qa: list[Mapping[str, Any]],
    references: list[Mapping[str, Any]],
    provenance: Mapping[str, Any],
) -> ReportSnapshot:
    """Assemble and validate one snapshot from already-filtered parts (D-38).

    Callers pass completed turns only (failed turns never enter a report);
    every included answer must carry this inference id and language, else
    :class:`SnapshotBuildError`. The model confidence is derived from
    ``inference_result`` through :func:`model_confidence` (R-30) and must
    agree with the screening projection's ``predicted_confidence``. The
    acknowledgements are copied from the Phase 6 constants, never passed in.
    """
    if language not in ("en", "vi"):
        raise SnapshotBuildError(f"language must be 'en' or 'vi', got {language!r}.")
    try:
        value, calibrated = model_confidence(inference_result)
    except (KeyError, ValueError, TypeError) as exc:
        raise SnapshotBuildError(f"cannot derive model_confidence: {exc}") from exc
    predicted_confidence = screening.get("predicted_confidence")
    if not isinstance(predicted_confidence, (int, float)) or abs(float(predicted_confidence) - value) > 1e-9:
        raise SnapshotBuildError(
            "screening predicted_confidence disagrees with model_confidence(result)."
        )
    if len(top_patches) > top_k:
        raise SnapshotBuildError(
            f"{len(top_patches)} top patches exceed the cap of {top_k}."
        )
    insight_answer = insight.get("answer")
    if insight.get("included"):
        if not isinstance(insight_answer, AnswerContract):
            raise SnapshotBuildError("an included insight needs its AnswerContract.")
        _check_answer_binding(insight_answer, inference_id=str(inference_result["inference_id"]), language=language, where="insight")
    elif insight_answer is not None:
        raise SnapshotBuildError("an excluded insight must not carry an answer.")
    qa_models: list[dict[str, Any]] = []
    for entry in qa:
        answer = entry.get("answer")
        if not isinstance(answer, AnswerContract):
            raise SnapshotBuildError("every qa pair needs its AnswerContract.")
        _check_answer_binding(answer, inference_id=str(inference_result["inference_id"]), language=language, where=f"qa {entry.get('qa_id')}")
        qa_models.append(dict(entry))
    try:
        slide_short = hashlib.sha256(str(slide_version).encode("utf-8")).hexdigest()[:_SLIDE_VERSION_SHORT_LEN]
    except (TypeError, ValueError) as exc:
        raise SnapshotBuildError(f"cannot hash slide_version: {exc}") from exc
    encoder_ids = inference_extra.get("encoder_ids")
    if encoder_ids is None:
        legacy = inference_extra.get("encoder_id")
        encoder_ids = [legacy] if legacy is not None else []
    feature_cache_ids = inference_extra.get("feature_cache_ids")
    if feature_cache_ids is None:
        legacy_cache = inference_extra.get("feature_cache_id")
        feature_cache_ids = [legacy_cache] if legacy_cache is not None else []
    try:
        return ReportSnapshot(
            language=language,
            synthetic=bool(synthetic),
            honesty_level=honesty_level,
            model_provenance=model_provenance,
            language_review=language_review,
            texts=dict(texts),
            slide={**dict(slide), "slide_version_short": slide_short},
            inference={
                "inference_id": inference_result["inference_id"],
                "pipeline_version": inference_result.get("pipeline_version"),
                "extraction_id": inference_result.get("extraction_id"),
                "model_id": inference_result.get("model_id"),
                "model_version": inference_result.get("model_version"),
                "model_weights_sha256_12": inference_extra.get("model_weights_sha256_12"),
                "encoder_ids": list(encoder_ids),
                "feature_cache_ids": list(feature_cache_ids),
                "created_at": inference_result.get("created_at"),
            },
            screening=dict(screening),
            model_confidence={"value": value, "calibrated": calibrated},
            model_card=dict(model_card) if model_card is not None else None,
            heatmap=dict(heatmap),
            top_patches=[dict(patch) for patch in top_patches],
            insight={
                "included": bool(insight.get("included")),
                "insight_id": insight.get("insight_id"),
                "unavailable_reason": insight.get("unavailable_reason"),
                "answer": insight_answer,
            },
            qa=qa_models,
            references=[dict(reference) for reference in references],
            provenance=dict(provenance),
            acknowledgements={
                "tcga_acknowledgement": TCGA_ACKNOWLEDGEMENT,
                "gdc_citation": GDC_CITATION,
            },
        )
    except SnapshotBuildError:
        raise
    except Exception as exc:
        raise SnapshotBuildError(f"invalid snapshot parts: {exc}") from exc
