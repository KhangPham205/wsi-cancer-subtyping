"""``report_pdf`` runner checks (Phase 15, D-52, D-53, D-54, D-55).

Covers: publish pdf plus render.json with a completed row and no tmp
leftovers, stale slide failing ``stale_inference``, tampered snapshot failing
``report_snapshot_invalid``, missing weasyprint giving
``report_renderer_unavailable``, trained-stale snapshots failing
``inference_pipeline_stale`` with nothing published, synthetic plus
test-mode exemption, and the torch-free worker subprocess line (D-55).
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from wsi_ai.generation.answer_contract import AnswerContract
from wsi_ai.generation.safety_texts import load_text_set, load_texts
from wsi_ai.inference.synthetic_fixture import write_synthetic_inference
from wsi_ai.reporting.job import REPORT_STAGES, run_report_pdf_job
from wsi_ai.reporting.snapshot import (
    ReportSnapshot,
    assemble_snapshot,
    content_sha256,
    derive_report_id,
)
from wsi_ai.slide_identity import slide_file_version
from wsi_ai.visualization.heatmap import legend
from wsi_ai.workers.assistant_store import AssistantStore
from wsi_ai.workers.errors import (
    InferencePipelineStaleError,
    ReportRendererUnavailableError,
    ReportSnapshotInvalidError,
    StaleSlideError,
)

SAFETY = load_text_set("safety_texts")
REPORT_UI = load_text_set("report_ui")

RESOLVED_KEYS = [
    "report.title", "report.subtitle_en", "report.badge", "report.generated_at",
    "report.language_review_note", "report.footer.page", "report.footer.of",
    "report.footer.not_diagnostic", "report.section.slide", "report.section.top_patches",
    "report.section.screening", "report.section.model_card", "report.section.insight",
    "report.section.qa", "report.section.references", "report.section.provenance",
    "report.qa.user_question", "report.qa.ai_reply",
    "report.insight_unavailable.llm_unavailable", "report.insight_unavailable.index_unavailable",
    "report.insight_unavailable.not_generated", "report.references.not_cited",
    "report.provenance.llm_model", "report.provenance.index_version",
    "report.provenance.kg_version", "report.provenance.ruleset_version",
    "report.provenance.router_version", "report.provenance.texts_version",
    "report.provenance.generated_at", "report.provenance.data_acknowledgement",
    "badges.safety_edited.label", "badges.safety_edited.description",
    "badges.standard_response.label", "badges.standard_response.description",
    "badges.out_of_scope.label", "badges.out_of_scope.description",
    "badges.emergency.label", "badges.emergency.description",
    "badges.crisis.label", "badges.crisis.description",
    "badges.synthetic.label", "badges.synthetic.description",
    "evidence.fixture_warning", "evidence.grounding_only",
    "about.nci_credit", "about.cdc_statement", "about.ogl_statement",
    "banner", "closing_statement", "synthetic_watermark",
    "heatmap_caption", "heatmap_note", "attribution.original_language",
]


def _slide(path: Path) -> Path:
    import numpy as np
    import tifffile

    path.parent.mkdir(parents=True, exist_ok=True)

    arr = (np.mgrid[0:512, 0:512].sum(axis=0) % 255).astype("uint8")
    rgb = np.stack([arr, arr, arr], axis=-1)
    with tifffile.TiffWriter(str(path)) as tif:
        tif.write(rgb, photometric="rgb", tile=(256, 256))
        tif.write(rgb[::2, ::2], photometric="rgb", tile=(256, 256), subfiletype=1)
    return path


def _answer(answer_id: str, inference_id: str) -> AnswerContract:
    return AnswerContract.model_validate(
        {
            "schema_version": "answer/1.0",
            "answer_id": answer_id,
            "kind": "insight",
            "language": "en",
            "language_review": None,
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
                "sentences_total": 1, "sentences_cited": 0, "sentences_dropped": 0,
                "citation_validation": "not_applicable", "numbers_checked": 0,
                "numbers_grounded": 0, "glossary_terms_checked": 0, "glossary_terms_grounded": 0,
            },
            "provenance": {"inference_id": inference_id, "honesty_level": "SYNTHETIC-TESTED"},
        }
    )


def _resolved() -> dict[str, str]:
    safety = load_texts("en", sets=("safety_texts",))
    ui = load_texts("en", sets=("report_ui",))
    out: dict[str, str] = {}
    for key in RESOLVED_KEYS:
        source = ui if key.split(".")[0] in ("report", "badges", "evidence", "about", "insight", "qa") else safety
        out[key] = source[key]
    return out


def _seeded(tmp_path: Path) -> dict[str, Any]:
    data = tmp_path / "data"
    processed = tmp_path / "processed"
    models = tmp_path / "models"
    slide_path = _slide(data / "slide.tif")
    fixture = write_synthetic_inference(
        slide_path=slide_path, data_dir=data, processed_dir=processed, models_dir=models
    )
    result = json.loads(
        (processed / fixture.slide_id / "inference" / fixture.inference_id / "result.json").read_text()
    )
    return {
        "data": data, "processed": processed, "models": models,
        "slide_path": slide_path, "fixture": fixture, "result": result,
    }


def _assemble(seeded: dict[str, Any], result: dict[str, Any], provenance: str) -> ReportSnapshot:
    from wsi_ai.inference.results import model_confidence

    value, calibrated = model_confidence(result)
    predicted = result["predicted_class"]
    answer = _answer("ins_aaaaaaaaaaaaaaaa", result["inference_id"])
    return assemble_snapshot(
        language="en", synthetic=True, honesty_level="SYNTHETIC-TESTED",
        model_provenance=provenance, language_review=None,
        texts={
            "safety_texts": f"safety_texts.{SAFETY.version}@{SAFETY.sha256[:12]}",
            "report_ui": f"report_ui.{REPORT_UI.version}@{REPORT_UI.sha256[:12]}",
            "resolved": _resolved(),
        },
        slide={
            "slide_id": result["slide_id"], "level0_width": 512, "level0_height": 512,
            "mpp_x": 0.5, "mpp_y": 0.5, "vendor": "synthetic",
        },
        slide_version=result["slide_version"],
        inference_result=result,
        inference_extra={
            "model_weights_sha256_12": "abcdef012345",
            "encoder_ids": ["resnet50_trunc_imagenet"],
            "feature_cache_ids": [result["feature_cache_id"]],
        },
        screening={
            "predicted_class": predicted,
            "class_names": ["LUAD", "LUSC"],
            "class_display_names": {},
            "confidence": {name: float(prob) for name, prob in result["class_probabilities"].items()},
            "predicted_confidence": value,
            "confidence_kind": "calibrated" if calibrated else "uncalibrated",
            "scope_text": "Screening support scope.",
            "honesty_level": "SYNTHETIC-TESTED",
        },
        model_card=None,
        heatmap={
            "available": True, "renderer_version": "heatmap-1.0.0",
            "legend_stops": legend("viridis")["stops"],
            "stats": {"effective_patches": 16, "top10_mass": 0.5},
        },
        top_patches=[
            {"rank": 1, "patch_index": 0, "x_level0": 0, "y_level0": 0,
             "width_level0": 128, "height_level0": 128, "attention": 0.5, "rank_pct": 6.25}
        ],
        top_k=8,
        insight={"included": True, "insight_id": answer.answer_id, "unavailable_reason": None, "answer": answer},
        qa=[], references=[],
        provenance={"renderer": "weasyprint", "renderer_version": None},
    )


def _write_report(seed: dict[str, Any], snapshot: ReportSnapshot, content_sha: str | None = None) -> tuple[str, AssistantStore]:
    from wsi_ai.reporting.paths import report_dir

    store = AssistantStore(seed["processed"].parent / "assistant.sqlite3")
    report_id = derive_report_id(content_sha256(snapshot))
    store.insert_report(
        report_id=report_id, inference_id=snapshot.inference.inference_id,
        slide_id=snapshot.slide.slide_id, language="en",
        content_sha256=content_sha or content_sha256(snapshot),
        synthetic=True, honesty_level="SYNTHETIC-TESTED",
    )
    directory = report_dir(seed["processed"], snapshot.slide.slide_id, report_id)
    directory.mkdir(parents=True, exist_ok=True)
    envelope = {
        "schema_version": "report-file/1.0", "report_id": report_id,
        "content_sha256": content_sha or content_sha256(snapshot),
        "content": snapshot.model_dump(mode="json"),
    }
    (directory / "report.json").write_bytes(json.dumps(envelope, ensure_ascii=False).encode("utf-8"))
    return report_id, store


def _spec(seed: dict[str, Any], report_id: str, **overrides: Any) -> dict[str, Any]:
    fixture = seed["fixture"]
    spec: dict[str, Any] = {
        "kind_version": 1,
        "report_id": report_id,
        "slide_id": fixture.slide_id,
        "inference_id": fixture.inference_id,
        "slide_path": str(seed["slide_path"]),
        "expected_slide_version": slide_file_version(seed["slide_path"]),
        "processed_dir": str(seed["processed"]),
        "extraction_dir": str(seed["processed"] / fixture.slide_id / fixture.extraction_id),
        "assistant_db": str(seed["processed"].parent / "assistant.sqlite3"),
        "top_k": 8,
        "overview_max_px": 1600,
        "pipeline_test_mode": False,
    }
    spec.update(overrides)
    return spec


def test_publish_pdf_and_render_json(tmp_path: Path) -> None:
    seed = _seeded(tmp_path)
    snapshot = _assemble(seed, seed["result"], seed["result"]["model_provenance"])
    report_id, store = _write_report(seed, snapshot)
    stages: list[str] = []

    def _record(stage: str, done: int | None, total: int | None, message: str | None = None) -> None:
        stages.append(stage)

    result = run_report_pdf_job(_spec(seed, report_id), _record)
    assert result["report_id"] == report_id and result["pages"] >= 1
    row = store.get_report(report_id)
    assert row is not None and row["status"] == "completed" and row["pdf_sha256"] == result["pdf_sha256"]
    assert stages == list(REPORT_STAGES)
    directory = seed["processed"] / seed["fixture"].slide_id / "reports" / report_id
    assert (directory / "report.pdf").is_file() and (directory / "render.json").is_file()
    assert not list(directory.glob("*.tmp-*"))
    render_record = json.loads((directory / "render.json").read_text())
    assert render_record["renderer"] == "weasyprint" and render_record["pages"] == result["pages"]
    assert render_record["pdf_sha256"] == result["pdf_sha256"] and render_record["peak_rss_mb"] > 0
    assert "fonts_manifest_sha256" in render_record and "path" not in json.dumps(render_record)


def test_stale_slide_fails_stale_inference(tmp_path: Path) -> None:
    seed = _seeded(tmp_path)
    snapshot = _assemble(seed, seed["result"], seed["result"]["model_provenance"])
    report_id, store = _write_report(seed, snapshot)
    with pytest.raises(StaleSlideError) as caught:
        run_report_pdf_job(_spec(seed, report_id, expected_slide_version="bogus-version"))
    assert caught.value.error_code == "stale_inference"
    assert store.get_report(report_id)["status"] == "failed"
    directory = seed["processed"] / seed["fixture"].slide_id / "reports" / report_id
    assert not (directory / "report.pdf").exists()


def test_tampered_snapshot_fails_snapshot_invalid(tmp_path: Path) -> None:
    seed = _seeded(tmp_path)
    snapshot = _assemble(seed, seed["result"], seed["result"]["model_provenance"])
    report_id, store = _write_report(seed, snapshot, content_sha="0" * 64)
    with pytest.raises(ReportSnapshotInvalidError):
        run_report_pdf_job(_spec(seed, report_id))
    assert store.get_report(report_id)["status"] == "failed"


def test_missing_weasyprint_gives_renderer_unavailable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seed = _seeded(tmp_path)
    snapshot = _assemble(seed, seed["result"], seed["result"]["model_provenance"])
    report_id, store = _write_report(seed, snapshot)
    monkeypatch.setitem(sys.modules, "weasyprint", None)
    with pytest.raises(ReportRendererUnavailableError) as caught:
        run_report_pdf_job(_spec(seed, report_id))
    assert caught.value.error_code == "report_renderer_unavailable"
    assert store.get_report(report_id)["status"] == "failed"


def test_trained_stale_pipeline_fails_with_nothing_published(tmp_path: Path) -> None:
    from wsi_ai.models.checkpoint import PROVENANCE_TRAINED

    seed = _seeded(tmp_path)
    result = dict(seed["result"], model_provenance=PROVENANCE_TRAINED, pipeline_version="1.0.0")
    snapshot = _assemble(seed, result, PROVENANCE_TRAINED)
    report_id, store = _write_report(seed, snapshot)
    with pytest.raises(InferencePipelineStaleError) as caught:
        run_report_pdf_job(_spec(seed, report_id))
    assert caught.value.error_code == "inference_pipeline_stale"
    assert store.get_report(report_id)["status"] == "failed"
    directory = seed["processed"] / seed["fixture"].slide_id / "reports" / report_id
    assert not (directory / "report.pdf").exists() and not (directory / "render.json").exists()


def test_synthetic_and_test_mode_exempt_from_pipeline_recheck(tmp_path: Path) -> None:
    from wsi_ai.inference.results import INFERENCE_PIPELINE_VERSION
    from wsi_ai.models.checkpoint import PROVENANCE_TRAINED

    seed = _seeded(tmp_path)
    synthetic_result = dict(seed["result"], pipeline_version="0.0.0")
    synthetic = _assemble(seed, synthetic_result, synthetic_result["model_provenance"])
    report_id, _ = _write_report(seed, synthetic)
    assert run_report_pdf_job(_spec(seed, report_id))["report_id"] == report_id
    trained_result = dict(seed["result"], model_provenance=PROVENANCE_TRAINED, pipeline_version="0.0.0")
    trained = _assemble(seed, trained_result, PROVENANCE_TRAINED)
    trained_id, _ = _write_report(seed, trained)
    assert run_report_pdf_job(_spec(seed, trained_id, pipeline_test_mode=True))["report_id"] == trained_id
    assert INFERENCE_PIPELINE_VERSION == "1.1.0"


def test_report_pdf_job_subprocess_torch_free(tmp_path: Path) -> None:
    from wsi_ai.workers.job_store import JobStore

    seed = _seeded(tmp_path)
    snapshot = _assemble(seed, seed["result"], seed["result"]["model_provenance"])
    report_id, _ = _write_report(seed, snapshot)
    jobs_db = tmp_path / "jobs.sqlite3"
    store = JobStore(jobs_db)
    record, _ = store.submit("report_pdf", seed["fixture"].slide_id, report_id, _spec(seed, report_id))
    claimed = store.claim_next(["report_pdf"])
    assert claimed is not None and claimed.job_id == record.job_id
    script = (
        "import sys; "
        "from wsi_ai.workers.analysis_worker import main; "
        f"rc = main(['--db', r'{jobs_db}', '--job-id', '{record.job_id}']); "
        "assert rc == 0, rc; "
        "assert 'torch' not in sys.modules, 'torch entered the report worker'; "
        "print('OK')"
    )
    proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=600)
    assert proc.returncode == 0 and "OK" in proc.stdout, (
        f"worker subprocess failed (rc={proc.returncode}):\n{proc.stdout[-2000:]}\n{proc.stderr[-2000:]}"
    )
    assert "torch_loaded=False" in proc.stderr or "torch_loaded=False" in proc.stdout
