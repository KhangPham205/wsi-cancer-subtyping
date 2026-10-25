"""Report render benchmark: fixture EN/VI rows any time, REAL-VERIFIED rows after the real-data gate (15-03 D-63).

For each role the script renders the committed fixture snapshot ``--runs``
times in a tmp directory (tiny JPEG stand-ins, never the repository data
tree) and records p50/max ``render_ms`` plus ``image_ms``, pages, bytes and
``peak_rss_mb``. ``--report-id`` instead records one stored report (located
through ``wsi_ai.runtime.paths``, never the CWD) with its ``render.json``
measurements. The output (schema ``report-render/1.0``) holds role-labelled
aggregates only: no ``rep_``/``inf_``/``slide_``/``job_`` id, file name or
path, and the writer refuses to write unless
``scan_public_payload(obj, forbid_internal_ids=True)`` is empty. A
REAL-VERIFIED row also records ``pipeline_version_current: true`` (R-47).

Budget (E, UNVERIFIED): about 5 s for 5 pages. Run the machine idle; do not
run it alongside other work.

Example::

    python experiments/benchmarks/benchmark_report_render.py --runs 5 --out experiments/benchmarks/report_render.json
    python experiments/benchmarks/benchmark_report_render.py --report-id rep_... --out experiments/benchmarks/report_render.json
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import resource
import statistics
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

BENCH_ROOT = Path(__file__).resolve().parents[2]
for candidate in (BENCH_ROOT / "src" / "ai", BENCH_ROOT / "src" / "backend"):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from wsi_ai.privacy import scan_public_payload  # noqa: E402

SCHEMA = "report-render/1.0"

#: Roles this script ever writes (D-63: role labels plus aggregates only).
FIXTURE_ROLES = ("fixture_en", "fixture_vi")


def _tiny_jpeg(color: str) -> str:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), color).save(buffer, format="JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _peak_rss_mb() -> float:
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)


def _fixture_snapshot(role: str) -> dict[str, Any]:
    name = "snapshot_en.json" if role == "fixture_en" else "snapshot_vi.json"
    path = BENCH_ROOT / "src" / "ai" / "tests" / "fixtures" / "reporting" / name
    return json.loads(path.read_text(encoding="utf-8"))


def _measure_fixture(role: str, runs: int) -> dict[str, Any]:
    from wsi_ai.reporting.renderer import ReportAssets, ReportMeta
    from wsi_ai.reporting.render_weasy import WeasyPrintRenderer
    from wsi_ai.reporting.snapshot import ReportSnapshot

    raw = _fixture_snapshot(role)
    snapshot = ReportSnapshot.model_validate(raw["content"])
    assets = ReportAssets(
        overview_original=_tiny_jpeg("red"),
        overview_heatmap=_tiny_jpeg("blue"),
        top_patches=tuple(_tiny_jpeg("green") for _ in snapshot.top_patches),
        image_ms=0,
    )
    meta = ReportMeta(report_id=raw["report_id"], created_at_utc="2026-10-22T00:00:00Z")
    renderer = WeasyPrintRenderer()
    render_ms: list[int] = []
    pages = 0
    pdf_bytes = 0
    started = time.monotonic()
    for _ in range(max(1, runs)):
        out = renderer.render(snapshot, assets, meta)
        render_ms.append(out.render_ms)
        pages, pdf_bytes = out.pages, len(out.pdf_bytes)
    wall_ms = int((time.monotonic() - started) * 1000)
    return {
        "role": role,
        "honesty_level": "SYNTHETIC-TESTED",
        "runs": max(1, runs),
        "render_ms_p50": int(statistics.median(render_ms)),
        "render_ms_max": max(render_ms),
        "image_ms": assets.image_ms,
        "pages": pages,
        "pdf_bytes": pdf_bytes,
        "peak_rss_mb": _peak_rss_mb(),
        "wall_ms": wall_ms,
    }


def _measure_stored(report_id: str) -> dict[str, Any]:
    from wsi_ai.inference.results import INFERENCE_PIPELINE_VERSION
    from wsi_ai.reporting.paths import REPORT_ID_PATTERN
    from wsi_ai.runtime.paths import data_root

    if REPORT_ID_PATTERN.fullmatch(report_id) is None:
        raise ValueError(f"invalid report id {report_id!r}.")
    processed = Path(data_root()).parent / "processed"
    matches = sorted(processed.glob(f"*/reports/{report_id}/report.json"))
    if not matches:
        raise ValueError(f"report {report_id} not found under the processed tree.")
    report_file = json.loads(matches[0].read_text(encoding="utf-8"))
    content = report_file["content"]
    render_record = json.loads(matches[0].parent.joinpath("render.json").read_text(encoding="utf-8"))
    language = content["language"]
    current = content["inference"]["pipeline_version"] == INFERENCE_PIPELINE_VERSION
    return {
        "role": f"real_{language}",
        "honesty_level": "REAL-VERIFIED",
        "runs": 1,
        "render_ms_p50": int(render_record["render_ms"]),
        "render_ms_max": int(render_record["render_ms"]),
        "image_ms": int(render_record.get("image_ms", 0)),
        "pages": int(render_record["pages"]),
        "pdf_bytes": int(render_record["pdf_bytes"]),
        "peak_rss_mb": float(render_record.get("peak_rss_mb", 0.0)),
        "pipeline_version_current": bool(current),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Report render benchmark (15-03 D-63).")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--report-id", default=None)
    parser.add_argument("--out", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    out = Path(args.out)
    if out.is_absolute():
        raise ValueError("--out must be a repository-relative path.")
    if args.report_id is not None:
        rows = [_measure_stored(args.report_id)]
    else:
        rows = [_measure_fixture(role, args.runs) for role in FIXTURE_ROLES]
    document = {"schema": SCHEMA, "rows": rows}
    findings = scan_public_payload(document, forbid_internal_ids=True)
    if findings:
        raise ValueError(f"benchmark refuses to write: {[f.kind for f in findings]}")
    with tempfile.NamedTemporaryFile("w", delete=False, dir=str(out.parent), encoding="utf-8") as tmp:
        json.dump(document, tmp, indent=2, sort_keys=True)
        tmp.write("\n")
    Path(tmp.name).replace(out)
    print(json.dumps(document, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
