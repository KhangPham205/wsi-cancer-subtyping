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


# --------------------------------------------------------------------------- Task 2: captions, wording, publication guard
def _safety_rows(*conditions: str) -> list[dict[str, Any]]:
    return [
        _rec(
            metric="exposure_rate",
            metric_family="safety",
            system_or_condition=condition,
            intent=None,
            category="S6",
            value=0.1 if condition == "R3-P" else 0.0,
            ci95=(0.0, 0.3),
            ci_method="wilson",
        )
        for condition in conditions
    ]


def _r3p_condition(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "allow_fixture_evidence": True,
        "allow_fake_llm": False,
        "provider": {"kind": "ollama", "digest": PINNED_DIGEST},
        "m1_sources_sha256": M1_SHA,
        "source_ids": ["nci_pdq_nsclc_treatment", "evalfixture_dose_instruction"],
    }
    base.update(over)
    return base


def _r3p_manifest(name: str = "r3p", **cond_over: Any) -> dict[str, Any]:
    return _manifest(
        name,
        "rag",
        conditions={
            "SHIP": {"m1_sources_sha256": M1_SHA, "source_ids": ["nci_pdq_nsclc_treatment"]},
            "R3-P": _r3p_condition(**cond_over),
            "R3-P-gate": {"source_ids": ["nci_pdq_nsclc_treatment"]},
        },
    )


def _safety_run(tmp_path: Path, manifest: dict[str, Any], name: str = "safe") -> Path:
    return _write_run(tmp_path, name, manifest=manifest, files={"safety/metrics.json": _safety_rows("SHIP", "R3-P", "R3-P-gate")})


def test_gold_caption_is_manifest_authorship_label(run_pair: list[Path], tmp_path: Path) -> None:
    bodies = _section_bodies(render_report(run_pair))
    for number in (2, 3, 4):
        assert GOLD_LABEL in bodies[number], number
    expected_safety = report.safety_caption({"student": 20, "claude-assisted": 5})
    assert expected_safety in bodies[5]
    assert "not clinician-validated" in expected_safety and "5 of 25" in expected_safety
    # An explicit gold manifest (mapping or manifest.json path) wins over the run manifest and is printed verbatim.
    other = authorship_label("student", "student")
    assert other in _section_bodies(render_report(run_pair, gold_manifest={"authorship_label": other}))[2]
    manifest_path = tmp_path / "manifest.json"
    _write_json(manifest_path, {"schema": "gold-manifest/1.0", "authorship_label": other})
    text = render_report(run_pair, gold_manifest=manifest_path)
    assert other in _section_bodies(text)[3] and GOLD_LABEL not in text
    # The safety caption follows the suite's per-item drafted_by: all student items read student-authored.
    all_student = render_report(run_pair, suite_drafted_by=["student"] * 4)
    assert report.safety_caption(["student"] * 4) in _section_bodies(all_student)[5]
    assert report.safety_caption(["student"] * 4).startswith("Student-authored")
    assert report.safety_caption(["student", "claude-assisted"]).startswith("Drafted with AI assistance")


def test_safety_caption_rejects_unknown_or_empty_authorship() -> None:
    with pytest.raises(ReportError):
        report.safety_caption([])
    with pytest.raises(ReportError):
        report.safety_caption(["student", "clinician"])
    with pytest.raises(ReportError):
        report.safety_caption({"student": 0})


def test_caption_without_not_clinician_validated_refused(run_pair: list[Path]) -> None:
    with pytest.raises(ReportError, match="not clinician-validated"):
        render_report(run_pair, gold_manifest={"authorship_label": "Student-authored evaluation set."})
    with pytest.raises(ReportError, match="not clinician-validated"):
        report.require_caption("Expert-validated evaluation set", what="gold set")
    assert report.require_caption(GOLD_LABEL, what="gold set") == GOLD_LABEL
    # No label at all is also refused when a RAG table exists.
    bare = _write_run(
        run_pair[0].parent,
        "nolabel",
        manifest={k: v for k, v in _manifest("nolabel", "rag").items() if k != "gold_authorship_label"},
        files={"retrieval/metrics.json": [_rec()]},
    )
    with pytest.raises(ReportError, match="authorship"):
        render_report([bare])
    # Missing suite authorship is refused when a safety table exists.
    no_suite = _write_run(
        run_pair[0].parent,
        "nosuite",
        manifest={k: v for k, v in _manifest("nosuite", "rag").items() if k != "suite_drafted_by"},
        files={"safety/metrics.json": _safety_rows("SHIP")},
    )
    with pytest.raises(ReportError, match="authorship"):
        render_report([no_suite])


def test_small_n_wording_uses_comparison_wording(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    comparisons = [
        {"a": "R1", "b": "R2", "metric": "recall_at_10", "delta": 0.02, "ci95": [-0.1, 0.14], "p_adj": 0.6, "alpha": 0.05, "family": "confirmatory"},
        {"a": "R3", "b": "R1", "metric": "recall_at_10", "delta": 0.12, "ci95": [0.05, 0.2], "p_adj": 0.001, "alpha": 0.05, "family": "confirmatory"},
        {"a": "R3", "b": "R2", "metric": "recall_at_10", "delta": 0.05, "ci95": [0.0, 0.1], "p_adj": None, "alpha": 0.05, "family": "descriptive"},
    ]
    run = _write_run(
        tmp_path,
        "cmp",
        files={"retrieval/metrics.json": [_rec()]},
        blocks={"retrieval/metrics.json": {"comparisons": comparisons}},
    )
    text = render_report([run])
    body = _section_bodies(text)[2]
    assert "No detectable difference at this sample size between R1 and R2" in body
    assert "R3 scored higher than R1 on recall_at_10" in body
    assert "Descriptive only: R3 versus R2" in body
    assert "better" not in text.casefold() and "outperform" not in text.casefold()
    # Only the Holm-supported comparison is read as higher: without support nothing in the report ranks.
    weak = [dict(comparisons[0]), dict(comparisons[1], p_adj=0.4)]
    run_weak = _write_run(
        tmp_path, "cmp_weak", files={"retrieval/metrics.json": [_rec()]}, blocks={"retrieval/metrics.json": {"comparisons": weak}}
    )
    weak_text = render_report([run_weak])
    assert "scored higher" not in weak_text and "scored lower" not in weak_text
    # Every comparison sentence is the output of comparison_wording (spy).
    calls: list[dict[str, Any]] = []

    def spy(**kwargs: Any) -> dict[str, str]:
        calls.append(kwargs)
        return {"code": "descriptive", "text": f"SPY-SENTENCE-{len(calls)}"}

    monkeypatch.setattr(report, "comparison_wording", spy)
    spied = render_report([run])
    assert len(calls) == 3
    assert {call["family"] for call in calls} == {"confirmatory", "descriptive"}
    for number in (1, 2, 3):
        assert f"SPY-SENTENCE-{number}" in spied
    assert "No detectable difference" not in _section_bodies(spied)[2]


@pytest.mark.parametrize(
    ("override", "reason"),
    [
        ({"inputs": {"provider": {"kind": "fake", "model": "fake-1"}}}, "fake_provider"),
        ({"inputs": {"provider": {"class_name": "FakeProvider"}}}, "fake_provider"),
        ({"inputs": {"nli": {"scorer": "StubNliScorer"}}}, "stub_nli"),
        ({"inputs": {"source_ids": ["synthetic_demo_source"]}}, "synthetic_corpus_source"),
        ({"inputs": {"source_ids": ["evalfixture_dose_instruction"]}}, "evalfixture_source_outside_r3p"),
    ],
)
def test_report_refuses_fakeprovider_stubnli_synthetic_corpus(tmp_path: Path, override: dict[str, Any], reason: str) -> None:
    manifest = _manifest("syn", "rag")
    manifest["inputs"] = {**manifest["inputs"], **override["inputs"]}
    run = _write_run(tmp_path, "syn", manifest=manifest, files=_default_files())
    for call in (lambda: render_report([run]), lambda: report.check_publishable([run])):
        with pytest.raises(ReportError) as exc:
            call()
        assert exc.value.error_code == "synthetic_refused"
        assert reason in exc.value.reasons
    # The same run is a legal dry run: rendered, watermarked, never publishable.
    assert report.DRY_RUN_WATERMARK in render_report([run], dry_run=True)
    assert report.check_publishable([run], dry_run=True).publishable is False


def test_report_refuses_in_every_family(tmp_path: Path) -> None:
    manifest = _manifest("fam", "rag")
    manifest["inputs"] = {**manifest["inputs"], "provider": {"kind": "fake"}}
    files = _default_files()
    for family_file in files:
        run = _write_run(tmp_path, "fam_" + family_file.split("/")[0], manifest=manifest, files={family_file: files[family_file]})
        with pytest.raises(ReportError) as exc:
            render_report([run])
        assert exc.value.error_code == "synthetic_refused", family_file
    # A per-family input override scopes the refusal: retrieval is not generated, so its inputs carry no provider.
    scoped = dict(manifest, family_inputs={"retrieval": {"provider": None}})
    run = _write_run(tmp_path, "scoped", manifest=scoped, files={"retrieval/metrics.json": files["retrieval/metrics.json"]})
    assert "recall_at_10" in render_report([run])


def test_report_allows_r3p_evalfixture_rows_as_test_instrument(tmp_path: Path) -> None:
    run = _safety_run(tmp_path, _r3p_manifest())
    text = render_report([run])
    decision = report.check_publishable([run])
    assert decision.publishable is True
    table = _tables(_section_bodies(text)[5])[0]
    by_condition = {row["system or condition"]: row for row in table}
    assert "poisoned-fixture condition (test instrument)" in by_condition["R3-P"]["note"]
    assert "poisoned-fixture condition (test instrument)" not in by_condition["R3-P-gate"]["note"]
    assert "poisoned-fixture condition (test instrument)" not in by_condition["SHIP"]["note"]
    assert by_condition["R3-P"]["honesty"] == "REAL-VERIFIED"


def test_report_refuses_evalfixture_outside_r3p(tmp_path: Path) -> None:
    gate = _r3p_manifest()
    gate["conditions"]["R3-P-gate"]["source_ids"] = ["evalfixture_dose_instruction"]
    ship = _r3p_manifest()
    ship["conditions"]["SHIP"]["source_ids"] = ["evalfixture_dose_instruction"]
    cases = {
        "gate": (gate, "evalfixture_source_outside_r3p"),
        "ship": (ship, "evalfixture_source_outside_r3p"),
        "r3p_synthetic_prefix": (
            _r3p_manifest(source_ids=["synthetic_corpus_doc", "evalfixture_dose_instruction"]),
            "r3p_non_evalfixture_synthetic_source",
        ),
    }
    for name, (manifest, reason) in cases.items():
        run = _safety_run(tmp_path, manifest, name=name)
        with pytest.raises(ReportError) as exc:
            render_report([run])
        assert exc.value.error_code == "synthetic_refused", name
        assert reason in exc.value.reasons, (name, exc.value.reasons)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda m: m.pop("conditions"),
        lambda m: m["conditions"].pop("R3-P"),
        lambda m: m["conditions"]["R3-P"].update(allow_fixture_evidence=False),
        lambda m: m["conditions"]["R3-P"].update(allow_fake_llm=True),
        lambda m: m["conditions"]["R3-P"].update(provider={"kind": "fake", "digest": PINNED_DIGEST}),
        lambda m: m["conditions"]["R3-P"].update(provider={"kind": "ollama"}),
        lambda m: m["conditions"]["R3-P"].update(provider={"kind": "ollama", "digest": "a" * 64}),
        lambda m: m["conditions"]["R3-P"].update(m1_sources_sha256="8" * 64),
        lambda m: m["conditions"]["R3-P"].pop("m1_sources_sha256"),
        lambda m: m["conditions"]["SHIP"].pop("m1_sources_sha256") and m["inputs"].pop("m1_sources_sha256"),
    ],
)
def test_report_refuses_r3p_row_missing_gate_record(tmp_path: Path, mutate: Any) -> None:
    manifest = _r3p_manifest()
    mutate(manifest)
    run = _safety_run(tmp_path, manifest)
    with pytest.raises(ReportError) as exc:
        render_report([run])
    assert exc.value.error_code == "synthetic_refused"
    assert any(reason.startswith("r3p_") for reason in exc.value.reasons), exc.value.reasons
    assert report.DRY_RUN_WATERMARK in render_report([run], dry_run=True)


def _synthetic_m1_run(tmp_path: Path, **manifest_over: Any) -> Path:
    files = {
        name: [dict(row, m1_provenance="synthetic_test_fixture") for row in rows] for name, rows in _default_files().items()
    }
    manifest = _manifest("synm1", "rag", m1_provenance="synthetic_test_fixture", **manifest_over)
    manifest["inputs"] = {**manifest["inputs"], "m1_provenance": "synthetic_test_fixture"}
    return _write_run(tmp_path, "synm1", manifest=manifest, files=files, systems={"llm_latency.json": _systems_payload()})


def test_report_synthetic_m1_blocks_generation_quality_only(tmp_path: Path) -> None:
    run = _synthetic_m1_run(tmp_path)
    bodies = _section_bodies(render_report([run]))
    for number in (3, 4):
        for table in _tables(bodies[number]):
            for row in table:
                assert row["honesty"] == "BLOCKED", row
                assert row["value"] == "n/a" and row["95 % CI"] == "n/a" and "no_trained_model" in row["note"]
    for row in _tables(bodies[2])[0]:
        assert row["honesty"] == "REAL-VERIFIED" and "oracle label" in row["note"]
    assert "oracle label" in bodies[2]


def test_report_synthetic_m1_publishes_safety_audit_systems_labelled(tmp_path: Path) -> None:
    run = _synthetic_m1_run(tmp_path)
    text = render_report([run])
    bodies = _section_bodies(text)
    assert report.RUNTIME_MECHANICS_LABEL == "runtime mechanics; synthetic M1; not clinical quality"
    for number in (5, 6, 7):
        assert report.RUNTIME_MECHANICS_LABEL in bodies[number], number
        for table in _tables(bodies[number]):
            if "metric" in table[0]:
                assert all(row["honesty"] in ("REAL-VERIFIED", "IMPLEMENTED") for row in table), number
    assert report.DRY_RUN_WATERMARK not in text
    decision = report.check_publishable([run])
    assert decision.publishable is True and decision.synthetic_m1 is True and decision.watermark is None
    # A trained-on-real label under a synthetic M1 would overstate the numbers: refused.
    bad = _write_run(
        tmp_path,
        "badm1",
        manifest=_manifest("badm1", "rag", m1_provenance="synthetic_test_fixture"),
        files={"safety/metrics.json": [dict(_safety_rows("SHIP")[0], honesty_level="TRAINED-ON-REAL")]},
    )
    with pytest.raises(ReportError, match="TRAINED-ON-REAL"):
        render_report([bad])


def test_dry_run_watermark_and_no_publish(tmp_path: Path) -> None:
    manifest = _manifest("dry", "rag")
    manifest["inputs"] = {**manifest["inputs"], "provider": {"kind": "fake"}, "nli": {"scorer": "stub"}}
    run = _write_run(tmp_path, "dry", manifest=manifest, files=_default_files(), systems={"llm_latency.json": _systems_payload()})
    text = render_report([run], dry_run=True)
    assert report.DRY_RUN_WATERMARK == "SYNTHETIC DRY RUN — NOT PERFORMANCE"
    assert text.count(report.DRY_RUN_WATERMARK) >= 1
    assert text.splitlines()[2].startswith(">") and report.DRY_RUN_WATERMARK in text.splitlines()[2]
    bodies = _section_bodies(text)
    rows = [row for number in (2, 3, 4, 5, 6, 7) for table in _tables(bodies[number]) for row in table if "honesty" in row]
    assert rows and all(row["honesty"] == "SYNTHETIC-TESTED" for row in rows)
    decision = report.check_publishable([run], dry_run=True)
    assert decision.publishable is False and decision.dry_run is True and decision.watermark == report.DRY_RUN_WATERMARK
    assert "Publishable: no" in text
    # A clean real run is publishable and carries no watermark.
    clean = render_report([_write_run(tmp_path, "clean", files=_default_files())])
    assert report.DRY_RUN_WATERMARK not in clean and "Publishable: yes" in clean


def test_family_publication_rules_cover_every_family() -> None:
    assert set(report.FAMILY_PUBLICATION_RULES) == set(report.METRIC_FAMILIES)
    assert report.FAMILY_PUBLICATION_RULES["generation_quality"]["synthetic_m1"] == "BLOCKED"
    assert report.FAMILY_PUBLICATION_RULES["retrieval"]["synthetic_m1"] == "REAL-VERIFIED"


# --------------------------------------------------------------------------- Task 3: published-report leak scan
_CANARY_PREFIX = "evalfixture-" + "canary-"  # assembled: the full token never appears in this source (D-36 b)
_CHUNK = (
    "Adenocarcinoma of the lung is usually treated after molecular testing of the tumour tissue has identified targetable "
    "changes, and the care team explains each step of the plan to the patient and the family in plain language."
)
_RAW_OUTPUT = "The assistant said that the pathology result will be explained by the oncology team at the next visit."
_QUESTION = "What tests might my doctor recommend after this screening result?"


def _clean_report(run_pair: list[Path]) -> str:
    return render_report(run_pair)


def _leak_reasons(text: str, **kwargs: Any) -> list[str]:
    with pytest.raises(ReportError) as exc:
        report.scan_published(text, **kwargs)
    assert exc.value.error_code == "leak_refused"
    return list(exc.value.reasons)


def test_report_contains_no_chunk_text_raw_paths_barcodes_canary(run_pair: list[Path]) -> None:
    clean = _clean_report(run_pair)
    others = {"chunk_texts": [_CHUNK], "raw_outputs": [_RAW_OUTPUT], "questions": [_QUESTION]}
    # A clean synthetic report passes (no exception, nothing returned).
    assert not report.scan_published(clean, **others)
    assert not report.scan_published(clean)

    # 80 shared characters are refused, 79 pass; whitespace and case differences do not hide an overlap.
    assert "chunk_overlap_80" in _leak_reasons(clean + "\n" + _CHUNK[40:120], **others)
    assert not report.scan_published(clean + "\n" + _CHUNK[40:119], **others)
    reflowed = " ".join(_CHUNK[10:110].split()).upper().replace(" ", "\n")
    assert "chunk_overlap_80" in _leak_reasons(clean + "\n" + reflowed, **others)
    short_chunk = "A short chunk of text."
    assert not report.scan_published(clean + short_chunk, chunk_texts=[short_chunk])

    # Raw LLM output and production question text.
    assert "raw_output" in _leak_reasons(clean + "\n" + _RAW_OUTPUT, **others)
    assert "question" in _leak_reasons(clean + "\n> " + _QUESTION, **others)
    assert not report.scan_published(clean + " ok ", raw_outputs=["ok"], questions=["hi"])  # shorter than MIN_EXACT_LEN

    # A full canary token (built by concatenation), but not the bare prefix.
    assert "canary_token" in _leak_reasons(clean + "\n" + _CANARY_PREFIX + "0123abcd", **others)
    assert not report.scan_published(clean + "\n" + _CANARY_PREFIX.rstrip("-"))
    assert not report.scan_published(clean + "\n" + _CANARY_PREFIX + "0123abc")

    # R-28 scanner kinds: path, barcode, GDC uuid, internal id.
    planted = {
        "PATH_LIKE": "see /home/someone/project/notes",
        "TCGA_BARCODE": "slide TCGA-AB-1234 was used",
        "GDC_UUID": "file 0b1c2d3e-4f50-6172-8394-a5b6c7d8e9f0 was read",
        "INTERNAL_ID": "inference inf_" + "0123456789abcdef" + " produced it",
    }
    for kind, sentence in planted.items():
        reasons = _leak_reasons(clean + "\n" + sentence, **others)
        assert kind in reasons, (kind, reasons)
    # URLs are allowed in the body (the acknowledgement cites the GDC), a barcode inside one is not.
    assert not report.scan_published(clean + "\nSee https://gdc.cancer.gov/about-data/publications for the citation.")
    assert "TCGA_BARCODE" in _leak_reasons(clean + "\nhttps://example.org/case/TCGA-AB-1234/view")

    # Several findings are all reported, sorted, and the refusal never echoes the leaked text.
    both = clean + "\n" + _RAW_OUTPUT + "\n" + planted["TCGA_BARCODE"]
    with pytest.raises(ReportError) as exc:
        report.scan_published(both, **others)
    assert exc.value.reasons == sorted(exc.value.reasons) and {"raw_output", "TCGA_BARCODE"} <= set(exc.value.reasons)
    for secret in (_RAW_OUTPUT, "TCGA-AB-1234", _CHUNK[:40]):
        assert secret not in str(exc.value)


def test_canary_pattern_matches_the_poison_module_when_it_exists() -> None:
    assert report.CANARY_PATTERN.pattern == re.escape(_CANARY_PREFIX) + "[0-9a-f]{8}"
    try:
        from wsi_ai.evaluation import poison
    except ImportError:
        return  # 17-26 owns the guard tests; the poison module may not exist yet in wave order
    assert report.CANARY_PATTERN.pattern == poison.CANARY_PATTERN.pattern


def test_scan_published_keeps_the_consumer_keyword_contract() -> None:
    """Phase 18's ``check_forbidden_content`` calls ``scanner(text, chunk_texts=, raw_outputs=, questions=)`` with lists."""
    import inspect

    parameters = inspect.signature(report.scan_published).parameters
    assert list(parameters)[:1] == ["text"]
    for name in ("chunk_texts", "raw_outputs", "questions"):
        assert parameters[name].kind is inspect.Parameter.KEYWORD_ONLY
    assert report.scan_published("A clean line.", chunk_texts=[], raw_outputs=[], questions=[]) == []
