"""Phase 18 (18-11): the D-42 provenance checker of the final report, proven on a fixture report.

The fixture lives in ``tests/fixtures/report_sources/``: a short Vietnamese report with three S-IDs (one rendered as a
percentage), two artefact JSONs, and a three-line ``REQUIREMENTS.md``.  No real slide id, barcode or absolute path is in
it.  Tracked-ness is injected (``is_tracked``) except in the tests that build a throw-away git repository.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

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
