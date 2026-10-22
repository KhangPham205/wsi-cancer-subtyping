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
    TEST_DOUBLE_SWITCHES,
    PointerError,
    active_test_doubles,
    git_state,
    honesty_tokens,
    normalize_honesty,
    placeholderize,
    resolve_pointer,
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


def test_resolve_pointer_rfc6901() -> None:
    doc = {
        "foo": ["bar", "baz"],
        "": 0,
        "a/b": 1,
        "c%d": 2,
        "e^f": 3,
        "g|h": 4,
        "i\\j": 5,
        "k\"l": 6,
        " ": 7,
        "m~n": 8,
        "nested": {"rows": [{"p95": 1.5}]},
    }
    assert resolve_pointer(doc, "") is doc  # the whole document
    assert resolve_pointer(doc, "/foo") == ["bar", "baz"]
    assert resolve_pointer(doc, "/foo/0") == "bar"
    assert resolve_pointer(doc, "/") == 0
    assert resolve_pointer(doc, "/a~1b") == 1
    assert resolve_pointer(doc, "/c%d") == 2
    assert resolve_pointer(doc, "/e^f") == 3
    assert resolve_pointer(doc, "/g|h") == 4
    assert resolve_pointer(doc, "/i\\j") == 5
    assert resolve_pointer(doc, '/k"l') == 6
    assert resolve_pointer(doc, "/ ") == 7
    assert resolve_pointer(doc, "/m~0n") == 8
    assert resolve_pointer(doc, "/nested/rows/0/p95") == 1.5
    assert resolve_pointer({"~1": "x", "/": "y"}, "/~01") == "x"  # ~01 is "~1", not "/"
    for bad in ("foo", "/missing", "/foo/2", "/foo/-", "/foo/01", "/foo/x", "/foo/0/deeper", "/a~", "/a~2b", "/nested/0"):
        with pytest.raises(PointerError):
            resolve_pointer(doc, bad)


def test_normalize_honesty_leading_token_and_mixed() -> None:
    # the two non-enum strings of research F-9
    real = "REAL-VERIFIED (retrieval mechanics on the real index; no quality claim)"
    mixed = "SYNTHETIC-TESTED content (watermarked synthetic model); REAL-VERIFIED runtime"
    assert honesty_tokens(real) == ["REAL-VERIFIED"]
    assert normalize_honesty(real) == "REAL-VERIFIED"
    assert honesty_tokens(mixed) == ["SYNTHETIC-TESTED", "REAL-VERIFIED"]  # two tokens: a mixed label
    assert normalize_honesty(mixed) == "SYNTHETIC-TESTED"
    assert normalize_honesty("TRAINED-ON-REAL") == "TRAINED-ON-REAL"
    assert honesty_tokens("BLOCKED then IMPLEMENTED") == ["BLOCKED", "IMPLEMENTED"]
    for none in ("", "verified", "REAL-VERIFIEDX", "NOT-REAL-VERIFIED", "real-verified"):
        with pytest.raises(ValueError):
            honesty_tokens(none)


def test_git_state_reports_dirty_tree(tmp_path: Path) -> None:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
    }

    def run(*argv: str) -> None:
        subprocess.run(["git", *argv], cwd=tmp_path, env=env, check=True, capture_output=True, timeout=60)

    run("init", "-q")
    (tmp_path / "a.txt").write_text("a", encoding="utf-8")
    run("add", "a.txt")
    run("-c", "commit.gpgsign=false", "commit", "-q", "-m", "init")
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=tmp_path, env=env, check=True, capture_output=True, text=True, timeout=60
    ).stdout.strip()
    commit, dirty = git_state(tmp_path)
    assert (commit, dirty) == (head, False)
    (tmp_path / "a.txt").write_text("changed", encoding="utf-8")
    assert git_state(tmp_path) == (head, True)
    (tmp_path / "untracked.txt").write_text("u", encoding="utf-8")
    run("checkout", "-q", "--", "a.txt")
    assert git_state(tmp_path) == (head, True)  # an untracked file also makes the tree dirty


def test_git_state_outside_a_work_tree_is_none(tmp_path: Path) -> None:
    missing = tmp_path / "does-not-exist"
    assert git_state(missing) == (None, None)


def test_active_test_doubles_detects_each_switch() -> None:
    assert active_test_doubles({}) == []
    assert active_test_doubles({"PATH": "/usr/bin", "WSI_DATA_DIR": "/x"}) == []
    assert set(TEST_DOUBLE_SWITCHES) == {
        "WSI_ALLOW_SYNTHETIC_CORPUS",
        "WSI_ALLOW_SYNTHETIC_MODELS",
        "WSI_ALLOW_FAKE_LLM",
        "WSI_LLM_PROVIDER",
        "WSI_RETRIEVER",
        "WSI_ASSISTANT_QUERY_EMBEDDER",
    }
    on_values = {
        "WSI_ALLOW_SYNTHETIC_CORPUS": ["1", "true", "YES", "On"],
        "WSI_ALLOW_SYNTHETIC_MODELS": ["1", "TRUE", "yes", "on"],
        "WSI_ALLOW_FAKE_LLM": ["1", "True", "yes", "ON"],
        "WSI_LLM_PROVIDER": ["fake", "FAKE"],
        "WSI_RETRIEVER": ["fixture", "Fixture"],
        "WSI_ASSISTANT_QUERY_EMBEDDER": ["fake", "Fake"],
    }
    for name, values in on_values.items():
        for value in values:
            assert active_test_doubles({name: value}) == [name]
    for name in ("WSI_ALLOW_SYNTHETIC_CORPUS", "WSI_ALLOW_SYNTHETIC_MODELS", "WSI_ALLOW_FAKE_LLM"):
        for off in ("0", "false", "no", "off", ""):
            assert active_test_doubles({name: off}) == []
    assert active_test_doubles({"WSI_LLM_PROVIDER": "ollama", "WSI_RETRIEVER": "qdrant"}) == []
    assert active_test_doubles({"WSI_ASSISTANT_QUERY_EMBEDDER": "ollama"}) == []
    everything = {name: "1" for name in TEST_DOUBLE_SWITCHES}
    everything.update({"WSI_LLM_PROVIDER": "fake", "WSI_RETRIEVER": "fixture", "WSI_ASSISTANT_QUERY_EMBEDDER": "fake"})
    assert active_test_doubles(everything) == sorted(TEST_DOUBLE_SWITCHES)
    # names only: no value ever appears in the result
    assert all(value not in " ".join(active_test_doubles(everything)) for value in ("fake", "fixture", "=1"))


def test_phase18_schema_names_include_the_documented_eight() -> None:
    assert PHASE18_SCHEMAS == {
        "bottlenecks/1",
        "api-latency/1",
        "inference-e2e/1",
        "phase18-perf/1",
        "repro-run/1",
        "demo-smoke/1",
        "report-sources/1",
        "test-counts/1",
    }
