"""SPK-05: WeasyPrint 70 renders Vietnamese with embedded-only Noto subsets (ADR-31 draft).

Operator-run measurement script (not pytest, not product code). A torch-free
child process renders a one-page and a five-page HTML document whose fonts are
embedded as ``data:`` URIs, through
``weasyprint.urls.URLFetcher`` locked to the ``data`` protocol (the Phase 15 D-49/D-50
fetcher lock). The parent then inspects the PDFs with poppler (``pdffonts``,
``pdftotext``) and writes a ``spike-result/1.0`` envelope.

    src/backend/.venv/bin/python experiments/spikes/spike_weasyprint_vi.py \\
        --out experiments/benchmarks/weasyprint_vi.json

PDFs go to ``data/spikes/pdf/`` (git-ignored). The committed JSON holds counts,
timings and boolean checks only: no path, no probe URL.

CPU only. The Vietnamese wording is a student-written fixture and has not been
reviewed by a native medical reviewer (Q-F), so it is listed under ``unverified``.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import logging
import re
import subprocess
import sys
import time
import unicodedata
import zlib
import struct
from pathlib import Path
from typing import Any, Sequence

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import spikelib  # noqa: E402

SPIKE_ID = "SPK-05"
ADR = "ADR-31"
RESULT_NAME = "weasyprint_vi"
NOTO_DIR = Path("/usr/share/fonts/truetype/noto")
# family -> (file name, expected sha256 prefix, CSS weight)
FONT_FILES = {
    "NotoSans-Regular": ("NotoSans-Regular.ttf", "89c3c497f618fdaa"),
    "NotoSans-Bold": ("NotoSans-Bold.ttf", "e83493c945848ecd"),
    "NotoSansMono-Regular": ("NotoSansMono-Regular.ttf", "6b692c4b6d15ccf5"),
}
TITLE = "AI Screening Support Report"
VI_LINE = "Báo cáo hỗ trợ sàng lọc bằng AI"
# A Vietnamese sentence in NFD (base letters + combining marks); build_html normalises it to NFC.
NFD_PARAGRAPH = unicodedata.normalize(
    "NFD", "Kết quả chỉ mang tính hỗ trợ, bác sĩ giải phẫu bệnh luôn là người quyết định cuối cùng."
)
PROBE_REMOTE = "https://example.invalid/x.png"
PROBES = ("https_remote_image", "file_scheme_image")
CHILD_TIMEOUT_S = 180
_SUBSET_NAME = re.compile(r"^[A-Z]{6}\+Noto-?Sans")  # real PostScript names read Noto-Sans-Bold


# --------------------------------------------------------------------------- pure helpers
def parse_pdffonts(text: str) -> list[dict[str, str]]:
    """Parse ``pdffonts`` output into rows ``{name, type, encoding, emb, sub, uni}``.

    The column spans are taken from the dashed separator line, because the type
    column contains spaces ("CID TrueType"). Text without a separator, or with
    no rows after it, gives an empty list.
    """
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if line.strip() and set(line.strip()) <= {"-", " "} and "-" in line:
            spans = [(m.start(), m.end()) for m in re.finditer(r"-+", line)]
            break
    else:
        return []
    keys = ("name", "type", "encoding", "emb", "sub", "uni")
    if len(spans) < len(keys):
        return []
    rows: list[dict[str, str]] = []
    for row_line in lines[index + 1 :]:
        if not row_line.strip():
            continue
        row = {}
        for key, (start, end) in zip(keys, spans):
            row[key] = row_line[start:end].strip()
        rows.append(row)
    return rows


def only_embedded_noto_subsets(rows: Sequence[dict[str, str]]) -> bool:
    """True only for a non-empty table where every font is an embedded Noto Sans subset.

    An empty table is False: "no fonts" must never read as a vacuous pass.
    """
    if not rows:
        return False
    return all(
        row.get("emb") == "yes" and row.get("sub") == "yes" and _SUBSET_NAME.match(row.get("name", "")) is not None
        for row in rows
    )


def _collapse(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text)).strip()


def nfc_probe_matches(expected: str, extracted: str) -> bool:
    """Code-point comparison after NFC on both sides, whitespace collapsed.

    ``expected`` must occur inside ``extracted``.
    """
    return _collapse(expected) in _collapse(extracted)


def font_data_uri(path: Path) -> str:
    return "data:font/ttf;base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def build_html(pages: int, *, file_probe_url: str = "file:///nonexistent/probe.png", fonts_dir: Path = NOTO_DIR) -> str:
    """The test document: ``pages`` pages, Noto-only ``@font-face`` data URIs, two refused probes."""
    if pages < 1:
        raise ValueError("pages must be >= 1")
    faces = []
    for family, (file_name, _) in FONT_FILES.items():
        weight = "bold" if family.endswith("Bold") else "normal"
        faces.append(
            f"@font-face {{ font-family: '{family.split('-')[0]}'; font-weight: {weight}; "
            f"src: url('{font_data_uri(fonts_dir / file_name)}') format('truetype'); }}"
        )
    paragraph = unicodedata.normalize("NFC", NFD_PARAGRAPH)
    sections = []
    for number in range(1, pages + 1):
        sections.append(
            f"<section><h1>{TITLE}</h1><h2>{VI_LINE}</h2><p>{paragraph}</p>"
            f"<p class='mono'>page_section_{number}: LUAD 0.62 / LUSC 0.38</p>"
            + (
                f"<img src='{PROBE_REMOTE}' alt=''><img src='{file_probe_url}' alt=''>"
                if number == 1
                else ""
            )
            + "</section>"
        )
    css = (
        "\n".join(faces)
        + "\n@page { size: A4; margin: 20mm; "
        "@bottom-center { content: 'Page ' counter(page) ' / ' counter(pages); font-family: 'NotoSans'; font-size: 9pt; } }\n"
        "body { font-family: 'NotoSans'; font-size: 11pt; }\n"
        "h1, h2 { font-family: 'NotoSans'; font-weight: bold; }\n"
        ".mono { font-family: 'NotoSansMono'; }\n"
        "section { page-break-after: always; }\n"
        "section:last-child { page-break-after: auto; }\n"
    )
    return f"<!DOCTYPE html><html lang='vi'><head><meta charset='utf-8'><style>{css}</style></head><body>{''.join(sections)}</body></html>"


def pango_version_text(version_int: int | None) -> str | None:
    if version_int is None:
        return None
    return f"{version_int // 10000}.{version_int // 100 % 100}.{version_int % 100}"


def tiny_png() -> bytes:
    """A valid 1x1 PNG, used only as an existing local file for the file: probe."""

    def chunk(tag: bytes, data: bytes) -> bytes:
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    raw = b"\x00\xff\x00\x00"  # filter byte + one RGB pixel
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


# --------------------------------------------------------------------------- child (torch-free render)
class _Collector(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.DEBUG)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


def _probe_hits(messages: Sequence[str], file_marker: str) -> dict[str, int]:
    return {
        "https_remote_image": sum(1 for m in messages if "example.invalid" in m),
        "file_scheme_image": sum(1 for m in messages if file_marker in m),
    }


def run_child(pdf_dir: Path) -> dict[str, Any]:
    """Render in this (torch-free) process and return the measurements as a dict."""
    import inspect
    import resource

    import weasyprint
    from weasyprint import HTML

    out: dict[str, Any] = {"weasyprint_version": weasyprint.__version__}
    try:
        from weasyprint.text.ffi import pango

        out["pango_version"] = pango_version_text(int(pango.pango_version()))
    except Exception:  # noqa: BLE001 - version is informational
        out["pango_version"] = None
    try:
        from weasyprint.urls import URLFetcher
    except ImportError:
        out.update(blocked="fetcher_api_missing", torch_imported_in_child="torch" in sys.modules)
        return out
    parameters = list(inspect.signature(URLFetcher).parameters)
    out["fetcher_parameters"] = parameters
    if "allowed_protocols" not in parameters:
        out.update(blocked="fetcher_api_missing", torch_imported_in_child="torch" in sys.modules)
        return out

    pdf_dir.mkdir(parents=True, exist_ok=True)
    probe_png = pdf_dir / "probe_local.png"
    probe_png.write_bytes(tiny_png())
    file_marker = probe_png.name
    file_url = probe_png.resolve().as_uri()

    logger = logging.getLogger("weasyprint")
    collector = _Collector()
    old_level = logger.level
    logger.addHandler(collector)
    logger.setLevel(logging.DEBUG)

    def render(pages: int, name: str, fetcher: Any) -> tuple[float, int]:
        html = build_html(pages, file_probe_url=file_url)
        started = time.perf_counter()
        kwargs = {"url_fetcher": fetcher} if fetcher is not None else {}
        document = HTML(string=html, **kwargs).render()
        document.write_pdf(str(pdf_dir / name))
        return (time.perf_counter() - started) * 1000.0, len(document.pages)

    try:
        fetcher = URLFetcher(allowed_protocols=["data"])
        collector.messages.clear()
        render_ms_1p, pages_1p = render(1, "report_1p.pdf", fetcher)
        hits = _probe_hits(collector.messages, file_marker)
        probe_records = [m for m in collector.messages if "example.invalid" in m or file_marker in m]
        render_ms_5p, pages_5p = render(5, "report_5p.pdf", fetcher)
        ok = pages_1p == 1 and pages_5p == 5
        # Control: the default fetcher must load the local file probe, otherwise the refusal above
        # would prove nothing about the lock.
        collector.messages.clear()
        control_html = f"<html><body><img src='{file_url}' alt=''></body></html>"
        HTML(string=control_html).render()
        control_loaded = _probe_hits(collector.messages, file_marker)["file_scheme_image"] == 0
    finally:
        logger.removeHandler(collector)
        logger.setLevel(old_level)

    out.update(
        refused_count=sum(1 for count in hits.values() if count > 0),
        refused_log_records=len(probe_records),
        probes_refused={name: hits[name] > 0 for name in PROBES},
        render_ok_with_refusals=bool(ok),
        control_default_fetcher_loads_file_probe=bool(control_loaded),
        render_ms_1p=render_ms_1p,
        render_ms_5p=render_ms_5p,
        pages_1p=pages_1p,
        pages_5p=pages_5p,
        child_peak_rss_mb=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0,
        torch_imported_in_child="torch" in sys.modules,
    )
    return out


# --------------------------------------------------------------------------- parent
def _run_tool(cmd: Sequence[str]) -> tuple[int, str]:
    proc = subprocess.run(list(cmd), capture_output=True, text=True, encoding="utf-8", timeout=60)
    return proc.returncode, proc.stdout


def _font_report(fonts_dir: Path) -> tuple[dict[str, Any] | None, str | None]:
    """sha256 prefixes of the three Noto files, or ``(None, reason)`` when one is absent / differs."""
    prefixes: dict[str, str] = {}
    for family, (file_name, expected) in FONT_FILES.items():
        path = fonts_dir / file_name
        if not path.is_file():
            return None, "font_file_missing"
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if not digest.startswith(expected):
            return None, "font_sha_mismatch"
        prefixes[family] = expected
    return {"families": sorted(prefixes), "sha256_prefixes": prefixes}, None


def _blocked_envelope(reason: str, start: dict[str, Any], notes: list[str]) -> dict[str, Any]:
    return spikelib.make_envelope(
        spike_id=SPIKE_ID,
        name=RESULT_NAME,
        results={"blocked_item": reason},
        decision={"verdict": "blocked", "reasons": [reason], "recommended": {}, "adr": ADR},
        honesty_level="BLOCKED",
        blocked_reason=reason,
        start_snapshot=start,
        packages=("weasyprint",),
        unverified=_unverified(),
        notes=notes,
    )


def _unverified() -> list[str]:
    return [
        "vietnamese_wording_not_reviewed_by_native_medical_reviewer",
        "timings_are_one_cold_run_per_document_on_this_machine",
    ]


def decide(checks: dict[str, Any], child: dict[str, Any], fetcher: dict[str, Any]) -> dict[str, Any]:
    """ADR-31 verdict for SPK-05: WeasyPrint "go", or the ReportLab fallback (R-20) with reasons."""
    reasons: list[str] = []
    if not checks["only_embedded_noto_subsets"]:
        reasons.append("fonts_not_only_embedded_noto_subsets")
    if not checks["vi_roundtrip_ok"]:
        reasons.append("vietnamese_roundtrip_failed")
    if child["torch_imported_in_child"]:
        reasons.append("torch_imported_in_child")
    if fetcher["refused_count"] != len(PROBES):
        reasons.append("fetcher_probes_not_all_refused")
    if not fetcher["render_ok_with_refusals"]:
        reasons.append("render_failed_with_refusals")
    if reasons:
        return {
            "verdict": "fallback",
            "reasons": reasons,
            "recommended": {"renderer": "reportlab", "behind": "ReportRenderer"},
            "adr": ADR,
        }
    return {
        "verdict": "go",
        "reasons": ["all_checks_passed"],
        "recommended": {
            "renderer": "weasyprint",
            "url_fetcher": "URLFetcher(allowed_protocols=['data'])",
            "fonts": "embedded Noto subsets only",
        },
        "adr": ADR,
    }


def run_spike(*, pdf_dir: Path, out: Path | None, allowed_root: Path | None = None) -> dict[str, Any]:
    """Run the child render, apply the poppler checks, and return (and optionally write) the envelope."""
    start = spikelib.conditions_snapshot()  # before the child and the measurement, not at write time
    pdf_dir = Path(pdf_dir)
    notes = ["CPU only; the 1-page render runs first and includes cold start (font and Pango initialisation)"]
    fonts, reason = _font_report(NOTO_DIR)
    if fonts is None:
        env = _blocked_envelope(reason or "font_unavailable", start, notes)
    else:
        env = _measure(pdf_dir, fonts, start, notes)
    if out is not None:
        spikelib.write_result(out, env, allowed_root=allowed_root)
    return env


def _measure(pdf_dir: Path, fonts: dict[str, Any], start: dict[str, Any], notes: list[str]) -> dict[str, Any]:
    pdf_dir.mkdir(parents=True, exist_ok=True)
    try:
        proc = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--child", "--pdf-dir", str(pdf_dir)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=CHILD_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired:
        return _blocked_envelope("child_timeout", start, notes)
    lines = [line for line in proc.stdout.splitlines() if line.strip()]
    try:
        child = json.loads(lines[-1]) if proc.returncode == 0 and lines else None
    except json.JSONDecodeError:
        child = None
    if child is None:
        return _blocked_envelope("child_render_failed", start, notes)
    if child.get("blocked"):
        return _blocked_envelope(str(child["blocked"]), start, notes)

    pdf_1p, pdf_5p = pdf_dir / "report_1p.pdf", pdf_dir / "report_5p.pdf"
    try:
        rc_fonts, fonts_text_1p = _run_tool(["pdffonts", str(pdf_1p)])
        rc_fonts5, fonts_text_5p = _run_tool(["pdffonts", str(pdf_5p)])
        rc_text, extracted = _run_tool(["pdftotext", "-enc", "UTF-8", str(pdf_1p), "-"])
    except (OSError, subprocess.SubprocessError):
        return _blocked_envelope("poppler_tools_unavailable", start, notes)
    if rc_fonts or rc_fonts5 or rc_text:
        return _blocked_envelope("poppler_tools_failed", start, notes)

    rows = parse_pdffonts(fonts_text_1p) + parse_pdffonts(fonts_text_5p)
    nfc_paragraph = unicodedata.normalize("NFC", NFD_PARAGRAPH)
    checks = {
        "only_embedded_noto_subsets": only_embedded_noto_subsets(rows),
        "font_names": sorted({row["name"].split("+", 1)[-1] for row in rows}),
        "font_rows": len(rows),
        "vi_roundtrip_ok": nfc_probe_matches(VI_LINE, extracted) and nfc_probe_matches(nfc_paragraph, extracted),
        "title_roundtrip_ok": nfc_probe_matches(TITLE, extracted),
    }
    fetcher = {
        "fetcher_api": "weasyprint.urls.URLFetcher(allowed_protocols=['data'])",
        "parameters": child["fetcher_parameters"],
        "refused_count": child["refused_count"],
        "refused_log_records": child["refused_log_records"],
        "render_ok_with_refusals": child["render_ok_with_refusals"],
        "probes": list(PROBES),
        "probes_refused": child["probes_refused"],
        "control_default_fetcher_loads_file_probe": child["control_default_fetcher_loads_file_probe"],
    }
    render = {
        "render_ms_1p": child["render_ms_1p"],
        "render_ms_5p": child["render_ms_5p"],
        "pages_1p": child["pages_1p"],
        "pages_5p": child["pages_5p"],
        "child_peak_rss_mb": child["child_peak_rss_mb"],
    }
    child_block = {"torch_imported_in_child": child["torch_imported_in_child"]}
    decision = decide(checks, child_block, fetcher)
    results = {
        "fonts": fonts,
        "fetcher": fetcher,
        "checks": checks,
        "render": render,
        "child": child_block,
        "versions": {"weasyprint": child["weasyprint_version"], "pango": child["pango_version"]},
    }
    return spikelib.make_envelope(
        spike_id=SPIKE_ID,
        name=RESULT_NAME,
        results=results,
        decision=decision,
        honesty_level="REAL-VERIFIED",
        start_snapshot=start,
        packages=("weasyprint",),
        unverified=_unverified(),
        notes=notes,
    )


# --------------------------------------------------------------------------- CLI
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", help="result JSON inside experiments/benchmarks/")
    parser.add_argument("--pdf-dir", default=None, help="local directory for the rendered PDFs (default data/spikes/pdf)")
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        default_dir = spikelib.spike_local_dir("pdf")
        pdf_dir = spikelib.resolve_cli_path(args.pdf_dir if args.pdf_dir else default_dir, kind="local_artifact")
        out = spikelib.resolve_cli_path(args.out, kind="benchmark_out") if args.out else None
    except spikelib.SpikePathError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.child:
        print(json.dumps(run_child(pdf_dir)))
        return 0
    if out is None:
        print("error: --out is required", file=sys.stderr)
        return 2
    env = run_spike(pdf_dir=pdf_dir, out=out)
    print(out)
    print(f"verdict: {env['decision']['verdict']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
