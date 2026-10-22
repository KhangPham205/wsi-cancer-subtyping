"""Confidence display formatter and its shared case file (D-37, R-44, XR-11).

The case file ``fixtures/confidence_format_cases.json`` is shared with Phases 10, 13, 15 and 17.
"""

from __future__ import annotations

import ast
import builtins
import inspect
import json
import math
import subprocess
import sys
import textwrap
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest
from wsi_ai.inference import results
from wsi_ai.inference.results import format_confidence_percent

CASE_FILE = Path(__file__).parent / "fixtures" / "confidence_format_cases.json"
CASE_DATA = json.loads(CASE_FILE.read_text(encoding="utf-8"))
CASES = CASE_DATA["cases"]
RULE_HEADER = "exact-binary ROUND_HALF_UP: Decimal(value)*100 quantized to 0.1; -0 → 0.0"
MANDATORY_VALUES = (0.874, 0.0, 1.0, 0.6785, 0.8755, -0.0)


def _case_id(case: dict) -> str:
    return f"{case['value']!r}"


@pytest.mark.parametrize("case", CASES, ids=_case_id)
def test_shared_case_file_en_vi(case):
    assert format_confidence_percent(case["value"], "en") == case["en"]
    assert format_confidence_percent(case["value"], "vi") == case["vi"]


def test_exact_binary_rounding_traps():
    assert format_confidence_percent(0.0015, "en") == "0.2%"
    assert format_confidence_percent(0.6785, "en") == "67.8%"
    assert format_confidence_percent(0.8755, "en") == "87.5%"
    assert format_confidence_percent(0.0005, "en") == "0.1%"
    assert format_confidence_percent(0.8745, "en") == "87.5%"
    assert format_confidence_percent(0.9995, "en") == "100.0%"

    # Why the exact-binary rule: rounding the shortest repr instead gives a different digit.
    def via_str(v: float) -> str:
        return f"{(Decimal(str(v)) * 100).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP):.1f}%"

    assert via_str(0.6785) == "67.9%"
    assert via_str(0.8755) == "87.6%"


def test_negative_zero_and_trailing_zero():
    assert format_confidence_percent(-0.0, "en") == "0.0%"
    assert format_confidence_percent(-0.0, "vi") == "0,0%"
    assert format_confidence_percent(0.05, "en") == "5.0%"
    assert format_confidence_percent(0.05, "vi") == "5,0%"


@pytest.mark.parametrize(
    ("value", "lang"),
    [
        (float("nan"), "en"),
        (float("inf"), "en"),
        (float("-inf"), "en"),
        (-0.01, "en"),
        (1.0001, "en"),
        (True, "en"),
        (False, "vi"),
        ("0.5", "en"),
        (None, "en"),
        (0.5, "fr"),
        (0.5, "EN"),
    ],
)
def test_rejects_nan_inf_out_of_range_bool_bad_lang(value, lang):
    with pytest.raises(ValueError):
        format_confidence_percent(value, lang)


def test_case_file_schema():
    assert CASE_DATA["schema"] == "confidence-format-cases/1.0"
    assert CASE_DATA["rule"] == RULE_HEADER
    assert len(CASES) == 13
    for case in CASES:
        assert set(case) >= {"value", "en", "vi", "why"}
        assert case["why"]
    keys = [(float(c["value"]), math.copysign(1.0, float(c["value"]))) for c in CASES]
    assert len(set(keys)) == len(keys), "case values must be unique (-0.0 distinct from 0)"
    present = {(float(c["value"]), math.copysign(1.0, float(c["value"]))) for c in CASES}
    for mandatory in MANDATORY_VALUES:
        assert (mandatory, math.copysign(1.0, mandatory)) in present, f"mandatory row {mandatory!r} missing"


def test_formatter_stdlib_only():
    code = textwrap.dedent(
        """
        import sys
        import wsi_ai.inference.results
        assert 'torch' not in sys.modules, 'results.py must stay torch-free'
        """
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr

    source = textwrap.dedent(inspect.getsource(format_confidence_percent))
    func = ast.parse(source).body[0]
    assert isinstance(func, ast.FunctionDef)
    local_names = {a.arg for a in func.args.args}
    for node in ast.walk(func):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            local_names.add(node.id)
    allowed = {"Decimal", "ROUND_HALF_UP", "Literal"} | set(dir(builtins)) | local_names
    used = {n.id for n in ast.walk(func) if isinstance(n, ast.Name)}
    assert used <= allowed, f"unexpected names in formatter: {sorted(used - allowed)}"
    # The module imports only stdlib for the formatter.
    assert results.Decimal is Decimal
