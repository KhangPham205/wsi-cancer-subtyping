"""Index operator CLI tracer: build → verify → activate → list (KB-05, 11-26 Task 1).

A prepared synthetic corpus goes through the operator CLI only: ``index
build`` publishes a verified index, ``index verify --audits`` passes,
``index activate`` writes the pointer and ``index list`` shows it.  The fake
embedder keeps the tracer offline; the switch is the only fixture bypass.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from wsi_ai.knowledge.testing.synthetic import prepare_synthetic_knowledge
from wsi_ai.runtime.paths import repo_root


def _run_index(argv: list[str], capsys) -> tuple[int, dict]:
    """Run one ``index …`` command in-process and parse its stdout JSON object."""
    from wsi_ai.knowledge import cli

    rc = cli.main(["index", *argv])
    return rc, json.loads(capsys.readouterr().out)


def test_build_verify_activate_list(tmp_path: Path, monkeypatch, capsys) -> None:
    """The operator lifecycle on the synthetic corpus in tmp dirs (D-37, D-40)."""
    monkeypatch.setenv("WSI_ALLOW_SYNTHETIC_CORPUS", "1")
    prepared = prepare_synthetic_knowledge(tmp_path / "prep")
    data_dir = tmp_path / "kdata"
    normalized = data_dir / "normalized"
    monkeypatch.setenv("WSI_KNOWLEDGE_DATA_DIR", str(data_dir))
    indexes = tmp_path / "indexes"
    build_flags = [
        "--raw-dir",
        str(prepared.raw_root),
        "--normalized-dir",
        str(normalized),
        "--indexes-dir",
        str(indexes),
        "--knowledge-dir",
        str(prepared.knowledge_dir),
    ]
    dir_flags = [
        "--indexes-dir",
        str(indexes),
        "--knowledge-dir",
        str(prepared.knowledge_dir),
    ]

    rc, built = _run_index(
        ["build", "--embedder", "fake:hash-v1", "--device", "cpu", *build_flags], capsys
    )
    assert rc == 0, built
    assert built["ok"] is True
    index_id = built["index_id"]
    assert built["published_verified"] is True
    for value in built["paths"].values():
        assert Path(value).is_absolute(), value

    rc, verified = _run_index(
        ["verify", "--index-id", index_id, "--audits", *dir_flags], capsys
    )
    assert rc == 0, verified
    assert verified["ok"] is True

    rc, activated = _run_index(
        ["activate", "--index-id", index_id, "--note", "tracer", *dir_flags], capsys
    )
    assert rc == 0, activated
    assert activated["ok"] is True
    active = json.loads((indexes / "active.json").read_bytes())
    assert active["index_id"] == index_id

    rc, listed = _run_index(["list", *dir_flags], capsys)
    assert rc == 0, listed
    assert index_id in [entry["index_id"] for entry in listed["indexes"]]


def test_build_dir_flags_resolve_against_repo_root(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Relative directory flags resolve against the repo root, never the CWD (D-05)."""
    monkeypatch.setenv("WSI_ALLOW_SYNTHETIC_CORPUS", "1")
    monkeypatch.chdir(tmp_path)
    prepared = prepare_synthetic_knowledge(tmp_path / "prep")
    rc, planned = _run_index(
        [
            "build",
            "--embedder",
            "fake:hash-v1",
            "--dry-run",
            "--raw-dir",
            str(prepared.raw_root),
            "--normalized-dir",
            "rel_norm_cli_t1",
            "--indexes-dir",
            "rel_indexes_cli_t1",
            "--knowledge-dir",
            str(prepared.knowledge_dir),
        ],
        capsys,
    )
    assert rc == 0, planned
    root = repo_root()
    assert Path(planned["paths"]["indexes_dir"]) == root / "rel_indexes_cli_t1"
    assert Path(planned["paths"]["normalized_dir"]) == root / "rel_norm_cli_t1"
    assert not (root / "rel_indexes_cli_t1").exists()
    assert not (root / "rel_norm_cli_t1").exists()
    assert list(tmp_path.iterdir()) == [tmp_path / "prep"]


def test_build_dry_run_writes_nothing(tmp_path: Path, monkeypatch, capsys) -> None:
    """``--dry-run`` answers identities and counts without creating a file (D-37)."""
    monkeypatch.setenv("WSI_ALLOW_SYNTHETIC_CORPUS", "1")
    prepared = prepare_synthetic_knowledge(tmp_path / "prep")
    before = sorted(path.relative_to(tmp_path).as_posix() for path in tmp_path.rglob("*"))
    rc, planned = _run_index(
        [
            "build",
            "--embedder",
            "fake:hash-v1",
            "--dry-run",
            "--raw-dir",
            str(prepared.raw_root),
            "--normalized-dir",
            str(tmp_path / "normalized"),
            "--indexes-dir",
            str(tmp_path / "indexes"),
            "--knowledge-dir",
            str(prepared.knowledge_dir),
        ],
        capsys,
    )
    assert rc == 0, planned
    assert planned["index_id"].startswith("idx_")
    assert planned["vectors_id"].startswith("vec_")
    assert planned["counts"]["n_sources"] > 0
    assert not (tmp_path / "indexes").exists()
    assert not (tmp_path / "normalized").exists()
    after = sorted(path.relative_to(tmp_path).as_posix() for path in tmp_path.rglob("*"))
    assert after == before
    assert "WSI_ALLOW_SYNTHETIC_CORPUS" in os.environ
