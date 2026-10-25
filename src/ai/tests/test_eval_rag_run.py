"""17-08: run directory, manifest and resumable JSONL (Task 1); gates, fingerprints, lock and passes follow (Tasks 2-3).

Synthetic only: every lock, run and jobs directory is a tmp dir (the autouse ``_isolate_wsi_env`` fixture).
"""

from __future__ import annotations

import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from wsi_ai.evaluation import rag_run
from wsi_ai.evaluation.rag_config import (
    LoadedConfig,
    ResolvedPaths,
    load_rag_config,
    resolve_paths,
)
from wsi_ai.evaluation.rag_run import EvalError, JsonlTable, RagEvalRun
from wsi_ai.evaluation.run_manifest import load_run_manifest
from wsi_ai.runtime.paths import (
    assert_no_absolute_paths,
    experiments_configs_dir,
    experiments_runs_dir,
)

NOW = datetime(2026, 10, 25, 14, 7, tzinfo=UTC)


def _loaded() -> LoadedConfig:
    return load_rag_config(experiments_configs_dir() / "eval_rag_v1.yaml")


def _make_run(kind: str = "ragdev") -> tuple[RagEvalRun, LoadedConfig, ResolvedPaths]:
    loaded = _loaded()
    resolved = resolve_paths(loaded.cfg, dry_run=True)
    return RagEvalRun.create(kind, loaded=loaded, resolved=resolved, now=NOW), loaded, resolved


# --------------------------------------------------------------------------- Task 1: run directory and manifest
@pytest.mark.parametrize("kind", ["ragdev", "rag"])
def test_run_dir_created_inside_runs_dir_with_kind_and_cfgsha8(kind: str) -> None:
    run, loaded, _ = _make_run(kind)
    assert run.run_id == f"20261025-1407_{kind}_{loaded.cfgsha8}"
    assert re.fullmatch(rf"\d{{8}}-\d{{4}}_{kind}_[0-9a-f]{{8}}", run.run_dir.name)
    assert run.run_dir.is_dir()
    assert run.run_dir.parent == experiments_runs_dir().resolve()
    assert run.kind == kind and run.cfgsha8 == loaded.cfgsha8
    reopened = RagEvalRun.open(run.run_id)
    assert (reopened.kind, reopened.run_id, reopened.run_dir, reopened.cfgsha8) == (kind, run.run_id, run.run_dir, run.cfgsha8)
    assert RagEvalRun.open(run.run_dir).run_dir == run.run_dir


def test_run_dir_refuses_unknown_kind_duplicates_and_foreign_dirs(tmp_path: Path) -> None:
    loaded = _loaded()
    resolved = resolve_paths(loaded.cfg, dry_run=True)
    with pytest.raises(ValueError):
        RagEvalRun.create("test", loaded=loaded, resolved=resolved, now=NOW)
    RagEvalRun.create("rag", loaded=loaded, resolved=resolved, now=NOW)
    with pytest.raises(EvalError) as again:
        RagEvalRun.create("rag", loaded=loaded, resolved=resolved, now=NOW)
    assert again.value.error_code == "internal"
    stray = tmp_path / "20261025-1407_other_0123abcd"
    stray.mkdir()
    with pytest.raises(EvalError) as foreign:
        RagEvalRun.open(stray)
    assert foreign.value.error_code == "path_outside_repo" and foreign.value.exit_code == 2
    with pytest.raises(EvalError):
        RagEvalRun.open("../escape")


def test_manifest_resolved_paths_are_repo_relative() -> None:
    run, loaded, resolved = _make_run("ragdev")
    path = run.write_manifest(
        honesty_level="SYNTHETIC-TESTED",
        extra={"rcfg": "rcfg_" + "a" * 16, "index_id": "idx_" + "1" * 16},
        deviations=[{"id": "D-x", "note": "synthetic"}],
    )
    assert path == run.run_dir / "run_manifest.json"
    manifest = load_run_manifest(run.run_dir)
    assert manifest["kind"] == "ragdev" and manifest["run_id"] == run.run_id
    assert manifest["honesty_level"] == "SYNTHETIC-TESTED"
    assert manifest["cfgsha8"] == loaded.cfgsha8
    assert manifest["config"]["sha256"] == loaded.sha256
    assert manifest["config"]["path"] == "experiments/configs/eval_rag_v1.yaml"
    assert manifest["rcfg"] == "rcfg_" + "a" * 16
    assert manifest["seeds"]["bootstrap"] == 1337
    labels = manifest["resolved_paths"]
    assert set(labels) == set(resolved.as_dict())
    assert labels["gold_set"] == "knowledge/eval/gold_v1"
    assert labels["knowledge_dir"] == "knowledge"
    assert labels["protocol"] == "experiments/configs/eval_protocol_rag.yaml"
    assert labels["jobs_dir"] == "tmp:jobs_dir"  # the isolation fixture points it into the temp dir
    assert labels["runs_dir"] == "tmp:runs_dir"
    assert_no_absolute_paths(manifest, where="test")
    text = path.read_text(encoding="utf-8")
    for absolute in resolved.absolute_strings().values():
        assert absolute not in text


def test_manifest_extra_may_not_override_labels_or_core_keys() -> None:
    run, _, _ = _make_run()
    with pytest.raises(ValueError, match="resolved_paths"):
        run.write_manifest(honesty_level="SYNTHETIC-TESTED", extra={"resolved_paths": {}})
    with pytest.raises(Exception, match="core keys"):
        run.write_manifest(honesty_level="SYNTHETIC-TESTED", extra={"kind": "x"})
    with pytest.raises(Exception, match="absolute"):
        run.write_manifest(honesty_level="SYNTHETIC-TESTED", extra={"note": "/etc/passwd"})
    reopened = RagEvalRun.open(run.run_id)
    with pytest.raises(EvalError) as no_config:
        reopened.write_manifest(honesty_level="SYNTHETIC-TESTED")
    assert no_config.value.error_code == "internal"


# --------------------------------------------------------------------------- Task 1: resumable JSONL
def _row(item: str, cond: str = "R1", lang: str = "en", fp: str = "rcfg_" + "a" * 16, **more: object) -> dict:
    return {"item_id": item, "condition": cond, "lang": lang, "fingerprint": fp, **more}


def test_jsonl_append_fsync_and_resume_skips_done_keys(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    synced: list[int] = []
    real_fsync = os.fsync
    monkeypatch.setattr(rag_run.os, "fsync", lambda fd: (synced.append(fd), real_fsync(fd))[1])
    table = JsonlTable(tmp_path / "retrieval" / "R1" / "results.jsonl")
    assert len(table) == 0 and list(table.rows()) == []
    assert table.append(_row("q1", score=1.0)) is True
    assert table.append(_row("q2", score=0.5)) is True
    assert len(synced) >= 2  # at least one fsync per appended line
    assert table.append(_row("q1", score=99.0)) is False  # same key, skipped, never overwritten
    assert len(table) == 2
    assert table.has(_row("q2")) and table.has(("q1", "R1", "en", "rcfg_" + "a" * 16))
    assert _row("q3") not in table
    # A different condition, language or fingerprint is a different key.
    assert table.append(_row("q1", cond="R2")) and table.append(_row("q1", lang="vi")) and table.append(_row("q1", fp="rcfg_" + "b" * 16))
    lines = (tmp_path / "retrieval" / "R1" / "results.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 5 and all(json.loads(line) for line in lines)

    # Resume: a new table over the same file knows every done key and appends only the missing ones.
    resumed = JsonlTable(tmp_path / "retrieval" / "R1" / "results.jsonl")
    assert len(resumed) == 5
    assert resumed.append(_row("q1", score=7.0)) is False
    assert resumed.append(_row("q9")) is True
    assert [r["item_id"] for r in resumed.rows()][-1] == "q9"
    assert next(iter(resumed.rows()))["score"] == 1.0


def test_jsonl_vietnamese_text_is_kept_as_utf8(tmp_path: Path) -> None:
    table = JsonlTable(tmp_path / "t.jsonl")
    table.append(_row("q1", text="Ung thư biểu mô tuyến"))
    raw = (tmp_path / "t.jsonl").read_text(encoding="utf-8")
    assert "Ung thư biểu mô tuyến" in raw
    assert JsonlTable(tmp_path / "t.jsonl").has(_row("q1"))


def test_jsonl_recovers_a_torn_last_line_and_refuses_a_corrupt_middle(tmp_path: Path) -> None:
    path = tmp_path / "torn.jsonl"
    table = JsonlTable(path)
    table.append(_row("q1"))
    table.append(_row("q2"))
    with path.open("ab") as handle:
        handle.write(b'{"item_id":"q3","condition":"R1","lang":"en","finger')  # crash mid-write
    recovered = JsonlTable(path)
    assert len(recovered) == 2 and not recovered.has(_row("q3"))
    assert recovered.append(_row("q3")) is True
    assert [json.loads(line)["item_id"] for line in path.read_text(encoding="utf-8").splitlines()] == ["q1", "q2", "q3"]

    complete_no_newline = tmp_path / "nonl.jsonl"
    complete_no_newline.write_bytes(json.dumps(_row("a")).encode("utf-8"))
    fixed = JsonlTable(complete_no_newline)
    assert fixed.has(_row("a")) and fixed.append(_row("b")) is True
    assert len(complete_no_newline.read_text(encoding="utf-8").splitlines()) == 2

    corrupt = tmp_path / "corrupt.jsonl"
    corrupt.write_text(json.dumps(_row("a")) + "\nnot json\n" + json.dumps(_row("b")) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="line 2") as bad:
        JsonlTable(corrupt)
    assert "not json" not in str(bad.value)


def test_jsonl_row_without_a_key_field_is_refused_and_custom_keys_work(tmp_path: Path) -> None:
    table = JsonlTable(tmp_path / "k.jsonl")
    with pytest.raises(ValueError, match="fingerprint"):
        table.append({"item_id": "q1", "condition": "R1", "lang": "en"})
    custom = JsonlTable(tmp_path / "c.jsonl", key_fields=("qid",))
    assert custom.append({"qid": "a", "x": 1}) and not custom.append({"qid": "a", "x": 2})
    with pytest.raises(ValueError):
        JsonlTable(tmp_path / "e.jsonl", key_fields=())
    with pytest.raises(ValueError):  # NaN is not valid JSON; a row must never poison the file
        custom.append({"qid": "n", "x": float("nan")})
    assert len(custom) == 1
