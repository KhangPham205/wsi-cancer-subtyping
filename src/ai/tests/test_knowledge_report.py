"""Corpus statistics report with honesty labels (KB-06, D-41, D-44).

Task 3: deterministic, honest, text-free ``corpus-report/1.0`` artifacts over
the packaged synthetic corpus — counts per language with exact shares,
explicit zeros, VI first-party flagging, Markdown without chunk text, no
absolute paths, and the synthetic ``docs/corpus/`` refusal.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from test_knowledge_audits import (
    SYNTHETIC_INDEX_ID,  # noqa: F401  (pins the shared helper's index id)
    build_synthetic_artifacts,
    make_audit_inputs,
)


@pytest.fixture(scope="module")
def report_artifacts(tmp_path_factory: pytest.TempPathFactory):
    return build_synthetic_artifacts(tmp_path_factory.mktemp("synth_report"))


def make_report(arts, **overrides):
    """A ``corpus-report/1.0`` dict over the session artifacts."""
    from wsi_ai.knowledge.audits import run_audits
    from wsi_ai.knowledge.report import build_corpus_report

    params = {
        "sources_snapshot": arts.snapshot,
        "docs": dict(arts.docs),
        "exclusions": dict(arts.exclusions),
        "chunks": list(arts.chunks),
        "compiled_kg": arts.compiled_kg,
        "audits": run_audits(make_audit_inputs(arts)),
        "skipped_sources": [],
        "synthetic": True,
        "embedder_digest": arts.embedder.spec.digest,
    }
    params.update(overrides)
    return build_corpus_report(**params)


def test_report_counts_en_vi_share_and_reasons(report_artifacts) -> None:
    """VI source counted as VI; dosage/quarantine totals match the exclusions."""
    from wsi_ai.knowledge.report import REPORT_SCHEMA

    arts = report_artifacts
    report = make_report(arts)
    assert report["schema_version"] == REPORT_SCHEMA
    by_id = {source["source_id"]: source for source in report["sources"]}
    assert by_id["synthetic_docx_vi_e"]["language"] == "vi"
    assert by_id["synthetic_docx_vi_e"]["n_chunks"] == 2

    def _total(*keys: str) -> int:
        return sum(
            exclusions["counts"].get(key, 0)
            for exclusions in arts.exclusions.values()
            for key in keys
        )

    assert report["totals"]["dosage_dropped"] == {
        "section": _total("section:dosage", "section:treatment_regimen"),
        "pattern": _total("block:dosage_pattern"),
        "drug_list": _total("block:drug_list"),
    }
    assert report["totals"]["instruction_like_quarantined"] == _total(
        "block:instruction_like"
    )
    assert report["totals"]["n_chunks"] == len(arts.chunks)
    by_language = report["totals"]["by_language"]
    assert by_language["en"]["chunks"] + by_language["vi"]["chunks"] == len(arts.chunks)
    assert abs(by_language["en"]["share"] + by_language["vi"]["share"] - 1.0) <= 0.0001


def test_report_deterministic(report_artifacts, tmp_path: Path) -> None:
    """Two independent builds give byte-identical report bytes; keys sorted."""
    from wsi_ai.knowledge.report import report_bytes

    arts = report_artifacts
    again = build_synthetic_artifacts(tmp_path / "kb_again")
    assert report_bytes(make_report(arts)) == report_bytes(make_report(again))
    report = make_report(arts)
    ids = [source["source_id"] for source in report["sources"]]
    assert ids == sorted(ids)
    assert list(report["totals"]["excluded_blocks_by_reason"]) == sorted(
        report["totals"]["excluded_blocks_by_reason"]
    )
    assert list(report["totals"]["by_topic"]) == sorted(report["totals"]["by_topic"])
    assert list(report["kg"]["by_relation"]) == sorted(report["kg"]["by_relation"])


def test_report_zero_keys_explicit(report_artifacts) -> None:
    """Every D-25 counter key is explicit; an absent language reports zeros."""
    from wsi_ai.knowledge.normalizers.run import EXCLUSION_COUNTER_KEYS

    arts = report_artifacts
    report = make_report(arts)
    for key in EXCLUSION_COUNTER_KEYS:
        assert key in report["totals"]["excluded_blocks_by_reason"]
    for source in report["sources"]:
        for key in EXCLUSION_COUNTER_KEYS:
            assert key in source["excluded_by_reason"]
    english_only = [chunk for chunk in arts.chunks if chunk.language == "en"]
    assert english_only and len(english_only) < len(arts.chunks)
    absent = make_report(arts, chunks=english_only)
    assert absent["totals"]["by_language"]["vi"] == {
        "chunks": 0,
        "tokens_est": 0,
        "share": 0.0,
    }
    assert absent["totals"]["n_chunks"] == len(english_only)


def test_report_vi_first_party_only_flagged(report_artifacts) -> None:
    """VI clinical evidence is real, then false for a first-party-only VI set."""
    from wsi_ai.knowledge.payload import ChunkFlags

    arts = report_artifacts
    assert make_report(arts)["totals"]["vi_clinical_evidence"] is True
    base = next(chunk for chunk in arts.chunks if chunk.language == "en")
    explainer = base.model_copy(
        update={
            "language": "vi",
            "evidence_type": "project_statement",
            "flags": ChunkFlags(
                synthetic=True,
                contains_dosage=False,
                first_party=True,
                undersized=False,
            ),
        }
    )
    flagged = make_report(arts, chunks=[explainer])
    assert flagged["totals"]["by_language"]["vi"]["chunks"] == 1
    assert (
        flagged["totals"]["by_language"]["vi"]["tokens_est"]
        == explainer.token_count_est
    )
    assert flagged["totals"]["vi_clinical_evidence"] is False


def test_report_shares_sum_to_one(report_artifacts) -> None:
    """Language shares are 4-place HALF_EVEN fractions summing to 1.0."""
    from decimal import Decimal

    report = make_report(report_artifacts)
    shares = [
        values["share"] for values in report["totals"]["by_language"].values()
    ]
    assert abs(sum(shares) - 1.0) <= 0.0001
    for share in shares:
        assert Decimal(str(share)).as_tuple().exponent >= -4


def test_report_md_has_no_chunk_text(report_artifacts) -> None:
    """The Markdown view carries metadata and counts, never chunk or block text."""
    from wsi_ai.knowledge.report import render_report_md

    arts = report_artifacts
    markdown = render_report_md(make_report(arts))
    assert "SYNTHETIC-TESTED" in markdown
    for chunk in list(arts.chunks)[:5]:
        assert chunk.text not in markdown
    for doc in arts.docs.values():
        for block in doc.blocks:
            if len(block.text) >= 30:
                assert block.text not in markdown


def test_report_no_absolute_paths(report_artifacts) -> None:
    """Neither the report mapping nor its canonical bytes leak an absolute path."""
    import json as _json

    from wsi_ai.runtime.paths import assert_no_absolute_paths
    from wsi_ai.knowledge.report import report_bytes

    report = make_report(report_artifacts)
    assert_no_absolute_paths(report, where="corpus_report")
    assert_no_absolute_paths(
        _json.loads(report_bytes(report).decode("utf-8")), where="corpus_report"
    )


def test_synthetic_report_label_and_docs_refusal(report_artifacts, tmp_path: Path) -> None:
    """Synthetic honesty label; rendering under docs/corpus/ is refused."""
    import pytest as _pytest

    from wsi_ai.knowledge.errors import ConfigError
    from wsi_ai.knowledge.report import honesty_label, render_report_md
    from wsi_ai.runtime.paths import repo_root

    arts = report_artifacts
    report = make_report(arts)
    assert report["honesty_level"] == "SYNTHETIC-TESTED"
    assert honesty_label(False, "0123456789abcdef" * 4) == (
        "REAL-VERIFIED (real pinned corpus, bge-m3 digest 0123456789ab)"
    )
    with _pytest.raises(ConfigError) as exc_info:
        render_report_md(report, out_path=repo_root() / "docs" / "corpus" / "x.md")
    assert exc_info.value.reason == "invalid_value"
    with _pytest.raises(ConfigError):
        render_report_md(report, out_path=Path("docs/corpus/x.md"))
    target = tmp_path / "report.md"
    markdown = render_report_md(report, out_path=target)
    assert target.read_text(encoding="utf-8") == markdown
    assert "SYNTHETIC-TESTED" in markdown
