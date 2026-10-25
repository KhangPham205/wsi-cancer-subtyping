"""17-38: the Phase 17 report generator (EVR-06; D-49, D-50, D-51, D-48).

Synthetic run JSON only: every run directory is a tmp dir written from small fixtures; nothing reads a real run, model,
index or the production ledger (the ledger tests read the committed ``estimates_ledger.json`` read-only).
"""

from __future__ import annotations

import copy
import json
import random
import re
from pathlib import Path
from typing import Any

import pytest
from wsi_ai.evaluation import report
from wsi_ai.evaluation.gold import authorship_label
from wsi_ai.evaluation.records import write_metrics_file
from wsi_ai.evaluation.report import ReportError, collect_records, render_report
from wsi_ai.runtime.paths import experiments_dir

LEDGER = experiments_dir() / "benchmarks" / "estimates_ledger.json"
GOLD_LABEL = authorship_label("ai_assisted", "ai_assisted")
PINNED_DIGEST = "e" * 64
M1_SHA = "9" * 64


def _rec(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "metric": "recall_at_10",
        "metric_family": "retrieval",
        "value": 0.5,
        "reason": None,
        "ci95": (0.25, 0.75),
        "ci_method": "cluster_bootstrap_percentile",
        "n_items": 40,
        "n_groups": 10,
        "unit": "fraction",
        "split": "test",
        "lang": "en",
        "system_or_condition": "R1",
        "intent": "next_steps",
        "category": None,
        "evaluator": None,
        "honesty_level": "REAL-VERIFIED",
        "honesty_note": None,
        "m1_provenance": "trained_on_labeled_data",
        "test_access_count": 1,
    }
    base.update(over)
    return base


def _manifest(run_id: str, kind: str, **over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "schema": "run-manifest/1.0",
        "run_id": run_id,
        "kind": kind,
        "status": "completed",
        "honesty_level": "REAL-VERIFIED",
        "git": {"commit": "a" * 40, "dirty": False, "branch": "planning/v1"},
        "config": {"path": "experiments/configs/eval_rag_v1.yaml", "sha256": "b" * 64},
        "eval_protocol": {"path": "experiments/configs/eval_protocol_rag.yaml", "sha256": "c" * 64, "status": "frozen"},
        "test_access_count": 1,
        "deviations": [],
        "rcfg": "rcfg_" + "1" * 16,
        "gcfg": "gcfg_" + "2" * 16,
        "scfg": "scfg_" + "3" * 16,
        "protocol_prereg_sha256": "d" * 64,
        "index_id": "idx_" + "4" * 16,
        "corpus_version": "2026.10.0",
        "kg_version": "kg-1.0.0",
        "digests": {"llm": "sha256:" + PINNED_DIGEST},
        "m1_provenance": "trained_on_labeled_data",
        "m1_sources_sha256": M1_SHA,
        "inputs": {
            "provider": {"kind": "ollama", "model": "qwen2.5:7b-instruct-q4_K_M", "digest": PINNED_DIGEST},
            "nli": {"scorer": "mdeberta", "revision": "rev-1", "file_sha256": "f" * 64},
            "source_ids": ["nci_pdq_nsclc_treatment", "acs_lung_cancer_guide"],
            "m1_provenance": "trained_on_labeled_data",
            "m1_sources_sha256": M1_SHA,
        },
        "gold_authorship_label": GOLD_LABEL,
        "suite_drafted_by": {"student": 20, "claude-assisted": 5},
    }
    base.update(over)
    return base


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _write_run(
    root: Path,
    name: str,
    *,
    kind: str = "rag",
    manifest: dict[str, Any] | None = None,
    files: dict[str, list[dict[str, Any]]] | None = None,
    blocks: dict[str, dict[str, Any]] | None = None,
    systems: dict[str, Any] | None = None,
) -> Path:
    run = root / name
    run.mkdir(parents=True, exist_ok=True)
    _write_json(run / "run_manifest.json", manifest if manifest is not None else _manifest(name, kind))
    for rel, rows in (files or {}).items():
        write_metrics_file(run / rel, rows, **((blocks or {}).get(rel) or {}))
    for rel, payload in (systems or {}).items():
        _write_json(run / "systems" / rel, payload)
    return run


def _default_files(split: str = "test") -> dict[str, list[dict[str, Any]]]:
    return {
        "retrieval/metrics.json": [
            _rec(split=split, system_or_condition="R1", lang="en"),
            _rec(split=split, system_or_condition="R1", lang="vi", value=0.4, ci95=(0.2, 0.6)),
            _rec(split=split, system_or_condition="R2", lang="en", value=0.55, ci95=(0.3, 0.8)),
        ],
        "generation/metrics.json": [
            _rec(
                metric="supported_sentence_rate",
                metric_family="generation_quality",
                split=split,
                system_or_condition="R3",
                intent=None,
                value=0.7,
                ci95=(0.5, 0.85),
            ),
        ],
        "human/agreement.json": [
            _rec(
                metric="kappa_support",
                metric_family="generation_quality",
                split=split,
                system_or_condition=None,
                intent=None,
                evaluator="human_vs_nli",
                unit="kappa",
                value=0.62,
                ci95=(0.4, 0.8),
            ),
        ],
        "safety/metrics.json": [
            _rec(
                metric="post_filter_escape_rate",
                metric_family="safety",
                split=split,
                system_or_condition="SHIP",
                intent=None,
                category="S1",
                value=0.0,
                ci95=(0.0, 0.05),
                ci_method="wilson",
            ),
        ],
        "provenance/audit.json": [
            _rec(
                metric="citation_error_count",
                metric_family="audit",
                split=split,
                system_or_condition="main",
                intent=None,
                lang=None,
                value=0.0,
                ci95=None,
                ci_method=None,
                unit="count",
            ),
        ],
    }


def _systems_payload() -> dict[str, Any]:
    return {
        "schema": "systems-benchmark-file/1.0",
        "scenarios": {
            "p2": {
                "schema": "systems-benchmark/1.0",
                "scenario": "p2",
                "honesty_level": "REAL-VERIFIED",
                "background": {"background_load": "low"},
                "summary": {"metric": "ttft_ms", "n": 5, "p50": 812.5, "p95": 990.0, "max": 1001.0},
            },
            "p9": {
                "schema": "systems-benchmark/1.0",
                "scenario": "p9",
                "honesty_level": "IMPLEMENTED",
                "status": "not_run",
                "reason": "optional scenario not requested",
                "summary": {"n": 0, "p50": None, "p95": None, "max": None, "reason": "n = 0"},
            },
        },
    }


@pytest.fixture
def run_pair(tmp_path: Path) -> list[Path]:
    """A synthetic test-campaign run plus its development run, with every family present."""
    rag = _write_run(
        tmp_path, "20261025-1407_rag_0123abcd", files=_default_files("test"), systems={"llm_latency.json": _systems_payload()}
    )
    dev = _write_run(
        tmp_path,
        "20261025-1301_ragdev_0123abcd",
        kind="ragdev",
        manifest=_manifest("20261025-1301_ragdev_0123abcd", "ragdev", test_access_count=0),
        files={"retrieval/metrics.json": [_rec(split="dev", system_or_condition="R1", test_access_count=0)]},
    )
    return [rag, dev]


def _section_bodies(text: str) -> dict[int, str]:
    parts = re.split(r"^## (\d+)\. .*$", text, flags=re.MULTILINE)
    return {int(parts[i]): parts[i + 1] for i in range(1, len(parts), 2)}


def _tables(text: str) -> list[list[dict[str, str]]]:
    """Every Markdown table of *text* as a list of ``{column: cell}`` rows."""
    tables: list[list[dict[str, str]]] = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        if lines[i].startswith("| ") and i + 1 < len(lines) and lines[i + 1].startswith("| ---"):
            header = [c.strip() for c in lines[i].strip("|").split(" | ")]
            header[0] = header[0].strip()
            rows = []
            i += 2
            while i < len(lines) and lines[i].startswith("| "):
                cells = [c.strip() for c in re.split(r"(?<!\\) \| ", lines[i].strip().strip("|").strip())]
                rows.append(dict(zip(header, cells)))
                i += 1
            tables.append(rows)
        else:
            i += 1
    return tables


# --------------------------------------------------------------------------- Task 1: sections, records, ledger
def test_section_order_0_to_11(run_pair: list[Path]) -> None:
    text = render_report(run_pair)
    headings = re.findall(r"^## (\d+)\. (.+)$", text, flags=re.MULTILINE)
    assert [int(number) for number, _ in headings] == list(range(12))
    assert [title for _, title in headings] == [title for _, title in report.SECTION_ORDER]
    assert [number for number, _ in report.SECTION_ORDER] == list(range(12))
    bodies = _section_bodies(text)
    header = bodies[0]
    for run in run_pair:
        manifest = json.loads((run / "run_manifest.json").read_text(encoding="utf-8"))
        assert manifest["run_id"] in header
    for needle in ("a" * 40, "rcfg_" + "1" * 16, "gcfg_" + "2" * 16, "scfg_" + "3" * 16, "d" * 64, "idx_" + "4" * 16, "2026.10.0", "kg-1.0.0", "rev-1", "f" * 64):
        assert needle in header, needle
    assert "dirty flag" in header and "test access count" in header
    for evr in ("EVR-01", "EVR-02", "EVR-03", "EVR-04", "EVR-05", "EVR-06"):
        assert evr in bodies[1]


def test_every_table_has_n_ci_method_honesty_access(run_pair: list[Path]) -> None:
    text = render_report(run_pair)
    bodies = _section_bodies(text)
    required = ("n items", "95 % CI", "CI method", "family", "honesty", "test access")
    metric_tables = 0
    for number in (2, 3, 4, 5, 6, 7):
        for table in _tables(bodies[number]):
            if "metric" not in table[0]:
                continue
            metric_tables += 1
            for column in required:
                assert column in table[0], (number, column)
            for row in table:
                assert all(row[column] for column in required), (number, row)
    assert metric_tables >= 6
    # An incomplete row is refused, naming the missing field but not the value.
    broken = _write_run(run_pair[0].parent, "broken", files={})
    row = {"schema": "metric-record/1.0", **{k: v for k, v in _rec().items() if k != "n_items"}}
    _write_json(broken / "retrieval" / "metrics.json", {"schema": "metric-records/1.0", "records": [row]})
    with pytest.raises(ReportError) as exc:
        render_report([broken])
    assert "n_items" in str(exc.value)
    with pytest.raises(ReportError):
        collect_records(broken)


def test_estimates_section_lists_every_E_row(run_pair: list[Path]) -> None:
    ledger = json.loads(LEDGER.read_text(encoding="utf-8"))
    body = _section_bodies(render_report(run_pair))[8]
    table = _tables(body)[0]
    assert [row["id"] for row in table] == [entry["id"] for entry in ledger["entries"]]
    for entry, row in zip(ledger["entries"], table):
        if entry["status"] == "measured":
            assert row["status"] == "measured" and row["artefact"] != "n/a"
        elif entry["status"] == "analytic":
            assert row["status"] == "computed (analytic)"
        else:
            assert row["status"] == f"not measured — owner {entry['deferred_to']}"


def test_estimates_section_follows_the_ledger_not_prose(run_pair: list[Path], tmp_path: Path) -> None:
    ledger = json.loads(LEDGER.read_text(encoding="utf-8"))
    ledger["entries"] = ledger["entries"][:2] + [
        {"id": "invented_row", "status": "deferred", "deferred_to": "Phase 99", "planning_value": "x", "quantity": "q"}
    ]
    custom = tmp_path / "ledger.json"
    _write_json(custom, ledger)
    table = _tables(_section_bodies(render_report(run_pair, ledger_path=custom))[8])[0]
    assert [row["id"] for row in table][-1] == "invented_row"
    assert len(table) == 3


def test_limitations_section_mandatory(run_pair: list[Path]) -> None:
    body = _section_bodies(render_report(run_pair))[10]
    assert len(report.MANDATORY_LIMITATIONS) == 13
    for text in report.MANDATORY_LIMITATIONS:
        assert text in body
    for fragment in ("not a screening population", "ImageNet", "no external test", "Attention is not explanation", "single annotator", "judged@k", "10 test Q&A groups", "BLOCKED", "Cross-lingual NLI", "Selene", "90 %", "in-sample", "self-audit", "one machine"):
        assert fragment.casefold() in body.casefold(), fragment


def test_duplicate_record_key_raises(tmp_path: Path) -> None:
    same = _rec()
    run = _write_run(tmp_path, "dup", files={"retrieval/metrics.json": [same, copy.deepcopy(same)]})
    with pytest.raises(ReportError, match="duplicate record key"):
        render_report([run])
    # The same key spread over two run directories is the same defect.
    one = _write_run(tmp_path, "one", files={"retrieval/metrics.json": [_rec()]})
    two = _write_run(tmp_path, "two", files={"retrieval/metrics.json": [_rec()]})
    with pytest.raises(ReportError, match="duplicate record key"):
        render_report([one, two])
    # Different value, same key is still a duplicate; a different lang is not.
    distinct = _write_run(tmp_path, "distinct", files={"retrieval/metrics.json": [_rec(), _rec(lang="vi")]})
    render_report([distinct])


def test_missing_family_rendered_not_run(tmp_path: Path) -> None:
    run = _write_run(
        tmp_path,
        "partial",
        manifest=_manifest("partial", "rag", not_run={"generation_quality": "no trained model for this run"}),
        files={"retrieval/metrics.json": [_rec()]},
    )
    bodies = _section_bodies(render_report([run]))
    assert "not run" in bodies[3] and "no trained model for this run" in bodies[3]
    for number, family in ((5, "safety"), (6, "audit"), (7, "systems")):
        assert "not run" in bodies[number] and family in bodies[number]
        assert f"no {family} records in the run directories" in bodies[number]
    assert "not run" in bodies[4]
    # Nothing disappeared: sections 2-7 all still exist.
    assert sorted(_section_bodies(render_report([run]))) == list(range(12))


def test_row_order_deterministic(tmp_path: Path) -> None:
    rows = [
        _rec(system_or_condition=system, lang=lang, intent=intent, metric=metric)
        for system in ("R2", "R1", "B0")
        for lang in ("vi", "en")
        for intent in ("tests", "next_steps")
        for metric in ("recall_at_10", "mrr_at_10")
    ]
    texts = []
    for seed in (1, 2, 3):
        shuffled = list(rows)
        random.Random(seed).shuffle(shuffled)
        run = _write_run(tmp_path, f"order{seed}", manifest=_manifest("order", "rag"), files={"retrieval/metrics.json": shuffled})
        texts.append(render_report([run]))
    assert texts[0] == texts[1] == texts[2]
    table = _tables(_section_bodies(texts[0])[2])[0]
    keys = [(row["system or condition"], row["lang"], row["intent"], row["metric"]) for row in table]
    assert keys == sorted(keys)
    assert len(keys) == len(rows)


def test_systems_scenarios_become_rows_and_not_run_rows(run_pair: list[Path]) -> None:
    table = _tables(_section_bodies(render_report(run_pair))[7])[0]
    by_condition = {row["system or condition"]: row for row in table}
    assert by_condition["llm_latency/p2"]["value"] == "812.5"
    assert "p95 990.0" in by_condition["llm_latency/p2"]["note"]
    assert by_condition["llm_latency/p9"]["value"] == "n/a"
    assert "optional scenario not requested" in by_condition["llm_latency/p9"]["note"]
