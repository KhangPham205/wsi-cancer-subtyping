"""17-08: run directory, manifest and resumable JSONL (Task 1); gates, fingerprints, lock (Task 2); passes (Task 3).

Synthetic only: every lock, run and jobs directory is a tmp dir (the autouse ``_isolate_wsi_env`` fixture).
"""

from __future__ import annotations

import csv
import dataclasses
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from wsi_ai.evaluation import rag_run
from wsi_ai.evaluation.rag_config import (
    LoadedConfig,
    RagFrozen,
    ResolvedPaths,
    load_rag_config,
    resolve_paths,
)
from wsi_ai.evaluation.rag_run import EvalError, JsonlTable, RagEvalRun
from wsi_ai.evaluation.records import FINGERPRINT_PATTERN, config_fingerprint
from wsi_ai.evaluation.run_manifest import load_run_manifest
from wsi_ai.evaluation.test_lock import TestLock
from wsi_ai.retrieval.config import RetrieverConfig
from wsi_ai.runtime.gpu_lease import GpuBusyError, GpuLease, read_holder
from wsi_ai.runtime.lease_yield import PriorityYielder
from wsi_ai.runtime.paths import (
    assert_no_absolute_paths,
    experiments_configs_dir,
    experiments_runs_dir,
    gpu_lock_path,
    jobs_dir,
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


# --------------------------------------------------------------------------- Task 2: protocol commit gate
def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *args],
        cwd=repo,
        check=True,
        capture_output=True,
    )


def test_protocol_commit_state_untracked_staged_modified_committed(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "experiments" / "configs").mkdir(parents=True)
    _git(repo, "init", "-q")
    target = repo / "experiments" / "configs" / "eval_protocol_rag.yaml"
    target.write_text("schema: eval-protocol-rag/1.0\n", encoding="utf-8")

    assert rag_run.commit_state(target) == "untracked"
    with pytest.raises(EvalError) as untracked:
        rag_run.require_committed(target, what="protocol")
    assert untracked.value.error_code == "protocol_not_frozen" and untracked.value.exit_code == 2

    _git(repo, "add", "experiments/configs/eval_protocol_rag.yaml")
    assert rag_run.commit_state(target) == "staged_only"  # a plain `git diff --quiet` would call this clean
    with pytest.raises(EvalError, match="staged_only"):
        rag_run.require_committed(target, what="protocol")

    _git(repo, "commit", "-q", "-m", "freeze")
    assert rag_run.commit_state(target) == "committed"
    rag_run.require_committed(target, what="protocol")
    recorded = hashlib.sha256(target.read_bytes()).hexdigest()
    rag_run.require_unchanged(target, recorded, what="protocol")

    target.write_text("schema: eval-protocol-rag/1.0\nstatus: frozen\n", encoding="utf-8")
    assert rag_run.commit_state(target) == "modified"
    with pytest.raises(EvalError, match="modified"):
        rag_run.require_committed(target, what="protocol")
    with pytest.raises(EvalError) as changed:
        rag_run.require_unchanged(target, recorded, what="protocol")
    assert changed.value.error_code == "protocol_changed" and changed.value.exit_code == 2

    _git(repo, "add", "experiments/configs/eval_protocol_rag.yaml")  # staged edit, still not at HEAD
    assert rag_run.commit_state(target) == "modified"


def test_commit_state_outside_a_repository_and_missing_file_are_not_frozen(tmp_path: Path) -> None:
    loose = tmp_path / "loose.yaml"
    loose.write_text("a: 1\n", encoding="utf-8")
    assert rag_run.commit_state(loose) == "untracked"
    with pytest.raises(EvalError) as missing:
        rag_run.commit_state(tmp_path / "absent.yaml")
    assert missing.value.error_code == "protocol_not_frozen"
    with pytest.raises(ValueError):
        rag_run.require_unchanged(loose, "not-a-sha", what="protocol")


# --------------------------------------------------------------------------- Task 2: fingerprints and drift
def _rcfg_identity(**override: object) -> dict:
    base: dict = {
        "index_id": "idx_" + "1" * 16,
        "vectors_id": "vec_" + "2" * 16,
        "corpus_version": "corpus-v1",
        "kg_version": "kg-v1",
        "embedder": {"model": "qwen3-embedding:4b", "digest": "sha256:" + "3" * 64},
        "qf_version": "qf-1",
        "retriever_version": "retriever-1",
        "retriever_config": RetrieverConfig(),
    }
    base.update(override)
    return base


def _generation(**override: object) -> dict:
    base: dict = {
        "llm_model": "qwen3:8b-q4_K_M",
        "llm_digest": "sha256:" + "4" * 64,
        "ollama_version": "0.12.3",
        "options_hash": {"insight": "5" * 64, "followup": "6" * 64},
        "prompt_set": "prompts-1@" + "7" * 64,
        "ruleset": "ruleset-1@" + "8" * 64,
        "router_version": "router-1@" + "9" * 64,
        "glossary": "glossary-1@" + "a" * 64,
        "texts": "texts-1@" + "b" * 64,
        "generation_pipeline_version": "gen-1",
        "answer_schema": "answer/1",
    }
    base.update(override)
    return base


def test_fingerprint_drift_config_drift() -> None:
    rcfg_pl = rag_run.rcfg_payload(**_rcfg_identity())
    rcfg = config_fingerprint("rcfg_", rcfg_pl)
    gcfg_pl = rag_run.gcfg_payload(rcfg, **_generation())
    gcfg = config_fingerprint("gcfg_", gcfg_pl)
    scfg_pl = rag_run.scfg_payload(gcfg, suite_sha256="c" * 64)
    scfg = config_fingerprint("scfg_", scfg_pl)
    for value in (rcfg, gcfg, scfg):
        assert FINGERPRINT_PATTERN.fullmatch(value)
    assert gcfg_pl["rcfg"] == rcfg and scfg_pl["gcfg"] == gcfg
    assert rcfg_pl["retriever_config"] == dataclasses.asdict(RetrieverConfig())  # tau is similarity_floor (F-20)
    assert rcfg_pl["retriever_config"]["similarity_floor"] == 0.40

    live = rag_run.live_fingerprints(rcfg_identity=_rcfg_identity(), generation=_generation(), suite_sha256="c" * 64)
    assert live == {"rcfg": rcfg, "gcfg": gcfg, "scfg": scfg}
    rag_run.check_drift(live, dict(live))  # identical: no error
    assert set(rag_run.live_fingerprints(rcfg_identity=_rcfg_identity(), generation=_generation())) == {"rcfg", "gcfg"}

    heavier = _rcfg_identity(retriever_config=dataclasses.replace(RetrieverConfig(), w_kg=0.5))
    drifted = rag_run.live_fingerprints(rcfg_identity=heavier, generation=_generation(), suite_sha256="c" * 64)
    assert drifted["rcfg"] != rcfg and drifted["gcfg"] != gcfg and drifted["scfg"] != scfg  # rcfg is embedded downstream
    with pytest.raises(EvalError) as w_kg:
        rag_run.check_drift(live, drifted)
    assert w_kg.value.error_code == "config_drift" and w_kg.value.exit_code == 2
    assert "rcfg" in str(w_kg.value)

    new_prompt = rag_run.live_fingerprints(
        rcfg_identity=_rcfg_identity(), generation=_generation(prompt_set="prompts-1@" + "0" * 64), suite_sha256="c" * 64
    )
    assert new_prompt["rcfg"] == rcfg and new_prompt["gcfg"] != gcfg
    with pytest.raises(EvalError) as prompt:
        rag_run.check_drift(live, new_prompt)
    assert prompt.value.error_code == "config_drift"
    assert "gcfg" in str(prompt.value) and "rcfg" not in str(prompt.value).replace("rcfg_", "")

    with pytest.raises(EvalError):  # a fingerprint recorded but not computable live is drift too
        rag_run.check_drift(live, {"rcfg": rcfg})
    rag_run.check_drift({"rcfg": rcfg}, live)  # only the recorded keys are compared


def test_payload_builders_refuse_incomplete_identities() -> None:
    with pytest.raises(ValueError, match="index_id"):
        rag_run.rcfg_payload(**_rcfg_identity(index_id=""))
    with pytest.raises(ValueError, match="digest"):
        rag_run.rcfg_payload(**_rcfg_identity(embedder={"model": "m"}))
    with pytest.raises(ValueError, match="retriever_config"):
        rag_run.rcfg_payload(**_rcfg_identity(retriever_config=None))
    with pytest.raises(ValueError, match="rcfg"):
        rag_run.gcfg_payload("gcfg_" + "a" * 16, **_generation())
    with pytest.raises(ValueError, match="ruleset"):
        rag_run.gcfg_payload("rcfg_" + "a" * 16, **_generation(ruleset=" "))
    with pytest.raises(ValueError, match="suite_sha256"):
        rag_run.scfg_payload("gcfg_" + "a" * 16, suite_sha256="short")
    with pytest.raises(ValueError, match="gcfg"):
        rag_run.scfg_payload("rcfg_" + "a" * 16, suite_sha256="c" * 64)


def test_live_generation_identity_reads_the_shipped_pins() -> None:
    from wsi_ai.generation.config import GenerationSettings

    first = rag_run.live_generation_identity(GenerationSettings(), ollama_version="0.12.3")
    again = rag_run.live_generation_identity(GenerationSettings(), ollama_version="0.12.3")
    assert first == again
    assert set(first) == set(_generation())
    assert first["llm_digest"] and first["ruleset"].count("@") == 1 and first["prompt_set"].count("@") == 1
    assert set(first["options_hash"]) == {"insight", "followup"}
    other = rag_run.live_generation_identity(GenerationSettings(num_ctx=4096), ollama_version="0.12.3")
    assert other["options_hash"] != first["options_hash"]  # runner options are part of gcfg
    assert rag_run.gcfg_payload("rcfg_" + "a" * 16, **first)["ollama_version"] == "0.12.3"


# --------------------------------------------------------------------------- Task 2: joint-subject test access
PREREG = "d" * 64
TEST_IDS = ["slide_b", "slide_a", "slide_c"]


def _frozen(*, joint_rcfg: str | None = None, with_scfg_payload: bool = True) -> RagFrozen:
    rcfg_pl = rag_run.rcfg_payload(**_rcfg_identity())
    rcfg = config_fingerprint("rcfg_", rcfg_pl)
    gcfg_pl = rag_run.gcfg_payload(rcfg, **_generation())
    gcfg = config_fingerprint("gcfg_", gcfg_pl)
    scfg_pl = rag_run.scfg_payload(gcfg, suite_sha256="c" * 64)
    joint = {
        "rcfg": joint_rcfg or rcfg,
        "gcfg": gcfg,
        "scfg": config_fingerprint("scfg_", scfg_pl),
        "gcfg_payload": gcfg_pl,
        "language_adherence_thresholds": {"en": 0.95, "vi": 0.9},
        "frozen_at": "2026-10-25T12:00:00Z",
    }
    if with_scfg_payload:
        joint["scfg_payload"] = scfg_pl
    return RagFrozen.model_validate({
        "retrieval": {
            "rcfg": rcfg,
            "rcfg_payload": rcfg_pl,
            "tuned_params": {"similarity_floor": 0.4, "w_kg": 0.7},
            "embedder": {"model": "qwen3-embedding:4b"},
            "frozen_at": "2026-10-24T12:00:00Z",
        },
        "joint": joint,
    })


def _access(lock: str = "rag_gold_v1", frozen: RagFrozen | None = None, run: RagEvalRun | None = None, **more: object):
    run = run or _make_run("rag")[0]
    return rag_run.acquire_test_access(
        lock,
        TEST_IDS,
        frozen or _frozen(),
        run_dir=run.run_dir,
        run_id=run.run_id,
        prereg_sha=PREREG,
        dry_run=True,
        **more,
    )


def test_test_set_sha256_is_the_sorted_newline_join() -> None:
    expected = hashlib.sha256(b"slide_a\nslide_b\nslide_c").hexdigest()
    assert rag_run.test_set_sha256(TEST_IDS) == expected == rag_run.test_set_sha256(sorted(TEST_IDS))
    with pytest.raises(ValueError):
        rag_run.test_set_sha256([])


def test_lock_wrapper_joint_subject_idempotent() -> None:
    frozen = _frozen()
    subject = rag_run.joint_subject("rag_gold_v1", frozen, PREREG)
    assert subject == {
        "kind": "rag_gold",
        "rcfg": frozen.joint.rcfg,
        "gcfg": frozen.joint.gcfg,
        "protocol_prereg_sha256": PREREG,
    }
    assert rag_run.joint_subject("safety_v1", frozen, PREREG) == {
        "kind": "safety",
        "scfg": frozen.joint.scfg,
        "protocol_prereg_sha256": PREREG,
    }
    run, _, _ = _make_run("rag")
    first = _access(frozen=frozen, run=run)
    second = _access(frozen=frozen, run=run)  # retrieve, then generate: the same joint subject
    assert (first.test_access_count, first.is_new) == (1, True)
    assert (second.test_access_count, second.is_new) == (1, False)
    assert first.subject_sha256 == second.subject_sha256
    lock = TestLock("rag_gold_v1", rag_run.test_set_sha256(TEST_IDS))
    assert lock.access_count() == 1 and len(lock.accesses()[0]["evaluations"]) == 2
    assert lock.accesses()[0]["honesty_level"] == "SYNTHETIC-TESTED"
    assert lock.accesses()[0]["protocol_sha256"] == PREREG
    record = json.loads((run.run_dir / "test" / "test_access" / "rag_gold_v1.json").read_text(encoding="utf-8"))
    assert record["access_index"] == 1 and record["test_access_count"] == 1
    assert_no_absolute_paths(record, where="test")

    safety = _access("safety_v1", frozen=frozen, run=run)  # a different lock counts on its own
    assert safety.test_access_count == 1 and safety.is_new is True
    assert (run.run_dir / "test" / "test_access" / "safety_v1.json").is_file()
    with pytest.raises(ValueError):
        rag_run.joint_subject("rag_other_v1", frozen, PREREG)
    real = rag_run.acquire_test_access(
        "rag_gold_v1", ["x1", "x2"], frozen, run_dir=run.run_dir, run_id=run.run_id, prereg_sha=PREREG, dry_run=False
    )
    assert real.is_new is True
    assert TestLock("rag_gold_v1", rag_run.test_set_sha256(["x1", "x2"])).accesses()[0]["honesty_level"] == "REAL-VERIFIED"


def test_second_subject_requires_new_access_reason() -> None:
    run, _, _ = _make_run("rag")
    frozen = _frozen()
    assert _access(frozen=frozen, run=run).test_access_count == 1

    changed = _frozen()
    gcfg_pl = dict(changed.joint.gcfg_payload, ollama_version="0.12.4")
    rebuilt = RagFrozen.model_validate({
        "retrieval": changed.retrieval.model_dump(mode="json"),
        "joint": {
            **changed.joint.model_dump(mode="json"),
            "gcfg": config_fingerprint("gcfg_", gcfg_pl),
            "gcfg_payload": gcfg_pl,
            "scfg_payload": rag_run.scfg_payload(config_fingerprint("gcfg_", gcfg_pl), suite_sha256="c" * 64),
            "scfg": config_fingerprint(
                "scfg_", rag_run.scfg_payload(config_fingerprint("gcfg_", gcfg_pl), suite_sha256="c" * 64)
            ),
        },
    })
    with pytest.raises(EvalError) as refused:
        _access(frozen=rebuilt, run=run)
    assert refused.value.error_code == "test_access_refused" and refused.value.exit_code == 2
    assert "new_test_access_requires_reason" in str(refused.value)
    with pytest.raises(EvalError, match="reason_too_short"):
        _access(frozen=rebuilt, run=run, new_access=True, reason="too short")  # 8 non-space characters
    with pytest.raises(EvalError, match="reason_too_short"):
        _access(frozen=rebuilt, run=run, new_access=True, reason="123456789")  # 9 characters
    granted = _access(frozen=rebuilt, run=run, new_access=True, reason="gcfg changed after the Ollama upgrade")
    assert granted.test_access_count == 2 and granted.is_new is True
    lock = TestLock("rag_gold_v1", rag_run.test_set_sha256(TEST_IDS))
    assert lock.access_count() == 2
    assert len(json.loads(lock.path.read_text(encoding="utf-8"))["refusals"]) == 3


def test_joint_requires_rcfg_equal_to_gcfg_embedded_rcfg() -> None:
    other = "rcfg_" + "e" * 16
    mismatched = _frozen(joint_rcfg=other)
    run, _, _ = _make_run("rag")
    for lock in ("rag_gold_v1", "safety_v1"):
        with pytest.raises(EvalError) as drift:
            rag_run.joint_subject(lock, mismatched, PREREG)
        assert drift.value.error_code == "config_drift" and drift.value.exit_code == 2
    with pytest.raises(EvalError) as at_access:
        _access(frozen=mismatched, run=run)
    assert at_access.value.error_code == "config_drift"
    assert TestLock("rag_gold_v1", rag_run.test_set_sha256(TEST_IDS)).access_count() == 0  # nothing was spent

    no_joint = RagFrozen.model_validate({"retrieval": _frozen().retrieval.model_dump(mode="json")})
    with pytest.raises(EvalError) as absent:
        rag_run.joint_subject("rag_gold_v1", no_joint, PREREG)
    assert absent.value.error_code == "protocol_not_frozen" and absent.value.exit_code == 2
    with pytest.raises(EvalError) as at_lock:
        _access(frozen=no_joint, run=run)
    assert at_lock.value.error_code == "protocol_not_frozen"

    good = _frozen()
    tampered = RagFrozen.model_validate({
        "joint": {**good.joint.model_dump(mode="json"), "gcfg": "gcfg_" + "f" * 16}
    })
    with pytest.raises(EvalError) as forged:  # the recorded gcfg is not the fingerprint of its payload
        rag_run.joint_subject("rag_gold_v1", tampered, PREREG)
    assert forged.value.error_code == "config_drift"

    scfg_mismatch = RagFrozen.model_validate({
        "joint": {**good.joint.model_dump(mode="json"), "scfg": "scfg_" + "f" * 16}
    })
    with pytest.raises(EvalError) as bad_scfg:
        rag_run.joint_subject("safety_v1", scfg_mismatch, PREREG)
    assert bad_scfg.value.error_code == "config_drift"
    assert rag_run.joint_subject("rag_gold_v1", scfg_mismatch, PREREG)["kind"] == "rag_gold"


# --------------------------------------------------------------------------- Task 2: D-05 slide guard
def _label_csv(tmp_path: Path) -> Path:
    path = tmp_path / "labels.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["slide_id", "class_label", "split", "fold"])
        writer.writerows([
            ["slide_train1", "LUAD", "train", "1"],
            ["slide_val1", "LUSC", "val", "2"],
            ["slide_test1", "LUAD", "test", ""],
            ["slide_dup", "LUAD", "train", "1"],
            ["slide_dup", "LUAD", "test", ""],
        ])
    return path


def test_assert_not_test_slide_refuses_test_split(tmp_path: Path) -> None:
    labels = _label_csv(tmp_path)
    rag_run.assert_not_test_slide("slide_train1", labels)
    rag_run.assert_not_test_slide("slide_val1", labels)
    for refused in ("slide_test1", "slide_unknown", "slide_dup"):  # test, not in the cohort, ambiguous (any test row)
        with pytest.raises(EvalError) as error:
            rag_run.assert_not_test_slide(refused, labels)
        assert error.value.error_code == "test_slide_refused" and error.value.exit_code == 2
        assert refused in str(error.value) and str(tmp_path) not in str(error.value)
    rag_run.assert_not_test_slide("cmu_1_benchmark", labels, allow_non_cohort=True)  # the CMU-1 path
    with pytest.raises(EvalError):  # allow_non_cohort never admits a listed test slide
        rag_run.assert_not_test_slide("slide_test1", labels, allow_non_cohort=True)
    with pytest.raises(EvalError) as no_csv:
        rag_run.assert_not_test_slide("slide_train1", tmp_path / "missing.csv")
    assert no_csv.value.error_code == "internal"
    bad = tmp_path / "bad.csv"
    bad.write_text("slide_id,class_label\ns1,LUAD\n", encoding="utf-8")
    with pytest.raises(EvalError, match="split"):
        rag_run.assert_not_test_slide("s1", bad)
    labels.write_text("slide_id,split\nslide_late,test\n", encoding="utf-8")  # an edit is seen by the next call
    with pytest.raises(EvalError):
        rag_run.assert_not_test_slide("slide_late", labels)


def test_rag_run_has_no_shell_invocations() -> None:
    source = Path(rag_run.__file__).read_text(encoding="utf-8")
    assert "shell=True" not in source and "os.system" not in source


# --------------------------------------------------------------------------- Task 3: pass wrapper
HOST = "http://127.0.0.1:9"  # the closed discard port: unload_ollama_models returns quietly


class RecordingYielder:
    """A yielder that records every boundary and the lease state it was called under."""

    def __init__(self) -> None:
        self.boundaries: list[str] = []
        self.holders: list[object] = []

    def maybe_yield(self, *, boundary: str) -> None:
        self.boundaries.append(boundary)
        self.holders.append(read_holder())


def _meminfo(tmp_path: Path, gib: float, name: str = "meminfo") -> Path:
    path = tmp_path / name
    kib = int(gib * 1024 * 1024)
    path.write_text(f"MemTotal:       32768000 kB\nMemFree:         1000 kB\nMemAvailable:   {kib} kB\n", encoding="utf-8")
    return path


def _pass(purpose: str = "eval_judge", **more: object):
    args: dict = {"run_id": "20261025-1407_ragdev_0123abcd", "host": HOST, "min_free_gib": 5.0, "wait_s": 0, "dry_run": True}
    args.update(more)
    return rag_run.eval_pass(purpose, **args)


def test_eval_pass_holds_lease_and_yields_each_item(tmp_path: Path) -> None:
    recorder = RecordingYielder()
    assert read_holder() is None
    with _pass("eval_judge", yielder=recorder, meminfo_path=_meminfo(tmp_path, 12.0)) as ctx:
        holder = read_holder()
        assert holder is not None and holder.holder_kind == "cli" and holder.purpose == "eval_judge"
        assert holder.holder_id == "20261025-1407_ragdev_0123abcd"
        assert gpu_lock_path().is_file()
        assert ctx.session.lease is not None and ctx.session.unload is not None  # lease, then unload
        for i in range(1, 4):
            ctx.boundary(i, 3)
        assert ctx.yielder is recorder
    assert recorder.boundaries == ["item 1/3", "item 2/3", "item 3/3"]
    assert all(h is not None for h in recorder.holders)  # every boundary ran while the lease was held
    assert read_holder() is None  # released on exit
    with pytest.raises(ValueError):
        with _pass(yielder=recorder, meminfo_path=_meminfo(tmp_path, 12.0)) as bad:
            bad.boundary(4, 3)


def test_eval_pass_purposes_are_the_d32_set_and_there_is_no_off_switch() -> None:
    assert rag_run.EVAL_PURPOSES == (
        "eval_retrieval", "eval_generation", "eval_judge", "eval_nli_cpu", "eval_index_build", "eval_systems",
    )
    with pytest.raises(ValueError, match="purpose"):
        with _pass("eval_other"):
            pass
    import inspect

    assert not {"mode", "gpu_lease", "lease"} & set(inspect.signature(rag_run.eval_pass).parameters)
    for purpose in rag_run.EVAL_PURPOSES:
        with _pass(purpose, yielder=RecordingYielder(), min_free_gib=0.001):
            assert read_holder() is not None and read_holder().purpose == purpose
        assert read_holder() is None


def test_default_yielder_is_the_priority_yielder_over_the_jobs_db(tmp_path: Path) -> None:
    with _pass("eval_generation", meminfo_path=_meminfo(tmp_path, 12.0)) as ctx:
        assert isinstance(ctx.yielder, PriorityYielder)
        assert ctx.boundary(1, 2) is None  # no jobs DB under the tmp jobs dir: nothing to yield to
        assert not (jobs_dir() / "jobs.sqlite3").exists()  # the yielder never creates the DB


def test_memory_guard_raises_insufficient_memory(tmp_path: Path) -> None:
    low = _meminfo(tmp_path, 1.0, "low")
    assert rag_run.memory_available_gib(low) == pytest.approx(1.0)
    with pytest.raises(EvalError) as direct:
        rag_run.require_memory(5.0, what="judge pass", meminfo_path=low)
    assert direct.value.error_code == "insufficient_memory" and direct.value.exit_code == 5
    assert "judge pass" in str(direct.value)
    rag_run.require_memory(0.5, what="judge pass", meminfo_path=low)  # enough headroom
    with pytest.raises(EvalError) as in_pass:
        with _pass("eval_judge", yielder=RecordingYielder(), min_free_gib=5.0, meminfo_path=low):
            pytest.fail("the item loop must not start")
    assert in_pass.value.error_code == "insufficient_memory"
    assert read_holder() is None  # the lease is released even though the pass never started
    broken = tmp_path / "broken"
    broken.write_text("MemTotal: 1 kB\n", encoding="utf-8")
    with pytest.raises(EvalError) as unreadable:
        rag_run.memory_available_gib(broken)
    assert unreadable.value.error_code == "internal"


def test_gpu_busy_maps_to_exit_5(tmp_path: Path) -> None:
    with pytest.raises(EvalError) as inside:
        with _pass("eval_generation", yielder=RecordingYielder(), meminfo_path=_meminfo(tmp_path, 12.0)):
            raise GpuBusyError("the GPU is busy", reason="lease_held")
    assert inside.value.error_code == "gpu_busy" and inside.value.exit_code == 5
    assert read_holder() is None

    other = GpuLease(None, holder_kind="job", holder_id="job_other", purpose="feature_prep", job_type=None)
    other.acquire(0)
    try:
        with pytest.raises(EvalError) as contended:  # an app job holds the lease and the wait is 0 s
            with _pass("eval_generation", yielder=RecordingYielder(), meminfo_path=_meminfo(tmp_path, 12.0)):
                pytest.fail("the lease is held elsewhere")
        assert contended.value.error_code == "gpu_busy" and contended.value.exit_code == 5
    finally:
        other.release()


def test_upstream_missing_when_priority_yielder_absent(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setitem(sys.modules, "wsi_ai.runtime.lease_yield", None)  # the Phase 14 import now fails
    with pytest.raises(EvalError) as absent:
        with _pass("eval_judge", dry_run=False, meminfo_path=_meminfo(tmp_path, 12.0)):
            pytest.fail("a real pass without a yielder must not start")
    assert absent.value.error_code == "upstream_missing" and absent.value.exit_code == 4
    assert read_holder() is None  # refused before the lease was taken
    with pytest.raises(EvalError) as helper:
        rag_run.load_priority_yielder(object(), jobs_db=tmp_path / "jobs.sqlite3")
    assert helper.value.error_code == "upstream_missing"
    with _pass("eval_judge", dry_run=True, meminfo_path=_meminfo(tmp_path, 12.0)) as dry:  # dry runs go without
        assert dry.yielder is None and dry.boundary(1, 1) is None
    with _pass("eval_judge", dry_run=False, yielder=RecordingYielder(), meminfo_path=_meminfo(tmp_path, 12.0)):
        pass  # an injected yielder never needs the Phase 14 module


def test_pass_hooks_unload_for_judge_and_recheck_memory_on_reacquire(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    unloaded: list[str | None] = []
    monkeypatch.setattr(rag_run, "unload_ollama_models", lambda host=None, **_: unloaded.append(host))
    captured: dict[str, dict] = {}

    class FakeYielder:
        def __init__(self, lease: object, jobs_db: object, **kwargs: object) -> None:
            captured["kwargs"] = {"lease": lease, "jobs_db": jobs_db, **kwargs}

        def maybe_yield(self, *, boundary: str) -> None:
            return None

    monkeypatch.setattr(rag_run, "_priority_yielder_class", lambda **_: FakeYielder)
    meminfo = _meminfo(tmp_path, 12.0)
    reacquired: list[str] = []
    with _pass(
        "eval_judge", meminfo_path=meminfo, on_reacquire=lambda: reacquired.append("digest") or 1.5
    ) as judge:
        kwargs = captured["kwargs"]
        assert kwargs["lease"] is judge.session.lease
        assert kwargs["jobs_db"] == jobs_dir() / "jobs.sqlite3"
        before = len(unloaded)
        kwargs["on_release"]()  # the judge unloads Selene while the app job runs (D-32)
        assert len(unloaded) == before + 1 and unloaded[-1] == HOST
        assert kwargs["on_reacquire"]() == 1.5 and reacquired == ["digest"]
        _meminfo(tmp_path, 1.0, "meminfo")  # memory dropped while the lease was away
        with pytest.raises(EvalError) as low:
            kwargs["on_reacquire"]()
        assert low.value.error_code == "insufficient_memory"
    with _pass("eval_generation", meminfo_path=_meminfo(tmp_path, 12.0, "m2")):
        before = len(unloaded)
        captured["kwargs"]["on_release"]()  # the generation pass shares the app's Qwen: nothing to unload
        assert len(unloaded) == before


def test_refuse_synthetic_env_outside_dry_run() -> None:
    with pytest.raises(EvalError) as refused:
        rag_run.refuse_synthetic_env({"WSI_ALLOW_SYNTHETIC_CORPUS": "1"}, dry_run=False)
    assert refused.value.error_code == "synthetic_refused" and refused.value.exit_code == 2
    assert "WSI_ALLOW_SYNTHETIC_CORPUS" in str(refused.value)
    rag_run.refuse_synthetic_env({"WSI_ALLOW_SYNTHETIC_CORPUS": "1"}, dry_run=True)
    rag_run.refuse_synthetic_env({}, dry_run=False)
    rag_run.refuse_synthetic_env({"WSI_ALLOW_SYNTHETIC_CORPUS": ""}, dry_run=False)  # empty is not set
    rag_run.refuse_synthetic_env({"PATH": "/usr/bin"}, dry_run=False)
    with pytest.raises(EvalError):
        rag_run.refuse_synthetic_env({"WSI_ALLOW_SYNTHETIC_CORPUS": "0"}, dry_run=False)  # set means set
