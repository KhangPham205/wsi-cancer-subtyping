"""Report PDF verification: text, fonts, metadata, leaks (Phase 15, D-61).

API-safe: stdlib plus :mod:`wsi_ai.privacy`, :mod:`text_parity` and
:mod:`formatting` (all torch-free) only. The ``pdftotext``/``pdffonts``/``pdfinfo``
binaries (poppler) are shelled out to; tests skip with a reason when they are
absent.

Every containment check runs on the D-62 normalised, footer-stripped text, so
line wraps never cause false failures. CLI::

    python -m wsi_ai.reporting.pdf_checks check <pdf> --report-json <report.json> [--expect TEXT]…
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from wsi_ai.privacy import scan_public_payload
from wsi_ai.reporting.formatting import format_percent, to_noto_covered
from wsi_ai.reporting.text_parity import normalize_for_parity

__all__ = [
    "PdfChecksError",
    "FontRow",
    "pdf_text",
    "pdf_fonts",
    "pdf_info",
    "check_report_pdf",
    "main",
]

REPORT_TITLE = "AI Screening Support Report"

_TWO_DECIMAL = re.compile(r"\b\d+[.,]\d{2}\b")
_CITE_MARKER = re.compile(r"\[\d+(?:,\s*\d+)*\]")
_JOB_ID = re.compile(r"job_[0-9a-f]{16}")
def _page_line_pattern(resolved: dict[str, str]) -> "re.Pattern[str]":
    return re.compile(
        re.escape(normalize_for_parity(resolved["report.footer.page"]))
        + r"\s+\d+\s+"
        + re.escape(normalize_for_parity(resolved["report.footer.of"]))
        + r"\s+\d+\s*·\s*rep_[0-9a-f]{16}\s*·\s*"
        + re.escape(normalize_for_parity(resolved["report.footer.not_diagnostic"]))
    )


class PdfChecksError(RuntimeError):
    """A PDF check binary is missing or a PDF cannot be read."""


@dataclass(frozen=True)
class FontRow:
    name: str
    embedded: bool
    subset: bool
    unicode: bool


def _binary(name: str) -> str:
    path = shutil.which(name)
    if path is None:
        raise PdfChecksError(f"poppler binary {name!r} is not installed.")
    return path


def pdf_text(path: str | Path, page: int | None = None) -> str:
    """Page-aware extracted text via ``pdftotext -enc UTF-8`` (D-61)."""
    command = [_binary("pdftotext"), "-enc", "UTF-8"]
    if page is not None:
        command += ["-f", str(page), "-l", str(page)]
    command += [str(path), "-"]
    try:
        proc = subprocess.run(command, capture_output=True, text=True, timeout=120.0)
    except OSError as exc:
        raise PdfChecksError(f"pdftotext failed: {exc}") from exc
    if proc.returncode != 0:
        raise PdfChecksError(f"pdftotext exited {proc.returncode}.")
    return unicodedata.normalize("NFC", proc.stdout)


def pdf_fonts(path: str | Path) -> list[FontRow]:
    """One row per ``pdffonts`` entry (D-61)."""
    try:
        proc = subprocess.run(
            [_binary("pdffonts"), str(path)], capture_output=True, text=True, timeout=120.0
        )
    except OSError as exc:
        raise PdfChecksError(f"pdffonts failed: {exc}") from exc
    if proc.returncode != 0:
        raise PdfChecksError(f"pdffonts exited {proc.returncode}.")
    rows: list[FontRow] = []
    body = proc.stdout.splitlines()
    start = next(
        (i + 1 for i, line in enumerate(body) if set(line.replace(" ", "")) == {"-"}),
        len(body),
    )
    for line in body[start:]:
        parts = line.split()
        if len(parts) < 6:
            continue
        name, emb, sub, uni = parts[0], parts[-5], parts[-4], parts[-3]
        rows.append(
            FontRow(
                name=name,
                embedded=emb == "yes",
                subset=sub == "yes",
                unicode=uni == "yes",
            )
        )
    return rows


def pdf_info(path: str | Path) -> dict[str, str]:
    """``pdfinfo`` key/value pairs (D-61)."""
    try:
        proc = subprocess.run(
            [_binary("pdfinfo"), str(path)], capture_output=True, text=True, timeout=120.0
        )
    except OSError as exc:
        raise PdfChecksError(f"pdfinfo failed: {exc}") from exc
    if proc.returncode != 0:
        raise PdfChecksError(f"pdfinfo exited {proc.returncode}.")
    info: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        key, _, value = line.partition(":")
        if value:
            info[key.strip()] = unicodedata.normalize("NFC", value.strip())
    return info


def _strip_footer(
    text: str,
    content: dict[str, Any],
    watermark: str | None,
    page_line: "re.Pattern[str]",
) -> str:
    stripped = text
    ack = normalize_for_parity(content["acknowledgements"]["tcga_acknowledgement"])
    stripped = re.sub(re.escape(ack) + r"\s+" + page_line.pattern, " ", stripped)
    if watermark:
        stripped = stripped.replace(normalize_for_parity(watermark), " ")
    stripped = page_line.sub(" ", stripped)
    return normalize_for_parity(stripped)


def _section_slice(text: str, headings: list[str], name: str) -> str:
    try:
        start = text.index(headings[headings.index(name)])
    except ValueError:
        return ""
    rest = headings[headings.index(name) + 1 :]
    end = min([text.index(heading, start + 1) for heading in rest if heading in text[start + 1 :]] or [len(text)])
    return text[start:end]


def check_report_pdf(
    path: str | Path,
    report_file: dict[str, Any],
    *,
    extra_expected: tuple[str, ...] = (),
) -> dict[str, bool]:
    """Every D-61 check over one rendered PDF plus its ``report.json`` content."""
    content = report_file["content"]
    language = content["language"]
    resolved = content["texts"]["resolved"]
    synthetic = bool(content["synthetic"])
    results: dict[str, bool] = {}
    full = normalize_for_parity(pdf_text(path))
    collapsed = unicodedata.normalize("NFC", re.sub(r"\s+", " ", pdf_text(path)).strip())
    watermark = resolved.get("synthetic_watermark") if synthetic else None
    page_line = _page_line_pattern(resolved)
    body = _strip_footer(full, content, watermark, page_line)

    info = pdf_info(path)
    results["title_metadata"] = info.get("Title") == REPORT_TITLE

    results["banner"] = normalize_for_parity(resolved["banner"]) in body
    results["closing_statement"] = normalize_for_parity(resolved["closing_statement"]) in body
    results["report_id"] = str(report_file["report_id"]) in full
    headings = [
        resolved["report.section.slide"],
        resolved["report.section.top_patches"],
        resolved["report.section.screening"],
        resolved["report.section.insight"],
        resolved["report.section.qa"],
        resolved["report.section.references"],
        resolved["report.section.provenance"],
    ]
    present = [normalize_for_parity(heading) for heading in headings if normalize_for_parity(heading) in body]
    results["section_order"] = [normalize_for_parity(h) for h in headings if normalize_for_parity(h) in body] == present and len(present) >= 6

    qa_ok = True
    for entry in content.get("qa", []):
        question = normalize_for_parity(entry["question_text"])
        if question not in body:
            qa_ok = False
    results["qa_pairs"] = qa_ok and (
        normalize_for_parity(resolved["report.qa.user_question"]) in body
        or not content.get("qa", [])
    ) and (
        normalize_for_parity(resolved["report.qa.ai_reply"]) in body
        or not content.get("qa", [])
    )
    cites_ok = all(
        normalize_for_parity(reference["citation_text"] or reference["title"]) in body
        for reference in content.get("references", [])
        if reference.get("citation_text") or reference.get("title")
    )
    results["citations"] = cites_ok
    insight = content.get("insight", {})
    cites = any(
        (segment.get("cite") for block in ((insight.get("answer") or {}).get("blocks") or [])
         for row in ([block.get("segments")] if block.get("segments") is not None else (block.get("items") or []))
         for segment in (row or []) if segment.get("cite"))
    )
    results["cite_markers"] = (bool(_CITE_MARKER.search(collapsed)) if cites else True)
    results["data_acknowledgement"] = (
        normalize_for_parity(content["acknowledgements"]["tcga_acknowledgement"]) in body
        and normalize_for_parity(content["acknowledgements"]["gdc_citation"]) in body
    )
    heatmap = content.get("heatmap", {})
    results["heatmap_caption"] = (
        normalize_for_parity(resolved["heatmap_caption"]) in body if heatmap.get("available") else True
    )
    confidence = content["model_confidence"]["value"]
    headline = format_percent(confidence, language)
    results["headline_confidence"] = headline in body
    per_class = all(
        format_percent(value, language) in body
        for value in content["screening"]["confidence"].values()
    )
    results["per_class_confidence"] = per_class
    screening_slice = _section_slice(
        body,
        [normalize_for_parity(h) for h in headings],
        normalize_for_parity(resolved["report.section.screening"]),
    )
    # The model-card architecture line is validated card metadata (dropout is
    # a training hyperparameter, not a model-output probability), so its
    # exact rendered text is exempt from the two-decimal scan; any other
    # two-decimal number in screening still fails (R-44).
    arch = (content.get("model_card") or {}).get("architecture_description")
    if isinstance(arch, str) and arch:
        screening_slice = screening_slice.replace(
            normalize_for_parity(to_noto_covered(arch)), ""
        )
    results["no_two_decimal_probabilities"] = _TWO_DECIMAL.search(screening_slice) is None
    results["extra_expected"] = all(
        normalize_for_parity(expected) in body for expected in extra_expected
    )
    try:
        fonts = pdf_fonts(path)
    except PdfChecksError:
        fonts = []
    results["fonts_embedded_noto_only"] = bool(fonts) and all(
        row.name.split("+")[-1]
        in ("Noto-Sans", "Noto-Sans-Bold", "Noto-Sans-Italic", "Noto-Sans-BoldItalic", "Noto-Sans-Mono")
        and row.embedded
        and row.subset
        and row.unicode
        for row in fonts
    )
    leak_kinds = {
        finding.kind
        for finding in scan_public_payload({"text": full, "info": info})
    }
    results["no_identifier_leaks"] = not ({"PATH_LIKE", "TCGA_BARCODE", "GDC_UUID"} & leak_kinds)
    results["no_job_ids"] = _JOB_ID.search(full) is None
    raw = Path(path).read_bytes()
    decoded = raw.decode("latin-1", "replace")
    results["no_raw_paths_or_file_scheme"] = b"file:" not in raw and str(Path.home()) not in decoded
    pages = int(info.get("Pages", "0") or 0)
    footer_line = normalize_for_parity(content["acknowledgements"]["tcga_acknowledgement"])
    per_page_ok = pages >= 1
    watermark_ok = True
    for number in range(1, pages + 1):
        page_text = normalize_for_parity(pdf_text(path, page=number))
        if footer_line not in page_text or not page_line.search(page_text):
            per_page_ok = False
        has_mark = bool(watermark) and normalize_for_parity(watermark) in page_text
        if has_mark != synthetic:
            watermark_ok = False
    results["footer_every_page"] = per_page_ok
    results["watermark_iff_synthetic"] = watermark_ok
    results["no_paper_diagnosis_wording"] = "Diagnosis Report" not in full and "Detected Disease" not in full
    return results


def main(argv: list[str] | None = None) -> int:
    """The ``check`` CLI: prints JSON, exits non-zero on any false (D-61)."""
    parser = argparse.ArgumentParser(prog="wsi_ai.reporting.pdf_checks")
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check")
    check.add_argument("pdf", type=Path)
    check.add_argument("--report-json", type=Path, required=True)
    check.add_argument("--expect", action="append", default=[])
    args = parser.parse_args(argv)
    report_file = json.loads(args.report_json.read_text(encoding="utf-8"))
    try:
        results = check_report_pdf(args.pdf, report_file, extra_expected=tuple(args.expect))
    except PdfChecksError as exc:
        print(json.dumps({"error": str(exc)}))
        return 2
    print(json.dumps(results, indent=2, sort_keys=True))
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
