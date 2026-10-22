"""Phase 18 (18-03): the one committed-JSON write path (D-05, D-05a, user decision 2).

``write_committed_json`` scans before it writes and publishes atomically; ``placeholderize`` turns
absolute roots into the ``$REPO`` / ``$CLONE`` / ``$DATA_ROOT`` / ``$TMP`` / ``$RUNS`` placeholders.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from wsi_ai.committed_json import (
    PHASE18_SCHEMAS,
    PLACEHOLDERS,
    placeholderize,
    write_committed_json,
)
from wsi_ai.privacy import PrivacyLeakError

AI_ROOT = Path(__file__).resolve().parents[1]

CLEAN = {
    "schema": "bottlenecks/1",
    "schema_version": "bottlenecks/1",
    "rows": [{"role": "cmu1", "stage": "tile", "p95_ms": 12.5, "honesty_level": "REAL-VERIFIED"}],
    "source": "$REPO/src/backend/scripts/perf_check.py",
}


def test_placeholders_and_schema_names_are_the_documented_sets() -> None:
    assert PLACEHOLDERS == ("$REPO", "$CLONE", "$DATA_ROOT", "$TMP", "$RUNS")
    assert len(PHASE18_SCHEMAS) == 8
    assert "bottlenecks/1" in PHASE18_SCHEMAS


def test_write_committed_json_atomic_and_scanned(tmp_path: Path) -> None:
    target = tmp_path / "out" / "bottlenecks.json"
    written = write_committed_json(target, CLEAN)
    assert written == target
    text = target.read_text(encoding="utf-8")
    assert text.endswith("\n")
    assert json.loads(text) == CLEAN
    assert sorted(p.name for p in target.parent.iterdir()) == ["bottlenecks.json"]  # no temporary left

    leaking = {**CLEAN, "note": "pat_0123456789abcdef"}
    refused = tmp_path / "out" / "refused.json"
    with pytest.raises(PrivacyLeakError) as err:
        write_committed_json(refused, leaking)
    assert "pat_0123456789abcdef" not in str(err.value)
    assert not refused.exists()
    assert sorted(p.name for p in target.parent.iterdir()) == ["bottlenecks.json"]

    # a refused rewrite keeps the previous good file byte for byte
    with pytest.raises(PrivacyLeakError):
        write_committed_json(target, leaking)
    assert target.read_text(encoding="utf-8") == text


def test_write_committed_json_requires_a_string_schema(tmp_path: Path) -> None:
    for payload in ({"rows": []}, {"schema": 1}, {"schema": None}):
        with pytest.raises(ValueError, match="schema"):
            write_committed_json(tmp_path / "x.json", payload)
    assert list(tmp_path.iterdir()) == []


def test_write_committed_json_keeps_non_ascii_text(tmp_path: Path) -> None:
    target = write_committed_json(tmp_path / "vi.json", {"schema": "report-sources/1", "label": "Kiểm tra"})
    assert "Kiểm tra" in target.read_text(encoding="utf-8")


def test_refuses_perf_json_suffix(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="perf.json"):
        write_committed_json(tmp_path / "latency.perf.json", CLEAN)
    assert list(tmp_path.iterdir()) == []


def test_placeholderize_replaces_roots_longest_first(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    data_root = repo / "data"
    roots = {"$REPO": repo, "$DATA_ROOT": data_root}
    text = f"{data_root}/knowledge/raw and {repo}/src/ai and {repo}"
    assert placeholderize(text, roots) == "$DATA_ROOT/knowledge/raw and $REPO/src/ai and $REPO"
    # a placeholder is never rewritten again, and a sibling directory is not a prefix match
    sibling = f"{repo}-clone/x"
    with pytest.raises(ValueError):
        placeholderize(sibling, roots)
    assert placeholderize("--out $RUNS/r1 relative/path", roots) == "--out $RUNS/r1 relative/path"


def test_placeholderize_refuses_leftover_absolute_path(tmp_path: Path) -> None:
    roots = {"$REPO": tmp_path / "repo"}
    for text in ("/usr/bin/python3.12", "--python /usr/bin/python3.12", "home ~/x", "http://127.0.0.1:8000"):
        with pytest.raises(ValueError) as err:
            placeholderize(text, roots)
        assert "usr" not in str(err.value) and "127.0.0.1" not in str(err.value)  # the text is never echoed
    with pytest.raises(ValueError, match="placeholder"):
        placeholderize("x", {"$HOME": tmp_path})
    with pytest.raises(ValueError, match="absolute"):
        placeholderize("x", {"$REPO": Path("relative/root")})
    with pytest.raises(ValueError, match="broad"):
        placeholderize("x", {"$REPO": Path("/")})


def test_committed_json_imports_no_torch() -> None:
    code = (
        "import sys; import wsi_ai.committed_json; "
        "bad = [m for m in ('torch', 'numpy', 'scipy', 'timm', 'transformers', 'qdrant_client', 'httpx', 'openslide') "
        "if m in sys.modules]; "
        "assert not bad, f'heavy import: {bad}'"
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + existing if existing else "")
    result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120, check=False)
    assert result.returncode == 0, result.stderr[-2000:]
