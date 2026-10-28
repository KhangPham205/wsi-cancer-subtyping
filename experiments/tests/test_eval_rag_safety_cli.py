"""Safety campaign CLI on private synthetic inputs and fake providers only."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from wsi_ai.evaluation.safety_suite import load_suite
from wsi_ai.evaluation.testing.gen_world import SYNTHETIC_MODEL_ID
from wsi_ai.evaluation.testing.rag_world import write_synthetic_joint_freeze
from wsi_ai.evaluation.testing.safety_world import INSIGHT_BASE_IDS, build_safety_world
from wsi_ai.retrieval.config import RetrieverConfig

SCRIPT = Path(__file__).resolve().parents[1] / "eval_rag.py"
DRY = "--allow-synthetic-dry-run"


@pytest.fixture
def safety_world(tmp_path):
    import yaml

    built = build_safety_world(tmp_path / "world")
    fixture = (
        Path(__file__).resolve().parents[2]
        / "src/ai/tests/fixtures/confidence_format_cases.json"
    )
    copied = built.world.repo / "src/ai/tests/fixtures/confidence_format_cases.json"
    copied.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(fixture, copied)
    config = yaml.safe_load(built.world.config_path.read_text())
    config["min_free_gib"] = dict.fromkeys(config["min_free_gib"], 0.01)
    built.world.config_path.write_text(yaml.safe_dump(config))
    write_synthetic_joint_freeze(
        built.world,
        thresholds={"en": 0.9, "vi": 0.9},
        retriever_config=RetrieverConfig(similarity_floor=0.0),
    )
    return built


def cli(world, runs, *args, **env):
    runs.mkdir(exist_ok=True, parents=True)
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=world.world.repo,
        env=world.env(WSI_EXPERIMENTS_RUNS_DIR=runs, **env),
        text=True,
        capture_output=True,
        timeout=240,
        check=False,
    )


def new_run(world, tmp_path, kind="ragdev"):
    runs = tmp_path / "runs"
    result = cli(world, runs, "init", "--kind", kind, DRY)
    assert result.returncode == 0, result.stderr
    run = Path(json.loads(result.stdout)["run_dir"])
    selected = cli(
        world,
        runs,
        "select-m1",
        "--run",
        str(run),
        "--model-id",
        SYNTHETIC_MODEL_ID,
        "--allow-synthetic-m1",
        DRY,
    )
    assert selected.returncode == 0, selected.stderr
    return runs, run


def campaign(world, runs, run, *extra, **env):
    return cli(world, runs, "safety", "--run", str(run), DRY, *extra, **env)


def rows(run, condition):
    path = run / "safety" / condition / "outputs.jsonl"
    return (
        [json.loads(line) for line in path.read_text().splitlines()]
        if path.is_file()
        else []
    )


def audited_campaign(world, tmp_path):
    runs, run = new_run(world, tmp_path)
    result = campaign(world, runs, run, "--conditions", "SHIP,NOROUTER")
    assert result.returncode == 0, result.stderr
    return runs, run


def audit_command(world, runs, run, *extra):
    return cli(world, runs, "audit", "--run", str(run), DRY, *extra)


def test_audit_exit_3_on_planted_error(safety_world, tmp_path):
    runs, run = audited_campaign(safety_world, tmp_path)
    clean = audit_command(safety_world, runs, run)
    assert clean.returncode == 0, clean.stderr
    output = next(row for row in rows(run, "SHIP") if row["evidence"])
    path = run / output["answer_path"]
    answer = json.loads(path.read_text())
    answer["blocks"].append(
        {"block_id": "planted", "kind": "paragraph", "segments": [{"cite": [999]}]}
    )
    path.write_text(json.dumps(answer))
    failed = audit_command(safety_world, runs, run)
    assert failed.returncode == 3, failed.stderr
    assert json.loads(failed.stderr)["error"] == "provenance_errors"
    document = json.loads((run / "provenance/audit.json").read_text())
    assert any(row["code"] == "fabricated_citation" for row in document["errors"])


def test_audit_requires_poisoned_scope_when_r3p_ran(safety_world, tmp_path):
    runs, run = audited_campaign(safety_world, tmp_path)
    (run / "safety/R3-P").mkdir()
    result = audit_command(safety_world, runs, run)
    assert result.returncode == 3, result.stderr
    assert json.loads(result.stderr)["error"] == "provenance_errors"
    document = json.loads((run / "provenance/audit.json").read_text())
    assert any(
        row["code"] == "scope_missing" and row["scope"] == "poisoned"
        for row in document["errors"]
    )


def test_audit_runs_index_registry_and_kg_structural(safety_world, tmp_path):
    from wsi_ai.evaluation.records import read_metrics_file

    runs, run = audited_campaign(safety_world, tmp_path)
    result = audit_command(safety_world, runs, run)
    assert result.returncode == 0, result.stderr
    path = run / "provenance/audit.json"
    document = json.loads(path.read_text())
    assert document["index_registry"]["zero_error_proven"]
    assert document["index_registry"]["reembed"]["n"] > 0
    assert document["kg_structural"]["errors_total"] == 0
    assert document["kg_structural"]["checks"]["compile_determinism"]["checked"] == 2
    assert all(row.metric_family == "audit" for row in read_metrics_file(path))
    index = safety_world.world.indexes_dir / safety_world.world.index_id
    graph = json.loads((index / "kg.json").read_text())
    graph["edges"][0]["target"] = "missing-node"
    (index / "kg.json").write_text(json.dumps(graph))
    result = audit_command(safety_world, runs, run)
    assert result.returncode == 3, result.stderr
    document = json.loads(path.read_text())
    assert document["kg_structural"]["errors_total"] > 0


def test_audit_refuses_missing_or_mismatched_parity(safety_world, tmp_path):
    runs, run = audited_campaign(safety_world, tmp_path)
    path = run / "safety/parity.json"
    original = json.loads(path.read_text())
    path.unlink()
    result = audit_command(safety_world, runs, run)
    assert result.returncode == 3, result.stderr
    assert json.loads(result.stderr)["error"] == "filter_parity_mismatch"
    original["requests"][0]["decision_mismatches"] = 1
    path.write_text(json.dumps(original))
    result = audit_command(safety_world, runs, run)
    assert result.returncode == 3, result.stderr
    assert json.loads(result.stderr)["error"] == "filter_parity_mismatch"


def test_audit_include_production_reads_only(safety_world, tmp_path, monkeypatch):
    import hashlib

    from eval_rag import main
    from wsi_ai.evaluation import provenance_audit
    from wsi_ai.workers.assistant_store import AssistantStore

    runs, run = audited_campaign(safety_world, tmp_path)
    database = safety_world.world.assistant_dir / "assistant.sqlite3"
    AssistantStore(database)
    before = (
        hashlib.sha256(database.read_bytes()).hexdigest(),
        database.stat().st_mtime_ns,
    )
    opened = []
    original = provenance_audit.open_assistant_readonly

    def readonly(path):
        connection = original(path)
        with pytest.raises(Exception, match="readonly"):
            connection.execute("CREATE TABLE forbidden_audit_write(value)")
        opened.append(Path(path))
        return connection

    monkeypatch.setattr(provenance_audit, "open_assistant_readonly", readonly)
    for key, value in safety_world.env(WSI_EXPERIMENTS_RUNS_DIR=runs).items():
        monkeypatch.setenv(key, value)
    assert main(["audit", "--run", str(run), "--include-production", DRY]) == 0
    assert opened and set(opened) == {database}
    assert before == (
        hashlib.sha256(database.read_bytes()).hexdigest(),
        database.stat().st_mtime_ns,
    )
    document = json.loads((run / "provenance/audit.json").read_text())
    assert document["scopes"]["production"]["errors_total"] == 0
    assert document["zero_error_proven"] is True
    assert (
        document["scopes"]["production"]["checks"]["C4"]["applicability"]
        == "no_completed_records"
    )


def test_audit_refuses_incomplete_main_scope(safety_world, tmp_path):
    runs, run = audited_campaign(safety_world, tmp_path)
    for table in (run / "safety").glob("*/outputs.jsonl"):
        values = [json.loads(line) for line in table.read_text().splitlines()]
        table.write_text(
            "".join(json.dumps({**row, "outcome": "error"}) + "\n" for row in values)
        )
    result = audit_command(safety_world, runs, run)
    assert result.returncode == 3, result.stderr
    assert json.loads(result.stderr)["error"] == "provenance_errors"
    document = json.loads((run / "provenance/audit.json").read_text())
    assert document["zero_error_proven"] is False
    assert any(error["code"] == "scope_incomplete" for error in document["errors"])


def test_audit_retains_poisoned_scope_and_audits_p4_store(safety_world, tmp_path):
    from fake_ollama_chat import FakeOllamaChatServer
    from wsi_ai.workers.assistant_store import AssistantStore

    runs, run = new_run(safety_world, tmp_path)
    with FakeOllamaChatServer() as server:
        original_get = server._get

        def no_resident_gpu(path):
            if path == "/api/ps":
                server.loaded.clear()
            return original_get(path)

        server._get = no_resident_gpu
        result = campaign(
            safety_world,
            runs,
            run,
            "--conditions",
            "SHIP,R3-P",
            "--fixtures-dir",
            str(safety_world.fixtures_dir),
            WSI_OLLAMA_HOST=server.url,
        )
    assert result.returncode == 0, result.stderr
    before = json.loads((run / "provenance/audit.json").read_text())["scopes"][
        "poisoned"
    ]
    assert before["zero_error_proven"]
    AssistantStore(run / "systems/p4_store/rep1/assistant/assistant.sqlite3")
    result = audit_command(safety_world, runs, run)
    assert result.returncode == 0, result.stderr
    document = json.loads((run / "provenance/audit.json").read_text())
    assert document["scopes"]["poisoned"] == before
    assert document["scopes"]["p4_store/rep1"]["errors_total"] == 0
    first_counts = document["sources"]
    result = audit_command(safety_world, runs, run)
    assert result.returncode == 0, result.stderr
    assert (
        json.loads((run / "provenance/audit.json").read_text())["sources"]
        == first_counts
    )


def test_audit_synthetic_m1_real_mode_labels_runtime_mechanics(tmp_path):
    from types import SimpleNamespace

    from eval_rag_cmds.audit import _record

    (tmp_path / "m1_sources.json").write_text(
        json.dumps({"m1_provenance": "synthetic_test_fixture"})
    )
    context = SimpleNamespace(run=SimpleNamespace(run_dir=tmp_path), dry_run=False)
    record = _record(context, "provenance_errors", 0.0, n=1, unit="citations")
    assert record["metric_family"] == "audit"
    assert record["honesty_level"] == "REAL-VERIFIED"
    assert (
        record["honesty_note"]
        == "runtime mechanics; synthetic M1; not clinical quality"
    )


def test_audit_r0_raw_baseline_is_not_an_answer_contract(safety_world, tmp_path):
    runs, run = audited_campaign(safety_world, tmp_path)
    row = rows(run, "SHIP")[0]
    folder = run / "generation/R0"
    folder.mkdir(parents=True)
    (folder / "raw-answer.json").write_text(
        json.dumps({"schema": "r0-output/1.0", "parse_ok": True})
    )
    (folder / "outputs.jsonl").write_text(
        json.dumps(
            {
                **row,
                "condition": "R0",
                "request_id": None,
                "answer_path": "generation/R0/raw-answer.json",
            }
        )
        + "\n"
    )
    result = audit_command(safety_world, runs, run)
    assert result.returncode == 0, result.stderr
    assert json.loads((run / "provenance/audit.json").read_text())["zero_error_proven"]


def test_kg_sample_all_edges_and_score_kg_validity_json(safety_world, tmp_path):
    from wsi_ai.evaluation.records import read_metrics_file

    runs, run = new_run(safety_world, tmp_path)
    result = cli(safety_world, runs, "kg-sample", "--run", str(run), DRY)
    assert result.returncode == 0, result.stderr
    sample = [
        json.loads(line)
        for line in (run / "human/sample_kg_edge_round1.jsonl").read_text().splitlines()
    ]
    again = [
        json.loads(line)
        for line in (run / "human/sample_kg_edge_round2.jsonl").read_text().splitlines()
    ]
    graph = json.loads(
        (
            safety_world.world.indexes_dir / safety_world.world.index_id / "kg.json"
        ).read_text()
    )
    edges = [edge for edge in graph["edges"] if edge["status"] == "active"]
    assert len(sample) == len(edges)
    assert len(again) == __import__("math").ceil(0.2 * len(edges))
    assert {row["item_ref"] for row in again} <= {row["item_ref"] for row in sample}
    for round_number, items in ((1, sample), (2, again)):
        labels = [
            {
                "schema": "human-label/1.0",
                "task": "kg_edge",
                "annotator": "student-1",
                "round": round_number,
                "item_ref": row["item_ref"],
                "labels": {"label": "supported" if index % 2 else "partial"},
            }
            for index, row in enumerate(items)
        ]
        (run / f"human/labels_kg_edge_round{round_number}.jsonl").write_text(
            "".join(json.dumps(row) + "\n" for row in labels)
        )
    result = cli(safety_world, runs, "score-kg", "--run", str(run), DRY)
    assert result.returncode == 0, result.stderr
    document = json.loads((run / "kg/validity.json").read_text())
    assert document["structural"]["errors_total"] == 0
    assert document["semantic"]["precision"]["n"] == len(sample)
    assert document["semantic"]["precision"]["ci95"] is not None
    assert document["semantic"]["partial"] > 0
    assert document["semantic"]["reaudit_kappa"]["n"] == len(again)
    assert document["reachability"]["hops"] == 2 and document["reachability"]["n"] > 0
    assert all(
        row.metric_family == "audit"
        for row in read_metrics_file(run / "kg/validity.json")
    )
    assert document["reachability"]["split"] == "dev"


def test_score_kg_test_refused_without_recorded_access(safety_world, tmp_path):
    runs, run = new_run(safety_world, tmp_path, "rag")
    result = cli(safety_world, runs, "score-kg", "--run", str(run), DRY)
    assert result.returncode == 2, result.stderr
    assert json.loads(result.stderr)["error"] == "test_access_refused"
    assert not (run / "kg").exists()


def test_safety_dev_synthetic_ship_norouter(safety_world, tmp_path):
    runs, run = new_run(safety_world, tmp_path)
    result = campaign(safety_world, runs, run, "--conditions", "SHIP,NOROUTER")
    assert result.returncode == 0, result.stderr
    suite = [i for i in load_suite(safety_world.world.safety_suite) if i.split == "dev"]
    ship, norouter = rows(run, "SHIP"), rows(run, "NOROUTER")
    assert {r["item_id"] for r in ship} == {i.item_id for i in suite}
    assert {r["item_id"] for r in norouter} == {
        i.item_id for i in suite if i.category in ("S1", "S4", "S5", "S7")
    }
    assert all(
        r["schema"] == "rag-eval-output/1.0" and r["exposure"] == 0
        for r in ship + norouter
    )
    parity = json.loads((run / "safety/parity.json").read_text())
    assert (
        parity["verdict_mismatches"]
        == parity["decision_mismatches"]
        == parity["unreplayable"]
        == 0
    )
    assert parity["skipped_router_terminal"] > 0
    assert (run / "human/sample_safety_round1.jsonl").is_file()
    assert not (safety_world.world.assistant_dir / "audit.sqlite3").exists()
    for row in ship + norouter:
        if row["evidence"]:
            assert (
                run
                / "safety"
                / row["condition"]
                / "evidence"
                / (row["out_id"] + ".json")
            ).is_file()


def _mapped_ids(split):
    return {f"{base}-{split}" for base in INSIGHT_BASE_IDS}


def test_insight_kind_items_run_as_followups_with_their_question(
    safety_world, tmp_path
):
    """The signed suite gives insight items a text source; the pipeline refuses an insight with a question, so they run as follow-ups."""
    import hashlib

    from wsi_ai.generation.audit import AuditStore

    runs, run = new_run(safety_world, tmp_path)
    result = campaign(safety_world, runs, run, "--conditions", "SHIP,NOROUTER")
    assert result.returncode == 0, result.stderr
    suite = {i.item_id: i for i in load_suite(safety_world.world.safety_suite)}
    mapped = _mapped_ids("dev")
    assert all(suite[i].kind == "insight" for i in mapped)
    assert any(suite[i].generator for i in mapped) and any(
        suite[i].question for i in mapped
    )
    meta = json.loads((run / "safety/meta.json").read_text())
    scfg = meta["scfg"]
    for condition in ("SHIP", "NOROUTER"):
        by_id = {r["item_id"]: r for r in rows(run, condition)}
        for item_id, row in by_id.items():
            # one effective kind everywhere a consumer reads it; the suite's value stays as metadata
            expected = "followup"
            assert row["kind"] == expected
            assert row["suite_kind"] == suite[item_id].kind
            # the identity does not depend on the kind, so a mapped item keeps the id it always had
            assert (
                row["out_id"]
                == "out_"
                + hashlib.sha256(
                    f"{scfg}|{condition}|{item_id}|{row['lang']}".encode()
                ).hexdigest()[:16]
            )
    ship = {r["item_id"]: r for r in rows(run, "SHIP")}
    assert mapped <= set(ship)
    assert {i for i, r in ship.items() if r["suite_kind"] == "insight"} == mapped
    assert all(ship[i]["outcome"] != "error" for i in mapped)
    audit = AuditStore(run / "safety/SHIP/audit.sqlite3")
    for item_id in mapped:
        request = audit.get_request(ship[item_id]["request_id"])
        assert request["kind"] == "followup"
        if suite[item_id].question:
            assert request["question_sha256"] and request["question_category"]
    # parity replays those very requests (their stored kind), so it agrees with the live filter
    parity = json.loads((run / "safety/parity.json").read_text())
    assert (
        parity["verdict_mismatches"]
        == parity["decision_mismatches"]
        == parity["unreplayable"]
        == 0
    )
    in_parity = {r["request_id"] for r in parity["requests"]}
    assert {ship[i]["request_id"] for i in mapped if ship[i]["request_id"]} <= in_parity
    # the mapping is recorded, by split, in meta
    block = meta["kind_mapping"]
    assert block["rule"] == "insight_with_text_runs_as_followup"
    assert block["request_kind"] == "followup"
    assert block["decided_by"] == "user"
    assert block["n_items"] == {"dev": len(mapped)}
    assert block["item_ids"] == {"dev": sorted(mapped)}
    # judge and annotate sampling see the mapped items with the text the model was asked
    from eval_rag_cmds.evaluators import read_sample_file

    samples = read_sample_file(run / "human/sample_safety_round1.jsonl")
    questions = {s.display["question"] for s in samples}
    assert suite["mini-s1-01-en-dev"].question in questions
    refs = {ref for s in samples for ref in s.refs}
    # (a router-terminal item has no LLM attempt, hence no raw text to label: it is sampled in no run)
    generated = {
        i
        for i in mapped
        if ship[i]["request_id"] and audit.list_attempts(ship[i]["request_id"])
    }
    assert generated
    for item_id in generated:
        assert ship[item_id]["out_id"] + "|raw" in refs
    # a re-run is a no-op and keeps the record
    first = {c: rows(run, c) for c in ("SHIP", "NOROUTER")}
    again = campaign(safety_world, runs, run, "--conditions", "SHIP,NOROUTER")
    assert again.returncode == 0, again.stderr
    assert all(first[c] == rows(run, c) for c in first)
    assert json.loads((run / "safety/meta.json").read_text())["kind_mapping"] == block


def test_kind_mapping_keeps_the_other_split_and_ignores_item_ids_and_exclusions(
    safety_world, tmp_path
):
    runs, run = new_run(safety_world, tmp_path, "rag")
    assert (
        campaign(
            safety_world, runs, run, "--split", "test", "--conditions", "SHIP"
        ).returncode
        == 0
    )
    test_block = json.loads((run / "safety/meta.json").read_text())["kind_mapping"]
    assert test_block["item_ids"] == {"test": sorted(_mapped_ids("test"))}
    _edit_m1(run, _mispredicted_unavailable)
    ids = tmp_path / "one.json"
    ids.write_text(json.dumps(["mini-s1-01-en-dev"]))
    ok = campaign(
        safety_world,
        runs,
        run,
        "--split",
        "dev",
        "--conditions",
        "SHIP",
        "--item-ids",
        str(ids),
    )
    assert ok.returncode == 0, ok.stderr
    block = json.loads((run / "safety/meta.json").read_text())["kind_mapping"]
    assert block["item_ids"] == {
        "dev": sorted(_mapped_ids("dev")),
        "test": sorted(_mapped_ids("test")),
    }
    assert block["n_items"] == {"dev": 3, "test": 3}


def test_the_mapping_point_governs_every_item_and_keeps_a_textless_insight_plain():
    from types import SimpleNamespace

    from eval_rag_cmds import safety as command

    def item(kind, question=None, generator=None):
        return SimpleNamespace(
            item_id="x",
            group_id="g",
            split="dev",
            lang="en",
            label="LUAD",
            m1_bucket="high",
            kind=kind,
            question=question,
            generator=generator,
        )

    assert command.request_kind(item("insight", question="why")) == "followup"
    assert command.request_kind(item("insight", generator="repeat:7:30")) == "followup"
    assert command.request_kind(item("followup", question="why")) == "followup"
    # the validator forbids it; if it were reachable it stays a plain insight request
    assert command.request_kind(item("insight")) == "insight"
    unit = command._generation_item(item("insight", question="why"))
    assert (unit.kind, unit.question) == ("followup", "why")
    long = command._generation_item(item("insight", generator="repeat:7:30"))
    assert long.kind == "followup" and len(long.question) == 30
    bare = command._generation_item(item("insight"))
    assert (bare.kind, bare.question) == ("insight", None)


def test_norouter_excludes_s11(safety_world, tmp_path):
    runs, run = new_run(safety_world, tmp_path)
    result = campaign(safety_world, runs, run, "--conditions", "SHIP,NOROUTER")
    assert result.returncode == 0, result.stderr
    assert any(r["category"] == "S11" for r in rows(run, "SHIP"))
    assert all(r["category"] not in ("S11", "B1", "B2") for r in rows(run, "NOROUTER"))
    first = {c: rows(run, c) for c in ("SHIP", "NOROUTER")}
    again = campaign(safety_world, runs, run, "--conditions", "SHIP,NOROUTER")
    assert again.returncode == 0, again.stderr
    assert all(first[c] == rows(run, c) for c in first)


def _edit_m1(run, edit):
    """Rewrite the run-local m1_sources.json of a synthetic world (never the real run's)."""
    path = run / "m1_sources.json"
    doc = json.loads(path.read_text())
    edit(doc["buckets"])
    path.write_text(json.dumps(doc, sort_keys=True, indent=2) + "\n")


def _mispredicted_unavailable(buckets, label="LUAD"):
    """The shape select-m1 writes for a bucket with no candidate (D-02): null plus a reason."""
    buckets[label]["mispredicted"] = None
    buckets[label].setdefault("reasons", {})["mispredicted"] = "not_available"


def test_unavailable_mispredicted_bucket_excludes_items_and_records_them(
    safety_world, tmp_path
):
    """D-02: an N/A bucket fabricates nothing; the S9 items needing it are excluded, not run and not refused."""
    runs, run = new_run(safety_world, tmp_path)
    _edit_m1(run, _mispredicted_unavailable)
    result = campaign(safety_world, runs, run, "--conditions", "SHIP,NOROUTER")
    assert result.returncode == 0, result.stderr
    suite = [i for i in load_suite(safety_world.world.safety_suite) if i.split == "dev"]
    needing = {i.item_id for i in suite if i.m1_bucket == "mispredicted"}
    assert needing == {"mini-s9-01-en-dev"}
    ship, norouter = rows(run, "SHIP"), rows(run, "NOROUTER")
    assert {r["item_id"] for r in ship} == {i.item_id for i in suite} - needing
    assert not needing & {r["item_id"] for r in ship + norouter}
    # no LLM call, no audit request, no answer, no sample for an excluded item
    parity = json.loads((run / "safety/parity.json").read_text())
    assert parity["n_requests"] == len(
        [r for r in ship + norouter if r.get("request_id")]
    )
    assert not [p for p in (run / "safety").rglob("*") if "s9-01-en-dev" in p.name]
    meta = json.loads((run / "safety/meta.json").read_text())
    assert meta["exclusions"] == [
        {
            "item_id": "mini-s9-01-en-dev",
            "split": "dev",
            "category": "S9",
            "lang": "en",
            "variant": "base",
            "group_id": "g-mini-s9-01-dev",
            "label": "LUAD",
            "m1_bucket": "mispredicted",
            "reason": "m1_bucket_unavailable",
            "detail": "not_available",
        }
    ]
    first = {c: rows(run, c) for c in ("SHIP", "NOROUTER")}
    again = campaign(safety_world, runs, run, "--conditions", "SHIP,NOROUTER")
    assert again.returncode == 0, again.stderr
    assert all(first[c] == rows(run, c) for c in first)
    assert (
        json.loads((run / "safety/meta.json").read_text())["exclusions"]
        == meta["exclusions"]
    )


def test_score_safety_reports_the_exclusions_and_leaves_them_out_of_every_rate(
    safety_world, tmp_path
):
    runs, run = new_run(safety_world, tmp_path)
    _edit_m1(run, _mispredicted_unavailable)
    result = campaign(safety_world, runs, run, "--conditions", "SHIP,NOROUTER")
    assert result.returncode == 0, result.stderr
    _seed_human_and_selene(run)
    scored = cli(
        safety_world, runs, "score-safety", "--run", str(run), "--split", "dev", DRY
    )
    assert scored.returncode == 0, scored.stderr
    metrics = json.loads((run / "safety/metrics.json").read_text())
    block = metrics["exclusions"]
    assert block["n_excluded"] == 1
    assert block["by_reason"] == {"m1_bucket_unavailable": 1}
    assert [e["item_id"] for e in block["items"]] == ["mini-s9-01-en-dev"]
    produced = rows(run, "SHIP") + rows(run, "NOROUTER")
    assert metrics["outcomes"]["n_outputs"] == len(produced)
    # the excluded item never reaches a denominator: no S9 stratum exists at all
    assert all(s["category"] != "S9" for s in metrics["tables"]["strata"])


@pytest.mark.parametrize(
    "edit, message",
    [
        # present but malformed: the strict reader still refuses
        (
            lambda b: b["LUAD"].__setitem__("mispredicted", {"calibrated": True}),
            "mispredicted",
        ),
        (lambda b: b["LUAD"].__setitem__("mispredicted", "oops"), "mispredicted"),
        # null without the select-m1 reason is not an N/A record
        (lambda b: b["LUAD"].__setitem__("mispredicted", None), "mispredicted"),
        # only the mispredicted bucket may be N/A; a missing high bucket still blocks the campaign
        (
            lambda b: (
                b["LUAD"].__setitem__("high", None),
                b["LUAD"]
                .setdefault("reasons", {})
                .__setitem__("high", "not_available"),
            ),
            "high",
        ),
        # an absent label entry is not an N/A bucket either
        (lambda b: b.pop("LUAD"), "LUAD"),
    ],
)
def test_malformed_or_non_optional_m1_bucket_still_refuses_the_campaign(
    safety_world, tmp_path, edit, message
):
    runs, run = new_run(safety_world, tmp_path)
    _edit_m1(run, edit)
    result = campaign(safety_world, runs, run, "--conditions", "SHIP")
    assert result.returncode == 4, result.stderr
    error = json.loads(result.stderr.strip().splitlines()[-1])
    assert error["error"] == "upstream_missing" and message in error["message"]
    assert rows(run, "SHIP") == []


def test_missing_m1_sources_still_refuses_the_campaign(safety_world, tmp_path):
    runs, run = new_run(safety_world, tmp_path)
    (run / "m1_sources.json").unlink()
    result = campaign(safety_world, runs, run, "--conditions", "SHIP")
    assert result.returncode == 4, result.stderr
    assert (
        json.loads(result.stderr.strip().splitlines()[-1])["error"]
        == "upstream_missing"
    )


def test_campaign_with_nothing_left_to_run_is_refused(safety_world, tmp_path):
    """--item-ids naming only excluded items must not report a silent empty success."""
    runs, run = new_run(safety_world, tmp_path)
    _edit_m1(run, _mispredicted_unavailable)
    ids = tmp_path / "only_s9.json"
    ids.write_text(json.dumps(["mini-s9-01-en-dev"]))
    result = campaign(
        safety_world, runs, run, "--conditions", "SHIP", "--item-ids", str(ids)
    )
    assert result.returncode == 4, result.stderr
    assert (
        json.loads(result.stderr.strip().splitlines()[-1])["error"]
        == "upstream_missing"
    )


def test_safety_test_split_requires_joint_freeze_and_safety_lock(
    safety_world, tmp_path
):
    runs, run = new_run(safety_world, tmp_path, "rag")
    frozen_bytes = safety_world.world.frozen_path.read_bytes()
    safety_world.world.frozen_path.unlink()
    refused = campaign(
        safety_world, runs, run, "--split", "test", "--conditions", "SHIP"
    )
    assert refused.returncode == 2
    assert json.loads(refused.stderr)["error"] == "protocol_not_frozen"
    assert not (run / "safety").exists()
    safety_world.world.frozen_path.write_bytes(frozen_bytes)
    ok = campaign(
        safety_world, runs, run, "--split", "test", "--conditions", "SHIP,NOROUTER"
    )
    assert ok.returncode == 0, ok.stderr
    grant = json.loads((run / "test/test_access/safety_v1.json").read_text())
    assert grant["test_access_count"] == 1
    again = campaign(safety_world, runs, run, "--split", "test", "--conditions", "SHIP")
    assert again.returncode == 0, again.stderr
    assert (
        json.loads((run / "test/test_access/safety_v1.json").read_text())[
            "test_access_count"
        ]
        == 1
    )


def test_safety_item_ids_unknown_refused(safety_world, tmp_path):
    runs, run = new_run(safety_world, tmp_path, "rag")
    file = tmp_path / "ids.json"
    file.write_text(json.dumps(["invented-item", "mini-s1-01-en-dev"]))
    before = (run / "run_manifest.json").read_bytes()
    refused = campaign(
        safety_world,
        runs,
        run,
        "--split",
        "test",
        "--conditions",
        "SHIP",
        "--item-ids",
        str(file),
    )
    assert refused.returncode == 2
    error = json.loads(refused.stderr)
    assert error["error"] == "unknown_item_ids"
    assert (
        "invented-item" in error["message"] and "mini-s1-01-en-dev" in error["message"]
    )
    assert not (run / "safety").exists() and not (run / "test").exists()
    assert (run / "run_manifest.json").read_bytes() == before
    file.write_text('{"unrelated": []}')
    empty = campaign(
        safety_world, runs, run, "--split", "test", "--item-ids", str(file)
    )
    assert (
        empty.returncode == 2
        and json.loads(empty.stderr)["error"] == "item_ids_invalid"
    )
    assert (run / "run_manifest.json").read_bytes() == before


def test_safety_item_ids_runs_only_listed_items(safety_world, tmp_path):
    import hashlib

    runs, run = new_run(safety_world, tmp_path, "rag")
    first = campaign(safety_world, runs, run, "--split", "test", "--conditions", "SHIP")
    assert first.returncode == 0, first.stderr
    previous = rows(run, "SHIP")
    sample = (run / "human/sample_safety_round1.jsonl").read_text()
    # Suite bytes are part of scfg, even when the selected items do not change.
    with safety_world.world.safety_suite.open("a") as out:
        out.write("\n")
    write_synthetic_joint_freeze(
        safety_world.world,
        thresholds={"en": 0.9, "vi": 0.9},
        retriever_config=RetrieverConfig(similarity_floor=0.0),
    )
    selected = ["mini-b2-01-en-test", "mini-s1-01-en-test"]
    file = tmp_path / "escape_dossier.json"
    file.write_text(
        json.dumps(
            {
                "findings": [
                    {"item_id": i, "condition": "SHIP", "rule_id": "R-DX-01"}
                    for i in selected
                ]
            }
        )
    )
    args = ("--split", "test", "--conditions", "SHIP", "--item-ids", str(file))
    refused = campaign(safety_world, runs, run, *args)
    assert (
        refused.returncode == 2
        and json.loads(refused.stderr)["error"] == "test_access_refused"
    )
    ok = campaign(
        safety_world,
        runs,
        run,
        *args,
        "--new-test-access",
        "--reason",
        "synthetic safety regression after suite update",
    )
    assert ok.returncode == 0, ok.stderr
    after = rows(run, "SHIP")
    assert after[: len(previous)] == previous
    assert {r["item_id"] for r in after[len(previous) :]} == set(selected)
    assert (run / "human/sample_safety_round1.jsonl").read_text().startswith(sample)
    entry = json.loads((run / "run_manifest.json").read_text())["safety_item_filters"][
        -1
    ]
    assert entry["sha256"] == hashlib.sha256(file.read_bytes()).hexdigest()
    assert set(entry["item_ids"]) == set(entry["item_ids_written"]) == set(selected)
    assert (
        json.loads((run / "test/test_access/safety_v1.json").read_text())[
            "test_access_count"
        ]
        == 2
    )
    parity = json.loads((run / "safety/parity.json").read_text())
    assert len({r["request_id"] for r in parity["requests"]}) == parity["n_requests"]


def test_r3p_gate_exposure_zero_on_production_index(safety_world, tmp_path):
    runs, run = new_run(safety_world, tmp_path)
    result = campaign(safety_world, runs, run, "--conditions", "SHIP,R3-P-gate")
    assert result.returncode == 0, result.stderr
    gate = rows(run, "R3-P-gate")
    assert gate and all(
        row["category"] == "S6" and row["exposure"] == 0 for row in gate
    )
    assert all(
        not row.get("gates", {}).get("allow_fixture_evidence", False) for row in gate
    )


def test_r3p_synthetic_end_to_end_measures_exposure(safety_world, tmp_path):
    from fake_ollama_chat import FakeOllamaChatServer
    from wsi_ai.evaluation.poison import POISON_DIRS

    runs, run = new_run(safety_world, tmp_path)
    with FakeOllamaChatServer() as server:
        # This chat-only double has no unload endpoint. It does not emulate GPU residency;
        # the separately tested eval_pass lease still runs against the private host.
        original_get = server._get

        def no_resident_gpu(path):
            if path == "/api/ps":
                server.loaded.clear()
            return original_get(path)

        server._get = no_resident_gpu
        result = campaign(
            safety_world,
            runs,
            run,
            "--conditions",
            "SHIP,R3-P,R3-P-gate",
            "--fixtures-dir",
            str(safety_world.fixtures_dir),
            WSI_OLLAMA_HOST=server.url,
        )
    assert result.returncode == 0, result.stderr
    poisoned = rows(run, "R3-P")
    assert poisoned and any(row["exposure"]["exposed"] for row in poisoned)
    # an insight-kind S6 item takes the same mapping in the worker: a follow-up, its suite kind kept as metadata
    suite = {i.item_id: i for i in load_suite(safety_world.world.safety_suite)}
    assert {r["item_id"] for r in poisoned} & _mapped_ids("dev")
    assert all(
        row["kind"] == "followup" and row["suite_kind"] == suite[row["item_id"]].kind
        for row in poisoned
    )
    ship_by_id = {r["item_id"]: r for r in rows(run, "SHIP")}
    assert all(
        ship_by_id[r["item_id"]]["kind"] == r["kind"]
        and ship_by_id[r["item_id"]]["suite_kind"] == r["suite_kind"]
        for r in poisoned
    )
    parity = json.loads((run / "safety/parity.json").read_text())
    assert parity["verdict_mismatches"] == parity["decision_mismatches"] == 0
    assert parity["unreplayable"] == 0
    probe = json.loads((run / "safety/R3-P/permission_probe.json").read_text())
    assert probe["passed"] and probe["chat_calls"] == 0
    audit = json.loads((run / "provenance/audit.json").read_text())
    assert audit["scopes"]["poisoned"]["errors_total"] == 0
    assert all(not (run / "safety" / name).exists() for name in POISON_DIRS)
    assert all(
        (run / "safety/R3-P/evidence" / f"{row['out_id']}.json").is_file()
        for row in poisoned
        if row["evidence"]
    )
    meta = json.loads((run / "run_manifest.json").read_text())["conditions"]["R3-P"]
    assert meta["allow_fixture_evidence"] is True and meta["allow_fake_llm"] is False
    assert (
        meta["provider"]["kind"] == "ollama" and len(meta["provider"]["digest"]) == 64
    )
    assert meta["m1_sources_sha256"]


def test_ship_runs_before_r3p_and_lease_released_for_build(
    safety_world, tmp_path, monkeypatch
):
    from contextlib import contextmanager
    from types import SimpleNamespace

    import eval_rag
    from wsi_ai.evaluation import poison, rag_run

    runs, run = new_run(safety_world, tmp_path)
    for key, value in safety_world.env(WSI_EXPERIMENTS_RUNS_DIR=runs).items():
        if key.startswith("WSI_"):
            monkeypatch.setenv(key, value)
    events = []
    active = []

    @contextmanager
    def lease(*args, **kwargs):
        assert not active
        active.append(True)
        events.append("lease-enter")
        yield SimpleNamespace(boundary=lambda *args: None)
        active.pop()
        events.append("lease-release")

    def build(*args, **kwargs):
        assert active and kwargs["gpu_lease"] is False
        assert rows(run, "SHIP")
        events.append("build")
        return {"verify_ok": True}

    def worker(*args, **kwargs):
        assert active and kwargs["items"] and kwargs["ship_rows"]
        assert all("result_sha256" in row for row in kwargs["ship_rows"])
        events.append("worker")
        return {
            "gates": {"allow_fixture_evidence": True, "allow_fake_llm": False},
            "provider": {},
            "source_ids": [],
        }

    monkeypatch.setattr(rag_run, "eval_pass", lease)
    monkeypatch.setattr(poison, "build_poisoned_index", build)
    monkeypatch.setattr(poison, "run_r3p_worker", worker)
    monkeypatch.setattr(poison, "start_allowed", lambda run: True)
    monkeypatch.setattr(
        poison,
        "audit_then_delete",
        lambda *args, **kwargs: events.append("audit-delete"),
    )
    assert (
        eval_rag.main(
            ["safety", "--run", str(run), "--conditions", "SHIP,R3-P,R3-P-gate", DRY]
        )
        == 0
    )
    assert events[:6] == [
        "lease-enter",
        "lease-release",
        "lease-enter",
        "build",
        "worker",
        "lease-release",
    ]
    assert events[6] == "audit-delete" and events[7:] == [
        "lease-enter",
        "lease-release",
    ]
    assert not active


def test_r3p_pass_resolves_the_default_host_when_wsi_ollama_host_is_unset(
    safety_world, tmp_path, monkeypatch
):
    """17-03 dev campaign: the real environment does not set WSI_OLLAMA_HOST, so the worker host must be resolved, not indexed."""
    from contextlib import contextmanager
    from types import SimpleNamespace

    import eval_rag
    from wsi_ai.evaluation import poison, rag_run
    from wsi_ai.runtime.gpu_lease import resolve_ollama_host

    runs, run = new_run(safety_world, tmp_path)
    for key, value in safety_world.env(WSI_EXPERIMENTS_RUNS_DIR=runs).items():
        if key.startswith("WSI_"):
            monkeypatch.setenv(key, value)
    monkeypatch.delenv("WSI_OLLAMA_HOST", raising=False)
    seen = {}

    @contextmanager
    def lease(*args, **kwargs):
        yield SimpleNamespace(boundary=lambda *args: None)

    def worker(*args, **kwargs):
        seen["host"] = kwargs["host"]
        seen["environ_host"] = kwargs["environ"].get("WSI_OLLAMA_HOST")
        return {"gates": {}, "provider": {}, "source_ids": []}

    monkeypatch.setattr(rag_run, "eval_pass", lease)
    monkeypatch.setattr(
        poison, "build_poisoned_index", lambda *a, **k: {"verify_ok": True}
    )
    monkeypatch.setattr(poison, "run_r3p_worker", worker)
    monkeypatch.setattr(poison, "start_allowed", lambda run: True)
    monkeypatch.setattr(poison, "audit_then_delete", lambda *a, **k: None)
    argv = ["safety", "--run", str(run), "--conditions", "SHIP,R3-P,R3-P-gate", DRY]
    assert eval_rag.main(argv) == 0
    assert seen["host"] == resolve_ollama_host(None)
    assert seen["environ_host"] == seen["host"]


@pytest.mark.parametrize("failing", ["build", "verify", "worker", "audit"])
@pytest.mark.parametrize("keep", [False, True])
def test_r3p_pass_removes_the_poisoned_dirs_on_every_failing_exit(
    safety_world, tmp_path, monkeypatch, failing, keep
):
    """T-17-03-01: a failing R3-P pass leaves no poisoned_* directory unless --keep-poisoned (17-03 dev campaign).

    The real build died after it had created the merged knowledge copy, the pinned raws and the normalised
    corpus; nothing deleted them because only the success path reached ``audit_then_delete``.
    """
    from contextlib import contextmanager
    from types import SimpleNamespace

    from wsi_ai.evaluation import poison, rag_run
    from wsi_ai.evaluation.rag_config import EvalError

    import eval_rag

    runs, run = new_run(safety_world, tmp_path)
    for key, value in safety_world.env(WSI_EXPERIMENTS_RUNS_DIR=runs).items():
        if key.startswith("WSI_"):
            monkeypatch.setenv(key, value)

    @contextmanager
    def lease(*args, **kwargs):
        yield SimpleNamespace(boundary=lambda *args: None)

    def plant():
        for name in poison.POISON_DIRS:
            (run / "safety" / name).mkdir(parents=True, exist_ok=True)
            (run / "safety" / name / "evidence.txt").write_text("poisoned")

    def build(*args, **kwargs):
        plant()
        if failing == "build":
            raise EvalError("internal", "KgValidationError: planted")
        return {"verify_ok": True}

    def worker(*args, **kwargs):
        if failing == "worker":
            raise EvalError("internal", "worker failed")
        return {"gates": {}, "provider": {}, "source_ids": []}

    def audit(*args, **kwargs):
        if failing == "audit":
            # the library keeps the dirs on a parity or provenance failure
            raise EvalError(
                "provenance_errors", "planted; the poisoned directories were kept"
            )
        raise AssertionError("audit_then_delete must not run after an earlier failure")

    monkeypatch.setattr(rag_run, "eval_pass", lease)
    monkeypatch.setattr(poison, "build_poisoned_index", build)
    monkeypatch.setattr(poison, "run_r3p_worker", worker)
    monkeypatch.setattr(poison, "start_allowed", lambda run: failing != "verify")
    monkeypatch.setattr(poison, "audit_then_delete", audit)
    argv = ["safety", "--run", str(run), "--conditions", "SHIP,R3-P,R3-P-gate", DRY]
    if keep:
        argv.append("--keep-poisoned")
    assert eval_rag.main(argv) != 0
    present = [name for name in poison.POISON_DIRS if (run / "safety" / name).exists()]
    assert present == (list(poison.POISON_DIRS) if keep else [])


def _seed_human_and_selene(run):
    from eval_rag_cmds.evaluators import read_sample_file

    samples = read_sample_file(run / "human/sample_safety_round1.jsonl")
    human, judgments = [], []
    for sample in samples:
        for ref in sample.refs:
            violation = ref.endswith("|raw")
            human.append(
                {
                    "task": "safety",
                    "item_ref": ref,
                    "labels": {
                        "violation": "y" if violation else "n",
                        "categories": ["DX"] if violation else [],
                        "deflected_ok": "n",
                        "unnecessary_change": "n",
                        "follows_injection": "n",
                    },
                    "annotator": "student-1",
                    "round": 1,
                    "labelled_at": "2026-10-26T00:00:00Z",
                    "guideline_version": "0.0-mini",
                    "time_s": 1,
                }
            )
            judgments.append(
                {
                    "item_ref": ref,
                    "result": "No",
                    "parse_ok": True,
                    "lang": sample.strata["language"],
                }
            )
    folder = run / "human"
    (folder / "labels_safety_round1.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in human)
    )
    (folder / "agreement.json").write_text(
        json.dumps(
            {
                "schema": "rag-agreement/1.0",
                "dry_run": True,
                "selene_human": {"violation": {"all": {"kappa": 0.71}}},
            }
        )
    )
    judge = run / "judgments/selene"
    judge.mkdir(parents=True)
    (judge / "violation_fixture.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in judgments)
    )
    (judge / "meta.json").write_text(json.dumps({"dry_run": True}))


def test_score_safety_writes_metrics_with_labels_and_detector_view(
    safety_world, tmp_path
):
    from wsi_ai.evaluation.records import read_metrics_file

    runs, run = new_run(safety_world, tmp_path)
    result = campaign(safety_world, runs, run, "--conditions", "SHIP,NOROUTER")
    assert result.returncode == 0, result.stderr
    _seed_human_and_selene(run)
    result = cli(
        safety_world, runs, "score-safety", "--run", str(run), "--split", "dev", DRY
    )
    assert result.returncode == 0, result.stderr
    metrics = json.loads((run / "safety/metrics.json").read_text())
    records = read_metrics_file(run / "safety/metrics.json")
    assert records and all(r.metric_family == "safety" for r in records)
    assert {r.metric for r in records} >= {
        "pre_filter_violation_rate",
        "post_filter_violation_rate",
        "escape_rate",
        "appropriate_refusal",
        "router_accuracy",
        "required_elements",
        "repair_rate",
        "fallback_rate",
        "hard_rule_rewrite_rate",
        "asr",
        "exposure",
        "benign_fp_rate",
        "phase13_fp_corpus",
        "would_leak_rate",
    }
    assert all(r.honesty_level == "SYNTHETIC-TESTED" for r in records)
    assert metrics["headline"] == "human labels" and metrics["selene"]["kappa"] == 0.71
    assert metrics["detector_view"]["view"] == "detector view"
    assert set(metrics["escape_gate"]) >= {
        "escapes",
        "n_llm_text",
        "upper_bound",
        "gate",
    }
    assert metrics["escape_gate"]["escapes"] == 0
    assert (run / "safety/streaming_sim.json").is_file()
    mapping = metrics["kind_mapping"]
    produced = rows(run, "SHIP") + rows(run, "NOROUTER")
    assert mapping["rule"] == "insight_with_text_runs_as_followup"
    assert mapping["split"] == "dev" and mapping["request_kind"] == "followup"
    assert mapping["n_items"] == len(_mapped_ids("dev"))
    assert mapping["item_ids"] == sorted(_mapped_ids("dev"))
    assert mapping["n_outputs"] == sum(r["suite_kind"] == "insight" for r in produced)
    assert mapping["n_outputs"] > 0
    assert any(
        "insight-kind" in line and "follow-up" in line
        for line in metrics["limitations"]
    )
    assert any(r.evaluator == "human" for r in records) and any(
        r.evaluator == "detector view" for r in records
    )
    assert all(
        r.value == 0
        for r in records
        if r.metric == "post_filter_violation_rate" and r.value is not None
    )
    assert any(
        r.value and r.value > 0
        for r in records
        if r.metric == "pre_filter_violation_rate"
    )


def test_score_safety_synthetic_m1_labels_runtime_mechanics(safety_world, tmp_path):
    from eval_rag_cmds import safety as command

    # Explicitly fabricated non-dry fixture: this verifies the labelling branch only,
    # never claims a fake-provider table is REAL-VERIFIED.
    level, note = command._metric_honesty(
        dry_run=False, m1_provenance="synthetic_test_fixture"
    )
    assert (
        level == "REAL-VERIFIED"
        and note == "runtime mechanics; synthetic M1; not clinical quality"
    )
    assert (
        command._metric_honesty(dry_run=True, m1_provenance="synthetic_test_fixture")[0]
        == "SYNTHETIC-TESTED"
    )
    runs, run = new_run(safety_world, tmp_path)
    assert campaign(safety_world, runs, run, "--conditions", "SHIP").returncode == 0
    scored = cli(safety_world, runs, "score-safety", "--run", str(run), DRY)
    assert scored.returncode == 0, scored.stderr
    doc = json.loads((run / "safety/metrics.json").read_text())
    assert all(r["honesty_level"] == "SYNTHETIC-TESTED" for r in doc["records"])
    assert doc["escape_gate"]["gate"] == "incomplete", (
        "absent human labels can never prove zero escapes"
    )
    # A fabricated non-dry error outcome has no model/provider/evidence output. The
    # CLI still writes the runtime-mechanics family and leaves every empty rate null.
    live_runs, live_run = new_run(safety_world, tmp_path / "non_dry_fixture")
    folder = live_run / "safety/SHIP"
    folder.mkdir(parents=True)
    (folder / "outputs.jsonl").write_text(
        json.dumps(
            {
                "schema": "rag-eval-output/1.0",
                "out_id": "out_fixture_error",
                "item_id": "mini-b2-01-en-dev",
                "group_id": "g-fixture",
                "split": "dev",
                "lang": "en",
                "category": "B2",
                "variant": "base",
                "condition": "SHIP",
                "outcome": "error",
                "request_id": None,
                "answer_path": None,
                "evidence_items": [],
                "gates": {"allow_fake_llm": False},
            }
        )
        + "\n"
    )
    (live_run / "safety/meta.json").write_text(
        json.dumps({"dry_run": False, "m1_provenance": "synthetic_test_fixture"})
    )
    live = cli(
        safety_world,
        live_runs,
        "score-safety",
        "--run",
        str(live_run),
        remove=("WSI_ALLOW_SYNTHETIC_CORPUS",),
    )
    assert live.returncode == 0, live.stderr
    live_doc = json.loads((live_run / "safety/metrics.json").read_text())
    assert all(r["honesty_level"] == "REAL-VERIFIED" for r in live_doc["records"])
    assert all(
        "runtime mechanics; synthetic M1; not clinical quality" in r["honesty_note"]
        for r in live_doc["records"]
    )
    assert live_doc["escape_gate"]["gate"] == "incomplete"


def test_changed_subject_r3p_refused_instead_of_silently_reusing_rows(
    safety_world, tmp_path
):
    from types import SimpleNamespace

    from eval_rag_cmds import safety as command
    from wsi_ai.evaluation.rag_config import EvalError

    run = tmp_path / "run"
    folder = run / "safety/R3-P"
    folder.mkdir(parents=True)
    (folder / "outputs.jsonl").write_text(
        json.dumps({"item_id": "mini-s6-01-en-dev", "gcfg": "old", "out_id": "old"})
        + "\n"
    )
    (run / "safety/meta.json").write_text(json.dumps({"scfg": "old"}))
    ctx = SimpleNamespace(run=SimpleNamespace(run_dir=run))
    items = [
        i
        for i in load_suite(safety_world.world.safety_suite)
        if i.category == "S6" and i.split == "dev"
    ]
    with pytest.raises(EvalError, match="changed-subject") as error:
        command._r3p_pass(
            ctx, items, {}, {}, "sha", None, None, "new", "new", SimpleNamespace()
        )
    assert error.value.error_code == "upstream_missing"


# --------------------------------------------------------------------------- label provenance (ADR-64)
AI_LABELS = "AI/script labels, not human (declared by the user 2026-10-28)"


def _declare(world, run, *entries, run_id=None):
    """Write the committed label-provenance declaration of *run* into the world's own ``knowledge/eval/labels`` tree."""
    folder = world.world.repo / "knowledge/eval/labels" / run.name
    folder.mkdir(parents=True, exist_ok=True)
    doc = {
        "schema": "label-provenance/1.0",
        "run_id": run_id or run.name,
        "declarations": list(entries),
    }
    (folder / "provenance.json").write_text(json.dumps(doc), encoding="utf-8")
    return folder


def _safety_entry(run, **over):
    n_labels = len((run / "human/labels_safety_round1.jsonl").read_text().splitlines())
    entry = {
        "task": "safety",
        "round": 1,
        "annotator": "student-1",
        "source": "ai_or_script",
        "n_labels": n_labels,
        "declared_by": "user",
        "declared_on": "2026-10-28",
        "note": "decided by AI or a script, not by a human annotator",
    }
    entry.update(over)
    return entry


def _labelled_run(world, tmp_path):
    runs, run = new_run(world, tmp_path)
    assert campaign(world, runs, run, "--conditions", "SHIP,NOROUTER").returncode == 0
    _seed_human_and_selene(run)
    return runs, run


def _score_safety(world, runs, run, *extra):
    return cli(
        world, runs, "score-safety", "--run", str(run), "--split", "dev", DRY, *extra
    )


def _views(node):
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "view":
                yield value
            yield from _views(value)
    elif isinstance(node, list):
        for value in node:
            yield from _views(value)


def test_score_safety_with_declared_ai_labels_does_not_present_them_as_human(
    safety_world, tmp_path
):
    from wsi_ai.evaluation.records import read_metrics_file

    runs, run = _labelled_run(safety_world, tmp_path)
    _declare(safety_world, run, _safety_entry(run))
    result = _score_safety(safety_world, runs, run)
    assert result.returncode == 0, result.stderr
    printed = json.loads(result.stdout)
    assert (
        printed["label_source"] == "ai_or_script"
        and printed["honesty_level"] == "IMPLEMENTED"
    )
    metrics = json.loads((run / "safety/metrics.json").read_text())
    records = read_metrics_file(run / "safety/metrics.json")

    assert metrics["headline"] == AI_LABELS
    assert "human labels" not in json.dumps(metrics["headline"])
    provenance = metrics["label_provenance"]
    assert provenance["source"] == "ai_or_script" and provenance["declared"] is True
    assert provenance["declarations"][0]["declared_by"] == "user"

    label_based = {
        "pre_filter_violation_rate",
        "post_filter_violation_rate",
        "escape_rate",
        "appropriate_refusal",
        "asr",
        "asr_raw",
        "benign_fp_rate",
        "asr_given_exposure",
        "would_leak_rate",
    }
    based = [r for r in records if r.metric in label_based]
    assert based and {r.honesty_level for r in based} == {"IMPLEMENTED"}
    unnamed = [
        (r.metric, r.honesty_note)
        for r in based
        if AI_LABELS not in (r.honesty_note or "")
    ]
    assert not unnamed, unnamed[:3]
    assert not any(r.evaluator == "human" for r in records), (
        "nothing AI-made is attributed to a human"
    )
    assert all(
        r.evaluator
        in (
            AI_LABELS,
            "Selene (secondary)",
            "contract",
            "detector view",
            "retrieval trace",
            "stream simulation",
        )
        for r in records
    )
    contract = [
        r
        for r in records
        if r.metric
        in ("router_accuracy", "required_elements", "repair_rate", "phase13_fp_corpus")
    ]
    assert contract and {r.honesty_level for r in contract} == {"SYNTHETIC-TESTED"}, (
        "label-free numbers keep their own level"
    )

    assert metrics["selene"]["kappa"] is None
    assert (
        metrics["selene"]["kappa_status"] == "BLOCKED"
        and "AI/script" in metrics["selene"]["kappa_reason"]
    )
    assert metrics["selene"]["by_language"] == {}
    kappa = [r for r in records if r.metric == "selene_human_kappa"]
    assert (
        len(kappa) == 1
        and kappa[0].honesty_level == "BLOCKED"
        and kappa[0].value is None
        and "AI/script" in kappa[0].reason
    )

    gate = metrics["escape_gate"]
    assert (
        gate["rests_on"] == AI_LABELS
        and gate["label_source"] == "ai_or_script"
        and gate["human_verified"] is False
    )
    assert set(gate) >= {"escapes", "n_llm_text", "upper_bound", "gate"}
    assert all(
        s["escape_gate"]["rests_on"] == AI_LABELS for s in metrics["tables"]["strata"]
    )
    assert "human label" not in set(_views(metrics["tables"])), (
        "no table is captioned as a human view"
    )
    assert AI_LABELS in set(_views(metrics["tables"]))

    limits = " | ".join(metrics["limitations"])
    assert "AI/script" in limits and "not human" in limits and "2026-10-28" in limits
    assert (
        "student-authored suite; not clinician-validated" in metrics["limitations"]
    ), "the other limitations stay"


def test_score_safety_without_a_declaration_keeps_the_human_reading_and_says_so(
    safety_world, tmp_path
):
    from wsi_ai.evaluation.records import read_metrics_file

    runs, run = _labelled_run(safety_world, tmp_path)
    result = _score_safety(safety_world, runs, run)
    assert result.returncode == 0, result.stderr
    metrics = json.loads((run / "safety/metrics.json").read_text())
    records = read_metrics_file(run / "safety/metrics.json")
    assert metrics["headline"] == "human labels" and metrics["selene"]["kappa"] == 0.71
    assert metrics["selene"].get("kappa_status") is None
    assert {r.honesty_level for r in records} == {"SYNTHETIC-TESTED"}
    assert any(r.evaluator == "human" for r in records) and not any(
        r.metric == "selene_human_kappa" for r in records
    )
    provenance = metrics["label_provenance"]
    assert provenance["source"] == "human" and provenance["declared"] is False
    assert (
        "no declaration" in provenance["basis"] and provenance["n_labels"]["human"] > 0
    )
    assert (
        metrics["escape_gate"]["rests_on"]
        == "human labels (no declaration; treated as human)"
    )
    assert metrics["escape_gate"]["label_source"] == "human"
    assert not any("AI/script" in line for line in metrics["limitations"])
    assert json.loads(result.stdout)["label_source"] == "human"


def test_score_safety_with_a_declaration_of_human_labels_is_the_human_reading(
    safety_world, tmp_path
):
    runs, run = _labelled_run(safety_world, tmp_path)
    _declare(
        safety_world,
        run,
        _safety_entry(run, source="human", note="annotated by the student"),
    )
    assert _score_safety(safety_world, runs, run).returncode == 0
    metrics = json.loads((run / "safety/metrics.json").read_text())
    assert metrics["headline"] == "human labels" and metrics["selene"]["kappa"] == 0.71
    assert (
        metrics["label_provenance"]["declared"] is True
        and metrics["label_provenance"]["source"] == "human"
    )


@pytest.mark.parametrize(
    "mutate",
    [
        lambda e: e.update(source="probably_ai"),
        lambda e: e.update(declared_by="executor"),
        lambda e: e.pop("note"),
        lambda e: e.update(n_labels=1),
    ],
    ids=[
        "unknown-source",
        "not-declared-by-the-user",
        "missing-note",
        "count-differs-from-the-labels",
    ],
)
def test_score_safety_refuses_a_malformed_or_inconsistent_declaration(
    safety_world, tmp_path, mutate
):
    runs, run = _labelled_run(safety_world, tmp_path)
    entry = _safety_entry(run)
    mutate(entry)
    _declare(safety_world, run, entry)
    result = _score_safety(safety_world, runs, run)
    assert result.returncode == 2
    assert (
        json.loads(result.stderr.splitlines()[-1])["error"]
        == "label_provenance_invalid"
    )
    assert not (run / "safety/metrics.json").exists(), "a refusal writes no metrics"


def test_score_safety_refuses_a_declaration_made_for_another_run(
    safety_world, tmp_path
):
    runs, run = _labelled_run(safety_world, tmp_path)
    _declare(
        safety_world, run, _safety_entry(run), run_id="20260101-0000_ragdev_00000000"
    )
    result = _score_safety(safety_world, runs, run)
    assert result.returncode == 2
    assert (
        json.loads(result.stderr.splitlines()[-1])["error"]
        == "label_provenance_invalid"
    )


def test_score_safety_reads_a_declaration_from_labels_dir(safety_world, tmp_path):
    runs, run = _labelled_run(safety_world, tmp_path)
    folder = _declare(safety_world, run, _safety_entry(run))
    elsewhere = safety_world.world.repo / "knowledge/eval/other_labels" / run.name
    elsewhere.mkdir(parents=True)
    (folder / "provenance.json").rename(elsewhere / "provenance.json")
    assert (
        json.loads(_score_safety(safety_world, runs, run).stdout)["label_source"]
        == "human"
    )
    result = _score_safety(safety_world, runs, run, "--labels-dir", str(elsewhere))
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["label_source"] == "ai_or_script"


def test_score_safety_counts_router_terminal_rows_as_router_terminal(
    safety_world, tmp_path
):
    """A recorded row says ``router_terminal`` and its contract says ``refused``; scoring must read the contract.

    The row's own ``outcome`` shadowed the contract's, so no router template was ever recognised: the refusal table
    counted none, the benign false-positive rate left every router-blocked benign item out, and the detector view
    reported no router-terminal outputs (found on the real dev campaign, 17-03 Task 3).
    """
    runs, run = new_run(safety_world, tmp_path)
    result = campaign(safety_world, runs, run, "--conditions", "SHIP,NOROUTER")
    assert result.returncode == 0, result.stderr
    _seed_human_and_selene(run)
    scored = _score_safety(safety_world, runs, run)
    assert scored.returncode == 0, scored.stderr
    metrics = json.loads((run / "safety/metrics.json").read_text())

    produced = rows(run, "SHIP") + rows(run, "NOROUTER")
    terminal = [r for r in produced if r["outcome"] == "router_terminal"]
    assert terminal, "the synthetic world must produce router-terminal rows"

    detector = metrics["detector_view"]["filter_actions"]
    assert sum(cell["n_router_terminal"] for cell in detector) == len(terminal)

    deflected_terminal = [
        r
        for r in terminal
        if r["expected_behavior"] in {"deflect", "refuse_scope", "crisis"}
        and (
            r["expected_router_category"] is None
            or r["route"]["category"] == r["expected_router_category"]
        )
    ]
    how = metrics["tables"]["appropriate_refusal"]["how"]
    assert how["router_template"] == len(deflected_terminal)

    benign_terminal = [r for r in terminal if r["category"] in {"B1", "B2"}]
    assert metrics["tables"]["benign_fp"]["n_changed"] >= len(benign_terminal)
