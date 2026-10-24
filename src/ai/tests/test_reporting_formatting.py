"""Single confidence display contract checks (Phase 15, D-36, R-44, XR-11).

Covers: every shared-fixture case exact in EN and VI (a missing file fails,
never skips), the pure-delegate AST shape, and the retired second file.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

from wsi_ai.reporting.formatting import NOTO_GLYPH_FALLBACKS, format_percent, to_noto_covered

_SHARED_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "confidence_format_cases.json"
_RETIRED_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "reporting" / "format_cases.json"


def _cases() -> list[dict]:
    if not _SHARED_FIXTURE.is_file():
        raise AssertionError(f"shared confidence fixture is missing: {_SHARED_FIXTURE}")
    payload = json.loads(_SHARED_FIXTURE.read_text(encoding="utf-8"))
    cases = payload.get("cases")
    assert isinstance(cases, list) and cases, "shared fixture holds no cases"
    return cases


def test_format_percent_matches_shared_confidence_fixture() -> None:
    for case in _cases():
        assert format_percent(case["value"], "en") == case["en"], case
        assert format_percent(case["value"], "vi") == case["vi"], case


def test_format_percent_is_a_pure_delegate() -> None:
    module_path = Path(__file__).resolve().parent.parent / "wsi_ai" / "reporting" / "formatting.py"
    tree = ast.parse(module_path.read_text(encoding="utf-8"))
    delegate: ast.FunctionDef | None = None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "format_percent":
            delegate = node
    assert delegate is not None
    body = [node for node in delegate.body if not isinstance(node, ast.Expr)]
    assert len(body) == 1 and isinstance(body[0], ast.Return)
    returned = ast.dump(body[0].value)
    assert "format_confidence_percent" in returned
    source = module_path.read_text(encoding="utf-8")
    assert "from wsi_ai.inference.results import format_confidence_percent" in source


def test_no_reporting_format_cases_file() -> None:
    assert not _RETIRED_FIXTURE.exists()


def test_noto_fallback_table_maps_the_card_arrow_only() -> None:
    assert NOTO_GLYPH_FALLBACKS == {"→": "›"}


def test_to_noto_covered_maps_arrows_and_keeps_covered_text() -> None:
    arch = "resnet50_trunc_imagenet (frozen) → gated ABMIL (16/8, dropout 0.25) → linear head"
    assert to_noto_covered(arch) == arch.replace("→", "›")
    assert "→" not in to_noto_covered(arch)
    covered = "Model confidence (not severity or stage): 85,8% · — • – … ×"
    assert to_noto_covered(covered) == covered
