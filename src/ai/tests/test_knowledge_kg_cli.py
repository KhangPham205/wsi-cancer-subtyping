"""The ``kg validate | find-quote`` curator CLI (KG-01).

Task 3: exit codes, ``--resolve`` against the prepared synthetic corpus, the
``--v1-size`` gate, the glossary VI warning and the terminal-only
``find-quote`` context report.  All CLI runs go through subprocesses with a
scrubbed environment, like the normalize CLI tests.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

AI_ROOT = Path(__file__).resolve().parents[1]


def _env(**extra: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env.update(extra)
    return env


def _run_kg(cwd: Path, *argv: str, env_extra: dict[str, str] | None = None):
    return subprocess.run(
        [sys.executable, "-m", "wsi_ai.knowledge.cli", "kg", *argv],
        cwd=cwd,
        env=_env(**(env_extra or {})),
        capture_output=True,
        text=True,
        timeout=300,
    )


def _one_json(proc) -> dict:
    lines = proc.stdout.strip().splitlines()
    assert len(lines) == 1, f"expected one stdout JSON object, got {len(lines)}: {proc.stdout[-2000:]}"
    return json.loads(lines[0])


def _warning_codes(payload: dict) -> set[str]:
    return {warning["code"] for warning in payload["warnings"]}


@pytest.fixture
def prepared(tmp_path: Path):
    from tests.test_knowledge_kg_compile import _normalize_all, _prepare

    prepared = _prepare(tmp_path)
    _normalize_all(prepared)
    return prepared


def _flags(prepared) -> list[str]:
    return [
        "--knowledge-dir",
        str(prepared.knowledge_dir),
        "--knowledge-data-dir",
        str(prepared.knowledge_data_dir),
    ]


def _fixture_kg() -> Path:
    from tests.test_knowledge_kg_compile import FIXTURE_KG

    return FIXTURE_KG


def test_kg_help_lists_commands(tmp_path: Path) -> None:
    """`kg --help` names both sub-commands (the 11-20 acceptance probe)."""
    proc = _run_kg(tmp_path, "--help")
    assert proc.returncode == 0, proc.stderr[-2000:]
    assert "validate" in proc.stdout
    assert "find-quote" in proc.stdout


def test_kg_validate_exit_codes(tmp_path: Path, prepared) -> None:
    """Valid KG with --allow-proposed exits 0; proposed/domain faults exit 3."""
    env = {"WSI_ALLOW_SYNTHETIC_CORPUS": "1"}

    proc = _run_kg(
        tmp_path, "validate", "--kg", str(_fixture_kg()), *_flags(prepared),
        "--allow-proposed", env_extra=env,
    )
    assert proc.returncode == 0, proc.stderr[-2000:] + proc.stdout[-2000:]
    payload = _one_json(proc)
    assert payload["ok"] is True
    assert payload["command"] == "kg validate"
    assert payload["issues"] == []
    assert payload["kg_id"] == "synthetic_kb"

    proc = _run_kg(tmp_path, "validate", "--kg", str(_fixture_kg()), *_flags(prepared), env_extra=env)
    assert proc.returncode == 3, proc.stdout[-2000:]
    payload = _one_json(proc)
    assert payload["ok"] is False
    assert payload["error"]["code"] == "kg_invalid"
    assert "proposed_edge" in {issue["code"] for issue in payload["issues"]}

    mutated = yaml.safe_load(_fixture_kg().read_text(encoding="utf-8"))
    mutated["edges"][2]["relation"] = "confirmed_by"
    bad_path = tmp_path / "bad.kg.yaml"
    bad_path.write_text(yaml.safe_dump(mutated, sort_keys=False, allow_unicode=True), encoding="utf-8")
    proc = _run_kg(
        tmp_path, "validate", "--kg", str(bad_path), *_flags(prepared),
        "--allow-proposed", env_extra=env,
    )
    assert proc.returncode == 3, proc.stdout[-2000:]
    payload = _one_json(proc)
    assert payload["error"]["code"] == "kg_invalid"
    assert "domain_range" in {issue["code"] for issue in payload["issues"]}


def test_kg_validate_default_kg_path(tmp_path: Path, prepared) -> None:
    """Without --kg the corpus default knowledge/kg/<corpus_id>.kg.yaml is used."""
    proc = _run_kg(
        tmp_path, "validate", *_flags(prepared), "--allow-proposed",
        env_extra={"WSI_ALLOW_SYNTHETIC_CORPUS": "1"},
    )
    assert proc.returncode == 0, proc.stderr[-2000:] + proc.stdout[-2000:]
    assert _one_json(proc)["kg_id"] == "synthetic_kb"


def test_kg_validate_resolve_uses_normalized_docs(tmp_path: Path, prepared) -> None:
    """--resolve on the prepared synthetic corpus reports resolution rate 1.0."""
    proc = _run_kg(
        tmp_path, "validate", "--kg", str(_fixture_kg()), *_flags(prepared),
        "--allow-proposed", "--resolve",
        env_extra={"WSI_ALLOW_SYNTHETIC_CORPUS": "1"},
    )
    assert proc.returncode == 0, proc.stderr[-2000:] + proc.stdout[-2000:]
    payload = _one_json(proc)
    assert payload["ok"] is True
    assert payload["resolution_rate"] == 1.0
    assert payload["counts"]["quotes"] == payload["counts"]["resolved"] > 0
    assert "kg_unreviewed_edges" in _warning_codes(payload)


def test_kg_validate_v1_size_flag(tmp_path: Path, prepared) -> None:
    """The 12-node fixture KG fails --v1-size with size_out_of_range."""
    proc = _run_kg(
        tmp_path, "validate", "--kg", str(_fixture_kg()), *_flags(prepared),
        "--allow-proposed", "--v1-size",
        env_extra={"WSI_ALLOW_SYNTHETIC_CORPUS": "1"},
    )
    assert proc.returncode == 3, proc.stdout[-2000:]
    payload = _one_json(proc)
    assert payload["error"]["code"] == "kg_invalid"
    assert "size_out_of_range" in {issue["code"] for issue in payload["issues"]}


def _write_test_glossary(knowledge_dir: Path) -> None:
    target = knowledge_dir / "glossary"
    target.mkdir(parents=True, exist_ok=True)
    (target / "nsclc_terms.en-vi.yaml").write_text(
        yaml.safe_dump(
            {
                "schema": "glossary/1.0",
                "glossary_version": "gloss_v1",
                "review": {"status": "UNVERIFIED", "reviewer": None, "reviewed_at": None},
                "terms": [
                    {
                        "id": "test_missing_vi",
                        "en": "Synthetic TTF1 stain",
                        "vi": "Bản dịch VI vắng mặt khỏi nút",
                        "en_variants": [],
                        "vi_variants": [],
                        "kind": "marker",
                    },
                    {
                        "id": "test_present_vi",
                        "en": "Synthetic EGFR test",
                        "vi": "Xét nghiệm EGFR giả lập",
                        "en_variants": [],
                        "vi_variants": [],
                        "kind": "molecular_test",
                    },
                ],
            },
            sort_keys=False,
            allow_unicode=True,
        ),
        encoding="utf-8",
    )


def test_glossary_vi_missing_warning(tmp_path: Path, prepared) -> None:
    """A glossary VI absent from its node warns glossary_vi_missing, exit 0."""
    _write_test_glossary(prepared.knowledge_dir)
    proc = _run_kg(
        tmp_path, "validate", "--kg", str(_fixture_kg()), *_flags(prepared),
        "--allow-proposed", env_extra={"WSI_ALLOW_SYNTHETIC_CORPUS": "1"},
    )
    assert proc.returncode == 0, proc.stderr[-2000:] + proc.stdout[-2000:]
    payload = _one_json(proc)
    assert payload["ok"] is True
    codes = [(w["code"], w["source_id"]) for w in payload["warnings"]]
    assert ("glossary_vi_missing", "marker:synthetic_ttf1") in codes
    assert all(ref != "test:synthetic_egfr" for _code, ref in codes)


def test_find_quote_prints_context_writes_nothing(tmp_path: Path, prepared) -> None:
    """Context, offsets and section print to the terminal; no file is written."""
    before = {p for p in tmp_path.rglob("*")}
    quote = "PD-L1 staining is recorded here."
    proc = _run_kg(
        tmp_path, "find-quote", "--source-id", "synthetic_pdf_note_d",
        "--text", quote, *_flags(prepared),
        env_extra={"WSI_ALLOW_SYNTHETIC_CORPUS": "1"},
    )
    assert proc.returncode == 0, proc.stderr[-2000:] + proc.stdout[-2000:]
    payload = _one_json(proc)
    assert payload["ok"] is True
    assert payload["count"] == 1
    (match,) = payload["matches"]
    assert match["section_path"] == ["Findings"]
    assert len(match["context_before"]) <= 80
    assert len(match["context_after"]) <= 80
    assert "1 occurrence(s)" in proc.stderr
    assert str(match["start"]) in proc.stderr
    assert "Findings" in proc.stderr
    assert quote[:40] in proc.stderr
    assert {p for p in tmp_path.rglob("*")} == before

    proc = _run_kg(
        tmp_path, "find-quote", "--source-id", "synthetic_pdf_note_d",
        "--text", "A sentence that occurs nowhere at all here.",
        *_flags(prepared), env_extra={"WSI_ALLOW_SYNTHETIC_CORPUS": "1"},
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    payload = _one_json(proc)
    assert payload["count"] == 0
    assert payload["matches"] == []
    assert "0 occurrence(s)" in proc.stderr


def _write_test_index(prepared, indexes_dir: Path):
    from tests.test_knowledge_kg_compile import _compile_inputs
    from wsi_ai.knowledge import kg as kg_mod
    from wsi_ai.knowledge.canonical import canonical_json_line
    from wsi_ai.knowledge.registry import load_registry

    registry = load_registry(prepared.knowledge_dir, allow_fixtures=True)
    docs, chunks = _compile_inputs(prepared, registry)
    graph = kg_mod.load_kg_file(_fixture_kg())
    compiled = kg_mod.compile_kg(graph, registry, docs, chunks)
    index_id = "idx_" + "0" * 16
    index_dir = indexes_dir / index_id
    index_dir.mkdir(parents=True)
    (index_dir / "kg.json").write_bytes(kg_mod.compiled_kg_bytes(compiled))
    with open(index_dir / "chunks.jsonl", "wb") as handle:
        for chunk in chunks:
            handle.write(canonical_json_line(chunk.model_dump(mode="json")))
    manifest = {
        "schema_version": "index-manifest/1.0",
        "index_format_version": "1.0",
        "index_id": index_id,
        "vectors_id": "vec_" + "1" * 16,
        "status": "completed",
        "identity": {},
        "vectors_identity": {},
        "files": {name: "0" * 64 for name in ("chunks.jsonl", "vectors.npy", "kg.json", "sources.json", "corpus_report.json")},
        "chunk_id_list_sha256": "0" * 64,
        "counts": {},
        "embedder": {},
        "payload_schema_version": "chunk-payload/1.0",
        "kg_schema_version": "1.0",
        "kg_version": compiled.kg_version,
        "kg_id": compiled.kg_id,
        "corpus_id": "synthetic_kb",
        "corpus_version": "2026.01.0",
        "content_fingerprint": "0" * 64,
        "payload_fingerprint": "0" * 64,
        "labels": ["LUAD", "LUSC", "synthetic_a", "synthetic_b"],
        "topics": [],
        "sources": {},
        "skipped_sources": [],
        "synthetic": True,
        "textnorm_version": compiled.textnorm_version,
        "chunker": {},
        "chunker_config_fingerprint": "0" * 64,
        "dosage_rules_version": "test",
        "quarantine_rules_version": "test",
        "audits": {},
        "warnings": [],
        "runtime": {"created_at": "2026-10-01T00:00:00Z"},
    }
    (index_dir / "index_manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    return index_id, index_dir


def test_kg_validate_compiled(tmp_path: Path, prepared) -> None:
    """--compiled checks the index kg.json against its chunk rows."""
    indexes_dir = tmp_path / "indexes"
    index_id, index_dir = _write_test_index(prepared, indexes_dir)
    env = {"WSI_ALLOW_SYNTHETIC_CORPUS": "1"}
    base = ["validate", "--compiled", index_id, *_flags(prepared), "--indexes-dir", str(indexes_dir)]

    proc = _run_kg(tmp_path, *base, env_extra=env)
    assert proc.returncode == 0, proc.stderr[-2000:] + proc.stdout[-2000:]
    payload = _one_json(proc)
    assert payload["ok"] is True
    assert payload["index_id"] == index_id
    assert payload["issues"] == []

    lines = (index_dir / "chunks.jsonl").read_bytes().splitlines(keepends=True)
    (index_dir / "chunks.jsonl").write_bytes(b"".join(lines[:-1]))
    proc = _run_kg(tmp_path, *base, env_extra=env)
    assert proc.returncode == 3, proc.stdout[-2000:]
    payload = _one_json(proc)
    assert payload["ok"] is False
    assert "unresolved_evidence" in {issue["code"] for issue in payload["issues"]}

    proc = _run_kg(
        tmp_path, "validate", "--compiled", "idx_" + "f" * 16,
        *_flags(prepared), "--indexes-dir", str(indexes_dir), env_extra=env,
    )
    assert proc.returncode == 4, proc.stdout[-2000:]
    assert _one_json(proc)["error"]["code"] == "index_unavailable"
