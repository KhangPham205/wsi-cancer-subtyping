"""Suite-coverage meta-tests: every code path the exit checklist names (D-26, D-20, RET-04).

These tests assert the suite exercises every provenance reason code, every
index-failure reason through the wrapper plus ``templates_incompatible``,
and every drop stage.  They read the suite structurally (test names and
sources), so removing a reason-code test fails the corresponding meta-test.
"""

from __future__ import annotations

import ast
from pathlib import Path

from wsi_ai.evidence_io import STAGE_ORDER
from wsi_ai.retrieval.provenance import REASON_CODES

SUITE = sorted((Path(__file__).parent).glob("test_retrieval_*.py"))
assert SUITE, "the retrieval suite is missing"


def _test_functions(path: Path) -> dict[str, str]:
    """Test function name to its lowercased source segment."""
    text = path.read_text(encoding="utf-8")
    tree = ast.parse(text)
    found = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
            found[node.name] = (ast.get_source_segment(text, node) or "").lower()
    return found


def _all_functions() -> dict[str, str]:
    merged: dict[str, str] = {}
    for path in SUITE:
        for name, source in _test_functions(path).items():
            merged[f"{path.name}::{name}"] = source
    return merged


def test_every_reason_code_exercised() -> None:
    """Each of the 11 D-26 reason codes names at least one suite test."""
    assert len(REASON_CODES) == 11
    functions = _all_functions()
    missing = [
        code
        for code in REASON_CODES
        if not any(code in name.lower() for name in functions)
    ]
    assert missing == [], f"reason codes without a dedicated suite test: {missing}"


def test_every_index_failure_reason_exercised() -> None:
    """Every Phase 11 index-failure reason runs through the wrapper (D-20, XR-10)."""
    from wsi_ai.knowledge.testing.index_corruptions import INDEX_CORRUPTION_CASES

    assert len(INDEX_CORRUPTION_CASES) == 23
    # The wrapper matrix must iterate the full symbol, never a hardcoded subset:
    # that is what proves every row — every reason — runs through open_rag_index.
    matrix_path = Path(__file__).parent / "test_retrieval_index_open.py"
    text = matrix_path.read_text(encoding="utf-8")
    tree = ast.parse(text)
    matrix = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == "test_phase11_failure_matrix_through_wrapper"
    )
    segment = ast.get_source_segment(text, matrix) or ""
    assert "INDEX_CORRUPTION_CASES" in segment

    exercised = {case.expected_reason for case in INDEX_CORRUPTION_CASES}
    assert exercised == {
        "alias_collision",
        "embedder_mismatch",
        "embedder_missing",
        "index_corrupt",
        "index_missing",
        "registry_missing",
        "schema_unsupported",
        "synthetic_refused",
        "unreachable",
    }
    suite_text = "\n".join(path.read_text(encoding="utf-8") for path in SUITE)
    missing = [reason for reason in sorted(exercised) if reason not in suite_text]
    assert missing == [], f"index-failure reasons without a suite test: {missing}"
    # The one retrieval-owned reason has its own dedicated wrapper tests.
    assert "templates_incompatible" in matrix_path.read_text(encoding="utf-8")


def test_every_drop_stage_exercised() -> None:
    """Each D-33 drop stage appears in a drop assertion (floor/provenance/dedup/budget)."""
    assert tuple(STAGE_ORDER) == ("floor", "provenance", "dedup", "budget")
    functions = _all_functions()
    missing = [
        stage
        for stage in STAGE_ORDER
        if not any(f'"{stage}"' in source and "drop" in source for source in functions.values())
    ]
    assert missing == [], f"drop stages without a suite test: {missing}"
