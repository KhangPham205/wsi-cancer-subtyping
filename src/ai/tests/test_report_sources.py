"""Phase 18 (18-11): the D-42 provenance checker of the final report, proven on a fixture report.

The fixture lives in ``tests/fixtures/report_sources/``: a short Vietnamese report with three S-IDs (one rendered as a
percentage), two artefact JSONs, and a three-line ``REQUIREMENTS.md``.  No real slide id, barcode or absolute path is in
it.  Tracked-ness is injected (``is_tracked``) except in the tests that build a throw-away git repository.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

import wsi_ai
from wsi_ai import privacy
from wsi_ai.datasets.tcga_nsclc import GDC_CITATION, TCGA_ACKNOWLEDGEMENT
from wsi_ai.evaluation import report_sources as rs

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "report_sources"
REPO_ROOT = Path(__file__).resolve().parents[3]
ARTEFACTS = "src/ai/tests/fixtures/report_sources/artefacts/"
VISION = ARTEFACTS + "fixture_vision_metrics.json"
SYSTEMS = ARTEFACTS + "fixture_systems_probe.json"


def _tracked(_root: Path, _relpath: str) -> bool:
    return True


def _text() -> str:
    return (FIXTURE / "report.md").read_text(encoding="utf-8")


REQUIREMENTS = FIXTURE / "requirements.md"
AI_ROOT = Path(wsi_ai.__file__).resolve().parents[1]


def _codes(issues: list[rs.Issue]) -> list[tuple[str, str | None]]:
    return [(issue.code, issue.sid) for issue in issues]


def test_parse_sids_and_appendix() -> None:
    parsed = rs.parse_report(_text())
    assert [m.sid for m in parsed.markers] == ["S01", "S02", "S03"]
    s01, s02, s03 = parsed.markers
    assert (s01.number, s01.decimals, s01.percent) == (Decimal("0.8267"), 4, False)
    assert (s02.number, s02.decimals, s02.percent) == (Decimal("76.67"), 2, True)  # "76,67 %": comma decimal
    assert (s03.number, s03.decimals, s03.percent) == (Decimal("12.5"), 1, False)  # "12,5 ms": a unit may follow
    assert s01.in_section3 and not s02.in_section3
    assert parsed.section3_sids == frozenset({"S01"})
    assert parsed.has_appendix_a and parsed.has_appendix_b and not parsed.malformed_rows

    assert [row.sid for row in parsed.rows] == ["S01", "S02", "S03"]
    row = parsed.rows[0]
    assert (row.value, row.unit, row.artefact, row.pointer, row.honesty) == (
        "0,8267",
        "ratio",
        VISION,
        "/metrics/roc_auc",
        "TRAINED-ON-REAL",
    )
    assert row.note.startswith("performance") and row.origin is None
    assert parsed.used_sids == parsed.defined_sids == frozenset({"S01", "S02", "S03"})
    assert [r.req for r in parsed.requirement_rows] == ["FIX-01", "FIX-02", "FIX-03"]
    assert parsed.closing is not None and "TCGA Research Network" in parsed.closing

    # Appendix cells never count as body markers, a dash rendering is recognised, an origin note is parsed.
    extra = rs.parse_report("## 2. Mục\nKhông có giá trị — [S09] và 7 [S10].\n")
    assert [(m.sid, m.number, m.dash) for m in extra.markers] == [("S09", None, True), ("S10", Decimal("7"), False)]
    origin = rs.AppendixRow("S01", "1", "ms", "x.json", "/a/b", "REAL-VERIFIED", "origin=vision_test_metrics#/m/auc", 1)
    assert origin.origin == ("vision_test_metrics", "/m/auc")


def test_clean_fixture_has_no_source_issues() -> None:
    assert rs.check_sources(rs.parse_report(_text()), REPO_ROOT, is_tracked=_tracked) == []


def test_unresolved_pointer_is_an_issue() -> None:
    text = _text().replace("/metrics/roc_auc", "/metrics/missing")
    issues = rs.check_sources(rs.parse_report(text), REPO_ROOT, is_tracked=_tracked)
    assert _codes(issues) == [("pointer_unresolved", "S01")]
    assert "missing" not in json.dumps([issue.to_dict() for issue in issues])  # the pointer text is never echoed

    missing_file = _text().replace("fixture_systems_probe.json", "fixture_absent.json")
    assert _codes(rs.check_sources(rs.parse_report(missing_file), REPO_ROOT, is_tracked=_tracked)) == [
        ("artefact_missing", "S03")
    ]
    escaping = _text().replace(SYSTEMS, "../outside.json")
    assert _codes(rs.check_sources(rs.parse_report(escaping), REPO_ROOT, is_tracked=_tracked)) == [
        ("artefact_path_invalid", "S03")
    ]
    absolute = _text().replace(SYSTEMS, "/etc/hostname")
    assert _codes(rs.check_sources(rs.parse_report(absolute), REPO_ROOT, is_tracked=_tracked)) == [
        ("artefact_path_invalid", "S03")
    ]


def test_value_mismatch_is_an_issue() -> None:
    appendix = _text().replace("| S01 | 0,8267 |", "| S01 | 0,8268 |")
    issues = rs.check_sources(rs.parse_report(appendix), REPO_ROOT, is_tracked=_tracked)
    assert _codes(issues) == [("value_mismatch", "S01")]
    assert issues[0].line is not None

    body = _text().replace("0,8267 [S01]", "0,8300 [S01]")
    issues = rs.check_sources(rs.parse_report(body), REPO_ROOT, is_tracked=_tracked)
    assert _codes(issues) == [("value_mismatch", "S01")] and issues[0].kind == "body"

    # The rendering may use fewer decimals (rounded), a point instead of a comma, and a unit word.
    rounded = _text().replace("0,8267 [S01]", "0,83 [S01]").replace("12,5 ms [S03]", "13 ms [S03]")
    assert rs.check_sources(rs.parse_report(rounded), REPO_ROOT, is_tracked=_tracked) == []
    assert rs.check_sources(rs.parse_report(_text().replace("0,8267 [S01]", "0.8267 [S01]")), REPO_ROOT, is_tracked=_tracked) == []


def test_percent_rendering_accepted(tmp_path: Path) -> None:
    parsed = rs.parse_report(_text())  # S02 is "76,67 % [S02]" for the artefact value 0.7667
    assert rs.check_sources(parsed, REPO_ROOT, is_tracked=_tracked) == []
    for shown in ("76,7 %", "77 %", "76.67%"):
        text = _text().replace("76,67 % [S02]", f"{shown} [S02]")
        assert rs.check_sources(rs.parse_report(text), REPO_ROOT, is_tracked=_tracked) == [], shown
    # a percentage sign never stands for the plain ratio ...
    wrong = _text().replace("76,67 % [S02]", "0,7667 % [S02]")
    assert _codes(rs.check_sources(rs.parse_report(wrong), REPO_ROOT, is_tracked=_tracked)) == [("value_mismatch", "S02")]

    # ... unless the row's unit is "%": the artefact then already holds percentage points.
    root = tmp_path / "repo"
    (root / "a").mkdir(parents=True)
    (root / "a" / "paper.json").write_text(json.dumps({"honesty_level": "REAL-VERIFIED", "acc": 98.46}), encoding="utf-8")
    report = (
        "## 5. Mô hình\nĐộ chính xác 98,46 % [S01].\n\n## Phụ lục A — Nguồn số liệu\n\n"
        "| S-ID | v | u | a | p | h | n |\n|---|---|---|---|---|---|---|\n"
        "| S01 | 98,46 | % | a/paper.json | /acc | REAL-VERIFIED | systems |\n"
    )
    assert rs.check_sources(rs.parse_report(report), root, is_tracked=_tracked) == []
    assert _codes(rs.check_sources(rs.parse_report(report.replace("| % |", "| ratio |")), root, is_tracked=_tracked)) == [
        ("value_mismatch", "S01")
    ]


# --------------------------------------------------------------------------- helpers of the second half
def _tmp_repo(tmp_path: Path) -> Path:
    """A throw-away git repository holding the fixture artefacts at their repo-relative paths (staged)."""
    root = tmp_path / "repo"
    shutil.copytree(FIXTURE / "artefacts", root / ARTEFACTS.rstrip("/"))
    subprocess.run(["git", "-C", str(root), "init", "-q"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(root), "add", "--", "."], check=True, capture_output=True)
    return root


def _row(sid: str, value: str, unit: str, artefact: str, pointer: str, honesty: str, note: str) -> str:
    return f"| {sid} | {value} | {unit} | {artefact} | {pointer} | {honesty} | {note} |"


def _inline(rows: list[str], body: str = "", section3: str = "") -> str:
    """A minimal report: an optional section 3 table, a body, and Appendix A with *rows*."""
    header = "| S-ID | v | u | a | p | h | n |\n|---|---|---|---|---|---|---|\n"
    return (
        f"## 3. So sánh bài báo và hệ thống\n\n{section3}\n\n## 5. Mô hình\n\n{body}\n\n"
        f"## Phụ lục A — Nguồn số liệu\n\n{header}" + "\n".join(rows) + "\n"
    )


def _write_json(root: Path, relpath: str, doc: object) -> None:
    target = root / relpath
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(doc), encoding="utf-8")


def _sources(report: str, root: Path) -> list[tuple[str, str | None]]:
    return _codes(rs.check_sources(rs.parse_report(report), root, is_tracked=_tracked))


# --------------------------------------------------------------------------- unused / undefined S-IDs
def test_unused_and_undefined_sids_reported() -> None:
    unused = _text().replace("12,5 ms [S03]", "12,5 ms")
    assert _codes(rs.check_sources(rs.parse_report(unused), REPO_ROOT, is_tracked=_tracked)) == [("sid_unused", "S03")]

    undefined = _text().replace("trên tập mẫu.", "trên tập mẫu, n = 30 [S09].")
    assert _codes(rs.check_sources(rs.parse_report(undefined), REPO_ROOT, is_tracked=_tracked)) == [("sid_undefined", "S09")]

    duplicate = _text().replace("| S03 | 12,5 |", "| S01 | 12,5 |", 1)
    codes = _codes(rs.check_sources(rs.parse_report(duplicate), REPO_ROOT, is_tracked=_tracked))
    assert ("duplicate_sid", "S01") in codes and ("sid_undefined", "S03") in codes

    malformed = _text().replace(" | performance: ước lượng mẫu |\n| S02", " |\n| S02", 1)
    assert ("appendix_row_malformed", "S01") in _codes(rs.check_sources(rs.parse_report(malformed), REPO_ROOT, is_tracked=_tracked))
    assert _codes(rs.check_sources(rs.parse_report("## 5. Mục\nChỉ có 3 [S01].\n"), REPO_ROOT)) == [("appendix_a_missing", None)]


# --------------------------------------------------------------------------- Appendix B
def test_requirement_coverage_exactly_once() -> None:
    parsed = rs.parse_report(_text())
    assert rs.check_requirements(parsed, REQUIREMENTS) == []
    assert rs.check_requirements(parsed, REQUIREMENTS.read_text(encoding="utf-8")) == []  # text or path

    targets = rs.parse_requirements(REQUIREMENTS.read_text(encoding="utf-8"))
    assert targets == {"FIX-01": "S", "FIX-02": "R", "FIX-03": "L"}  # the v2 requirement is not listed

    def issues(text: str) -> list[tuple[str, str | None]]:
        return [(i.code, i.req) for i in rs.check_requirements(rs.parse_report(text), REQUIREMENTS)]

    assert issues(_text().replace("| FIX-02 | R | — |\n", "")) == [("requirement_missing", "FIX-02")]
    assert issues(_text().replace("| FIX-01 | S | — |", "| FIX-01 | S | — |\n| FIX-01 | S | — |")) == [("requirement_repeated", "FIX-01")]
    assert issues(_text().replace("| FIX-01 | S | — |", "| FIX-01 | S | — |\n| V2-01 | I | — |")) == [("requirement_unknown", "V2-01")]
    assert issues(_text().split("## Phụ lục B")[0]) == [("appendix_b_missing", None)]

    # The real REQUIREMENTS.md: 96 v1 REQ-IDs, none of the v2 ones.
    real = REPO_ROOT / ".planning" / "REQUIREMENTS.md"
    if real.is_file():
        real_targets = rs.parse_requirements(real.read_text(encoding="utf-8"))
        assert len(real_targets) == 96 and not any(req.startswith("V2-") for req in real_targets)
        assert real_targets["DOC-03"] == "I" and real_targets["EVL-01"] == "S" and real_targets["HYG-02"] == "R"


def test_lower_than_target_requires_reason() -> None:
    def issues(row: str, target_row: str = "| FIX-03 | R | Chưa có đánh giá held-out ở mức L. |") -> list[tuple[str, str | None]]:
        text = _text().replace(target_row, row)
        return [(i.code, i.req) for i in rs.check_requirements(rs.parse_report(text), REQUIREMENTS)]

    assert issues("| FIX-03 | R | Chưa có đánh giá held-out ở mức L. |") == []  # below target, with a reason
    assert issues("| FIX-03 | R | — |") == [("level_below_target_without_reason", "FIX-03")]
    assert issues("| FIX-03 | R |  |") == [("level_below_target_without_reason", "FIX-03")]
    assert issues("| FIX-03 | I,S | — |") == [("level_below_target_without_reason", "FIX-03")]
    assert issues("| FIX-03 | L | — |") == []  # at target: no reason needed
    assert issues("| FIX-03 | I,S,R,L | — |") == []  # a list means all of them: the highest counts
    assert issues("| FIX-03 | X | reason |") == [("level_invalid", "FIX-03")]
    assert issues("| FIX-03 | | reason |") == [("level_invalid", "FIX-03")]
    assert issues("| FIX-01 | I | — |", "| FIX-01 | S | — |") == [("level_below_target_without_reason", "FIX-01")]
    assert issues("| FIX-01 | L | — |", "| FIX-01 | S | — |") == []  # above target is fine


# --------------------------------------------------------------------------- forbidden content and acknowledgement
def _no_scan(text: str, **_kw: object) -> list[str]:
    return []


def test_forbidden_content_detected(tmp_path: Path) -> None:
    clean = rs.check_forbidden_content(_text(), scan_published=_no_scan)
    assert clean == []  # Appendix A pointers, repo-relative artefact paths, the DOI and the URL are not leaks

    barcode = "TCGA-" + "AB-1234"
    uuid = "0123abcd-4567-89ab-cdef-0123456789ab"
    user_path = "/" + "home/someone/work"
    slide = "slide_" + "0123456789abcdef"
    repo = tmp_path / "checkout"
    repo.mkdir()
    leaks = [
        f"Mẫu {barcode} được dùng.",
        f"Tệp {uuid} đã tải.",
        f"Thư mục {user_path} chứa dữ liệu.",
        f"Mã {slide} xuất hiện.",
        "Xem file:" + "//server/x.",
        f"Gốc repo là {repo.as_posix()}.",
        "Ổ đĩa " + "C:" + "\\Users\\x.",
        "Dữ liệu ở " + "data/raw/x.",
    ]
    text = _text().replace("Không có nội dung trong fixture này.", "\n".join(leaks))
    start = next(i for i, line in enumerate(text.splitlines(), start=1) if line.startswith("Mẫu "))
    issues = rs.check_forbidden_content(text, repo_root=repo, scan_published=_no_scan)
    found = {(issue.line - start, issue.kind) for issue in issues if issue.code == "forbidden_content"}
    assert {
        (0, "TCGA_BARCODE"),
        (1, "GDC_UUID"),
        (2, "USER_PATH"),
        (2, "PATH_LIKE"),
        (3, "INTERNAL_ID"),
        (4, "USER_PATH"),
        (5, "REPO_ROOT"),
        (6, "USER_PATH"),
        (7, "PATH_LIKE"),
    } <= found
    dumped = json.dumps([issue.to_dict() for issue in issues])
    for secret in (barcode, uuid, user_path, slide, "someone", str(repo)):
        assert secret not in dumped  # an issue holds a kind and a line, never the text
    # a barcode hidden inside a URL is still found
    url_text = _text().replace("Không có nội dung trong fixture này.", f"Xem https://example.org/{barcode}.")
    assert any(i.kind == "TCGA_BARCODE" for i in rs.check_forbidden_content(url_text, scan_published=_no_scan))


def test_forbidden_content_scan_published_hook(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, object] = {}

    def recording(text: str, *, chunk_texts: list[str], raw_outputs: list[str], questions: list[str]) -> list[str]:
        seen.update(text=text, chunk_texts=chunk_texts, raw_outputs=raw_outputs, questions=questions)
        return []

    assert rs.check_forbidden_content(_text(), chunk_texts=["c1"], raw_outputs=["r1"], questions=["q1"], scan_published=recording) == []
    assert (seen["chunk_texts"], seen["raw_outputs"], seen["questions"]) == (["c1"], ["r1"], ["q1"])
    assert "/metrics/roc_auc" not in str(seen["text"])  # the pointer cells are masked before the guard sees the text

    findings = rs.check_forbidden_content(_text(), scan_published=lambda text, **kw: ["overlap"])
    assert _codes(findings) == [("published_scan_finding", None)] and "overlap" not in json.dumps([i.to_dict() for i in findings])

    def refusing(text: str, **kw: object) -> list[str]:
        raise RuntimeError("canary token leaked")

    refused = rs.check_forbidden_content(_text(), scan_published=refusing)
    assert [(i.code, i.kind) for i in refused] == [("published_scan_refused", "RuntimeError")]
    assert "canary" not in json.dumps([i.to_dict() for i in refused])

    # not importable (Phase 17 plan 17-38 pending): an issue, never a silent pass
    monkeypatch.setattr(rs, "_load_scan_published", lambda: None)
    unavailable = rs.check_forbidden_content(_text())
    assert [(i.code, i.detail) for i in unavailable] == [("scan_published_unavailable", "scan_published unavailable (owner 17-38)")]


def test_acknowledgement_must_match_constants() -> None:
    assert rs.check_acknowledgement(_text()) == []  # the fixture closing section, soft-wrapped, matches the constants

    def closing(*lines: str) -> str:
        return "## 3. Mục\nNội dung.\n\n## Lời cảm ơn và giấy phép\n\n" + "\n".join(lines) + "\n"

    assert rs.check_acknowledgement(closing(TCGA_ACKNOWLEDGEMENT, "", GDC_CITATION)) == []
    codes = lambda text: [i.code for i in rs.check_acknowledgement(text)]  # noqa: E731
    assert codes(closing(TCGA_ACKNOWLEDGEMENT.replace("TCGA Research Network", "TCGA Network"), GDC_CITATION)) == [
        "tcga_acknowledgement_missing"
    ]
    assert codes(closing(TCGA_ACKNOWLEDGEMENT, GDC_CITATION.replace("1109", "1110"))) == ["gdc_citation_missing"]
    assert codes(closing("Cảm ơn TCGA.")) == ["tcga_acknowledgement_missing", "gdc_citation_missing"]
    # the texts must sit in the closing section, not earlier in the report
    elsewhere = f"## 1. Mở đầu\n{TCGA_ACKNOWLEDGEMENT}\n{GDC_CITATION}\n\n## Lời cảm ơn và giấy phép\n\nKhông có.\n"
    assert codes(elsewhere) == ["tcga_acknowledgement_missing", "gdc_citation_missing"]
    assert codes("## 1. Mở đầu\nKhông có phần cảm ơn.\n") == ["closing_section_missing"]


# --------------------------------------------------------------------------- tracked artefacts, snapshot, origins
def test_untracked_artefact_or_snapshot_origin_mismatch_is_an_issue(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _tmp_repo(tmp_path)
    parsed = rs.parse_report(_text())
    assert rs.check_sources(parsed, root) == []  # the real `git ls-files` default: everything is staged

    shutil.copy(root / VISION, root / ARTEFACTS / "untracked.json")  # present but never `git add`ed
    untracked = _text().replace("fixture_systems_probe.json", "untracked.json").replace("/latency/p95_ms", "/metrics/roc_auc")
    codes = _codes(rs.check_sources(rs.parse_report(untracked), root))
    assert ("artefact_untracked", "S03") in codes

    # snapshot origins: a git-ignored run file is pinned by sha256 and re-resolved by --verify-origins
    runs = tmp_path / "runs"
    run_file = runs / "run_a" / "test_metrics.json"
    _write_json(runs, "run_a/test_metrics.json", {"honesty_level": "TRAINED-ON-REAL", "metrics": {"roc_auc": 0.8267}})
    monkeypatch.setenv("WSI_EXPERIMENTS_RUNS_DIR", str(runs))
    monkeypatch.setitem(rs.ORIGIN_ARTIFACTS, "vision_test_metrics", ("experiments_runs_dir", "*/test_metrics.json"))
    report = _inline(
        [_row("S01", "0,8267", "ratio", rs.SNAPSHOT_RELPATH, "/rows/0/value", "TRAINED-ON-REAL", "performance; origin=vision_test_metrics#/metrics/roc_auc")],
        body="ROC-AUC 0,8267 [S01].",
    )
    parsed = rs.parse_report(report)
    assert parsed.rows[0].origin == ("vision_test_metrics", "/metrics/roc_auc")
    document, written = rs.snapshot(parsed, root)
    assert written == root / rs.SNAPSHOT_RELPATH
    subprocess.run(["git", "-C", str(root), "add", "--", rs.SNAPSHOT_RELPATH], check=True, capture_output=True)
    assert rs.check_sources(parsed, root) == []  # clean-clone check: only the tracked snapshot is read
    assert rs.verify_origins(document) == []

    # a different origin file (changed bytes) no longer matches the recorded sha256
    run_file.write_text(json.dumps({"honesty_level": "TRAINED-ON-REAL", "metrics": {"roc_auc": 0.5}}), encoding="utf-8")
    assert _codes(rs.verify_origins(document)) == [("origin_not_found", "S01")]
    # restored, a second file with the same bytes is ambiguous: never a guess
    run_file.write_text(json.dumps({"honesty_level": "TRAINED-ON-REAL", "metrics": {"roc_auc": 0.8267}}), encoding="utf-8")
    assert hashlib.sha256(run_file.read_bytes()).hexdigest() == document["rows"][0]["origin"]["sha256"]
    assert rs.verify_origins(document) == []
    shutil.copy(run_file, runs / "run_a" / "copy.json")
    monkeypatch.setitem(rs.ORIGIN_ARTIFACTS, "vision_test_metrics", ("experiments_runs_dir", "run_a/*.json"))
    assert _codes(rs.verify_origins(document)) == [("origin_ambiguous", "S01")]
    # an unknown logical name, and a value that no longer equals the origin's
    unknown = json.loads(json.dumps(document))
    unknown["rows"][0]["origin"]["artifact"] = "never_registered"
    assert _codes(rs.verify_origins(unknown)) == [("origin_unknown", "S01")]
    monkeypatch.setitem(rs.ORIGIN_ARTIFACTS, "vision_test_metrics", ("experiments_runs_dir", "run_a/test_metrics.json"))
    changed = json.loads(json.dumps(document))
    changed["rows"][0]["value"] = 0.5
    changed["rows"][0]["origin"]["sha256"] = hashlib.sha256(run_file.read_bytes()).hexdigest()
    assert _codes(rs.verify_origins(changed)) == [("origin_value_mismatch", "S01")]
    assert _codes(rs.verify_origins({"schema": "x"})) == [("snapshot_invalid", None)]

    # the Appendix A row must point at its own snapshot row and name its own origin
    tampered = json.loads((root / rs.SNAPSHOT_RELPATH).read_text(encoding="utf-8"))
    tampered["rows"][0]["sid"] = "S07"
    (root / rs.SNAPSHOT_RELPATH).write_text(json.dumps(tampered), encoding="utf-8")
    assert ("snapshot_row_sid_mismatch", "S01") in _codes(rs.check_sources(parsed, root))
    wrong_name = report.replace("origin=vision_test_metrics", "origin=other_metrics")
    assert _codes(rs.check_sources(rs.parse_report(wrong_name), root)) == [("snapshot_row_sid_mismatch", "S01")]
    (root / rs.SNAPSHOT_RELPATH).write_text(json.dumps(document), encoding="utf-8")
    assert _codes(rs.check_sources(rs.parse_report(wrong_name), root)) == [("origin_name_mismatch", "S01")]
    # an origin row that cites an ordinary artefact instead of the snapshot cannot be checked on a clean clone
    direct = _inline([_row("S01", "0,8267", "ratio", VISION, "/metrics/roc_auc", "TRAINED-ON-REAL", "performance; origin=vision_test_metrics#/m")], body="0,8267 [S01]")
    assert ("origin_requires_snapshot", "S01") in _codes(rs.check_sources(rs.parse_report(direct), root))


def test_snapshot_rows_are_artifact_refs_and_refusals_write_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runs = tmp_path / "runs"
    _write_json(runs, "run_a/test_metrics.json", {"honesty_level": "TRAINED-ON-REAL (note)", "metrics": {"roc_auc": 0.8267, "n": 30}})
    monkeypatch.setenv("WSI_EXPERIMENTS_RUNS_DIR", str(runs))
    monkeypatch.setitem(rs.ORIGIN_ARTIFACTS, "vision_test_metrics", ("experiments_runs_dir", "*/test_metrics.json"))

    def report(value: str = "0,8267", pointer: str = "/metrics/roc_auc", honesty: str = "TRAINED-ON-REAL") -> str:
        row = _row("S01", value, "ratio", rs.SNAPSHOT_RELPATH, "/rows/0/value", honesty, f"performance; origin=vision_test_metrics#{pointer}")
        return _inline([row], body=f"{value} [S01].")

    out = tmp_path / "out" / "v1_report_sources.json"
    document, path = rs.snapshot(rs.parse_report(report()), tmp_path, out=out)
    assert path == out and json.loads(out.read_text(encoding="utf-8")) == document
    assert document["schema"] == "report-sources/1" and list(document) == ["schema", "rows"]
    (row,) = document["rows"]
    assert set(row) == {"sid", "value", "unit", "origin", "pointer", "honesty_level"}
    sha = hashlib.sha256((runs / "run_a" / "test_metrics.json").read_bytes()).hexdigest()
    assert row["origin"] == privacy.artifact_ref("vision_test_metrics", sha)  # exactly {artifact, sha256}, never a path
    assert row["pointer"] == ["metrics", "roc_auc"] and row["value"] == 0.8267 and row["honesty_level"] == "TRAINED-ON-REAL"
    assert privacy.scan_committed_json(document) == []
    assert str(tmp_path) not in out.read_text(encoding="utf-8")
    assert rs.pointer_from_tokens(row["pointer"]) == "/metrics/roc_auc"
    assert rs.pointer_tokens("/a~1b/c~0d") == ["a/b", "c~d"]

    def refusal(text: str, origins: dict[str, list[Path]] | None = None) -> str:
        target = tmp_path / "refused" / "snap.json"
        with pytest.raises(rs.SnapshotError) as err:
            rs.snapshot(rs.parse_report(text), tmp_path, origins, out=target)
        assert not target.parent.exists()  # nothing was written
        return err.value.code

    assert refusal(report(value="0,9")) == "origin_value_mismatch"
    assert refusal(report(pointer="/metrics/absent")) == "origin_unresolved"
    assert refusal(report(honesty="REAL-VERIFIED")) == "honesty_mismatch"
    assert refusal(report(honesty="BLOCKED")) == "honesty_invalid"
    assert refusal(report(), {"vision_test_metrics": [runs / "run_a" / "test_metrics.json", runs / "run_a" / "test_metrics.json"]}) == "origin_ambiguous"
    assert refusal(report(), {"vision_test_metrics": []}) == "origin_unresolved"
    monkeypatch.setitem(rs.ORIGIN_ARTIFACTS, "bad_glob", ("experiments_runs_dir", "../*"))
    monkeypatch.setitem(rs.ORIGIN_ARTIFACTS, "bad_root", ("os_getcwd", "*"))
    assert rs.origin_candidates("bad_glob") == [] and rs.origin_candidates("bad_root") == []

    # the committed-JSON scan still refuses a leaking row (here a path-like unit), before any byte is written
    leaky = report().replace("| ratio |", "| /home/x/y |")
    target = tmp_path / "leak" / "snap.json"
    with pytest.raises(privacy.PrivacyLeakError):
        rs.snapshot(rs.parse_report(leaky), tmp_path, out=target)
    assert not target.exists()


# --------------------------------------------------------------------------- honesty and performance rules (R-23, D-41)
def test_synthetic_artefact_cannot_back_performance(tmp_path: Path) -> None:
    _write_json(tmp_path, "a/synthetic.json", {"honesty_level": "SYNTHETIC-TESTED", "auc": 0.9})
    _write_json(tmp_path, "a/mixed.json", {"honesty_level": "SYNTHETIC-TESTED content (watermarked); REAL-VERIFIED runtime", "auc": 0.9})
    _write_json(tmp_path, "a/implemented.json", {"honesty_level": "IMPLEMENTED", "n": 3})

    def sources(rows: list[str], body: str = "0,9 [S01].", section3: str = "") -> list[tuple[str, str | None]]:
        return _sources(_inline(rows, body=body, section3=section3), tmp_path)

    perf = _row("S01", "0,9", "ratio", "a/synthetic.json", "/auc", "SYNTHETIC-TESTED", "performance: ROC-AUC")
    assert sources([perf]) == [("synthetic_backs_performance", "S01")]
    mislabeled = _row("S01", "0,9", "ratio", "a/synthetic.json", "/auc", "REAL-VERIFIED", "performance: ROC-AUC")
    assert sources([mislabeled]) == [("honesty_mismatch", "S01"), ("synthetic_backs_performance", "S01")]
    # the same artefact cited in the section 3 table, whatever the note says
    plain = _row("S01", "0,9", "ratio", "a/synthetic.json", "/auc", "SYNTHETIC-TESTED", "systems: mechanics")
    assert sources([plain]) == []
    assert sources([plain], section3="| ROC-AUC | 0,9 [S01] |") == [("synthetic_backs_performance", "S01")]
    # a mixed label is its lowest level: it never backs performance and never equals REAL-VERIFIED
    mixed = _row("S01", "0,9", "ratio", "a/mixed.json", "/auc", "SYNTHETIC-TESTED", "performance: ROC-AUC")
    assert sources([mixed]) == [("synthetic_backs_performance", "S01")]
    mixed_up = _row("S01", "0,9", "ratio", "a/mixed.json", "/auc", "REAL-VERIFIED", "systems: runtime")
    assert sources([mixed_up]) == [("honesty_mismatch", "S01")]
    implemented = _row("S01", "3", "n", "a/implemented.json", "/n", "IMPLEMENTED", "Performance claim")
    assert sources([implemented], body="3 [S01].") == [("synthetic_backs_performance", "S01")]


def test_blocked_rows_and_honesty_labels(tmp_path: Path) -> None:
    _write_json(tmp_path, "a/real.json", {"honesty_level": "TRAINED-ON-REAL", "auc": 0.8})
    _write_json(tmp_path, "a/unlabelled.json", {"auc": 0.8})
    section3 = "| ROC-AUC | — [S01] |"

    def sources(rows: list[str], body: str = "— [S01].", section3: str = section3) -> list[tuple[str, str | None]]:
        return _sources(_inline(rows, body=body, section3=section3), tmp_path)

    blocked = _row("S01", "—", "—", "—", "—", "BLOCKED", "performance: no trained model")
    assert sources([blocked]) == []  # BLOCKED: value "—", no artefact; allowed inside the section 3 table
    assert sources([_row("S01", "0,8", "ratio", "—", "—", "BLOCKED", "x")]) == [("blocked_row_has_value", "S01")]
    assert sources([_row("S01", "—", "—", "a/real.json", "/auc", "BLOCKED", "x")]) == [("blocked_row_has_source", "S01")]
    assert sources([blocked], body="0,8 [S01].") == [("blocked_value_rendered", "S01")]
    assert sources([_row("S01", "—", "—", "a/real.json", "/auc", "TRAINED-ON-REAL", "x")]) == [("value_missing", "S01")]
    assert sources([_row("S01", "0,8", "ratio", "—", "—", "TRAINED-ON-REAL", "x")], body="0,8 [S01].") == [("artefact_missing", "S01")]

    ok = _row("S01", "0,8", "ratio", "a/real.json", "/auc", "TRAINED-ON-REAL", "performance: ROC-AUC")
    assert sources([ok], body="0,8 [S01].", section3="") == []
    assert sources([ok.replace("TRAINED-ON-REAL", "REAL-VERIFIED")], body="0,8 [S01].", section3="") == [("honesty_mismatch", "S01")]
    assert sources([ok.replace("TRAINED-ON-REAL", "TRAINED")], body="0,8 [S01].", section3="") == [("honesty_invalid", "S01")]
    unlabelled = _row("S01", "0,8", "ratio", "a/unlabelled.json", "/auc", "TRAINED-ON-REAL", "x")
    assert sources([unlabelled], body="0,8 [S01].", section3="") == [("artefact_honesty_missing", "S01")]
    _write_json(tmp_path, "a/odd.json", {"honesty_level": "unknown wording", "auc": 0.8})
    odd = _row("S01", "0,8", "ratio", "a/odd.json", "/auc", "TRAINED-ON-REAL", "x")
    assert sources([odd], body="0,8 [S01].", section3="") == [("artefact_honesty_invalid", "S01")]
    (tmp_path / "a" / "broken.json").write_text("{not json", encoding="utf-8")
    broken = _row("S01", "0,8", "ratio", "a/broken.json", "/auc", "TRAINED-ON-REAL", "x")
    assert sources([broken], body="0,8 [S01].", section3="") == [("artefact_unreadable", "S01")]


def test_per_entry_honesty_level_of_a_record_without_a_top_level_label(tmp_path: Path) -> None:
    """A record such as docs/test-counts.json labels each suite; the row's level is the enclosing entry's (18-32)."""
    record = {
        "schema": "x/1",
        "suites": [
            {"id": "a", "passed": 7, "honesty_level": "SYNTHETIC-TESTED"},
            {"id": "b", "passed": 9, "honesty_level": "REAL-VERIFIED"},
            {"id": "c", "passed": 4},
        ],
    }
    _write_json(tmp_path, "a/record.json", record)

    def sources(row: str, body: str) -> list[tuple[str, str | None]]:
        return _sources(_inline([row], body=body, section3=""), tmp_path)

    ok = _row("S01", "7", "tests", "a/record.json", "/suites/0/passed", "SYNTHETIC-TESTED", "x")
    assert sources(ok, "7 [S01].") == []
    # the nearest enclosing label decides: a row cannot claim more than its own entry says
    assert sources(ok.replace("SYNTHETIC-TESTED", "REAL-VERIFIED"), "7 [S01].") == [("honesty_mismatch", "S01")]
    other = _row("S01", "9", "tests", "a/record.json", "/suites/1/passed", "SYNTHETIC-TESTED", "x")
    assert sources(other, "9 [S01].") == [("honesty_mismatch", "S01")]
    # an entry without a label, and no label above it, stays an error
    unlabelled = _row("S01", "4", "tests", "a/record.json", "/suites/2/passed", "SYNTHETIC-TESTED", "x")
    assert sources(unlabelled, "4 [S01].") == [("artefact_honesty_missing", "S01")]
    # a top-level label still wins over a deeper one
    _write_json(tmp_path, "a/top.json", {"honesty_level": "IMPLEMENTED", "e": {"honesty_level": "REAL-VERIFIED", "n": 3}})
    top = _row("S01", "3", "tests", "a/top.json", "/e/n", "IMPLEMENTED", "x")
    assert sources(top, "3 [S01].") == []


def test_yaml_artefacts_and_string_values(tmp_path: Path) -> None:
    (tmp_path / "cfg").mkdir()
    (tmp_path / "cfg" / "paper.yaml").write_text("honesty_level: REAL-VERIFIED\nname: AGDPF-Net\nacc: 98.46\n", encoding="utf-8")
    rows = [
        _row("S01", "98,46", "%", "cfg/paper.yaml", "/acc", "REAL-VERIFIED", "paper"),
        _row("S02", "AGDPF-Net", "—", "cfg/paper.yaml", "/name", "REAL-VERIFIED", "paper"),
    ]
    assert _sources(_inline(rows, body="98,46 [S01] và AGDPF-Net [S02]."), tmp_path) == []
    assert _sources(_inline([rows[1].replace("AGDPF-Net |", "Other |", 1)], body="x [S02]."), tmp_path) == [("value_mismatch", "S02")]


# --------------------------------------------------------------------------- import guard
def test_report_sources_imports_no_torch() -> None:
    code = (
        "import sys\n"
        "import wsi_ai.evaluation.report_sources as rs\n"
        "parsed = rs.parse_report('## Lời cảm ơn và giấy phép\\nx\\n')\n"
        "rs.check_acknowledgement(parsed)\n"
        "rs.check_forbidden_content(parsed, scan_published=lambda text, **kw: [])\n"
        "heavy = [m for m in ('torch', 'numpy', 'scipy', 'timm', 'transformers', 'qdrant_client', 'httpx', 'openslide', 'h5py', 'cv2') if m in sys.modules]\n"
        "assert not heavy, f'heavy imports: {heavy}'\n"
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120, check=False)
    assert result.returncode == 0, result.stderr[-2000:]
