"""Report snapshot identity and binding checks (Phase 15, D-38, D-39).

Covers: key-order independence, ``rep_`` derivation, unhashed row stamps, no
paths or raw output, completed-only binding (other-inference and
other-language answers rejected), empty qa means none, verbatim Phase 6
acknowledgements, ``model_confidence`` agreement, fixture flags carried.
"""

from __future__ import annotations

import json
from typing import Any, Literal

import pytest

from wsi_ai.datasets.tcga_nsclc import GDC_CITATION, TCGA_ACKNOWLEDGEMENT
from wsi_ai.generation.answer_contract import AnswerContract
from wsi_ai.inference.results import model_confidence
from wsi_ai.privacy import scan_public_payload
from wsi_ai.reporting.snapshot import (
    SnapshotBuildError,
    assemble_snapshot,
    canonical_json,
    content_sha256,
    derive_report_id,
)

_FIXTURE_INFERENCE = "inf_0123456789abcdef"
_FIXTURE_SLIDE = "slide_0123456789abcdef"


def _answer(answer_id: str, inference_id: str, language: str) -> AnswerContract:
    return AnswerContract.model_validate(
        {
            "schema_version": "answer/1.0",
            "answer_id": answer_id,
            "kind": "insight",
            "language": language,
            "language_review": None if language == "en" else "unverified",
            "outcome": "generated",
            "outcome_detail": "clean",
            "synthetic": True,
            "blocks": [
                {
                    "block_id": "b00-result",
                    "type": "paragraph",
                    "role": "result",
                    "owner": "code",
                    "variant": None,
                    "title": "Result",
                    "segments": [{"text": "The screening summary notes the finding."}],
                }
            ],
            "evidence": [],
            "safety": {},
            "grounding": {
                "sentences_total": 1,
                "sentences_cited": 0,
                "sentences_dropped": 0,
                "citation_validation": "not_applicable",
                "numbers_checked": 0,
                "numbers_grounded": 0,
                "glossary_terms_checked": 0,
                "glossary_terms_grounded": 0,
            },
            "provenance": {"inference_id": inference_id, "honesty_level": "SYNTHETIC-TESTED"},
        }
    )


def _result(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "inference_id": _FIXTURE_INFERENCE,
        "slide_id": _FIXTURE_SLIDE,
        "pipeline_version": "1.1.0",
        "extraction_id": "ext_0123456789abcdef",
        "model_id": "fixture_model",
        "model_version": "1.0.0",
        "predicted_class": "LUAD",
        "class_probabilities": {"LUAD": 0.75, "LUSC": 0.25},
        "created_at": "2026-10-22T00:00:00Z",
    }
    base.update(overrides)
    return base


def _parts(language: Literal["en", "vi"] = "en", **overrides: Any) -> dict[str, Any]:
    answer = _answer("ins_0123456789abcdef", _FIXTURE_INFERENCE, language)
    parts: dict[str, Any] = {
        "language": language,
        "synthetic": True,
        "honesty_level": "SYNTHETIC-TESTED",
        "model_provenance": "synthetic_test_fixture",
        "language_review": None if language == "en" else "unverified",
        "texts": {
            "safety_texts": "safety_texts.v1@0123456789ab",
            "report_ui": "report_ui.v1@0123456789ab",
            "resolved": {"report.title": "AI Screening Support Report"},
        },
        "slide": {
            "slide_id": _FIXTURE_SLIDE,
            "level0_width": 1024,
            "level0_height": 768,
            "mpp_x": 0.5,
            "mpp_y": 0.5,
            "vendor": "synthetic",
        },
        "slide_version": "size:1:mtime:1:inode:1",
        "inference_result": _result(),
        "inference_extra": {
            "model_weights_sha256_12": "abcdef012345",
            "encoder_ids": ["resnet50_trunc_imagenet"],
            "feature_cache_ids": ["feat_0123456789abcdef"],
        },
        "screening": {
            "predicted_class": "LUAD",
            "class_names": ["LUAD", "LUSC"],
            "class_display_names": {"LUAD": "LUAD", "LUSC": "LUSC"},
            "confidence": {"LUAD": 0.75, "LUSC": 0.25},
            "predicted_confidence": 0.75,
            "confidence_kind": "uncalibrated",
            "scope_text": "Screening support scope.",
            "honesty_level": "SYNTHETIC-TESTED",
        },
        "model_card": {"model_version": "1.0.0", "held_out_test_text": "not yet evaluated"},
        "heatmap": {
            "available": True,
            "renderer_version": "heatmap-1.0.0",
            "legend_stops": ["#000000"] * 9,
            "stats": {"effective_patches": 16, "top10_mass": 0.5},
        },
        "top_patches": [
            {
                "rank": 1, "patch_index": 3, "x_level0": 0, "y_level0": 0,
                "width_level0": 256, "height_level0": 256,
                "attention": 0.9, "rank_pct": 6.25,
            }
        ],
        "top_k": 8,
        "insight": {"included": True, "insight_id": "ins_0123456789abcdef", "unavailable_reason": None, "answer": answer},
        "qa": [],
        "references": [],
        "provenance": {"renderer": "weasyprint", "renderer_version": None},
    }
    parts.update(overrides)
    return parts


def test_content_sha256_independent_of_key_order() -> None:
    first = assemble_snapshot(**_parts())
    reordered = _parts()
    reordered["screening"] = dict(reversed(list(reordered["screening"].items())))
    second = assemble_snapshot(**reordered)
    assert content_sha256(first) == content_sha256(second)


def test_report_id_derived_from_content_sha256() -> None:
    snapshot = assemble_snapshot(**_parts())
    content = content_sha256(snapshot)
    report_id = derive_report_id(content)
    assert report_id.startswith("rep_") and len(report_id) == 20
    assert derive_report_id(content) == report_id
    with pytest.raises(SnapshotBuildError):
        derive_report_id("not-a-sha")


def test_row_timestamps_stay_unhashed() -> None:
    snapshot = assemble_snapshot(**_parts())
    raw = json.loads(canonical_json(snapshot.model_dump(mode="json")).decode("utf-8"))
    assert "generated_at" not in raw and "created_at" not in raw
    assert raw["inference"]["created_at"] == "2026-10-22T00:00:00Z"
    first_id = derive_report_id(content_sha256(snapshot))
    changed_result = _parts()
    changed_result["inference_result"] = _result(created_at="2026-10-23T00:00:00Z")
    changed = assemble_snapshot(**changed_result)
    assert derive_report_id(content_sha256(changed)) != first_id


def test_no_paths_or_raw_output_in_snapshot() -> None:
    snapshot = assemble_snapshot(**_parts())
    text = canonical_json(snapshot.model_dump(mode="json")).decode("utf-8")
    assert "raw_output_text" not in text and "matched_excerpt" not in text
    findings = scan_public_payload(snapshot.model_dump(mode="json"))
    kinds = {finding.kind for finding in findings}
    assert "PATH_LIKE" not in kinds and "TCGA_BARCODE" not in kinds and "GDC_UUID" not in kinds


def test_other_inference_or_language_answers_rejected() -> None:
    wrong_inf = _parts()
    wrong_inf["insight"] = {
        "included": True, "insight_id": "ins_0123456789abcdef",
        "unavailable_reason": None,
        "answer": _answer("ins_0123456789abcdef", "inf_ffffffffffffffff", "en"),
    }
    with pytest.raises(SnapshotBuildError):
        assemble_snapshot(**wrong_inf)
    wrong_lang = _parts()
    wrong_lang["insight"] = {
        "included": True, "insight_id": "ins_0123456789abcdef",
        "unavailable_reason": None,
        "answer": _answer("ins_0123456789abcdef", _FIXTURE_INFERENCE, "vi"),
    }
    with pytest.raises(SnapshotBuildError):
        assemble_snapshot(**wrong_lang)
    wrong_qa = _parts(
        qa=[{
            "qa_id": "qa_0123456789abcdef", "turn_index": 0,
            "question_text": "What tests?", "suggested_key": None,
            "answer": _answer("ans_0123456789abcdef", "inf_ffffffffffffffff", "en"),
        }]
    )
    with pytest.raises(SnapshotBuildError):
        assemble_snapshot(**wrong_qa)


def test_empty_qa_means_none_and_excluded_insight_carries_no_answer() -> None:
    snapshot = assemble_snapshot(**_parts())
    assert snapshot.qa == []
    unavailable = _parts(
        insight={"included": False, "insight_id": None, "unavailable_reason": "not_generated", "answer": None}
    )
    assert assemble_snapshot(**unavailable).insight.included is False
    bad = _parts(
        insight={
            "included": False, "insight_id": None, "unavailable_reason": None,
            "answer": _answer("ins_0123456789abcdef", _FIXTURE_INFERENCE, "en"),
        }
    )
    with pytest.raises(SnapshotBuildError):
        assemble_snapshot(**bad)


def test_acknowledgements_copied_from_phase6_constants() -> None:
    snapshot = assemble_snapshot(**_parts())
    assert snapshot.acknowledgements.tcga_acknowledgement == TCGA_ACKNOWLEDGEMENT
    assert snapshot.acknowledgements.gdc_citation == GDC_CITATION


def test_model_confidence_agrees_with_screening() -> None:
    snapshot = assemble_snapshot(**_parts())
    value, calibrated = model_confidence(_result())
    assert snapshot.model_confidence.value == pytest.approx(value)
    assert snapshot.model_confidence.calibrated is calibrated
    assert snapshot.screening.confidence_kind == ("calibrated" if calibrated else "uncalibrated")
    drifted = _parts()
    drifted["screening"] = {**drifted["screening"], "predicted_confidence": 0.5}
    with pytest.raises(SnapshotBuildError):
        assemble_snapshot(**drifted)


def test_top_patches_capped_and_single_encoder_normalised() -> None:
    many = _parts(top_patches=[{**_parts()["top_patches"][0], "rank": rank} for rank in range(1, 10)])
    with pytest.raises(SnapshotBuildError):
        assemble_snapshot(**many)
    legacy = _parts()
    legacy["inference_extra"] = {
        "model_weights_sha256_12": "abcdef012345",
        "encoder_id": "resnet50_trunc_imagenet",
        "feature_cache_id": "feat_0123456789abcdef",
    }
    snapshot = assemble_snapshot(**legacy)
    assert snapshot.inference.encoder_ids == ["resnet50_trunc_imagenet"]
    assert snapshot.inference.feature_cache_ids == ["feat_0123456789abcdef"]
