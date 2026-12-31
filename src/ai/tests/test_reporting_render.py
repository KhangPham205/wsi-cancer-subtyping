"""Renderer checks on the three committed snapshots (Phase 15, D-47, D-48, D-61, D-62).

Requires WeasyPrint plus poppler: skips with a reason when either is absent,
never fails. Covers title metadata, banner/closing/report_id, appendix plus
per-page footer acknowledgement, citations plus Q&A pairs, the VI probe
round-trip, embedded Noto subsets only, privacy leaks, watermark-iff
synthetic, footer every page, emergency-after-watermark order, web/PDF
parity, section order, no diagnosis wording, the VI subtitle, shared-formatter
confidence strings and the heatmap caption.
"""

from __future__ import annotations

import base64
import io
import json
import shutil
import sys
import subprocess
import os
from pathlib import Path

import pytest

weasyprint = pytest.importorskip("weasyprint")

if shutil.which("pdftotext") is None or shutil.which("pdffonts") is None or shutil.which("pdfinfo") is None:
    pytest.skip("poppler binaries are not installed", allow_module_level=True)

from PIL import Image

from wsi_ai.generation.answer_contract import AnswerContract
from wsi_ai.reporting.pdf_checks import check_report_pdf, pdf_text
from wsi_ai.reporting.renderer import ReportAssets, ReportMeta
from wsi_ai.reporting.render_weasy import WeasyPrintRenderer, apply_render_order
from wsi_ai.reporting.snapshot import ReportSnapshot
from wsi_ai.reporting.text_parity import flatten_answer_text, normalize_for_parity

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "reporting"
VI_PROBE = "Ung th\u01b0 bi\u1ec3u m\u00f4 t\u1ebf b\u00e0o v\u1ea3y \u2014 \u1ec7 \u1edf \u1eef \u1ef9 \u0110"


def _tiny(color: str) -> str:
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), color).save(buffer, format="JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _render(name: str, tmp_path: Path) -> Path:
    raw = json.loads((FIXTURES / name).read_bytes().decode("utf-8"))
    snapshot = ReportSnapshot.model_validate(raw["content"])
    assets = ReportAssets(
        overview_original=_tiny("red"),
        overview_heatmap=_tiny("blue"),
        top_patches=tuple(_tiny("green") for _ in snapshot.top_patches),
        image_ms=1,
    )
    rendered = WeasyPrintRenderer().render(
        snapshot, assets,
        ReportMeta(report_id=raw["report_id"], created_at_utc="2026-10-22T00:00:00Z"),
    )
    assert rendered.pages >= 1 and rendered.pdf_bytes.startswith(b"%PDF-")
    pdf = tmp_path / name.replace(".json", ".pdf")
    pdf.write_bytes(rendered.pdf_bytes)
    return pdf


def _check(name: str, tmp_path: Path, extra: tuple[str, ...] = ()) -> None:
    raw = json.loads((FIXTURES / name).read_bytes().decode("utf-8"))
    pdf = _render(name, tmp_path)
    results = check_report_pdf(pdf, raw, extra_expected=extra)
    assert results == {key: True for key in results}, {key: value for key, value in results.items() if not value}


def test_render_en_passes_every_check(tmp_path: Path) -> None:
    _check("snapshot_en.json", tmp_path)


def test_render_vi_passes_every_check_with_probe(tmp_path: Path) -> None:
    _check("snapshot_vi.json", tmp_path, extra=(VI_PROBE,))


def test_render_synthetic_passes_every_check(tmp_path: Path) -> None:
    _check("snapshot_synthetic.json", tmp_path)


def test_render_with_real_card_architecture_passes_every_check(tmp_path: Path) -> None:
    """A real card architecture line (→ plus a dropout decimal) renders Noto-only and check-clean.

    The committed snapshots carry ``architecture_description: null``; the E2E
    seeded card carries the pinned wording with the ``→`` arrow (uncovered by
    the vendored Noto set) and ``dropout 0.25`` (a hyperparameter, not a
    model-output probability). The renderer transliterates the arrow and the
    two-decimal scan exempts exactly that card-owned string.
    """
    raw = json.loads((FIXTURES / "snapshot_en.json").read_bytes().decode("utf-8"))
    raw["content"]["model_card"]["architecture_description"] = (
        "resnet50_trunc_imagenet (frozen) → gated ABMIL (16/8, dropout 0.25) → linear head"
    )
    snapshot = ReportSnapshot.model_validate(raw["content"])
    assets = ReportAssets(
        overview_original=_tiny("red"),
        overview_heatmap=_tiny("blue"),
        top_patches=tuple(_tiny("green") for _ in snapshot.top_patches),
        image_ms=1,
    )
    rendered = WeasyPrintRenderer().render(
        snapshot, assets,
        ReportMeta(report_id=raw["report_id"], created_at_utc="2026-10-22T00:00:00Z"),
    )
    pdf = tmp_path / "snapshot_real_card.pdf"
    pdf.write_bytes(rendered.pdf_bytes)
    text = normalize_for_parity(pdf_text(pdf))
    assert "→" not in text
    assert "›" in text
    results = check_report_pdf(pdf, raw)
    assert results == {key: True for key in results}, {key: value for key, value in results.items() if not value}


def test_two_decimal_scan_still_catches_non_card_numbers(tmp_path: Path) -> None:
    """The card-architecture exemption is narrow: a two-decimal number anywhere
    else in screening still fails ``no_two_decimal_probabilities``."""
    raw = json.loads((FIXTURES / "snapshot_en.json").read_bytes().decode("utf-8"))
    raw["content"]["model_card"]["architecture_description"] = (
        "resnet50_trunc_imagenet (frozen) → gated ABMIL (16/8, dropout 0.25) → linear head"
    )
    raw["content"]["screening"]["scope_text"] = "Screening support scope with raw score 0.86."
    snapshot = ReportSnapshot.model_validate(raw["content"])
    assets = ReportAssets(
        overview_original=_tiny("red"),
        overview_heatmap=_tiny("blue"),
        top_patches=tuple(_tiny("green") for _ in snapshot.top_patches),
        image_ms=1,
    )
    rendered = WeasyPrintRenderer().render(
        snapshot, assets,
        ReportMeta(report_id=raw["report_id"], created_at_utc="2026-10-22T00:00:00Z"),
    )
    pdf = tmp_path / "snapshot_raw_decimal.pdf"
    pdf.write_bytes(rendered.pdf_bytes)
    results = check_report_pdf(pdf, raw)
    assert results["no_two_decimal_probabilities"] is False
    assert results["fonts_embedded_noto_only"] is True


def test_vi_pdf_carries_subtitle_and_review_note(tmp_path: Path) -> None:
    raw = json.loads((FIXTURES / "snapshot_vi.json").read_bytes().decode("utf-8"))
    text = normalize_for_parity(pdf_text(_render("snapshot_vi.json", tmp_path)))
    assert normalize_for_parity(raw["content"]["texts"]["resolved"]["report.subtitle_en"]) in text
    assert normalize_for_parity(raw["content"]["texts"]["resolved"]["report.language_review_note"]) in text


def test_markup_question_and_title_render_literally(tmp_path: Path) -> None:
    raw = json.loads((FIXTURES / "snapshot_en.json").read_bytes().decode("utf-8"))
    hostile = "<img src=x onerror=alert(1)> javascript:alert(2)"
    raw["content"]["qa"][0]["question_text"] = f"What tests? {hostile}"
    raw["content"]["references"][0]["citation_text"] = f"Citation {hostile}."
    snapshot = ReportSnapshot.model_validate(raw["content"])
    assets = ReportAssets(overview_original=_tiny("red"), overview_heatmap=_tiny("blue"), top_patches=())
    rendered = WeasyPrintRenderer().render(
        snapshot, assets, ReportMeta(report_id=raw["report_id"], created_at_utc="2026-10-22T00:00:00Z")
    )
    pdf = tmp_path / "hostile.pdf"
    pdf.write_bytes(rendered.pdf_bytes)
    text = normalize_for_parity(pdf_text(pdf))
    assert hostile in text
    results = check_report_pdf(pdf, raw)
    assert results["citations"] is True and results["qa_pairs"] is True


def test_emergency_after_watermark_order_from_shared_cases() -> None:
    cases = json.loads(
        (FIXTURES.parent / "reporting" / "render_order_cases.json").read_bytes().decode("utf-8")
    )
    by_name = {case["name"]: case for case in cases["cases"]}
    first = by_name["synthetic-first-then-emergency"]
    ordered, moved = apply_render_order(
        [{"role": block["role"], "variant": block["variant"]} for block in first["blocks"]]
    )
    assert [block["role"] for block in ordered] == first["expected_roles"]
    assert moved is first["moved"]
    second = by_name["insight-urgent-block-untouched"]
    ordered, moved = apply_render_order(
        [{"role": block["role"], "variant": block["variant"]} for block in second["blocks"]]
    )
    assert [block["role"] for block in ordered] == second["expected_roles"]
    assert moved is second["moved"]


def test_web_pdf_parity_on_d06_fixtures(tmp_path: Path) -> None:
    answers_dir = Path(__file__).resolve().parent / ".." / ".." / "frontend" / "src" / "features" / "assistant" / "__fixtures__" / "answers"
    pdfs = {
        "insight_generated_en.json": _render("snapshot_en.json", tmp_path),
        "insight_generated_vi_from_en.json": _render("snapshot_vi.json", tmp_path),
    }
    for fixture_name, pdf in pdfs.items():
        answer = AnswerContract.model_validate_json((answers_dir / fixture_name).read_bytes())
        text = normalize_for_parity(pdf_text(pdf))
        assert flatten_answer_text(answer) in text, fixture_name


def test_vendored_fonts_are_used_without_any_system_font(tmp_path: Path) -> None:
    """The host may have Noto installed, which hid that the bundled files were never loaded (found in a container)."""
    config = tmp_path / "fonts.conf"
    config.write_text(
        '<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "fonts.dtd">'
        f"<fontconfig><cachedir>{tmp_path / 'cache'}</cachedir></fontconfig>"
    )
    node = f"{__file__}::test_render_vi_passes_every_check_with_probe"
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", node],
        env={**os.environ, "FONTCONFIG_FILE": str(config)}, capture_output=True, text=True, timeout=300,
    )
    assert done.returncode == 0, done.stdout[-2000:]
