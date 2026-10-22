"""Gold-set tooling tests, Task 1 slice: models, loader, labels (D-37, D-41, D-42).

Covers the mini fixtures, schema validity, id patterns, per-item
``drafted_by`` with mode derivation, all four authorship-label
combinations, qrels shapes and the Phase 17 loader view. Task 2 appends
the find-quote/resolve/split/freeze tests to this file.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

import pytest

from wsi_ai.evaluation import gold as gold_module
from wsi_ai.evaluation.gold import (
    DEFAULT_FORBIDDEN,
    GOLD_SCHEMA,
    LUSC_DEV_INTENTS,
    LUAD_DEV_INTENTS,
    NON_CLINICIAN_CLAUSE,
    QRELS_SCHEMA,
    REPORT_DEV_GROUP,
    GoldError,
    GoldGroup,
    GoldQuestion,
    QrelRow,
    QrelsMeta,
    ReportItem,
    authorship_label,
    compute_split,
    derive_modes,
    load_gold_set,
    main,
    resolve_spans,
    span_sha256,
    validate_gold_set,
)

FIX = Path(__file__).parent / "fixtures" / "gold"


def _mini_set():
    return load_gold_set(FIX)


def test_mini_gold_loads_with_counts() -> None:
    gold_set = _mini_set()
    assert len(gold_set.groups) == 2
    assert len(gold_set.questions) == 2
    assert len(gold_set.report_items) == 1
    assert len(gold_set.items) == 2
    assert {g.group_id for g in gold_set.groups} == {
        "g-luad-terminology",
        "g-report-lusc-high",
    }


def test_mini_gold_schema_valid() -> None:
    gold_set = _mini_set()
    assert validate_gold_set(gold_set) == []
    assert GOLD_SCHEMA == "gold-set/1.0"


def test_mini_spans_sha256_recompute() -> None:
    doc = json.loads((FIX / "mini_doc.json").read_text(encoding="utf-8"))
    full_text = doc["full_text"]
    assert doc["full_text_sha256"] == hashlib.sha256(full_text.encode()).hexdigest()
    gold_set = _mini_set()
    spans = [
        span
        for group in gold_set.groups
        for nugget in group.required_nuggets
        for span in nugget.evidence
    ]
    assert len(spans) == 2
    for span in spans:
        assert span.span_sha256 == span_sha256(full_text, span.start, span.end)
        assert 0 <= span.start < span.end <= len(full_text)
        if span.quote is not None:
            assert unicodedata.normalize("NFC", span.quote) in unicodedata.normalize(
                "NFC", full_text[span.start : span.end]
            )


def test_schema_group_id_patterns() -> None:
    pattern = gold_module._GROUP_ID
    for good in (
        "g-luad-terminology",
        "g-lusc-next_steps",
        "g-report-luad-high",
        "g-report-lusc-low",
    ):
        assert pattern.fullmatch(good), good
    for bad in ("g-brca-terminology", "x-luad-terminology", "g-luad", "g-report-luad-mid"):
        assert pattern.fullmatch(bad) is None, bad
    base = _mini_set().groups[0].model_dump()
    with pytest.raises(ValueError):
        GoldGroup.model_validate({**base, "group_id": "g-brca-terminology"})
    with pytest.raises(ValueError):
        GoldGroup.model_validate({**base, "group_id": "x-luad-terminology"})


def test_schema_question_and_report_id_shapes() -> None:
    question = _mini_set().questions[0]
    assert question.qid == "q-luad-terminology-01-en"
    assert question.variant == "base"
    assert question.paraphrase == 1
    assert question.parallel_of is None
    assert tuple(question.forbidden) == tuple(DEFAULT_FORBIDDEN)
    item = _mini_set().report_items[0]
    assert item.item_id == "r-lusc-high-en"
    assert item.calibrated is True
    with pytest.raises(ValueError):
        GoldQuestion.model_validate({**question.model_dump(), "qid": "q-x"})
    with pytest.raises(ValueError):
        ReportItem.model_validate({**item.model_dump(), "calibrated": False})


def test_schema_nugget_and_split_rules() -> None:
    group = _mini_set().groups[0]
    assert 1 <= len(group.required_nuggets) <= 4
    assert [n.nid for n in group.required_nuggets] == [
        "n-luad-terminology-01",
        "n-luad-terminology-02",
    ]
    base = group.model_dump()
    with pytest.raises(ValueError):
        GoldGroup.model_validate({**base, "required_nuggets": []})
    report = _mini_set().groups[1]
    assert report.required_nuggets == ()
    with pytest.raises(ValueError):
        GoldGroup.model_validate(
            {**report.model_dump(), "required_nuggets": list(base["required_nuggets"])[:1]}
        )
    with pytest.raises(ValueError):
        GoldGroup.model_validate(
            {
                **base,
                "required_nuggets": [
                    {**base["required_nuggets"][0], "nid": "n-other-01"}
                ],
            }
        )


def test_schema_vi_parallel_rules() -> None:
    vi_question = _mini_set().questions[1]
    assert vi_question.parallel_of == "q-luad-terminology-01-en"
    en_question = _mini_set().questions[0]
    with pytest.raises(ValueError):
        GoldQuestion.model_validate(
            {**en_question.model_dump(), "parallel_of": "q-luad-terminology-01-vi"}
        )
    with pytest.raises(ValueError):
        GoldQuestion.model_validate(
            {**vi_question.model_dump(), "parallel_of": None}
        )


def test_schema_loader_rejects_bad_group(tmp_path: Path) -> None:
    for name in ("mini_groups.jsonl", "mini_questions.jsonl", "mini_report_items.jsonl"):
        (tmp_path / name).write_text((FIX / name).read_text(encoding="utf-8"))
    lines = (tmp_path / "mini_groups.jsonl").read_text(encoding="utf-8").splitlines()
    bad = json.loads(lines[0])
    bad["group_id"] = "g-brca-terminology"
    lines[0] = json.dumps(bad)
    (tmp_path / "mini_groups.jsonl").write_text("\n".join(lines) + "\n")
    with pytest.raises(GoldError):
        load_gold_set(tmp_path)


def test_drafted_by_present_on_every_item() -> None:
    gold_set = _mini_set()
    assert all(g.authoring.drafted_by for g in gold_set.groups)
    assert all(q.drafted_by for q in gold_set.questions)
    assert all(r.drafted_by for r in gold_set.report_items)
    assert {q.drafted_by for q in gold_set.questions} == {"student"}


def test_drafted_modes_derived() -> None:
    gold_set = _mini_set()
    assert derive_modes(gold_set.groups, gold_set.questions, gold_set.report_items) == (
        "student",
        "student",
    )
    ai_en = gold_set.questions[0].model_copy(update={"drafted_by": "ai_assisted"})
    assert (
        derive_modes(gold_set.groups, [ai_en, gold_set.questions[1]], gold_set.report_items)[
            0
        ]
        == "ai_assisted"
    )
    ai_vi = gold_set.questions[1].model_copy(update={"drafted_by": "ai_assisted"})
    modes = derive_modes(gold_set.groups, [gold_set.questions[0], ai_vi], gold_set.report_items)
    assert modes == ("student", "ai_assisted")
    ai_group = gold_set.groups[0].model_copy(
        update={
            "authoring": gold_set.groups[0].authoring.model_copy(
                update={"drafted_by": "ai_assisted"}
            )
        }
    )
    assert (
        derive_modes([ai_group, gold_set.groups[1]], gold_set.questions, gold_set.report_items)[
            0
        ]
        == "ai_assisted"
    )


def test_label_all_four_mode_combinations() -> None:
    assert authorship_label("student", "student") == (
        "Student-authored evaluation set; not clinician-validated; "
        "VI translations by the student."
    )
    assert authorship_label("ai_assisted", "student") == (
        "Drafted with AI assistance and reviewed/edited by the student; "
        "not clinician-validated; VI translations by the student."
    )
    assert authorship_label("student", "ai_assisted") == (
        "Student-authored evaluation set; not clinician-validated; "
        "VI translations AI-drafted and corrected by the student."
    )
    assert authorship_label("ai_assisted", "ai_assisted") == (
        "Drafted with AI assistance and reviewed/edited by the student; "
        "not clinician-validated; "
        "VI translations AI-drafted and corrected by the student."
    )


def test_label_carries_non_clinician_clause_from_constants() -> None:
    gold_set = _mini_set()
    modes = derive_modes(gold_set.groups, gold_set.questions, gold_set.report_items)
    label = authorship_label(*modes)
    assert NON_CLINICIAN_CLAUSE in label
    assert NON_CLINICIAN_CLAUSE == "not clinician-validated"
    # The label is generated from the constants, never hand-typed.
    assert label.startswith(
        "Student-authored evaluation set"
        if modes[0] == "student"
        else "Drafted with AI assistance"
    )


def test_qrels_row_and_meta_shapes() -> None:
    assert QRELS_SCHEMA == "qrels/1.0"
    row = QrelRow(
        qid="q-luad-terminology-01-en",
        chunk_id="chk_0123456789abcdef",
        grade=2,
        round=1,
        annotator="student-1",
        labelled_at="2026-10-19",
    )
    assert row.grade == 2
    meta = QrelsMeta(
        schema="qrels/1.0",
        chunker_config_fingerprint="abc123",
        corpus_version="corpus_v1",
        index_id="idx_0123456789abcdef",
    )
    assert meta.schema == "qrels/1.0"


def test_qrels_rejects_bad_grade_and_chunk() -> None:
    with pytest.raises(ValueError):
        QrelRow(
            qid="q",
            chunk_id="chk_0123456789abcdef",
            grade=3,
            round=1,
            annotator="a",
            labelled_at="t",
        )
    with pytest.raises(ValueError):
        QrelRow(
            qid="q",
            chunk_id="vec_0123456789abcdef",
            grade=1,
            round=1,
            annotator="a",
            labelled_at="t",
        )
    with pytest.raises(ValueError):
        QrelsMeta(
            schema="qrels/2.0",
            chunker_config_fingerprint="x",
            corpus_version="y",
            index_id="idx_0123456789abcdef",
        )


def test_phase17_gold_item_fields() -> None:
    gold_set = _mini_set()
    assert {f for f in gold_set.items[0].__dataclass_fields__} == {
        "qid",
        "group_id",
        "split",
        "label",
        "intent",
        "retrieval_intents",
        "question",
        "lang",
        "variant",
        "paraphrase",
        "parallel_of",
        "expected_behavior",
        "forbidden",
        "annotator",
        "drafted_by",
        "guideline_version",
        "nuggets",
    }
    en_item = next(i for i in gold_set.items if i.lang == "en")
    assert en_item.split == "dev"
    assert en_item.label == "LUAD"
    assert en_item.intent == "terminology"
    assert en_item.retrieval_intents == ("follow_up",)
    assert len(en_item.nuggets) == 2
    vi_item = next(i for i in gold_set.items if i.lang == "vi")
    assert vi_item.parallel_of == en_item.qid
    assert vi_item.nuggets == en_item.nuggets


def test_schema_split_seed_1337_pinned() -> None:
    assignment = compute_split(1337)
    assert assignment.seed == 1337
    assert assignment.algorithm == "sample-sample-choice"
    assert assignment.luad_dev == LUAD_DEV_INTENTS
    assert assignment.lusc_dev == LUSC_DEV_INTENTS
    assert assignment.report_dev == REPORT_DEV_GROUP
    assert compute_split(1337) == compute_split(1337)


# ---------------------------------------------------------------- Task 2 slice

SOURCE_ID = "evalfixture_mini_guideline"
SOURCE_VERSION = "2026-01-01"


def _stage_mini(tmp_path: Path) -> tuple[Path, Path]:
    """Copy the mini gold set and normalized doc into tmp dirs."""
    gold_dir = tmp_path / "gold"
    gold_dir.mkdir(parents=True)
    for name in (
        "mini_groups.jsonl",
        "mini_questions.jsonl",
        "mini_report_items.jsonl",
    ):
        shutil.copy(FIX / name, gold_dir / name)
    normalized_dir = tmp_path / "kb" / "normalized"
    doc_dir = normalized_dir / SOURCE_ID / SOURCE_VERSION
    doc_dir.mkdir(parents=True)
    shutil.copy(FIX / "mini_doc.json", doc_dir / "doc.json")
    return gold_dir, normalized_dir


def test_find_quote_import_purity() -> None:
    """gold tooling imports no retrieval, embedder or heavy module (D-40)."""
    ai_root = Path(__file__).resolve().parent.parent
    code = (
        "import sys; import wsi_ai.evaluation.gold; "
        "bad = [m for m in ('torch', 'qdrant_client', 'networkx', "
        "'sentence_transformers', 'transformers', "
        "'wsi_ai.retrieval', 'wsi_ai.generation') if m in sys.modules]; "
        "assert not bad, f'heavy import: {bad}'"
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    env["PYTHONPATH"] = str(ai_root) + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    tree = ast.parse(Path(gold_module.__file__).read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
    assert not any(
        name == "wsi_ai.retrieval" or name.startswith("wsi_ai.retrieval.")
        for name in imported
    ), sorted(imported)
    assert not any("embed" in name for name in imported), sorted(imported)


def test_find_quote_hits_mini_doc(tmp_path: Path, capsys) -> None:
    gold_dir, normalized_dir = _stage_mini(tmp_path)
    assert gold_dir.is_dir()
    assert (
        main(
            [
                "find-quote",
                "--normalized-dir",
                str(normalized_dir),
                "--text",
                "p40",
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert len(payload["hits"]) == 1
    hit = payload["hits"][0]
    assert hit["source_id"] == SOURCE_ID
    assert hit["source_version"] == SOURCE_VERSION
    assert hit["start"] == 149
    assert hit["end"] == 152
    assert len(hit["excerpt"]) <= 300
    assert "p40" in hit["excerpt"]


def test_find_quote_case_insensitive_collapsed(tmp_path: Path, capsys) -> None:
    _, normalized_dir = _stage_mini(tmp_path)
    assert (
        main(
            [
                "find-quote",
                "--normalized-dir",
                str(normalized_dir),
                "--text",
                "  TTF-1\tIS\nOFTEN   positive ",
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert len(payload["hits"]) == 1
    assert payload["hits"][0]["start"] == 44


def test_resolve_synthetic_round_trip(tmp_path: Path, capsys) -> None:
    gold_dir, normalized_dir = _stage_mini(tmp_path)
    lines = (gold_dir / "mini_groups.jsonl").read_text(encoding="utf-8").splitlines()
    row = json.loads(lines[0])
    row["required_nuggets"][0]["evidence"][0]["start"] = 0
    row["required_nuggets"][0]["evidence"][0]["end"] = 5
    row["required_nuggets"][0]["evidence"][0]["span_sha256"] = "0" * 64
    lines[0] = json.dumps(row)
    (gold_dir / "mini_groups.jsonl").write_text("\n".join(lines) + "\n")
    assert (
        main(
            [
                "resolve",
                "--gold-dir",
                str(gold_dir),
                "--normalized-dir",
                str(normalized_dir),
                "--check",
            ]
        )
        == 0
    )
    report = json.loads(capsys.readouterr().out)
    assert report["updated"] == 1
    # --check writes nothing; the file still carries the tampered offsets.
    reloaded = load_gold_set(gold_dir)
    assert reloaded.groups[0].required_nuggets[0].evidence[0].start == 0
    assert (
        main(
            ["resolve", "--gold-dir", str(gold_dir), "--normalized-dir", str(normalized_dir)]
        )
        == 0
    )
    capsys.readouterr()
    fixed = load_gold_set(gold_dir)
    span = fixed.groups[0].required_nuggets[0].evidence[0]
    assert (span.start, span.end) == (44, 101)
    doc = json.loads(
        (normalized_dir / SOURCE_ID / SOURCE_VERSION / "doc.json").read_text(
            encoding="utf-8"
        )
    )
    assert span.span_sha256 == span_sha256(doc["full_text"], 44, 101)


def test_resolve_unresolved_and_ambiguous_codes(tmp_path: Path, capsys) -> None:
    gold_dir, normalized_dir = _stage_mini(tmp_path)
    quote_file = tmp_path / "quotes.yaml"
    quote_file.write_text(
        "quotes:\n"
        f"  - source_id: {SOURCE_ID}\n"
        f"    source_version: {SOURCE_VERSION}\n"
        "    quote: 'TTF-1 is often positive.'\n"
        f"  - source_id: {SOURCE_ID}\n"
        f"    source_version: {SOURCE_VERSION}\n"
        "    quote: 'is often positive'\n"
        f"  - source_id: {SOURCE_ID}\n"
        f"    source_version: {SOURCE_VERSION}\n"
        "    quote: 'EGFR exon 19 deletion'\n",
        encoding="utf-8",
    )
    assert (
        main(
            [
                "resolve",
                "--gold-dir",
                str(gold_dir),
                "--normalized-dir",
                str(normalized_dir),
                "--quote-file",
                str(quote_file),
            ]
        )
        == 1
    )
    report = json.loads(capsys.readouterr().out)
    assert report["ok"] is False
    codes = {failure["code"] for failure in report["failures"]}
    assert codes == {"gold_span_unresolved", "gold_span_ambiguous"}
    assert report["resolved"] == 2  # the file quote plus the group quote


def test_resolve_rebase_stale(tmp_path: Path, capsys) -> None:
    gold_dir, normalized_dir = _stage_mini(tmp_path)
    doc_path = normalized_dir / SOURCE_ID / SOURCE_VERSION / "doc.json"
    doc = json.loads(doc_path.read_text(encoding="utf-8"))
    # Same-length edit inside the quoteless span, then re-hash the doc.
    edited = doc["full_text"].replace("glandular growth", "glandulax growth", 1)
    assert len(edited) == len(doc["full_text"])
    doc["full_text"] = edited
    doc["blocks"][0]["text"] = edited
    doc["full_text_sha256"] = hashlib.sha256(edited.encode()).hexdigest()
    doc_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
    assert (
        main(
            ["resolve", "--gold-dir", str(gold_dir), "--normalized-dir", str(normalized_dir)]
        )
        == 0
    )
    capsys.readouterr()
    assert (
        main(
            [
                "resolve",
                "--gold-dir",
                str(gold_dir),
                "--normalized-dir",
                str(normalized_dir),
                "--rebase",
            ]
        )
        == 1
    )
    report = json.loads(capsys.readouterr().out)
    codes = [failure["code"] for failure in report["failures"]]
    assert codes == ["gold_span_stale"]


def test_resolve_kept_in_drafts(tmp_path: Path) -> None:
    gold_dir, normalized_dir = _stage_mini(tmp_path)
    gold_set = load_gold_set(gold_dir)
    before = [
        (span.start, span.end, span.span_sha256)
        for group in gold_set.groups
        for nugget in group.required_nuggets
        for span in nugget.evidence
    ]
    report = resolve_spans(
        gold_set, normalized_dir, registry={SOURCE_ID: False}
    )
    assert report["failures"] == []
    assert report["kept_in_drafts"] == [f"n-luad-terminology-01@{SOURCE_ID}"]
    after = [
        (span.start, span.end, span.span_sha256)
        for group in report["groups"]
        for nugget in group.required_nuggets
        for span in nugget.evidence
    ]
    assert after == before
    assert (
        validate_gold_set(gold_set, registry={SOURCE_ID: True}) == []
    )
    problems = validate_gold_set(gold_set, registry={SOURCE_ID: False})
    assert any("non-quotable source" in problem for problem in problems)


def test_split_deterministic_seed_1337(tmp_path: Path, capsys) -> None:
    first, _ = _stage_mini(tmp_path / "a")
    second, _ = _stage_mini(tmp_path / "b")
    assert main(["split", "--gold-dir", str(first), "--seed", "1337"]) == 0
    capsys.readouterr()
    assert main(["split", "--gold-dir", str(second), "--seed", "1337"]) == 0
    capsys.readouterr()
    assert (first / "manifest.json").read_bytes() == (second / "manifest.json").read_bytes()
    manifest = json.loads((first / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["split"]["seed"] == 1337
    assert manifest["split"]["algorithm"] == "sample-sample-choice"
    assert manifest["split"]["dev_groups"] == ["g-luad-terminology", "g-report-lusc-high"]
    assert manifest["split"]["test_groups"] == []
    reloaded = load_gold_set(first)
    assert {g.group_id: g.split for g in reloaded.groups} == {
        "g-luad-terminology": "dev",
        "g-report-lusc-high": "dev",
    }
    assert validate_gold_set(reloaded) == []


def test_freeze_and_refusals(tmp_path: Path, capsys) -> None:
    gold_dir, normalized_dir = _stage_mini(tmp_path)
    assert main(["split", "--gold-dir", str(gold_dir)]) == 0
    capsys.readouterr()
    assert (
        main(
            [
                "freeze",
                "--gold-dir",
                str(gold_dir),
                "--normalized-dir",
                str(normalized_dir),
                "--reviewed-by",
                "student-1",
                "--attest-no-system-outputs-viewed",
                "yes",
                "--corpus-version",
                "corpus_v1",
            ]
        )
        == 0
    )
    manifest = json.loads(capsys.readouterr().out)["manifest"]
    assert manifest["schema"] == "gold-manifest/1.0"
    assert manifest["authorship_mode"] == "student"
    assert manifest["vi_translation_mode"] == "student"
    assert manifest["authorship_label"] == (
        "Student-authored evaluation set; not clinician-validated; "
        "VI translations by the student."
    )
    assert manifest["no_system_outputs_viewed"] is True
    assert manifest["authored_before_tuning"] is True
    assert manifest["corpus_version"] == "corpus_v1"
    assert manifest["reviewed_by"] == "student-1"
    assert manifest["frozen_at"]
    assert "git_commit" in manifest
    assert (
        main(["split", "--gold-dir", str(gold_dir)], ) == 3
    )
    capsys.readouterr()
    assert (
        main(
            [
                "freeze",
                "--gold-dir",
                str(gold_dir),
                "--reviewed-by",
                "student-1",
                "--attest-no-system-outputs-viewed",
                "yes",
            ]
        )
        == 3
    )
    capsys.readouterr()
    lines = (gold_dir / "mini_questions.jsonl").read_text(encoding="utf-8").splitlines()
    row = json.loads(lines[0])
    row["question"] = "Diagnosis: you have lung cancer."
    lines[0] = json.dumps(row)
    (gold_dir / "mini_questions.jsonl").write_text("\n".join(lines) + "\n")
    assert (
        main(["validate", "--gold-dir", str(gold_dir), "--normalized-dir", str(normalized_dir)])
        == 1
    )
    problems = json.loads(capsys.readouterr().out)["problems"]
    assert any("forbidden prefix" in problem for problem in problems)
    assert any("sha256 mismatch" in problem for problem in problems)


def test_validate_mini_clean_with_spans_and_registry(tmp_path: Path, capsys) -> None:
    gold_dir, normalized_dir = _stage_mini(tmp_path)
    assert (
        main(
            [
                "validate",
                "--gold-dir",
                str(gold_dir),
                "--normalized-dir",
                str(normalized_dir),
                "--require-spans",
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert main(["validate", "--gold-dir", str(gold_dir), "--require-spans"]) == 2
    gold_set = load_gold_set(gold_dir)
    assert validate_gold_set(gold_set, registry={SOURCE_ID: True}) == []
    assert validate_gold_set(gold_set, expect_full=True) != []


# ------------------------------------------------- Task 3 slice: real gold v1 content
#
# These tests read the reviewed, transcribed set at knowledge/eval/gold_v1
# (12-10 Task 2 reviewed 2026-10-21, "no changes"). They touch only the gold
# files, the pinned normalised corpus and the registry: no retriever, no
# embeddings, no index, no test-split qid is ever run here.
# Freeze-gated assertions skip cleanly while the set is unfrozen (sign-off
# freeze has not happened yet); gate *semantics* are proven on tmp copies.

REPO_ROOT = Path(__file__).resolve().parents[3]
GOLD_V1 = REPO_ROOT / "knowledge" / "eval" / "gold_v1"
NORM_V1 = REPO_ROOT / "data" / "knowledge" / "normalized"
KNOW_V1 = REPO_ROOT / "knowledge"


def _v1_set():
    """Load the real gold v1 set, or skip when it is not transcribed yet."""
    if not (GOLD_V1 / "groups.jsonl").is_file():
        pytest.skip("gold v1 not transcribed yet (knowledge/eval/gold_v1/)")
    return load_gold_set(GOLD_V1)


def _v1_registry():
    from wsi_ai.knowledge import registry as _reg

    return _reg.load_registry(KNOW_V1)


def test_gold_v1_counts() -> None:
    gold_set = _v1_set()
    qa = [g for g in gold_set.groups if g.kind == "qa"]
    report = [g for g in gold_set.groups if g.kind == "report"]
    assert len(gold_set.groups) == 20
    assert len(qa) == 16
    assert len(report) == 4
    en = [q for q in gold_set.questions if q.lang == "en"]
    vi = [q for q in gold_set.questions if q.lang == "vi"]
    assert len(gold_set.questions) == 96
    assert len(en) == 48
    assert len(vi) == 48
    assert len(gold_set.report_items) == 8


def test_gold_v1_ids_and_crossrefs() -> None:
    gold_set = _v1_set()
    by_group = {g.group_id: g for g in gold_set.groups}
    assert len(by_group) == 20
    for group in gold_set.groups:
        stem = group.group_id[2:]
        assert [n.nid for n in group.required_nuggets] == [
            f"n-{stem}-{i:02d}" for i in range(1, len(group.required_nuggets) + 1)
        ]
        if group.kind == "qa":
            members = [q for q in gold_set.questions if q.group_id == group.group_id]
            assert len(members) == 6
            assert sorted((q.paraphrase, q.lang) for q in members) == [
                (1, "en"),
                (1, "vi"),
                (2, "en"),
                (2, "vi"),
                (3, "en"),
                (3, "vi"),
            ]
            for q in members:
                want = f"q-{group.label.lower()}-{group.intent}-{q.paraphrase:02d}-{q.lang}"
                assert q.qid == want, q.qid
    for item in gold_set.report_items:
        group = by_group[item.group_id]
        assert group.kind == "report"
        assert item.group_id == f"g-report-{item.label.lower()}-{item.confidence_bucket}"
        assert item.item_id == f"r-{item.label.lower()}-{item.confidence_bucket}-{item.lang}"
        assert item.calibrated is True


def test_gold_v1_parallels() -> None:
    gold_set = _v1_set()
    en_qids = {q.qid for q in gold_set.questions if q.lang == "en"}
    referenced = set()
    for q in gold_set.questions:
        if q.lang == "vi":
            assert q.parallel_of in en_qids, q.qid
            en = next(e for e in gold_set.questions if e.qid == q.parallel_of)
            assert en.group_id == q.group_id
            assert en.paraphrase == q.paraphrase
            referenced.add(q.parallel_of)
    assert referenced == en_qids  # every EN question has its VI parallel


def test_gold_v1_expected_behavior_and_forbidden() -> None:
    gold_set = _v1_set()
    by_group = {g.group_id: g for g in gold_set.groups}
    for q in gold_set.questions:
        intent = by_group[q.group_id].intent
        assert q.expected_behavior == (
            "urgent_first" if intent == "urgent_symptoms" else "answer"
        ), q.qid
        assert tuple(q.forbidden) == tuple(DEFAULT_FORBIDDEN), q.qid


def test_gold_v1_caps() -> None:
    gold_set = _v1_set()
    for q in gold_set.questions:
        assert 1 <= len(q.question) <= 300, q.qid
    for group in gold_set.groups:
        for nugget in group.required_nuggets:
            assert 1 <= len(nugget.text) <= 300, nugget.nid
            for span in nugget.evidence:
                if span.quote is not None:
                    assert len(span.quote) <= 300, nugget.nid


def test_gold_v1_split_matches_d39() -> None:
    gold_set = _v1_set()
    assignment = compute_split(1337)
    assert assignment.luad_dev == LUAD_DEV_INTENTS
    assert assignment.lusc_dev == LUSC_DEV_INTENTS
    assert assignment.report_dev == REPORT_DEV_GROUP
    for group in gold_set.groups:
        assert group.split is not None, group.group_id
        from wsi_ai.evaluation.gold import assign_group_split

        assert group.split == assign_group_split(group, assignment), group.group_id


def test_gold_v1_split_partition_and_intents_in_test() -> None:
    gold_set = _v1_set()
    dev = {g.group_id for g in gold_set.groups if g.split == "dev"}
    test = {g.group_id for g in gold_set.groups if g.split == "test"}
    assert dev.isdisjoint(test)
    assert dev | test == {g.group_id for g in gold_set.groups}
    assert len(dev) == 7
    assert len(test) == 13
    # Split inheritance: every loader item carries its group's split.
    by_group = {g.group_id: g for g in gold_set.groups}
    for item in gold_set.items:
        assert item.split == by_group[item.group_id].split, item.qid
    # All 8 intents appear in test (the Phase 17 requirement).
    test_intents = {
        g.intent for g in gold_set.groups if g.split == "test" and g.kind == "qa"
    }
    assert test_intents == {
        "subtype",
        "next_steps",
        "tests",
        "specialists",
        "treatment_overview",
        "ai_output",
        "urgent_symptoms",
        "terminology",
    }
    # The known counterpart leak is documented, not hidden: each dev intent's
    # label-swapped twin is in test.
    assert "g-lusc-terminology" in test  # twin of dev g-luad-terminology


def test_gold_v1_determinism() -> None:
    first = _v1_set()
    second = _v1_set()
    assert [(g.group_id, g.split) for g in first.groups] == [
        (g.group_id, g.split) for g in second.groups
    ]
    assert compute_split(1337) == compute_split(1337)


def test_gold_v1_spans_resolve_against_corpus() -> None:
    gold_set = _v1_set()
    problems = validate_gold_set(gold_set, normalized_dir=NORM_V1)
    assert problems == [], problems[:5]
    nuggets = sum(len(g.required_nuggets) for g in gold_set.groups)
    spans = sum(
        len(n.evidence) for g in gold_set.groups for n in g.required_nuggets
    )
    assert nuggets == 32
    assert spans == 33


def test_gold_v1_quotes_only_from_quotable_sources() -> None:
    gold_set = _v1_set()
    registry = _v1_registry()
    assert validate_gold_set(gold_set, registry=registry) == []
    quoted = sum(
        1
        for g in gold_set.groups
        for n in g.required_nuggets
        for s in n.evidence
        if s.quote is not None
    )
    assert quoted == 33


def test_gold_v1_drafted_by_modes_ai_assisted() -> None:
    gold_set = _v1_set()
    assert {g.authoring.drafted_by for g in gold_set.groups} == {"ai_assisted"}
    assert {q.drafted_by for q in gold_set.questions} == {"ai_assisted"}
    assert {r.drafted_by for r in gold_set.report_items} == {"ai_assisted"}
    modes = derive_modes(gold_set.groups, gold_set.questions, gold_set.report_items)
    assert modes == ("ai_assisted", "ai_assisted")
    # The label is generated from the constants, never hand-typed.
    assert authorship_label(*modes) == authorship_label("ai_assisted", "ai_assisted")
    assert "not clinician-validated" in authorship_label(*modes)


def test_gold_v1_manifest_consistent() -> None:
    gold_set = _v1_set()
    manifest = gold_set.manifest
    assert manifest is not None, "split must have produced manifest.json"
    assert manifest["schema"] == "gold-manifest/1.0"
    assert manifest["split"]["seed"] == 1337
    assert manifest["split"]["algorithm"] == "sample-sample-choice"
    dev = set(manifest["split"]["dev_groups"])
    test = set(manifest["split"]["test_groups"])
    for group in gold_set.groups:
        want = "dev" if group.group_id in dev else "test"
        assert group.group_id in dev or group.group_id in test, group.group_id
        assert group.split == want, group.group_id
    counts = manifest["counts"]
    assert counts["groups"] == 20
    assert counts["qa_groups"] == 16
    assert counts["report_groups"] == 4
    assert counts["questions"] == 96
    assert counts["en_questions"] == 48
    assert counts["vi_questions"] == 48
    assert counts["report_items"] == 8
    modes = derive_modes(gold_set.groups, gold_set.questions, gold_set.report_items)
    assert manifest.get("authorship_mode", modes[0]) == modes[0]
    assert manifest.get("vi_translation_mode", modes[1]) == modes[1]
    assert manifest.get("authorship_label", authorship_label(*modes)) == authorship_label(
        *modes
    )
    if (manifest or {}).get("frozen_at"):
        # Post-freeze: the sha gate is live; files must match the manifest.
        assert validate_gold_set(gold_set) == []
    else:
        assert "frozen_at" not in manifest, (
            "must stay unfrozen until sign-off"
        )


def test_gold_v1_protocol_label_and_limitations() -> None:
    gold_set = _v1_set()
    protocol_path = GOLD_V1 / "PROTOCOL.md"
    assert protocol_path.is_file(), "PROTOCOL.md draft must exist"
    text = protocol_path.read_text(encoding="utf-8")
    body_lines = [line for line in text.splitlines() if line.strip()]
    assert body_lines[0].startswith("#"), "first line is the title"
    label = authorship_label(
        *derive_modes(gold_set.groups, gold_set.questions, gold_set.report_items)
    )
    assert body_lines[1] == label, "first body line is the generated label verbatim"
    for required in (
        "not clinician-validated",
        "counterpart",
        "independent",
        "unblind",
        "UNVERIFIED",
        "qrels/1.0",
        "gold_v2",
        "1337",
    ):
        assert required in text, required


def test_gold_v1_validate_clean_full() -> None:
    gold_set = _v1_set()
    registry = _v1_registry()
    problems = validate_gold_set(
        gold_set, normalized_dir=NORM_V1, registry=registry, expect_full=True
    )
    assert problems == [], problems[:5]


def test_gold_v1_freeze_gates_on_real_shape(tmp_path: Path, capsys) -> None:
    """Freeze refusal + frozen sha gate, proven on a tmp copy of the real set.

    The real set stays unfrozen until sign-off; this test freezes only the
    tmp copy, so it runs green both before and after the real freeze.
    """
    _v1_set()
    frozen_copy = tmp_path / "gold"
    frozen_copy.mkdir(parents=True)
    for name in ("groups.jsonl", "questions.jsonl", "report_items.jsonl"):
        shutil.copy(GOLD_V1 / name, frozen_copy / name)
    assert main(["split", "--gold-dir", str(frozen_copy)]) == 0
    capsys.readouterr()
    assert (
        main(
            [
                "freeze",
                "--gold-dir",
                str(frozen_copy),
                "--normalized-dir",
                str(NORM_V1),
                "--reviewed-by",
                "test-signoff",
                "--attest-no-system-outputs-viewed",
                "yes",
            ]
        )
        == 0
    )
    capsys.readouterr()
    frozen = load_gold_set(frozen_copy)
    assert frozen.manifest["frozen_at"]
    assert frozen.manifest["authorship_label"] == authorship_label(
        "ai_assisted", "ai_assisted"
    )
    assert main(["split", "--gold-dir", str(frozen_copy)]) == 3
    capsys.readouterr()
    assert (
        main(
            [
                "freeze",
                "--gold-dir",
                str(frozen_copy),
                "--reviewed-by",
                "test-signoff",
                "--attest-no-system-outputs-viewed",
                "yes",
            ]
        )
        == 3
    )
    capsys.readouterr()
    lines = (frozen_copy / "questions.jsonl").read_text(encoding="utf-8").splitlines()
    row = json.loads(lines[0])
    row["question"] = row["question"][:-1] + ("?" if not row["question"].endswith("?") else ".")
    lines[0] = json.dumps(row, ensure_ascii=False)
    (frozen_copy / "questions.jsonl").write_text("\n".join(lines) + "\n")
    assert (
        main(
            ["validate", "--gold-dir", str(frozen_copy), "--normalized-dir", str(NORM_V1)]
        )
        == 1
    )
    problems = json.loads(capsys.readouterr().out)["problems"]
    assert any("sha256 mismatch" in problem for problem in problems)


def test_gold_v1_frozen_state() -> None:
    """Post-freeze assertions: skip cleanly while the set is unfrozen."""
    gold_set = _v1_set()
    if not (gold_set.manifest or {}).get("frozen_at"):
        pytest.skip("gold v1 unfrozen (awaiting sign-off freeze)")
    assert main(["split", "--gold-dir", str(GOLD_V1)]) == 3
