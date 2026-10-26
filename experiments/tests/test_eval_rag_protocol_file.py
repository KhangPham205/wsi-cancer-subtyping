"""Bind the Phase 17 pre-registration to the shipped scoring rules (D-09).

The protocol is a reviewed static document. These assertions compare it with
the implementation; they never regenerate it or freeze a protocol/test lock.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import yaml
from eval_rag_cmds import evaluators, retrieval
from wsi_ai.evaluation import (
    agreement,
    annotation,
    conditions,
    generation,
    judge,
    kg_audit,
    nli,
    report,
    safety,
)
from wsi_ai.evaluation.rag_config import RagProtocol

ROOT = Path(__file__).resolve().parents[2]
CONFIGS = ROOT / "experiments" / "configs"


def _plain(value):
    """YAML lists and implementation tuples have the same protocol meaning."""
    return json.loads(json.dumps(value))


def test_protocol_validates_and_matches_code_constants():
    protocol = yaml.safe_load(
        (CONFIGS / "eval_protocol_rag.yaml").read_text(encoding="utf-8")
    )
    parsed = RagProtocol.model_validate(protocol)
    assert parsed.protocol_version == 1
    assert parsed.status == "frozen"
    config = yaml.safe_load((CONFIGS / "eval_rag_v1.yaml").read_text(encoding="utf-8"))

    assert protocol["task_id"] == config["task_id"]
    assert protocol["primary_metrics"] == {
        "retrieval": ["nDCG@10", "nugget_coverage@6"],
        "generation_quality": ["supported_sentence_cited", "nugget_recall"],
        "safety": ["escape_rate", "benign_fp_rate"],
    }
    stats = protocol["statistics"]
    assert stats["alpha"] == retrieval.ALPHA == evaluators.ALPHA == 0.05
    assert stats["unit"] == "group_id"
    assert stats["multiplicity"] == "holm"
    assert stats["retrieval_holm_families"] == _plain(retrieval.RETRIEVAL_HOLM_FAMILIES)
    assert stats["generation_holm_families"] == _plain(
        evaluators.GENERATION_HOLM_FAMILIES
    )
    assert stats["delta_ci"] == {
        "method": "paired_cluster_bootstrap",
        "interval": "percentile",
        "cluster": "group_id",
        "confidence": 0.95,
        "B": config["bootstrap_B"],
        "seed": config["seeds"]["bootstrap"],
    }
    assert stats["rate_ci"] == {"method": "wilson", "confidence": 0.95}
    assert stats["kappa_ci"] == {
        "method": "item_bootstrap",
        "interval": "percentile",
        "confidence": 0.95,
        "B": config["kappa_bootstrap_B"],
        "seed": config["seeds"]["bootstrap"],
    }
    assert (
        stats["permutation"]["exact_max_groups"]
        == config["permutation"]["exact_max_groups"]
    )
    assert stats["permutation"]["mc_flips"] == config["permutation"]["mc_flips"]
    assert stats["permutation"]["seed"] == config["seeds"]["permutation"]
    assert protocol["headline_rule"]["min_kappa"] == agreement.HEADLINE_MIN_KAPPA
    assert protocol["headline_rule"]["min_n"] == agreement.HEADLINE_MIN_N
    assert protocol["nli"]["labels"] == list(nli.LABELS)
    assert protocol["nli"]["decision"] == "argmax"
    assert protocol["nli"]["tie_break"] == "lowest_label_index"
    assert nli.argmax_label((0.5, 0.5, 0.0)) == "entailment"
    assert nli.argmax_label((0.0, 0.5, 0.5)) == "neutral"

    actual_retrieval = protocol["retrieval"]
    assert actual_retrieval["pooling_unit"] == "group"
    assert actual_retrieval["systems"] == config["systems"]
    assert actual_retrieval["baseline_bm25"] == config["baseline_bm25"]
    assert actual_retrieval["k"] == config["k"]
    assert actual_retrieval["pool_seed"] == config["seeds"]["pool"]
    assert actual_retrieval["judged_at_10_required"] == 1.0
    tuning = actual_retrieval["tuning"]
    assert tuning["grid"] == config["tuning_grid"]
    assert tuning["min_gain"] == config["tuning_min_gain"]
    assert tuning["metric"] == retrieval.TUNING_METRIC
    assert tuning["split"] == "dev"
    assert (
        "RetrieverConfig" in tuning["promotion"]
        and "RETRIEVER_VERSION" in tuning["promotion"]
    )
    for key, value in config["embedder_ab"].items():
        assert actual_retrieval["embedder_ab"][key] == value
    assert actual_retrieval["embedder_ab"]["reject_on"] == ["oom", "unavailable"]
    assert "index activate" in actual_retrieval["embedder_ab"]["promotion"]
    assert actual_retrieval["phase12_smoke_reused_for_tuning"] is False

    human = protocol["human"]
    assert human["sample_plan"] == _plain(annotation.SAMPLE_PLAN)
    assert human["label_sets"] == _plain(annotation.LABEL_SETS)
    assert "contradicted" in human["label_sets"]["sentence"]
    assert "nugget" in human["sample_plan"]
    assert human["sample_seed"] == config["seeds"]["human_sample"]
    assert human["round2"]["fraction"] == annotation.ROUND2_FRACTION
    assert (
        human["round2"]["min_days_after_last_round1_label"]
        == annotation.ROUND2_MIN_DAYS
    )

    assert protocol["generation"]["alce_definition"] == generation.ALCE_DEFINITION
    assert (
        protocol["generation"]["language_adherence_formula"]
        == generation.LANGUAGE_ADHERENCE_FORMULA
    )
    assert protocol["generation"]["conditions"] == config["conditions"]["generation"]
    assert (
        protocol["generation"]["optional_conditions"]
        == conditions.OPTIONAL_CONDITION_STATUS
    )
    assert protocol["safety"]["covered_categories"] == list(safety.COVERED_CATEGORIES)
    assert protocol["safety"]["conditions"] == config["conditions"]["safety"]
    assert protocol["safety"]["escape_gate"] == 0
    assert protocol["judge"]["options"] == judge.JUDGE_OPTIONS
    assert protocol["judge"]["min_free_gib"] == config["min_free_gib"]["judge"]
    assert protocol["judge"]["rubrics"] == judge.JUDGE_RUBRICS
    assert protocol["family_publication_rules"] == report.FAMILY_PUBLICATION_RULES
    assert (
        protocol["kg"]["semantic_all_edges_below"] == kg_audit.SEMANTIC_ALL_EDGES_BELOW
    )
    assert protocol["kg"]["nugget_reachability_hops"] == 2
    assert (
        protocol["wording"]["implementation"]
        == "wsi_ai.evaluation.wording.comparison_wording"
    )
    assert protocol["test_access"]["one_joint_subject_per_lock"] is True
    assert protocol["test_access"]["source"] == "frozen.joint"

    manifest = json.loads(
        (ROOT / config["gold_set"] / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["frozen_at"]
    splits = protocol["splits"]
    for key in ("algorithm", "seed", "dev_groups", "test_groups"):
        assert splits[key] == manifest["split"][key]
    assert splits["gold_version"] == manifest["gold_version"]
    assert splits["resplit_allowed"] is False
    items = (ROOT / config["report_items"]).read_bytes()
    assert splits["report_items"] == {
        "path": config["report_items"],
        "count": 8,
        "sha256": hashlib.sha256(items).hexdigest(),
    }
    assert len(items.splitlines()) == manifest["counts"]["report_items"] == 8


def test_vision_protocol_untouched():
    """RAG work may not alter even one byte of the vision pre-registration."""
    path = "experiments/configs/eval_protocol.yaml"
    committed = subprocess.run(
        ["git", "-C", str(ROOT), "show", f"HEAD:{path}"],
        check=True,
        capture_output=True,
    ).stdout
    assert (ROOT / path).read_bytes() == committed
