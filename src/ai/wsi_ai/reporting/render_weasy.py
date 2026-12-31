"""WeasyPrint report renderer behind the ``ReportRenderer`` protocol (Phase 15, D-46, D-47, D-48).

Worker-only. WeasyPrint and Jinja2 are imported lazily inside
:meth:`WeasyPrintRenderer.render`, never at module import, so the API
process stays free of both (import-guard tested).

C1 probe outcome (recorded here and in 15-03-SUMMARY.md): WeasyPrint 70.x
supports ``HTML(string=…, base_url=None, url_fetcher=…)`` and ``write_pdf()``
and serves ``data:`` URLs through the default fetcher, but ``string-set``
with ``attr()`` in a margin box does **not** reach the extracted text. The
documented fallback is used instead: the two footer lines and the synthetic
watermark render as ``position: running(…)`` elements referenced from the
margin boxes via ``element(…)`` — verified per-page with live
``counter(page)``/``counter(pages)`` on a 3-page probe. No report text is
interpolated into CSS: every dynamic string travels through Jinja
autoescaping in the HTML flow.
"""

from __future__ import annotations

import hashlib
import logging
import re
import time
from importlib import resources
from typing import Any

from wsi_ai.reporting.fetcher import make_url_fetcher
from wsi_ai.reporting.fonts import font_face_css, verify_fonts
from wsi_ai.reporting.formatting import format_percent, to_noto_covered
from wsi_ai.reporting.renderer import RenderedPdf, ReportAssets, ReportMeta
from wsi_ai.reporting.snapshot import ReportSnapshot
from wsi_ai.workers.errors import ReportAssetRefusedError, ReportRenderFailedError

__all__ = [
    "WeasyPrintRenderer",
    "apply_render_order",
    "answer_view",
    "TEMPLATE_SHA_MISMATCH_NOTE",
    "TEMPLATE_TEXT_KEYS",
]

#: Resolved text keys the Jinja template reads (D-38: the snapshot freezes
#: exactly these; the service and fixture builders share this list).
TEMPLATE_TEXT_KEYS: tuple[str, ...] = (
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
)

logger = logging.getLogger(__name__)

#: Note recorded when the snapshot's template pin differs from this build's.
TEMPLATE_SHA_MISMATCH_NOTE = "template_sha256 differs from this build; rendering anyway"

_NON_DATA_URL = re.compile(r'''(?:src|href)\s*=\s*["'](?!\s*data:)([^"']*)["']''', re.IGNORECASE)

_BADGE_ORDER: tuple[str, ...] = ("crisis", "emergency", "out_of_scope", "safety_edited", "standard_response")


def apply_render_order(blocks: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], bool]:
    """Mirror of the web ``hoistEmergencyFirst`` (D-12, shared cases file).

    The first ``emergency``-variant callout (never the ``urgent-symptoms``
    in-body block) must sit directly after the optional ``synthetic``
    callout, never above it. Returns ``(ordered, moved)``.
    """
    anchor = 1 if blocks and blocks[0].get("variant") == "synthetic" else 0
    index: int | None = None
    for position in range(anchor, len(blocks)):
        block = blocks[position]
        if block.get("variant") == "emergency" and block.get("role") not in ("urgent-symptoms", "urgent_symptoms"):
            index = position
            break
    if index is None or index == anchor:
        return list(blocks), False
    logger.warning("apply_render_order moved an emergency callout after the synthetic callout.")
    ordered = list(blocks)
    moved = ordered.pop(index)
    ordered.insert(anchor, moved)
    return ordered, True


def _segment_markers(segments: list[dict[str, Any]] | None) -> list[dict[str, str]]:
    view: list[dict[str, str]] = []
    for segment in segments or []:
        if segment.get("text") is not None:
            view.append({"text": segment["text"]})
        elif segment.get("cite") is not None:
            numbers = ", ".join(str(n) for n in segment["cite"])
            view.append({"cite": numbers})
        elif segment.get("cite_model"):
            view.append({"model": "M"})
    return view


def _badges_for(answer: dict[str, Any], texts: dict[str, str]) -> list[dict[str, str]]:
    safety = answer.get("safety") or {}
    route = safety.get("route") or {}
    detail = answer.get("outcome_detail")
    outcome = answer.get("outcome")
    key: str | None = None
    if detail == "crisis_template" or route.get("category") == "self_harm":
        key = "crisis"
    elif route.get("urgent_first") or detail == "urgent_template":
        key = "emergency"
    elif outcome == "refused":
        key = "out_of_scope"
    elif outcome == "repaired":
        key = "safety_edited"
    elif outcome == "fallback":
        key = "standard_response"
    badges: list[dict[str, str]] = []
    if key is not None and key in _BADGE_ORDER:
        badges.append(
            {
                "key": key,
                "label": texts.get(f"badges.{key}.label", key),
                "description": texts.get(f"badges.{key}.description", ""),
            }
        )
    if answer.get("synthetic"):
        badges.append(
            {
                "key": "synthetic",
                "label": texts.get("badges.synthetic.label", "Synthetic"),
                "description": texts.get("badges.synthetic.description", ""),
            }
        )
    return badges


def answer_view(answer: dict[str, Any], texts: dict[str, str]) -> dict[str, Any]:
    """Ordered blocks plus badges for one answer (D-47 contract order)."""
    ordered, _ = apply_render_order(list(answer.get("blocks") or []))
    blocks: list[dict[str, Any]] = []
    for block in ordered:
        rows = [block.get("segments")] if block.get("segments") is not None else (block.get("items") or [])
        blocks.append(
            {
                "title": block.get("title"),
                "type": block.get("type"),
                "variant": block.get("variant"),
                "role": block.get("role"),
                "rows": [_segment_markers(row) for row in rows],
            }
        )
    rules: list[str] = []
    for applied in ((answer.get("safety") or {}).get("rules_applied") or []):
        message = texts.get(f"rule_messages.{applied.get('message_key')}")
        rules.append(message or texts.get("badges.safety_edited.description", ""))
    return {"badges": _badges_for(answer, texts), "blocks": blocks, "rules": rules}


def template_sha256() -> str:
    """sha256 of the packaged Jinja template (recorded in provenance)."""
    template_dir = resources.files("wsi_ai.reporting") / "templates"
    return hashlib.sha256((template_dir / "report.html.j2").read_bytes()).hexdigest()


class WeasyPrintRenderer:
    """The single report renderer (D-46)."""

    renderer_id = "weasyprint"

    def render(self, doc: ReportSnapshot, assets: ReportAssets, meta: ReportMeta) -> RenderedPdf:
        from jinja2 import Environment, FileSystemLoader, StrictUndefined

        started = time.monotonic()
        try:
            template_dir = resources.files("wsi_ai.reporting") / "templates"
            environment = Environment(
                loader=FileSystemLoader(str(template_dir)),
                autoescape=True,
                undefined=StrictUndefined,
            )
            environment.filters["percent"] = lambda value: format_percent(value, doc.language)
            environment.filters["noto"] = to_noto_covered
            template = environment.get_template("report.html.j2")
            font_set = verify_fonts()
            snapshot = doc.model_dump(mode="json")
            texts: dict[str, str] = dict(snapshot["texts"]["resolved"])
            insight_answer = snapshot["insight"]["answer"] if snapshot["insight"]["included"] else None
            context = {
                "doc": snapshot,
                "lang": doc.language,
                "t": texts,
                "assets": {
                    "overview_original": assets.overview_original,
                    "overview_heatmap": assets.overview_heatmap,
                    "top_patches": list(assets.top_patches),
                },
                "meta": {"report_id": meta.report_id, "created_at_utc": meta.created_at_utc},
                "insight_view": answer_view(insight_answer, texts) if insight_answer else None,
                "qa_views": [
                    {
                        "question_text": entry["question_text"],
                        "suggested_key": entry.get("suggested_key"),
                        "view": answer_view(entry["answer"], texts),
                    }
                    for entry in snapshot["qa"]
                ],
                "cited": [entry for entry in snapshot["references"] if entry["cited"]],
                "not_cited": [entry for entry in snapshot["references"] if not entry["cited"]],
            }
            html = template.render(context)
        except ImportError:
            raise
        except Exception as exc:
            raise ReportRenderFailedError(f"report template failed: {type(exc).__name__}.") from exc
        refused = _NON_DATA_URL.search(html)
        if refused is not None:
            raise ReportAssetRefusedError("report HTML references a non-data: asset.")
        try:
            from weasyprint import CSS, HTML
            from weasyprint.text.fonts import FontConfiguration

            # One configuration for the stylesheet and the render: without it WeasyPrint ignores @font-face and uses
            # whatever the system has.
            font_config = FontConfiguration()
            base_css = CSS(
                filename=str(resources.files("wsi_ai.reporting") / "templates" / "report.css")
            )
            fonts_css = CSS(string=font_face_css(font_set), font_config=font_config)
            document = HTML(string=html, base_url=None, url_fetcher=make_url_fetcher()).render(
                stylesheets=[fonts_css, base_css], font_config=font_config
            )
            pages = len(document.pages)
            pdf_bytes = bytes(document.write_pdf())
        except ReportAssetRefusedError:
            raise
        except ImportError:
            raise
        except Exception as exc:
            raise ReportRenderFailedError(f"report render failed: {type(exc).__name__}.") from exc
        if not pdf_bytes.startswith(b"%PDF-"):
            raise ReportRenderFailedError("report render produced no PDF header.")
        render_ms = int((time.monotonic() - started) * 1000)
        return RenderedPdf(pdf_bytes=pdf_bytes, pages=max(pages, 1), render_ms=render_ms)
