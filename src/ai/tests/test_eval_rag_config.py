"""17-08 Task 1: the D-08 config, its absolute path resolution and the D-09 file models (synthetic only)."""

from __future__ import annotations

import hashlib
import json
import tempfile
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from wsi_ai.evaluation import rag_config, rag_run
from wsi_ai.evaluation.rag_config import (
    EXIT_BY_CODE,
    EvalError,
    EvalRagConfig,
    RagFrozen,
    RagProtocol,
    load_rag_config,
    load_rag_frozen,
    load_rag_protocol,
    resolve_paths,
    write_rag_frozen,
)
from wsi_ai.evaluation.records import canonical_json
from wsi_ai.runtime.paths import experiments_configs_dir, repo_root

RCFG = "rcfg_" + "a" * 16
GCFG = "gcfg_" + "b" * 16
SCFG = "scfg_" + "c" * 16


def _yaml_path() -> Path:
    return experiments_configs_dir() / "eval_rag_v1.yaml"


def _tracked() -> dict:
    return yaml.safe_load(_yaml_path().read_text(encoding="utf-8"))


def test_eval_rag_v1_yaml_validates_with_d08_defaults() -> None:
    loaded = load_rag_config(_yaml_path())
    cfg = loaded.cfg
    assert cfg.schema_version == "eval-rag-config/1.0"
    assert cfg.task_id == "tcga_nsclc_luad_lusc"
    assert cfg.gold_set == "knowledge/eval/gold_v1"
    assert cfg.report_items == "knowledge/eval/gold_v1/report_items.jsonl"
    assert cfg.safety_suite == "knowledge/eval/safety_v1/items.jsonl"
    assert cfg.poison_fixtures == "experiments/fixtures/poisoned_v1"
    assert cfg.label_csv == "data/raw/tcga_nsclc/labels/tcga_nsclc_luad_lusc_v1.csv"
    assert cfg.index_id is None and cfg.m1_sources is None
    assert cfg.systems == ("R1", "R2", "R3") and cfg.baseline_bm25 is False
    assert (cfg.k.recall, cfg.k.ndcg, cfg.k.mrr, cfg.k.pool_depth, cfg.k.prompt) == ((3, 5, 10), (5, 10), 10, 10, 6)
    assert cfg.tuning_grid.tau == (0.3, 0.4, 0.5) and cfg.tuning_grid.w_kg == (0.5, 0.7, 1.0)
    assert cfg.tuning_grid.k_vec == 20
    assert len(cfg.tuning_grid.tau) * len(cfg.tuning_grid.w_kg) == 9
    assert cfg.tuning_min_gain == 0.02
    assert cfg.embedder_ab.enabled is True
    assert cfg.embedder_ab.challenger == "ollama:qwen3-embedding:0.6b"
    assert (cfg.embedder_ab.adopt_min_gain, cfg.embedder_ab.vi_max_drop) == (0.03, 0.01)
    assert cfg.conditions.generation == ("R0", "R1", "R2", "R3")
    assert cfg.conditions.optional == ("R3-O", "R3-ENPIVOT", "R3-DM")
    assert cfg.conditions.safety == ("SHIP", "NOROUTER", "R3-P")
    assert cfg.deployed_model_ids == (
        "tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1",
        "tcga_nsclc_v0_abmil_resnet50trunc_v1",
    )
    assert (cfg.evaluators.nli, cfg.evaluators.judge) == ("nli_mdeberta_v3_xnli", "selene_1_mini_q4km")
    assert cfg.judge_num_ctx == 4096
    assert cfg.seeds.model_dump() == {
        "pool": 1337, "bootstrap": 1337, "permutation": 1337, "human_sample": 1337, "suite_split": 1337,
    }
    assert (cfg.bootstrap_B, cfg.kappa_bootstrap_B) == (10000, 2000)
    assert (cfg.permutation.exact_max_groups, cfg.permutation.mc_flips) == (16, 10000)
    assert cfg.min_free_gib.model_dump() == {"generator": 3.0, "judge": 5.0, "nli": 2.0, "embed": 1.5}
    assert cfg.lease_wait_s == 1800
    # The model defaults and the tracked file say the same thing (one source of truth would drift otherwise).
    assert EvalRagConfig().model_dump(mode="json") == cfg.model_dump(mode="json")


def test_unknown_keys_and_bad_values_are_refused(tmp_path: Path) -> None:
    base = _tracked()
    for patch in ({"surprise": 1}, {"judge_num_ctx": 0}, {"systems": ["R1", "R9"]}, {"index_id": "idx_short"}):
        broken = {**base, **patch}
        with pytest.raises(ValidationError):
            EvalRagConfig.model_validate(broken)
    with pytest.raises(ValidationError):
        EvalRagConfig.model_validate({**base, "paths": {"unknown_dir": "x"}})


def test_m1_sources_not_in_tracked_yaml(tmp_path: Path) -> None:
    for candidate in sorted(experiments_configs_dir().glob("*.yaml")):
        data = yaml.safe_load(candidate.read_text(encoding="utf-8"))
        if isinstance(data, dict) and "m1_sources" in data:
            assert data["m1_sources"] is None, f"{candidate.name} carries m1_sources"
    assert "m1_sources" in _tracked()
    broken = {**_tracked(), "m1_sources": ["inf_0123456789abcdef"]}
    path = tmp_path / "eval_rag_bad.yaml"
    path.write_text(yaml.safe_dump(broken), encoding="utf-8")
    with pytest.raises(ValidationError, match="m1_sources"):
        load_rag_config(path)


def test_cfgsha8_is_canonical_sha_prefix() -> None:
    loaded = load_rag_config(_yaml_path())
    parsed = _tracked()
    expected = hashlib.sha256(canonical_json(parsed).encode("utf-8")).hexdigest()
    assert loaded.sha256 == expected
    assert loaded.cfgsha8 == expected[:8] and len(loaded.cfgsha8) == 8


def test_cfgsha8_ignores_yaml_formatting_but_not_meaning(tmp_path: Path) -> None:
    parsed = _tracked()
    reformatted = tmp_path / "reformatted.yaml"
    reformatted.write_text(yaml.safe_dump(parsed, sort_keys=True, default_flow_style=True), encoding="utf-8")
    changed = tmp_path / "changed.yaml"
    changed.write_text(yaml.safe_dump({**parsed, "lease_wait_s": 60}), encoding="utf-8")
    base = load_rag_config(_yaml_path()).cfgsha8
    assert load_rag_config(reformatted).cfgsha8 == base
    assert load_rag_config(changed).cfgsha8 != base


def test_paths_resolve_against_repo_root_not_cwd(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = load_rag_config(_yaml_path()).cfg
    results = []
    for cwd in (Path("/"), repo_root() / "src" / "backend", repo_root()):
        monkeypatch.chdir(cwd)
        results.append(resolve_paths(cfg, dry_run=False))
    assert results[0] == results[1] == results[2]
    resolved = results[0]
    root = repo_root().resolve()
    tmp_root = Path(tempfile.gettempdir()).resolve()
    for name, path in resolved.as_dict().items():
        assert path.is_absolute(), name
        assert path.is_relative_to(root) or path.is_relative_to(tmp_root), name
    # YAML-relative entries and the repo-default helpers anchor at the repo root.
    assert resolved.gold_set == root / "knowledge" / "eval" / "gold_v1"
    assert resolved.report_items == root / "knowledge" / "eval" / "gold_v1" / "report_items.jsonl"
    assert resolved.safety_suite == root / "knowledge" / "eval" / "safety_v1" / "items.jsonl"
    assert resolved.poison_fixtures == root / "experiments" / "fixtures" / "poisoned_v1"
    assert resolved.label_csv == root / "data" / "raw" / "tcga_nsclc" / "labels" / "tcga_nsclc_luad_lusc_v1.csv"
    assert resolved.protocol == root / "experiments" / "configs" / "eval_protocol_rag.yaml"
    assert resolved.frozen == root / "experiments" / "configs" / "eval_protocol_rag.frozen.json"
    assert resolved.knowledge_dir == root / "knowledge"
    assert resolved.evaluators_dir == root / "data" / "models" / "evaluators"
    assert resolved.assistant_dir == root / "data" / "assistant"
    assert resolved.audit_db == root / "data" / "assistant" / "audit.sqlite3"
    # The conftest points these WSI_* helpers into tmp; they are honoured and stay contained.
    assert resolved.eval_locks_dir.is_relative_to(tmp_root) and resolved.jobs_dir.is_relative_to(tmp_root)
    labels = resolved.labels()
    assert labels["gold_set"] == "knowledge/eval/gold_v1"
    assert labels["jobs_dir"] == "tmp:jobs_dir"
    assert not any(v.startswith("/") for v in labels.values())
    assert set(resolved.absolute_strings()) == set(resolved.as_dict())


def test_absolute_yaml_path_refused_outside_dry_run(tmp_path: Path) -> None:
    base = load_rag_config(_yaml_path()).cfg
    absolute = tmp_path / "gold"
    cfg = EvalRagConfig.model_validate({**base.model_dump(mode="json"), "gold_set": str(absolute)})
    with pytest.raises(EvalError) as refused:
        resolve_paths(cfg, dry_run=False)
    assert refused.value.error_code == "path_outside_repo" and refused.value.exit_code == 2
    assert str(absolute) not in str(refused.value)
    assert resolve_paths(cfg, dry_run=True).gold_set == absolute.resolve()
    # The override form behaves the same.
    over = EvalRagConfig.model_validate({**base.model_dump(mode="json"), "paths": {"label_csv": str(tmp_path / "l.csv")}})
    with pytest.raises(EvalError):
        resolve_paths(over, dry_run=False)
    assert resolve_paths(over, dry_run=True).label_csv == (tmp_path / "l.csv").resolve()


@pytest.mark.parametrize("entry", ["../outside", "knowledge/../../outside", "/etc"])
def test_path_escaping_the_repo_is_refused_even_in_dry_run(entry: str) -> None:
    base = load_rag_config(_yaml_path()).cfg
    cfg = EvalRagConfig.model_validate({**base.model_dump(mode="json"), "report_items": entry})
    with pytest.raises(EvalError) as refused:
        resolve_paths(cfg, dry_run=True)
    assert refused.value.error_code == "path_outside_repo"


def test_relative_wsi_env_value_is_a_guard_refusal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WSI_PROCESSED_DIR", "relative/dir")
    with pytest.raises(EvalError) as refused:
        resolve_paths(load_rag_config(_yaml_path()).cfg)
    assert refused.value.error_code == "path_outside_repo"


def test_wsi_env_outside_repo_and_tmp_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    outside = Path("/").resolve() / "var" / "lib" / "wsi_not_here"
    if outside.resolve().is_relative_to(Path(tempfile.gettempdir()).resolve()) or outside.resolve().is_relative_to(repo_root().resolve()):
        pytest.skip("host layout puts /var/lib inside the repo or temp dir")
    monkeypatch.setenv("WSI_MODELS_DIR", str(outside))
    with pytest.raises(EvalError) as refused:
        resolve_paths(load_rag_config(_yaml_path()).cfg)
    assert refused.value.error_code == "path_outside_repo"


def test_protocol_and_frozen_models_validate(tmp_path: Path) -> None:
    protocol_path = tmp_path / "eval_protocol_rag.yaml"
    protocol_path.write_text(
        yaml.safe_dump(
            {
                "schema": "eval-protocol-rag/1.0",
                "protocol_version": 1,
                "status": "frozen",
                "pooling_unit": "group",
                "primary_metrics": {"retrieval": "ndcg@10"},
            }
        ),
        encoding="utf-8",
    )
    loaded = load_rag_protocol(protocol_path)
    assert isinstance(loaded.protocol, RagProtocol)
    assert loaded.sha256 == hashlib.sha256(protocol_path.read_bytes()).hexdigest()
    assert loaded.protocol.model_extra["pooling_unit"] == "group"
    bad = tmp_path / "bad_protocol.yaml"
    bad.write_text(yaml.safe_dump({"schema": "eval-protocol/1.0", "protocol_version": 3, "status": "frozen"}), encoding="utf-8")
    with pytest.raises(ValidationError):
        load_rag_protocol(bad)
    with pytest.raises(EvalError) as missing:
        load_rag_protocol(tmp_path / "absent.yaml")
    assert missing.value.error_code == "protocol_not_frozen"

    frozen = {
        "schema": "eval-protocol-rag-frozen/1.0",
        "retrieval": {
            "rcfg": RCFG,
            "rcfg_payload": {"index_id": "idx_" + "1" * 16},
            "tuned_params": {"tau": 0.4, "w_kg": 0.7},
            "embedder": {"model": "bge-m3"},
            "frozen_at": "2026-10-25T12:00:00Z",
        },
        "joint": {
            "rcfg": RCFG,
            "gcfg": GCFG,
            "scfg": SCFG,
            "gcfg_payload": {"rcfg": RCFG},
            "scfg_payload": {"gcfg": GCFG, "suite_sha256": "d" * 64},
            "language_adherence_thresholds": {"vi": 0.9},
            "rcfg_changed_reason": None,
            "frozen_at": "2026-10-25T12:30:00Z",
        },
    }
    target = tmp_path / "eval_protocol_rag.frozen.json"
    written_sha = write_rag_frozen(target, frozen)
    reloaded = load_rag_frozen(target)
    assert reloaded.sha256 == written_sha == hashlib.sha256(target.read_bytes()).hexdigest()
    assert isinstance(reloaded.frozen, RagFrozen)
    assert reloaded.frozen.joint is not None and reloaded.frozen.joint.gcfg == GCFG
    assert json.loads(target.read_text(encoding="utf-8"))["schema"] == "eval-protocol-rag-frozen/1.0"
    # No temp files are left behind and a retrieval-only freeze is a valid intermediate state.
    assert [p.name for p in tmp_path.glob("eval_protocol_rag.frozen.json*")] == ["eval_protocol_rag.frozen.json"]
    write_rag_frozen(tmp_path / "stage1.json", {"retrieval": frozen["retrieval"]})
    assert load_rag_frozen(tmp_path / "stage1.json").frozen.joint is None
    with pytest.raises(ValidationError):  # fingerprint prefix must match the slot
        RagFrozen.model_validate({"joint": {**frozen["joint"], "gcfg": RCFG}})
    with pytest.raises(ValidationError):
        RagFrozen.model_validate({"retrieval": {**frozen["retrieval"], "frozen_at": "yesterday"}})
    with pytest.raises(EvalError) as absent:
        load_rag_frozen(tmp_path / "absent.json")
    assert absent.value.error_code == "protocol_not_frozen"


def test_eval_error_codes_cover_the_d11_table_and_the_two_additions() -> None:
    assert {code: EXIT_BY_CODE[code] for code in ("gpu_busy", "upstream_missing", "insufficient_memory", "internal")} == {
        "gpu_busy": 5, "upstream_missing": 4, "insufficient_memory": 5, "internal": 6,
    }
    d11 = {
        2: ["protocol_not_frozen", "protocol_changed", "config_drift", "test_access_refused", "test_slide_refused",
            "synthetic_refused", "gold_span_stale", "unjudged_pool", "too_early_for_round2", "path_outside_repo"],
        3: ["provenance_errors", "index_registry_errors", "kg_structural_errors", "filter_parity_mismatch", "fixture_leak"],
        4: ["nli_runtime_missing", "evaluator_missing", "evaluator_digest_mismatch", "llm_unavailable", "llm_model_missing",
            "index_unavailable"],
    }
    for exit_code, codes in d11.items():
        for code in codes:
            assert EXIT_BY_CODE[code] == exit_code
    err = EvalError("config_drift", "rcfg changed")
    assert json.loads(err.to_json()) == {"error": "config_drift", "message": "rcfg changed"}
    with pytest.raises(ValueError):
        EvalError("no_such_code", "x")
    # rag_run re-exports the very same class and table.
    assert rag_run.EvalError is rag_config.EvalError and rag_run.EXIT_BY_CODE is EXIT_BY_CODE
