"""Report API service: snapshot assembly plus reports history (Phase 15, D-41..D-44).

Locked ``create_report`` order: id validation (404), Phase 10 freshness
(409 ``stale_inference`` inside the helper), the R-47
``require_current_pipeline`` gate **before** selection, snapshot building
and the existing-row lookup (a refused inference gets no row, directory,
job, cache-hit 200 or failed-row resubmission), synthetic refusal (409),
registry lookup (404), selection (422), snapshot build, then the
200-completed / 202-same-job / failed-reset / 202-new branches. Answers are
read only through :meth:`FileAnswerCache.read_answer` with the stored sha
plus contract validation. Phase 15 never compares ``pipeline_version``
itself — the one comparison lives in Phase 14's
:func:`require_current_pipeline` (proven by the 0-hit grep, D-05i).

Every response body passes :func:`wsi_ai.privacy.scan_public_payload`
(fail-closed) with ``download_url`` as the one exempted, asserted name.
"""

from __future__ import annotations

import calendar
import importlib.metadata
import json
import logging
import shutil
import time
import uuid
from pathlib import Path
from typing import Any, Literal

from wsi_ai.generation.answer_contract import AnswerContract
from wsi_ai.generation.safety_texts import load_text_set, load_texts
from wsi_ai.imaging.patch_manifest import atomic_publish_dir, load_patch_manifest
from wsi_ai.inference.results import INFERENCE_ID_PATTERN, model_confidence
from wsi_ai.models.model_registry import ModelNotFoundError
from wsi_ai.privacy import assert_public_payload_clean
from wsi_ai.reporting.fonts import verify_fonts
from wsi_ai.reporting.paths import report_dir, report_pdf_path
from wsi_ai.reporting.references import renumber_citations
from wsi_ai.reporting.render_weasy import TEMPLATE_TEXT_KEYS, template_sha256
from wsi_ai.reporting.renderer import select_renderer
from wsi_ai.reporting.snapshot import (
    ReportSnapshot,
    SnapshotBuildError,
    assemble_snapshot,
    content_sha256,
    derive_report_id,
)
from wsi_ai.visualization.heatmap import (
    HeatmapError,
    check_alignment,
    concentration,
    grid_from_manifest,
    load_inference_attention,
    top_k,
)
from wsi_ai.visualization.heatmap import HEATMAP_RENDERER_VERSION, legend
from wsi_ai.workers.answer_cache import FileAnswerCache, answer_cache_root
from wsi_ai.workers.assistant_store import REPORT_ID_PATTERN, AssistantStore
from wsi_ai.workers.errors import InferencePipelineStaleError
from wsi_ai.workers.pipeline_gate import require_current_pipeline

from app.core.config import Settings
from app.errors import (
    AssistantDisabledError,
    InferenceNotFoundError,
    InferencePipelineStaleHttpError,
    InvalidReportSelectionError,
    ModelUnavailableError,
    ReportBusyError,
    ReportNotFoundError,
    ReportNotReadyError,
    SyntheticModelRefusedError,
)
from app.schemas.analysis import JobInfo
from app.schemas.reports import ReportCreateRequest, ReportInfo
from app.services.analysis_service import AnalysisService, FreshInference, _job_info
from app.services.job_service import JobService
from app.services.screening_service import ScreeningService

logger = logging.getLogger(__name__)

#: Grace window for a queued row with no job yet (D-44; insert→submit is
#: synchronous, so anything older is an orphaned create).
NULL_JOB_GRACE_S = 60.0

_REPORT_FILE_SCHEMA = "report-file/1.0"


class ReportService:
    """R-47-first report creation plus reconciled history (D-41..D-44)."""

    def __init__(
        self,
        settings: Settings,
        analysis: AnalysisService,
        jobs: JobService,
        store: AssistantStore,
        screening: ScreeningService,
        status: Any | None = None,
    ) -> None:
        self.settings = settings
        self.analysis = analysis
        self.jobs = jobs
        self.store = store
        self.screening = screening
        self.status = status
        self.processed_dir = settings.resolved_processed_dir
        # Fail closed at startup on an unknown renderer name (D-46).
        self.renderer_name = select_renderer(settings.report_renderer).renderer_id

    # ------------------------------------------------------------------ entry
    def create_report(self, inference_id: str, req: ReportCreateRequest) -> tuple[ReportInfo, int]:
        """POST: 200 with the completed report or 202 with its job (D-41)."""
        self._require_enabled()
        fresh = self._fresh_or_404(inference_id)
        result = fresh.result
        try:
            require_current_pipeline(result, test_mode=self.settings.pipeline_test_mode)
        except InferencePipelineStaleError as exc:
            raise InferencePipelineStaleHttpError(str(exc)) from exc
        self._check_synthetic(result)
        contract = self._load_contract_or_404(str(result.get("model_id")))
        weights_sha = getattr(contract, "weights_sha256", "") or ""
        if len(weights_sha) < 12 or any(c not in "0123456789abcdef" for c in weights_sha[:12]):
            raise ModelUnavailableError("No completed prediction is available for this slide.")
        insight_id, insight_answer = self._select_insight(fresh, req)
        qa_pairs = self._select_qa(fresh, req)
        snapshot = self._build_snapshot(fresh, req.language, insight_id, insight_answer, qa_pairs, weights_sha[:12])
        report_id = derive_report_id(content_sha256(snapshot))
        row = self.store.get_report(report_id)
        if row is not None and row["status"] == "completed" and self._pdf_path(row).is_file():
            return self._info(row), 200
        if row is not None and row["status"] in ("queued", "running"):
            job = self._active_job(row)
            if job is not None:
                return self._info(row), 202
            row = self._reconcile(row)
            if row is not None and row["status"] in ("queued", "running") and self._active_job(row) is not None:
                return self._info(row), 202
        if row is not None and row["status"] == "failed":
            row = self.store.set_report_status(report_id, "queued", stage=None, job_id=None, error_code=None, error_message=None)
            assert row is not None
        if row is None:
            self._write_report_file(fresh.slide_id, report_id, snapshot)
            row = self.store.insert_report(
                report_id=report_id, inference_id=inference_id, slide_id=fresh.slide_id,
                language=req.language, content_sha256=content_sha256(snapshot),
                synthetic=bool(result.get("model_provenance") == "synthetic_test_fixture")
                or bool(snapshot.synthetic),
                honesty_level=snapshot.honesty_level,
                insight_id=insight_id, insight_included=insight_answer is not None,
                qa_count=len(qa_pairs),
            )
        spec = self._report_spec(fresh, result, report_id, req.language)
        _record, _created = self.jobs.submit("report_pdf", fresh.slide_id, report_id, spec)
        job = self.jobs.latest(report_id)
        row = self.store.set_report_status(report_id, "queued", job_id=job.job_id if job else None)
        assert row is not None
        return self._info(row), 202

    def get_report(self, report_id: str) -> ReportInfo:
        """GET one report, reconciling non-terminal rows first (D-44)."""
        self._require_enabled()
        row = self._row_or_404(report_id)
        row = self._reconcile(row)
        assert row is not None
        return self._info(row)

    def get_pdf_path(self, report_id: str) -> Path:
        """The PDF file, or 409 when the report is not ready (D-59)."""
        self._require_enabled()
        row = self._row_or_404(report_id)
        row = self._reconcile(row)
        assert row is not None
        if row["status"] != "completed" or not self._pdf_path(row).is_file():
            raise ReportNotReadyError(f"Report '{report_id}' is not ready.")
        return self._pdf_path(row)

    def list_reports(self, inference_id: str, language: Literal["en", "vi"] | None = None) -> list[ReportInfo]:
        """Newest-first history, capped at 50 (D-56). A malformed id is a 404, as in ``_fresh_or_404``."""
        self._require_enabled()
        if not isinstance(inference_id, str) or not INFERENCE_ID_PATTERN.fullmatch(inference_id):
            raise InferenceNotFoundError(f"Inference '{inference_id}' not found.")
        rows = self.store.list_reports(inference_id, language=language, limit=50)
        infos: list[ReportInfo] = []
        for row in rows:
            reconciled = self._reconcile(row)
            infos.append(self._info(reconciled if reconciled is not None else row))
        return infos

    def delete_report(self, report_id: str) -> None:
        """DELETE the row plus its directory; 409 while rendering (D-56)."""
        self._require_enabled()
        row = self._row_or_404(report_id)
        if self.jobs.find_active(report_id) is not None:
            raise ReportBusyError(f"Report '{report_id}' is still rendering.")
        latest = self.jobs.latest(report_id)
        if latest is not None and latest.is_active:
            raise ReportBusyError(f"Report '{report_id}' is still rendering.")
        shutil.rmtree(report_dir(self.processed_dir, row["slide_id"], report_id), ignore_errors=True)
        self.store.delete_report(report_id)

    # ------------------------------------------------------------------ gates
    def _require_enabled(self) -> None:
        if not self.settings.assistant_enabled:
            raise AssistantDisabledError("AI Insight is disabled on this server.")

    def _fresh_or_404(self, inference_id: str) -> FreshInference:
        if not isinstance(inference_id, str) or not INFERENCE_ID_PATTERN.fullmatch(inference_id):
            raise InferenceNotFoundError(f"Inference '{inference_id}' not found.")
        return self.analysis.require_fresh_inference(inference_id)

    def _row_or_404(self, report_id: str) -> dict[str, Any]:
        if not isinstance(report_id, str) or not REPORT_ID_PATTERN.fullmatch(report_id):
            raise ReportNotFoundError(f"Report '{report_id}' not found.")
        row = self.store.get_report(report_id)
        if row is None:
            raise ReportNotFoundError(f"Report '{report_id}' not found.")
        return row

    def _check_synthetic(self, result: dict[str, Any]) -> None:
        if result.get("model_provenance") == "synthetic_test_fixture" and not self.settings.allow_synthetic_models:
            raise SyntheticModelRefusedError("This result is a synthetic test fixture, not a real prediction.")

    def _load_contract_or_404(self, model_id: str) -> Any:
        try:
            return self.analysis.model_registry.load_contract(model_id)
        except ModelNotFoundError as exc:
            raise ModelUnavailableError("No completed prediction is available for this slide.") from exc

    # --------------------------------------------------------------- selection
    def _cache(self, slide_id: str) -> FileAnswerCache:
        return FileAnswerCache(answer_cache_root(self.processed_dir, slide_id))

    def _read_answer(self, slide_id: str, answer_id: str, expected_sha256: str | None) -> AnswerContract | None:
        if not expected_sha256:
            return None
        return self._cache(slide_id).read_answer(answer_id, expected_sha256=expected_sha256)

    def _select_insight(
        self, fresh: FreshInference, req: ReportCreateRequest
    ) -> tuple[str | None, AnswerContract | None]:
        inference_id = fresh.result["inference_id"]
        if req.insight_id is not None:
            row = self.store.get_insight(req.insight_id)
            if (
                row is None or row["status"] != "completed"
                or row["inference_id"] != inference_id or row["language"] != req.language
            ):
                raise InvalidReportSelectionError(f"Insight '{req.insight_id}' cannot be used in this report.")
            answer = self._read_answer(fresh.slide_id, row["insight_id"], row.get("answer_sha256"))
            if answer is None or answer.provenance.inference_id != inference_id:
                raise InvalidReportSelectionError(f"Insight '{req.insight_id}' cannot be used in this report.")
            return row["insight_id"], answer
        latest = self.store.latest_insight(inference_id, req.language)
        if latest is not None and latest["status"] == "completed":
            answer = self._read_answer(fresh.slide_id, latest["insight_id"], latest.get("answer_sha256"))
            if answer is not None and answer.provenance.inference_id == inference_id:
                return latest["insight_id"], answer
        return None, None

    def _unavailable_reason(self, language: str) -> str:
        if self.status is not None:
            try:
                reasons = self.status.snapshot(language).get("reasons", [])
            except Exception:
                reasons = []
            if "llm_unavailable" in reasons:
                return "llm_unavailable"
            if "index_unavailable" in reasons:
                return "index_unavailable"
        return "not_generated"

    def _select_qa(
        self, fresh: FreshInference, req: ReportCreateRequest
    ) -> list[dict[str, Any]]:
        inference_id = fresh.result["inference_id"]
        if req.qa_ids is not None and len(req.qa_ids) == 0:
            return []
        pairs: list[dict[str, Any]] = []
        if req.qa_ids is None:
            conversation = self.store.find_conversation(inference_id, req.language)
            if conversation is None:
                return []
            turns = [turn for turn in self.store.turns(conversation["conversation_id"]) if turn["status"] == "completed"]
            wanted = turns[: self.settings.report_max_qa_pairs]
        else:
            wanted = []
            for qa_id in req.qa_ids[: self.settings.report_max_qa_pairs]:
                turn = self.store.get_turn(qa_id)
                if turn is None or turn["status"] != "completed":
                    raise InvalidReportSelectionError(f"Question '{qa_id}' cannot be used in this report.")
                conversation = self.store.get_conversation(turn["conversation_id"])
                if (
                    conversation is None or conversation["inference_id"] != inference_id
                    or conversation["language"] != req.language
                ):
                    raise InvalidReportSelectionError(f"Question '{qa_id}' cannot be used in this report.")
                wanted.append(turn)
        for turn in wanted:
            answer = self._read_answer(fresh.slide_id, turn["answer_id"], turn.get("answer_sha256"))
            if answer is None or answer.provenance.inference_id != inference_id:
                raise InvalidReportSelectionError(f"Question '{turn['qa_id']}' cannot be used in this report.")
            pairs.append(
                {
                    "qa_id": turn["qa_id"],
                    "turn_index": turn["turn_index"],
                    "question_text": turn["question_text"],
                    "suggested_key": turn.get("suggested_key"),
                    "answer": answer,
                }
            )
        return pairs

    # ---------------------------------------------------------------- snapshot
    def _texts(self, language: str) -> tuple[str, str, dict[str, str]]:
        safety = load_text_set("safety_texts")
        report_ui = load_text_set("report_ui")
        merged = load_texts(language, sets=("safety_texts", "assistant_ui", "report_ui"))
        return (
            f"safety_texts.{safety.version}@{safety.sha256[:12]}",
            f"report_ui.{report_ui.version}@{report_ui.sha256[:12]}",
            {key: merged[key] for key in TEMPLATE_TEXT_KEYS},
        )

    def _slide_part(self, fresh: FreshInference) -> dict[str, Any]:
        import openslide

        try:
            osr = openslide.OpenSlide(str(fresh.record.abs_path))
        except Exception as exc:
            raise InvalidReportSelectionError("The slide file cannot be read for this report.") from exc
        try:
            width, height = osr.dimensions
            properties = dict(osr.properties)
        finally:
            osr.close()
        synthetic = fresh.result.get("model_provenance") == "synthetic_test_fixture"
        try:
            mpp_x = float(properties.get("openslide.mpp-x", 0.0) or 0.0)
            mpp_y = float(properties.get("openslide.mpp-y", 0.0) or 0.0)
        except (TypeError, ValueError):
            mpp_x, mpp_y = 0.0, 0.0
        if mpp_x <= 0 or mpp_y <= 0:
            # Synthetic E2E slides carry no MPP metadata; real TCGA slides do.
            mpp_x, mpp_y = 0.5, 0.5
        return {
            "slide_id": fresh.slide_id,
            "level0_width": int(width),
            "level0_height": int(height),
            "mpp_x": mpp_x,
            "mpp_y": mpp_y,
            "vendor": str(properties.get("openslide.vendor", "synthetic" if synthetic else "unknown")),
        }

    def _heatmap_part(self, fresh: FreshInference) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        base: dict[str, Any] = {
            "available": False,
            "renderer_version": HEATMAP_RENDERER_VERSION,
            "legend_stops": legend("viridis")["stops"],
            "stats": None,
        }
        try:
            attention = load_inference_attention(self.processed_dir, fresh.slide_id, fresh.result["inference_id"])
            manifest = load_patch_manifest(fresh.manifest_dir)
            check_alignment(attention, manifest)
            grid_from_manifest(manifest)
        except Exception:
            return base, []
        import numpy as np

        values = np.asarray(attention.attention, dtype=float)
        stats = concentration(values)
        patches: list[dict[str, Any]] = []
        order = [int(i) for i in top_k(values, min(len(values), self.settings.report_top_k))]
        total = len(values)
        for rank, index in enumerate(order, start=1):
            record = manifest.patch_record(index)
            patches.append(
                {
                    "rank": rank,
                    "patch_index": index,
                    "x_level0": int(record.x_level0),
                    "y_level0": int(record.y_level0),
                    "width_level0": int(record.width_level0),
                    "height_level0": int(record.height_level0),
                    "attention": float(values[index]),
                    "rank_pct": round(100.0 * rank / total, 2),
                }
            )
        base["available"] = True
        base["stats"] = {
            "effective_patches": int(round(float(stats["effective_patches"]))),
            "top10_mass": float(stats["top10_mass"]),
        }
        return base, patches

    def _provenance_part(
        self, answers: list[AnswerContract], language: str
    ) -> dict[str, Any]:
        first = answers[0].provenance if answers else None
        safety_version, report_version, _ = self._texts(language)
        try:
            renderer_version: str | None = importlib.metadata.version("weasyprint")
        except Exception:
            renderer_version = None
        try:
            app_version: str | None = importlib.metadata.version("wsi-backend")
        except Exception:
            app_version = None
        return {
            "llm_provider": getattr(first, "llm_provider", None),
            "llm_model": getattr(first, "llm_model", None),
            "llm_model_digest": getattr(first, "llm_model_digest", None),
            "prompt_set_version": getattr(first, "prompt_set_version", None),
            "ruleset_version": getattr(first, "ruleset_version", None),
            "router_version": getattr(first, "router_version", None),
            "glossary_version": getattr(first, "glossary_version", None),
            "texts_versions": {"safety_texts": safety_version, "report_ui": report_version},
            "index_id": getattr(first, "index_version", None),
            "kg_version": getattr(first, "kg_version", None),
            "embedding_model": getattr(first, "embedding_model", None),
            "renderer": "weasyprint",
            "renderer_version": renderer_version,
            "template_sha256": template_sha256(),
            "fonts_manifest_sha256": verify_fonts().manifest_sha256,
            "app_version": app_version,
            "git_commit": None,
        }

    def _build_snapshot(
        self,
        fresh: FreshInference,
        language: str,
        insight_id: str | None,
        insight_answer: AnswerContract | None,
        qa_pairs: list[dict[str, Any]],
        weights_sha12: str,
    ) -> ReportSnapshot:
        result = fresh.result
        safety_ref, report_ref, resolved = self._texts(language)
        body, _etag = self.screening.screening(fresh.result["inference_id"], language)
        prediction = body.get("prediction", {})
        card_summary = (body.get("model_card") or {}).get("summary") or None
        model_card = None
        if card_summary is not None:
            model_card = {
                "model_version": card_summary.get("model_version"),
                "architecture_description": (card_summary.get("architecture") or {}).get("description")
                if isinstance(card_summary.get("architecture"), dict)
                else card_summary.get("architecture_description"),
                "encoders": [
                    entry.get("encoder_id")
                    for entry in card_summary.get("encoders", [])
                    if isinstance(entry, dict) and entry.get("encoder_id")
                ],
                "held_out_test_text": card_summary.get("held_out_test_text"),
                "calibration_method": card_summary.get("calibration_method"),
            }
        heatmap, top_patches = self._heatmap_part(fresh)
        copies, references = renumber_citations(
            insight_answer, [pair["answer"] for pair in qa_pairs]
        )
        new_insight = copies[0] if insight_answer is not None else None
        new_qa = copies[1:] if insight_answer is not None else copies
        qa = [
            {
                "qa_id": pair["qa_id"],
                "turn_index": pair["turn_index"],
                "question_text": pair["question_text"],
                "suggested_key": pair.get("suggested_key"),
                "answer": answer,
            }
            for pair, answer in zip(qa_pairs, new_qa)
        ]
        answers = ([new_insight] if new_insight is not None else []) + list(new_qa)
        try:
            return assemble_snapshot(
                language=language,
                synthetic=bool(result.get("model_provenance") == "synthetic_test_fixture"),
                honesty_level="SYNTHETIC-TESTED"
                if result.get("model_provenance") == "synthetic_test_fixture"
                else "TRAINED-ON-REAL",
                model_provenance=str(result.get("model_provenance")),
                language_review=None if language == "en" else "unverified",
                texts={"safety_texts": safety_ref, "report_ui": report_ref, "resolved": resolved},
                slide=self._slide_part(fresh),
                slide_version=str(result.get("slide_version")),
                inference_result=result,
                inference_extra={
                    "model_weights_sha256_12": weights_sha12,
                    "encoder_ids": result.get("encoder_ids"),
                    "encoder_id": result.get("encoder_id"),
                    "feature_cache_ids": result.get("feature_cache_ids"),
                    "feature_cache_id": result.get("feature_cache_id"),
                },
                screening={
                    "predicted_class": prediction.get("predicted_class"),
                    "class_names": prediction.get("class_names"),
                    "class_display_names": prediction.get("class_display_names") or {},
                    "confidence": prediction.get("confidence"),
                    "predicted_confidence": prediction.get("predicted_confidence"),
                    "confidence_kind": prediction.get("confidence_kind"),
                    "scope_text": body.get("scope_text"),
                    "honesty_level": body.get("honesty_level"),
                },
                model_card=model_card,
                heatmap=heatmap,
                top_patches=top_patches,
                top_k=self.settings.report_top_k,
                insight={
                    "included": new_insight is not None,
                    "insight_id": insight_id,
                    "unavailable_reason": None
                    if new_insight is not None
                    else self._unavailable_reason(language),
                    "answer": new_insight,
                },
                qa=qa,
                references=references,
                provenance=self._provenance_part(answers, language),
            )
        except SnapshotBuildError as exc:
            raise InvalidReportSelectionError(f"Report selection is invalid: {type(exc).__name__}.") from exc

    # ------------------------------------------------------------------ files
    def _write_report_file(self, slide_id: str, report_id: str, snapshot: ReportSnapshot) -> None:
        envelope = {
            "schema_version": _REPORT_FILE_SCHEMA,
            "report_id": report_id,
            "content_sha256": content_sha256(snapshot),
            "content": snapshot.model_dump(mode="json"),
        }
        final_dir = report_dir(self.processed_dir, slide_id, report_id)
        tmp_dir = final_dir.parent / f".{report_id}.tmp-{uuid.uuid4().hex[:8]}"
        tmp_dir.mkdir(parents=True, exist_ok=False)
        try:
            (tmp_dir / "report.json").write_bytes(json.dumps(envelope, ensure_ascii=False).encode("utf-8"))
            atomic_publish_dir(tmp_dir, final_dir)
        except BaseException:
            shutil.rmtree(tmp_dir, ignore_errors=True)
            raise

    def _report_spec(
        self, fresh: FreshInference, result: dict[str, Any], report_id: str, language: str
    ) -> dict[str, Any]:
        record = fresh.record
        return {
            "kind_version": 1,
            "report_id": report_id,
            "slide_id": fresh.slide_id,
            "inference_id": result["inference_id"],
            "slide_path": str(record.abs_path),
            "expected_slide_version": str(self.analysis.registry.file_version(record.abs_path)),
            "processed_dir": str(self.processed_dir.resolve()),
            "extraction_dir": str(fresh.manifest_dir.resolve()),
            "assistant_db": str(self.settings.assistant_db_path.resolve()),
            "top_k": self.settings.report_top_k,
            "overview_max_px": self.settings.report_overview_max_px,
            "pipeline_test_mode": self.settings.pipeline_test_mode,
            "renderer": self.renderer_name,
            "language": language,
        }

    # -------------------------------------------------------------- reconcile
    @staticmethod
    def _young(created_at: Any) -> bool:
        try:
            stamp = calendar.timegm(time.strptime(str(created_at), "%Y-%m-%dT%H:%M:%SZ"))
        except (ValueError, TypeError):
            return False
        return 0.0 <= time.time() - stamp < NULL_JOB_GRACE_S

    def _active_job(self, row: dict[str, Any]) -> Any | None:
        if row.get("job_id"):
            job = self.jobs.get(row["job_id"])
            return job if job is not None and job.is_active else None
        return self.jobs.find_active(row["report_id"])

    def _reconcile(self, row: dict[str, Any]) -> dict[str, Any] | None:
        if row["status"] not in ("queued", "running"):
            return row
        job = self._active_job(row)
        if job is not None:
            return row
        if row.get("job_id") is None and self._young(row.get("created_at")):
            return row
        if row.get("job_id"):
            job = self.jobs.get(row["job_id"])
        else:
            job = self.jobs.latest(row["report_id"])
        if job is not None and job.status == "completed" and self._pdf_path(row).is_file():
            render_file = report_dir(self.processed_dir, row["slide_id"], row["report_id"]) / "render.json"
            try:
                render_record = json.loads(render_file.read_bytes().decode("utf-8"))
                completed = self.store.complete_report(
                    row["report_id"], pages=int(render_record["pages"]),
                    pdf_bytes=int(render_record["pdf_bytes"]), pdf_sha256=str(render_record["pdf_sha256"]),
                    render_ms=int(render_record["render_ms"]), renderer=str(render_record.get("renderer", "weasyprint")),
                )
                return completed if completed is not None else row
            except (OSError, ValueError, KeyError):
                pass
        code = (job.error_code if job is not None else None) or "worker_crashed"
        message = job.error_message if job is not None and job.error_message else code
        failed = self.store.set_report_status(row["report_id"], "failed", error_code=code, error_message=message)
        return failed if failed is not None else row

    # ------------------------------------------------------------------ views
    def _pdf_path(self, row: dict[str, Any]) -> Path:
        return report_pdf_path(self.processed_dir, row["slide_id"], row["report_id"])

    def _job_view(self, row: dict[str, Any]) -> Any | None:
        if row.get("job_id"):
            job = self.jobs.get(row["job_id"])
            return _job_info(job) if job is not None else None
        job = self.jobs.latest(row["report_id"])
        return _job_info(job) if job is not None else None

    def _info(self, row: dict[str, Any]) -> ReportInfo:
        completed_pdf = row["status"] == "completed" and self._pdf_path(row).is_file()
        info = ReportInfo(
            report_id=row["report_id"],
            inference_id=row["inference_id"],
            slide_id=row["slide_id"],
            language=row["language"],
            status=row["status"],
            stage=row.get("stage"),
            job=self._job_view(row),
            pages=row.get("pages"),
            pdf_bytes=row.get("pdf_bytes"),
            pdf_sha256=row.get("pdf_sha256"),
            content_sha256=row["content_sha256"],
            synthetic=bool(row.get("synthetic")),
            honesty_level=row.get("honesty_level"),
            insight_included=bool(row.get("insight_included")),
            qa_count=int(row.get("qa_count") or 0),
            created_at=row.get("created_at"),
            finished_at=row.get("finished_at"),
            error={"code": row["error_code"], "message": row.get("error_message") or row["error_code"]}
            if row["status"] == "failed"
            else None,
            download_url=f"/api/reports/{row['report_id']}/pdf" if completed_pdf else None,
        )
        body = info.model_dump(mode="json")
        assert body["download_url"] in (None, f"/api/reports/{row['report_id']}/pdf")
        assert_public_payload_clean(body, url_fields={"download_url"})
        return info
