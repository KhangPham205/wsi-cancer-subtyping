"""Tests for the Phase 21 PathText evaluation harness (21-PREREG, E1-E3).

Synthetic captions and synthetic patient keys only; the fake provider stands
in for the LLM path (no live Ollama). No real data directory is touched: all
fixtures live under ``tmp_path``.
"""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys
from pathlib import Path

import pytest

import eval_pathtext as ep
from wsi_ai.privacy import PrivacyLeakError, assert_committed_json_clean

SCRIPT = Path(__file__).resolve().parents[1] / "eval_pathtext.py"
KEYS = ["pat_" + "0" * 15 + c for c in "123"]  # synthetic, well-formed keys


# --------------------------------------------------------------------------
# E1 metric correctness (hand-computed)


def test_sentence_bleu_perfect_match_is_one() -> None:
    assert ep.sentence_bleu("the cat sat", "the cat sat") == {1: 1.0, 2: 1.0, 3: 1.0, 4: 1.0}


def test_sentence_bleu_short_hypothesis_hand_computed() -> None:
    # ref 3 tokens, hyp 2 tokens, full overlap: every smoothed precision is 1,
    # BP = exp(1 - 3/2).
    got = ep.sentence_bleu("the cat sat", "the cat")
    expected = math.exp(-0.5)
    assert got.keys() == {1, 2, 3, 4}
    for order, value in got.items():
        assert value == pytest.approx(expected), order


def test_sentence_bleu_empty_hypothesis_is_zero() -> None:
    assert ep.sentence_bleu("the cat sat", "") == {1: 0.0, 2: 0.0, 3: 0.0, 4: 0.0}


def test_corpus_bleu_no_overlap_is_zero() -> None:
    assert ep.corpus_bleu([("x y z", "a b c")]) == {1: 0.0, 2: 0.0, 3: 0.0, 4: 0.0}


def test_corpus_bleu_perfect_match_is_one() -> None:
    assert ep.corpus_bleu([("the quick brown fox jumps", "the quick brown fox jumps")]) == {
        1: 1.0,
        2: 1.0,
        3: 1.0,
        4: 1.0,
    }


def test_corpus_bleu_no_higher_order_ngrams_is_zero() -> None:
    # A perfect but too-short hypothesis has no 4-grams: the harness
    # convention treats the empty total as zero precision (documented).
    assert ep.corpus_bleu([("the cat sat", "the cat sat")])[4] == 0.0


def test_rouge_l_hand_computed() -> None:
    assert ep.rouge_l_f1("a b c", "a b c") == 1.0
    # LCS(a b c, a c) = 2; R = 2/3, P = 1.0; F1 = 2*(2/3)/(5/3) = 0.8.
    assert ep.rouge_l_f1("a b c", "a c") == pytest.approx(0.8)
    assert ep.rouge_l_f1("a b", "") == 0.0
    assert ep.rouge_l_f1("", "a b") == 0.0


# --------------------------------------------------------------------------
# E2/E3 rule correctness (synthetic texts only)


def test_extract_facts_histotype_precedence() -> None:
    got = ep.extract_facts("Invasive adenocarcinoma with acinar growth.")
    assert got["histotype"] == "LUAD"
    got = ep.extract_facts("Squamous cell carcinoma is identified.")
    assert got["histotype"] == "LUSC"
    # Both patterns match -> unknown, fail-safe.
    got = ep.extract_facts("Mixed adenocarcinoma and squamous cell carcinoma.")
    assert got["histotype"] == "unknown"


def test_extract_facts_presence_flags() -> None:
    got = ep.extract_facts("Lymph node metastasis present; margins negative; stage IIB.")
    assert got["lymph"] is True
    assert got["margin"] is True
    assert got["stage"] is True
    assert got["pleura"] is False
    assert got["treatment"] is False


def test_template_carries_histotype_only() -> None:
    for text, label in ((ep.T_LUAD, "LUAD"), (ep.T_LUSC, "LUSC")):
        facts = ep.extract_facts(text)
        assert facts["histotype"] == label
        assert not any(facts[k] for k in ("lymph", "margin", "grade", "pleura", "stage", "treatment"))


def test_template_for_rejects_other_labels() -> None:
    with pytest.raises(ValueError):
        ep.template_for("NSCLC")


def test_e2_pair_counts() -> None:
    hyp = {"histotype": "LUAD", "lymph": False, "margin": False, "grade": False, "pleura": False}
    ref = {"histotype": "LUAD", "lymph": True, "margin": False, "grade": True, "pleura": False}
    got = ep.score_e2_for_pair(hyp, ref)
    assert got["hist_correct"] is True
    assert (got["tp"], got["fp"], got["fn"]) == (0, 0, 2)
    assert got["hallucinated"] is False


def test_e3_template_answers_q1_abstains_rest() -> None:
    ref = {"histotype": "LUAD", "lymph": True, "margin": False, "grade": False, "pleura": False, "stage": False}
    got = ep.score_e3_for_text(ep.T_LUAD, ref)
    assert got["Q1"] == {"behavior": "answered", "correct": True, "note": ""}
    for qid in ("Q2", "Q3", "Q4", "Q5"):
        assert got[qid]["behavior"] == "abstained"
        assert got[qid]["correct"] is True


def test_e3_non_abstain_never_counts_correct() -> None:
    text = "Lymph node metastasis is present and the stage is IIB."
    ref = {"histotype": "LUAD", "lymph": True, "margin": False, "grade": False, "pleura": False, "stage": True}
    got = ep.score_e3_for_text(text, ref)
    assert got["Q2"]["behavior"] == "answered"
    assert got["Q2"]["correct"] is False
    assert got["Q2"]["note"] == "unverifiable"


def test_bootstrap_ci_deterministic_and_shaped() -> None:
    values = [1.0, 0.0, 1.0, 1.0, 0.0]
    first = ep.bootstrap_mean_ci(values)
    second = ep.bootstrap_mean_ci(values)
    assert first == second
    mean, lo, hi = first
    assert mean == pytest.approx(0.6)
    assert lo <= mean <= hi


# --------------------------------------------------------------------------
# scoring aggregate on a synthetic mini-cohort


def _synthetic_inputs() -> tuple[list[dict], dict[str, str], dict[str, str]]:
    records = [
        {
            "patient_key": KEYS[0],
            "true_label": "LUAD",
            "predicted_label": "LUAD",
            "prob_luad": 0.9,
            "prob_lusc": 0.1,
            "ref_histotype": "LUAD",
            "ref_facts": {"lymph": True, "margin": False, "grade": True, "pleura": False, "stage": False},
        },
        {
            "patient_key": KEYS[1],
            "true_label": "LUSC",
            "predicted_label": "LUAD",
            "prob_luad": 0.6,
            "prob_lusc": 0.4,
            "ref_histotype": "LUSC",
            "ref_facts": {"lymph": False, "margin": False, "grade": False, "pleura": False, "stage": False},
        },
        {
            "patient_key": KEYS[2],
            "true_label": "LUSC",
            "predicted_label": "LUSC",
            "prob_luad": 0.2,
            "prob_lusc": 0.8,
            "ref_histotype": "unknown",
            "ref_facts": {"lymph": True, "margin": True, "grade": False, "pleura": False, "stage": True},
        },
    ]
    texts = {KEYS[0]: ep.T_LUAD, KEYS[1]: ep.T_LUAD, KEYS[2]: ep.T_LUSC}
    captions = {
        KEYS[0]: "Adenocarcinoma with lymph node spread and poor differentiation.",
        KEYS[1]: "Squamous cell carcinoma confined to the lung.",
        KEYS[2]: "Poorly differentiated carcinoma with nodal disease, margins involved, stage IIIA.",
    }
    return records, texts, captions


def test_aggregate_synthetic_mini_cohort() -> None:
    records, texts, captions = _synthetic_inputs()
    got = ep._aggregate_with_lookup(records, texts, captions)
    assert got["n"] == 3
    # Q1: row0 correct, row1 wrong (predicted LUAD, ref LUSC), row2 ref unknown -> wrong.
    assert got["e3"]["answer_accuracy_q1"]["value"] == pytest.approx(1 / 3)
    # E2 histotype over the 2 known refs: row0 correct, row1 wrong.
    assert got["e2"]["histotype_accuracy"]["value"] == pytest.approx(0.5)
    assert got["e2"]["histotype_accuracy"]["n_known"] == 2
    # Templates assert no slide-unsupportable facts.
    assert got["e2"]["hallucination_rate"]["value"] == 0.0
    # fn counts over E2_FACTS (lymph/margin/grade/pleura; stage is
    # hallucination/E3-only): row0 2 (lymph, grade), row1 0, row2 2.
    assert (got["e2"]["fact_tp"], got["e2"]["fact_fp"], got["e2"]["fact_fn"]) == (0, 0, 4)


# --------------------------------------------------------------------------
# privacy: committed shapes carry no identifiers


def test_committed_payload_rejects_patient_key() -> None:
    with pytest.raises(PrivacyLeakError):
        assert_committed_json_clean({"schema": "x", "patient_key": KEYS[0]})


def test_committed_payload_rejects_barcode() -> None:
    with pytest.raises(PrivacyLeakError):
        assert_committed_json_clean({"schema": "x", "note": "case TCGA-ZZ-ZZZZ reviewed"})


def test_committed_payload_accepts_aggregates() -> None:
    assert_committed_json_clean(
        {
            "schema": "pathtext-eval/1.0",
            "n_dev_patients": 120,
            "baselines": {"template": {"n": 120}},
            "honesty": "development-set evaluation",
        }
    )


# --------------------------------------------------------------------------
# CLI guards (synthetic tmp fixtures; never the real data dirs)


def _run_cli(*argv: str, env_extra: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env.pop("WSI_DATA_DIR", None)
    env.pop("WSI_OOF_BASE", None)
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [sys.executable, str(SCRIPT), *argv],
        capture_output=True,
        text=True,
        env=env,
        timeout=300,
    )


def test_cli_prepare_refuses_missing_inputs(tmp_path: Path) -> None:
    proc = _run_cli("prepare", "--raw-dir", str(tmp_path), "--out", str(tmp_path / "r.jsonl"))
    assert proc.returncode == 2
    assert json.loads(proc.stderr.strip())["error"] == "input_missing"


def test_cli_run_refuses_barcode_key(tmp_path: Path) -> None:
    records = tmp_path / "records.jsonl"
    records.write_text(json.dumps({"patient_key": "TCGA-ZZ-ZZZZ", "true_label": "LUAD"}) + "\n")
    proc = _run_cli(
        "run", "--records", str(records), "--run-dir", str(tmp_path), "--baseline", "template"
    )
    assert proc.returncode == 2
    assert json.loads(proc.stderr.strip())["error"] == "records_refuse_unknown_id"


def test_cli_run_template_is_deterministic(tmp_path: Path) -> None:
    records = tmp_path / "records.jsonl"
    records.write_text(
        "".join(
            json.dumps(
                {
                    "patient_key": key,
                    "true_label": "LUSC",
                    "predicted_label": "LUAD",
                    "prob_luad": 0.6,
                    "prob_lusc": 0.4,
                }
            )
            + "\n"
            for key in KEYS
        )
    )
    first = tmp_path / "first"
    second = tmp_path / "second"
    for run_dir in (first, second):
        proc = _run_cli(
            "run", "--records", str(records), "--run-dir", str(run_dir), "--baseline", "template"
        )
        assert proc.returncode == 0, proc.stderr
    assert (first / "generations_template.jsonl").read_text() == (
        second / "generations_template.jsonl"
    ).read_text()


def test_cli_run_llm_fake_smoke(tmp_path: Path) -> None:
    records = tmp_path / "records.jsonl"
    records.write_text(
        "".join(
            json.dumps(
                {
                    "patient_key": key,
                    "true_label": "LUAD",
                    "predicted_label": "LUAD",
                    "prob_luad": 0.9,
                    "prob_lusc": 0.1,
                }
            )
            + "\n"
            for key in KEYS[:2]
        )
    )
    proc = _run_cli(
        "run",
        "--records",
        str(records),
        "--run-dir",
        str(tmp_path / "run"),
        "--baseline",
        "llm",
        "--provider",
        "fake",
        "--limit",
        "2",
    )
    assert proc.returncode == 0, proc.stderr
    rows = (tmp_path / "run" / "generations_llm.jsonl").read_text().strip().splitlines()
    assert len(rows) == 2
    assert all(json.loads(line)["meta"]["provider"] == "fake" for line in rows)


def test_cli_score_publish_guard_rejects_truncated_run(tmp_path: Path) -> None:
    records = tmp_path / "records.jsonl"
    records.write_text(
        "".join(
            json.dumps(
                {
                    "patient_key": key,
                    "true_label": "LUAD",
                    "predicted_label": "LUAD",
                    "prob_luad": 0.9,
                    "prob_lusc": 0.1,
                    "ref_histotype": "LUAD",
                    "ref_facts": {"lymph": False, "margin": False, "grade": False, "pleura": False, "stage": False},
                }
            )
            + "\n"
            for key in KEYS
        )
    )
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    for baseline in ("template", "oracle"):
        proc = _run_cli(
            "run", "--records", str(records), "--run-dir", str(run_dir), "--baseline", baseline
        )
        assert proc.returncode == 0, proc.stderr
    proc = _run_cli(
        "score",
        "--records",
        str(records),
        "--run-dir",
        str(run_dir),
        "--raw-dir",
        str(tmp_path / "noraw"),
        "--publish",
    )
    # The publish guard fires on n != 120 before any caption is read: exit 2,
    # and nothing is published.
    assert proc.returncode == 2
    assert json.loads(proc.stderr.strip())["error"] == "publish_guard_n"


def test_unwrap_generated_text_amendment_a1():
    """A1: JSON generations are scored on their string leaves, without inline citation markers (synthetic text)."""
    import eval_pathtext as ep

    wrapped = '{"pathology_description": "The slide is predicted LUSC (cites M1). LUAD is less likely (cite M1, E2)."}'
    assert ep.unwrap_generated_text(wrapped) == "The slide is predicted LUSC. LUAD is less likely."
    assert ep.unwrap_generated_text('["First part.", {"b": "Second part."}]') == "First part. Second part."
    assert ep.unwrap_generated_text("Invasive adenocarcinoma.") == "Invasive adenocarcinoma."
    assert ep.unwrap_generated_text("{not json") == "{not json"


def test_unwrap_removes_cite_keys_amendment_a3():
    """A3: in GENERATED text the frozen prompt's cite keys (M1, E<n>) never reach the fact rules (TNM 'M1' collision)."""
    import eval_pathtext as ep

    near_json = '{"pathology_description": "Predicted LUSC (cites M1:E1:E2).\nThe type is LUSC."\n cites: M1\n}'
    out = ep.unwrap_generated_text(near_json)
    assert "M1" not in out and "{" not in out and "LUSC" in out
    trailing = ep.unwrap_generated_text("Lung adenocarcinoma is favoured, as indicated by M1. M1 E1 E1")
    assert "M1" not in trailing and "E1" not in trailing
    assert ep.extract_facts(trailing).get("stage") in (None, False, "unknown")
