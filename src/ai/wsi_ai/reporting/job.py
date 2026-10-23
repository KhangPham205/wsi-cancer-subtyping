"""The ``report_pdf`` cpu-lane runner (Phase 15, D-52, D-53, D-54, D-55).

Dispatched by Phase 14's registry as
``wsi_ai.reporting.job:run_report_pdf_job`` (lane ``cpu``, priority 10,
``dedup_key = report_id``). Five stages run through the ``(stage, i, 5)``
progress shape and mirror into the reports row. Torch is never imported here:
the runner only touches stdlib, pydantic, Pillow/OpenSlide (inside
:mod:`assets`) and WeasyPrint (inside :mod:`render_weasy`); Phase 14's
``sys.modules``-guarded CUDA release owns the ``torch_loaded=False`` log
line (D-55).
"""

from __future__ import annotations

import json
import logging
import os
import time
import uuid
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from wsi_ai.reporting.snapshot import (
    ReportSnapshot,
    SnapshotBuildError,
    content_sha256,
)
from wsi_ai.workers.errors import ReportSnapshotInvalidError

__all__ = ["run_report_pdf_job", "REPORT_STAGES"]

logger = logging.getLogger(__name__)

#: The five D-53 stages, reported as ``(stage, i, 5)``.
REPORT_STAGES: tuple[str, ...] = (
    "loading_snapshot",
    "rendering_images",
    "rendering_pdf",
    "verifying",
    "publishing",
)


def _emit(progress: Callable[..., None] | None, stage: str) -> None:
    if progress is None:
        return
    index = REPORT_STAGES.index(stage) + 1
    try:
        progress(stage, index, len(REPORT_STAGES))
    except TypeError:
        try:
            progress(stage, index, len(REPORT_STAGES), None)
        except TypeError:
            pass


def _peak_rss_mb() -> float:
    import resource

    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)


def run_report_pdf_job(
    spec: Mapping[str, Any], progress: Callable[..., None] | None = None
) -> dict[str, Any]:
    """Run one report render; return ``{report_id, pages, pdf_bytes, pdf_sha256, render_ms}`` (D-52)."""
    from wsi_ai.workers.assistant_store import AssistantStore

    for key in (
        "kind_version", "report_id", "slide_id", "inference_id", "slide_path",
        "expected_slide_version", "processed_dir", "extraction_dir",
        "assistant_db", "top_k", "overview_max_px", "pipeline_test_mode",
    ):
        if key not in spec:
            raise ReportSnapshotInvalidError(f"report spec misses {key}.")
    if spec.get("kind_version") != 1:
        raise ReportSnapshotInvalidError("unknown report spec kind_version.")
    report_id = str(spec["report_id"])
    store = AssistantStore(Path(str(spec["assistant_db"])))
    store.set_report_status(report_id, "running", stage=REPORT_STAGES[0], job_id=spec.get("_job_id"))
    started = time.monotonic()
    try:
        from wsi_ai.reporting.paths import report_dir, render_json_path, report_json_path, report_pdf_path

        processed_dir = Path(str(spec["processed_dir"]))
        slide_id = str(spec["slide_id"])
        directory = report_dir(processed_dir, slide_id, report_id)

        # -- stage 1: loading_snapshot (re-hash plus the R-47 re-check) ----
        _emit(progress, "loading_snapshot")
        store.set_report_status(report_id, "running", stage=REPORT_STAGES[0])
        try:
            raw = json.loads(report_json_path(processed_dir, slide_id, report_id).read_bytes().decode("utf-8"))
        except (OSError, ValueError) as exc:
            raise ReportSnapshotInvalidError("stored report.json is unreadable.") from exc
        if not isinstance(raw, dict) or raw.get("schema_version") != "report-file/1.0":
            raise ReportSnapshotInvalidError("stored report.json has no report-file/1.0 envelope.")
        try:
            snapshot = ReportSnapshot.model_validate(raw.get("content"))
        except ValueError as exc:
            raise ReportSnapshotInvalidError(f"stored snapshot is invalid: {type(exc).__name__}.") from exc
        if content_sha256(snapshot) != raw.get("content_sha256") or derive_id(snapshot) != report_id:
            raise ReportSnapshotInvalidError("stored snapshot does not re-hash to its report id.")
        from wsi_ai.workers.pipeline_gate import require_current_pipeline

        require_current_pipeline(
            {
                "model_provenance": snapshot.model_provenance,
                "pipeline_version": snapshot.inference.pipeline_version,
            },
            test_mode=bool(spec.get("pipeline_test_mode")),
        )

        # -- stage 2: rendering_images (freshness first) --------------------
        _emit(progress, "rendering_images")
        store.set_report_status(report_id, "running", stage=REPORT_STAGES[1])
        from wsi_ai.slide_identity import slide_file_version
        from wsi_ai.workers.errors import StaleSlideError

        try:
            current_version = slide_file_version(str(spec["slide_path"]))
        except OSError as exc:
            raise StaleSlideError("the slide file is no longer readable.") from exc
        if current_version != str(spec["expected_slide_version"]):
            raise StaleSlideError("the slide file changed after the report was requested.")
        from wsi_ai.generation.safety_texts import load_texts
        from wsi_ai.reporting.assets import render_report_assets

        try:
            watermark = load_texts(snapshot.language, sets=("safety_texts",))["synthetic_watermark"]
        except Exception:
            watermark = None
        assets = render_report_assets(
            snapshot,
            slide_path=str(spec["slide_path"]),
            extraction_dir=str(spec["extraction_dir"]),
            processed_dir=str(processed_dir),
            overview_max_px=int(spec["overview_max_px"]),
            top_k=int(spec["top_k"]),
            watermark=watermark,
        )

        # -- stage 3: rendering_pdf ----------------------------------------
        _emit(progress, "rendering_pdf")
        store.set_report_status(report_id, "running", stage=REPORT_STAGES[2])
        try:
            from wsi_ai.reporting.render_weasy import WeasyPrintRenderer
            from wsi_ai.reporting.renderer import ReportMeta

            rendered = WeasyPrintRenderer().render(
                snapshot, assets,
                ReportMeta(report_id=report_id, created_at_utc=_row_created_at(store, report_id)),
            )
        except ImportError as exc:
            from wsi_ai.workers.errors import ReportRendererUnavailableError

            raise ReportRendererUnavailableError(
                "The PDF renderer is not available in this build."
            ) from exc

        # -- stage 4: verifying (header, pages, sha) ------------------------
        _emit(progress, "verifying")
        store.set_report_status(report_id, "running", stage=REPORT_STAGES[3])
        if not rendered.pdf_bytes.startswith(b"%PDF-") or rendered.pages < 1:
            from wsi_ai.workers.errors import ReportRenderFailedError

            raise ReportRenderFailedError("rendered PDF failed verification.")
        import hashlib

        pdf_sha256 = hashlib.sha256(rendered.pdf_bytes).hexdigest()

        # -- stage 5: publishing (PDF first, row update last) ----------------
        _emit(progress, "publishing")
        store.set_report_status(report_id, "running", stage=REPORT_STAGES[4])
        from wsi_ai.reporting.fonts import verify_fonts
        from wsi_ai.reporting.render_weasy import template_sha256

        render_record = {
            "schema_version": "render/1.0",
            "renderer": "weasyprint",
            "renderer_version": _renderer_version(),
            "render_ms": rendered.render_ms,
            "image_ms": assets.image_ms,
            "pages": rendered.pages,
            "pdf_bytes": len(rendered.pdf_bytes),
            "pdf_sha256": pdf_sha256,
            "peak_rss_mb": _peak_rss_mb(),
            "fonts_manifest_sha256": verify_fonts().manifest_sha256,
            "template_sha256": template_sha256(),
        }
        pdf_tmp = directory / f"report.pdf.tmp-{uuid.uuid4().hex[:8]}"
        json_tmp = directory / f"render.json.tmp-{uuid.uuid4().hex[:8]}"
        try:
            pdf_tmp.write_bytes(rendered.pdf_bytes)
            json_tmp.write_bytes(
                json.dumps(render_record, sort_keys=True, ensure_ascii=False).encode("utf-8")
            )
            os.replace(pdf_tmp, report_pdf_path(processed_dir, slide_id, report_id))
            os.replace(json_tmp, render_json_path(processed_dir, slide_id, report_id))
        finally:
            for leftover in (pdf_tmp, json_tmp):
                try:
                    leftover.unlink()
                except OSError:
                    pass
        store.complete_report(
            report_id, pages=rendered.pages, pdf_bytes=len(rendered.pdf_bytes),
            pdf_sha256=pdf_sha256, render_ms=rendered.render_ms, renderer="weasyprint",
        )
        total_ms = int((time.monotonic() - started) * 1000)
        logger.info("report_pdf job finished report_id=%s pages=%d render_ms=%d", report_id, rendered.pages, total_ms)
        return {
            "report_id": report_id,
            "pages": rendered.pages,
            "pdf_bytes": len(rendered.pdf_bytes),
            "pdf_sha256": pdf_sha256,
            "render_ms": rendered.render_ms,
        }
    except SnapshotBuildError as exc:
        raise ReportSnapshotInvalidError(f"stored snapshot is invalid: {type(exc).__name__}.") from exc
    except Exception as exc:
        from wsi_ai.workers.analysis_worker import classify_error

        code, message = classify_error(exc, torch_free=True)
        try:
            store.set_report_status(report_id, "failed", error_code=code, error_message=message)
        except Exception:
            pass
        raise


def derive_id(snapshot: ReportSnapshot) -> str:
    """The content-addressed id this snapshot hashes to (D-39)."""
    from wsi_ai.reporting.snapshot import derive_report_id

    return derive_report_id(content_sha256(snapshot))


def _row_created_at(store: Any, report_id: str) -> str:
    row = store.get_report(report_id)
    if row is not None and row.get("created_at"):
        return str(row["created_at"])
    import time as _time

    return _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime())


def _renderer_version() -> str | None:
    try:
        import importlib.metadata

        return importlib.metadata.version("weasyprint")
    except Exception:
        return None
