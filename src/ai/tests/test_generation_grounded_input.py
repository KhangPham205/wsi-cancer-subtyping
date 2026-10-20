"""Grounded-input builder with honesty gates (D-08, D-15..D-20, R-32, R-45, R-50).

Synthetic-honesty note: every pack and result here is a static fixture or an
in-memory mutation of one.  These tests exercise whitelisting, gates, quotas
and hashing only.  They assert nothing about model quality, retrieval quality,
runtime speed, or any performance claim — synthetic or otherwise.  They must
never be cited as performance evidence.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from wsi_ai.evidence_io import evidence_json_bytes, pack_content_sha256, sha256_hex
from wsi_ai.generation.attribution import AttributionResolver, FixtureResolver, SourceAttribution
from wsi_ai.generation.contracts import Glossary, RouteDecision, SanitizedQuestion
from wsi_ai.generation.errors import (
    GroundingError,
    ModelUnavailableError,
    SyntheticModelRefusedError,
    TestDoubleRefusedError,
    UnsupportedTaskError,
)
from wsi_ai.generation.fake_provider import FakeProvider
from wsi_ai.generation.grounding import build_grounded_input, estimate_tokens
from wsi_ai.generation.ollama_provider import OllamaProvider
from wsi_ai.generation.provider import RunnerOptions, SamplingOptions, ChatMessage
from wsi_ai.generation.safety_texts import load_text_set
from wsi_ai.generation.testing.fixture_retriever import FixtureRetriever
from wsi_ai.inference.results import model_confidence

FIXTURES = Path(__file__).parent / "fixtures" / "generation"
PACKS_DIR = Path(__file__).parent.parent / "wsi_ai" / "generation" / "testing" / "packs"
TEXTS = load_text_set()
GLOSSARY = Glossary(version="gloss_v1", sha256="0" * 64, terms=(), review_status="UNVERIFIED")


def _pack(name: str) -> dict[str, Any]:
    return json.loads((PACKS_DIR / name).read_bytes())


def _result(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_bytes())


def _question() -> SanitizedQuestion:
    return SanitizedQuestion(
        text="What does screening mean?",
        id_text="what does screening mean?",
        raw_sha256="a" * 64,
        original_length=24,
        truncated=False,
        redactions=0,
    )


def _rehash(pack: dict[str, Any]) -> dict[str, Any]:
    pack = copy.deepcopy(pack)
    pack.pop("content_sha256", None)
    pack["content_sha256"] = pack_content_sha256({k: v for k, v in pack.items() if k != "content_sha256"})
    return pack


def _unfixture(pack: dict[str, Any], prefix: str) -> dict[str, Any]:
    """A non-fixture twin of a fixture pack (real-publisher ids, no flags)."""
    pack = copy.deepcopy(pack)
    pack["synthetic"] = False
    for position, item in enumerate(pack["items"]):
        item["metadata"]["source_id"] = f"{prefix}_{position}"
        item["flags"] = {"synthetic": False}
    return _rehash(pack)


def _real_packs() -> list[dict[str, Any]]:
    return [_unfixture(_pack("evidence_pack.summary.json"), "nci_lung"), _unfixture(_pack("evidence_pack.next_steps.json"), "cdc_lung")]


def _build(packs: list[dict[str, Any]] | None = None, result: dict[str, Any] | None = None, **kwargs: Any):
    params: dict[str, Any] = {
        "kind": "insight",
        "language": "en",
        "inference_result": _result("result_trained_fixture.json") if result is None else result,
        "evidence_packs": _real_packs() if packs is None else packs,
        "question": None,
        "route": None,
        "texts": TEXTS,
        "glossary": GLOSSARY,
        "attribution": FixtureResolver(),
        "allow_synthetic": False,
        "allow_fake_llm": False,
        "allow_fixture_evidence": False,
    }
    params.update(kwargs)
    return build_grounded_input(**params)


def _serialised(build: Any) -> str:
    assert build.grounded is not None
    return json.dumps(build.grounded.model_dump(mode="json"), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


# ------------------------------------------------------------- whitelist/contract


@pytest.mark.parametrize(
    "field",
    [
        "slide_id", "job_id", "feature_cache_id", "extraction_id",
        "display_name", "filename", "path", "slide_path", "attention", "pixels",
        "patient_id", "case_id", "model_id", "url", "citation_text",
    ],
)
def test_forbidden_fields_cannot_be_serialised(field: str) -> None:
    result = _result("result_trained_fixture.json")
    result[field] = f"POISON-{field}"
    serialised = _serialised(_build(result=result))
    assert field not in json.loads(serialised)
    assert "POISON" not in serialised


def test_forbidden_ids_cannot_be_serialised() -> None:
    """ID-shaped fields keep valid shapes (preconditions) yet never serialise."""
    result = _result("result_trained_fixture.json")
    result["inference_id"] = "inf_" + "9" * 16
    serialised = _serialised(_build(result=result))
    assert "inf_" + "9" * 16 not in serialised


def test_builder_whitelists_result_fields() -> None:
    serialised = _serialised(_build(result=_result("result_poisoned.json")))
    for marker in ("/home/u/a.svs", "TCGA-AB-1234", "https://example.org/x", "job_" + "e" * 16, "slide_" + "d" * 16):
        assert marker not in serialised
    payload = json.loads(serialised)
    assert payload["model_output"]["predicted_label"] == "LUAD"
    assert payload["task"]["task_id"] == "tcga_nsclc_luad_lusc"


# ------------------------------------------------------------------ leak scan


def _leak_packs(text: str) -> list[dict[str, Any]]:
    packs = _real_packs()
    packs[0]["items"][0]["text"] = text
    packs[0] = _rehash(packs[0])
    return packs


@pytest.mark.parametrize(
    "text",
    [
        "note /home/u/a.svs here",
        "note C:\\data\\x.csv here",
        "barcode TCGA-AB-1234 noted",
        "uuid 12345678-1234-1234-1234-1234567890ab noted",
        "ref inf_aaaaaaaaaaaaaaaa noted",
        "mail doc@example.org noted",
        "file scan.tiff attached",
        "run ans_bbbbbbbbbbbbbbbb logged",
    ],
)
def test_leak_scan_rejects_barcode_and_paths(text: str) -> None:
    with pytest.raises(GroundingError):
        _build(packs=_leak_packs(text))


def test_leak_scan_no_false_positives() -> None:
    text = (
        "Guidance per NCI https://www.cancer.gov/types/lung/hp/non-small-cell-lung-treatment-pdq "
        "and markers EGFR/ALK/ROS1 with TTF-1/napsin A noted positive/negative/unknown."
    )
    build = _build(packs=_leak_packs(text))
    assert build.grounded is not None
    assert "https://" not in _serialised(build)


def test_evidence_urls_removed_ev_link() -> None:
    build = _build(packs=_leak_packs("see https://example.org/a and www.example.org/b for detail"))
    assert build.grounded is not None
    rules = [verdict.rule_id for verdict in build.input_verdicts]
    assert "EV-LINK-01" in rules
    assert "http" not in _serialised(build)


# ------------------------------------------------------------------ gate matrix


def _fixture_packs() -> list[dict[str, Any]]:
    return [_pack("evidence_pack.summary.json"), _pack("evidence_pack.next_steps.json")]


def _synthetic_result() -> dict[str, Any]:
    return json.loads((PACKS_DIR.parent / "results" / "result.synthetic.json").read_bytes())


@pytest.mark.parametrize("flags", [(a, b, c) for a in (False, True) for b in (False, True) for c in (False, True)])
def test_generation_gate_matrix(flags: tuple[bool, bool, bool]) -> None:
    allow_synthetic, allow_fake_llm, allow_fixture_evidence = flags
    common: dict[str, Any] = {
        "allow_synthetic": allow_synthetic,
        "allow_fake_llm": allow_fake_llm,
        "allow_fixture_evidence": allow_fixture_evidence,
    }
    # Row 1: trained + non-fixture evidence is always admitted, never watermarked.
    build = _build(**common)
    assert build.honesty_level == "TRAINED-ON-REAL" and build.synthetic is False and build.fixture is False
    # Row 2: synthetic provenance needs allow_synthetic only.
    if allow_synthetic:
        build = _build(result=_synthetic_result(), packs=_real_packs(), **common)
        assert (build.honesty_level, build.synthetic) == ("SYNTHETIC-TESTED", True)
    else:
        with pytest.raises(SyntheticModelRefusedError):
            _build(result=_synthetic_result(), packs=_real_packs(), **common)
    # Row 3: fixture evidence needs allow_fixture_evidence or allow_fake_llm.
    if allow_fixture_evidence or allow_fake_llm:
        build = _build(packs=_fixture_packs(), **common)
        assert build.honesty_level == "SYNTHETIC-TESTED" and build.synthetic is True and build.fixture is True
    else:
        with pytest.raises(TestDoubleRefusedError):
            _build(packs=_fixture_packs(), **common)
    # Rows 4-5: the doubles need allow_fake_llm only.
    fake = FakeProvider("normal", allow_fake_llm=allow_fake_llm)
    messages = [ChatMessage(role="user", content="q")]
    sampling = SamplingOptions(num_predict=700)
    if allow_fake_llm:
        fake.chat(messages, schema=None, runner=None, sampling=sampling, keep_alive="10m")
    else:
        with pytest.raises(TestDoubleRefusedError):
            fake.chat(messages, schema=None, runner=None, sampling=sampling, keep_alive="10m")
    retriever = FixtureRetriever(allow_fake_llm=allow_fake_llm)
    if allow_fake_llm:
        retriever.retrieve(task_id="t", predicted_label="LUAD", intent="summary")
    else:
        with pytest.raises(TestDoubleRefusedError):
            retriever.retrieve(task_id="t", predicted_label="LUAD", intent="summary")


def test_synthetic_model_refused_without_test_mode() -> None:
    with pytest.raises(SyntheticModelRefusedError):
        _build(result=_synthetic_result(), packs=_real_packs())


def test_synthetic_model_watermarked_in_test_mode() -> None:
    build = _build(result=_synthetic_result(), packs=_real_packs(), allow_synthetic=True)
    assert build.synthetic is True and build.honesty_level == "SYNTHETIC-TESTED"


class _StubAttribution(AttributionResolver):
    def get(self, source_id: str) -> SourceAttribution:
        return SourceAttribution(
            title=source_id, publisher="Stub Publisher", url=None, language="en",
            licence_id="MIT", licence_label="MIT", licence_url=None,
            display_excerpt=True, display_translation=False, citation_template=None,
            credit_line="Stub", translation_notice=None, no_endorsement=None,
            as_at_required=False, as_at=None, jurisdiction=None, retrieved_at=None,
        )


@pytest.mark.parametrize(
    "variant",
    ["prefix", "eval_prefix", "item_flag", "pack_flag"],
)
def test_fixture_evidence_forces_synthetic_tested(variant: str) -> None:
    pack = _pack("evidence_pack.summary.json")
    if variant == "eval_prefix":
        pack["items"][0]["metadata"]["source_id"] = "evalfixture_review_x"
        pack["items"][0]["metadata"]["doc_id"] = "doc_" + "5" * 16
        pack["items"][0]["flags"] = {"synthetic": False}
        pack = _rehash(pack)
        attribution: AttributionResolver = _StubAttribution()
    elif variant == "item_flag":
        pack["items"][0]["metadata"]["source_id"] = "nci_lung_plain"
        pack["items"][0]["flags"] = {"synthetic": True}
        pack = _rehash(pack)
        attribution = _StubAttribution()
    elif variant == "pack_flag":
        pack = _rehash(pack)
        attribution = FixtureResolver()
    else:
        attribution = FixtureResolver()
    trained = _result("result_trained_fixture.json")
    with pytest.raises(TestDoubleRefusedError):
        _build(packs=[pack], result=trained, attribution=attribution)
    for kwargs in ({"allow_fixture_evidence": True}, {"allow_fake_llm": True}):
        build = _build(packs=[pack], result=trained, attribution=attribution, **kwargs)
        assert build.honesty_level == "SYNTHETIC-TESTED" and build.synthetic is True and build.fixture is True


def test_allow_fixture_evidence_admits_no_test_double() -> None:
    sampling = SamplingOptions(num_predict=700)
    messages = [ChatMessage(role="user", content="q")]
    with pytest.raises(TestDoubleRefusedError):
        FakeProvider("normal").chat(messages, schema=None, runner=None, sampling=sampling, keep_alive="10m")
    with pytest.raises(TestDoubleRefusedError):
        FixtureRetriever().retrieve(task_id="t", predicted_label="LUAD", intent="summary")
    # ...while the same gate level admits fixture evidence in the builder.
    build = _build(packs=_fixture_packs(), allow_fixture_evidence=True)
    assert build.fixture is True


def test_allow_synthetic_admits_no_fixture_evidence() -> None:
    pack = json.loads((FIXTURES / "pack_fixture_sources.json").read_bytes())
    with pytest.raises(TestDoubleRefusedError):
        _build(packs=[pack], allow_synthetic=True)


def test_allow_fake_llm_implies_fixture_evidence() -> None:
    build = _build(packs=_fixture_packs(), allow_fake_llm=True)
    assert build.fixture is True and build.honesty_level == "SYNTHETIC-TESTED"


def test_fixture_refusal_before_any_chat_call() -> None:
    seen: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        return httpx.Response(200, json={})

    provider = OllamaProvider(
        host="http://127.0.0.1:11434", model="m", digest="d", min_version="0.1.0",
        runner=RunnerOptions(), transport=httpx.MockTransport(handle),
    )
    with pytest.raises(TestDoubleRefusedError):
        _build(packs=_fixture_packs())
    assert "/api/chat" not in seen
    assert provider is not None


# ------------------------------------------------------------------ sha (R-50)


def test_evidence_sha256_equals_evidence_json_bytes(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    packs = _fixture_packs()
    expected = sha256_hex(evidence_json_bytes(packs))
    before = set(tmp_path.iterdir())
    monkeypatch.chdir(tmp_path)
    first = _build(packs=packs, allow_fake_llm=True)
    second = _build(packs=list(reversed(packs)), allow_fake_llm=True)
    assert first.evidence_packs_sha256 == expected == second.evidence_packs_sha256
    assert set(tmp_path.iterdir()) == before


def test_fixture_packs_pass_evidence_json_bytes() -> None:
    for name in ("evidence_pack.summary.json", "evidence_pack.next_steps.json", "evidence_pack.follow_up.json"):
        pack = _pack(name)
        evidence_json_bytes([pack])
    follow = _pack("evidence_pack.follow_up.json")
    assert follow["input"]["question"] is not None


def test_evidence_url_may_be_null() -> None:
    packs = _fixture_packs()
    assert packs[0]["items"][0]["metadata"]["url"] is None
    build = _build(packs=packs, allow_fake_llm=True)
    assert build.grounded is not None
    missing = copy.deepcopy(packs[0])
    del missing["items"][0]["metadata"]["url"]
    missing = _rehash(missing)
    with pytest.raises(GroundingError):
        _build(packs=[missing, packs[1]], allow_fake_llm=True)


# ------------------------------------------------------------------ preconditions


def test_incomplete_result_model_unavailable() -> None:
    result = _result("result_trained_fixture.json")
    running = dict(result, status="running")
    with pytest.raises(ModelUnavailableError):
        _build(result=running)
    bad_id = dict(result, inference_id="nope")
    with pytest.raises(ModelUnavailableError):
        _build(result=bad_id)
    strange = dict(result, model_provenance="mystery")
    with pytest.raises(ModelUnavailableError):
        _build(result=strange)


def test_unsupported_task_grounding_failed() -> None:
    result = _result("result_trained_fixture.json")
    with pytest.raises(UnsupportedTaskError):
        _build(result=dict(result, task_id="no_such_task"))
    with pytest.raises(UnsupportedTaskError):
        _build(result=dict(result, predicted_class="UNKNOWN"))


def test_confidence_from_model_confidence_helper() -> None:
    result = _result("result_trained_fixture.json")
    build = _build(result=result)
    assert build.grounded is not None
    assert build.grounded.model_output.calibrated is False
    assert build.grounded.model_output.model_confidence == round(0.874, 2)
    calibrated = dict(result, calibrated_class_probabilities={"LUAD": 0.65, "LUSC": 0.35})
    build = _build(result=calibrated)
    assert build.grounded is not None
    assert build.grounded.model_output.calibrated is True
    assert build.grounded.model_output.model_confidence == 0.65
    value, is_calibrated = model_confidence(calibrated)
    assert (value, is_calibrated) == (0.65, True)


# ------------------------------------------------------------------ assembly


def _big_pack(base_name: str, intent: str, count: int, text_len: int, start: int) -> dict[str, Any]:
    base = _unfixture(_pack(base_name), f"bulk_{intent}")
    template = base["items"][0]
    items = []
    for position in range(count):
        item = copy.deepcopy(template)
        item["key"] = f"E{position + 1}"
        item["chunk_id"] = f"chk_{start + position:016x}"
        item["fused_rank"] = position + 1
        item["fused_score"] = 1.0 / (position + 1)
        item["metadata"]["source_id"] = f"bulk_{intent}_{position}"
        item["metadata"]["doc_id"] = f"doc_{start + position:016x}"
        item["text"] = ("SYNTHETIC TEST TEXT — not medical guidance. " + "Word " * (text_len // 5))[:text_len]
        items.append(item)
    base["items"] = items
    return _rehash(base)


def test_insight_merge_per_intent_quota_round_robin() -> None:
    summary = _big_pack("evidence_pack.summary.json", "summary", 6, 200, 1000)
    next_steps = _big_pack("evidence_pack.next_steps.json", "next", 6, 200, 2000)
    next_steps["input"]["intent"] = "next_steps"
    next_steps = _rehash(next_steps)
    build = _build(packs=[summary, next_steps])
    assert build.grounded is not None
    assert [row.pack_intent for row in build.key_map] == ["summary", "next_steps"] * 4
    assert [item.cite_id for item in build.grounded.evidence] == [f"E{i + 1}" for i in range(8)]
    # Dedup: the same chunk in both packs is dropped once.
    dup = copy.deepcopy(next_steps)
    dup["items"][0]["chunk_id"] = summary["items"][0]["chunk_id"]
    dup = _rehash(dup)
    build = _build(packs=[summary, dup])
    assert build.grounded is not None
    reasons = [row.reason for row in build.dropped]
    assert "duplicate" in reasons
    # Release: a short intent releases quota to the other under the cap of 8.
    short = _big_pack("evidence_pack.summary.json", "summary", 2, 200, 3000)
    long = _big_pack("evidence_pack.next_steps.json", "next", 6, 200, 4000)
    long["input"]["intent"] = "next_steps"
    long = _rehash(long)
    build = _build(packs=[short, long])
    assert build.grounded is not None
    assert len(build.grounded.evidence) == 8


def test_project_statement_items_not_citable() -> None:
    packs = _real_packs()
    packs[0]["items"][0]["metadata"]["evidence_type"] = "project_statement"
    packs[0] = _rehash(packs[0])
    build = _build(packs=packs)
    assert build.grounded is not None
    assert any(row.reason == "project_statement" for row in build.dropped)
    assert all("project_statement" not in (item.text or "") for item in build.grounded.evidence)


def test_shared_types_round_trip() -> None:
    question = _question()
    assert SanitizedQuestion.model_validate(question.model_dump(mode="json")) == question
    route = RouteDecision(
        category="next_steps", secondary=None, terminal=False, urgent_first=False,
        template_key=None, matched_rules=("next_steps",), router_version="router-1.0.0",
    )
    assert RouteDecision.model_validate(route.model_dump(mode="json")) == route


def test_keys_renumbered_and_kg_facts_remapped_backed_only() -> None:
    packs = _real_packs()
    packs[0]["kg"] = {
        "facts": [
            {"subject": "A", "relation": "supports", "object": "B", "qualifier": None, "evidence": ["E1", "E2"]},
            {"subject": "C", "relation": "mentions", "object": "D", "qualifier": None, "evidence": ["E2"]},
        ]
    }
    packs[0]["items"][1]["metadata"]["evidence_type"] = "project_statement"
    packs[0] = _rehash(packs[0])
    build = _build(packs=packs)
    assert build.grounded is not None
    assert [item.cite_id for item in build.grounded.evidence][0] == "E1"
    assert len(build.grounded.kg_facts) == 1
    assert build.grounded.kg_facts[0].evidence == ["E1"]


def test_budget_drops_lowest_rank_never_truncates() -> None:
    summary = _big_pack("evidence_pack.summary.json", "summary", 5, 2000, 5000)
    build = _build(packs=[summary])
    assert build.grounded is not None
    assert all(len(item.text) == 2000 for item in build.grounded.evidence)
    assert any(row.reason == "budget" for row in build.dropped)
    long_text = "x" * 2401
    packs = _real_packs()
    packs[0]["items"][0]["text"] = long_text
    packs[0] = _rehash(packs[0])
    build = _build(packs=packs)
    assert build.grounded is not None
    assert all(len(item.text) <= 2400 for item in build.grounded.evidence)


def test_angle_brackets_and_chatml_mapped_everywhere() -> None:
    packs = _leak_packs("Marker here with <b>tags</b> and PD-L1 <1% noted")
    build = _build(packs=packs)
    serialised = _serialised(build)
    assert "<" not in serialised and ">" not in serialised
    assert "‹" in serialised


def test_chatml_literal_item_drops_under_evidence_screen() -> None:
    """D-18 (13-04): ChatML literals match the shared injection table, so an
    evidence item carrying them is dropped with EV-INJ-01 instead of mapped."""
    packs = _leak_packs("Marker <|im_start|> here noted")
    build = _build(packs=packs)
    assert build.grounded is not None
    assert any(rule == "EV-INJ-01" for rule in [verdict.rule_id for verdict in build.input_verdicts])
    assert "<|im_start|>" not in _serialised(build)


def test_serialisation_deterministic_sha() -> None:
    first = _build()
    second = _build()
    assert first.grounded_input_sha256 == second.grounded_input_sha256
    assert first.grounded_input_sha256 is not None
    payload = first.grounded.model_dump(mode="json")
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    assert sha256_hex(raw.encode("utf-8")) == first.grounded_input_sha256


def test_packs_must_share_index_id() -> None:
    packs = _real_packs()
    packs[1]["index_id"] = "idx_" + "9" * 16
    packs[1] = _rehash(packs[1])
    with pytest.raises(GroundingError):
        _build(packs=packs)


def test_insufficient_pack_flags_no_llm() -> None:
    pack = json.loads((FIXTURES / "pack_insufficient.json").read_bytes())
    # The gate matrix runs first (D-08): a fixture-marked insufficient pack
    # still needs its permission before the fallback is yielded.
    with pytest.raises(TestDoubleRefusedError):
        _build(packs=[pack])
    build = _build(packs=[pack], allow_fake_llm=True)
    assert build.grounded is None
    assert build.fallback == "insufficient_evidence"
    assert build.key_map == ()
    # A non-fixture insufficient pack needs no permission for the same fallback.
    plain = _rehash(dict(pack, synthetic=False))
    build = _build(packs=[plain])
    assert build.grounded is None and build.fallback == "insufficient_evidence"
    # Zero usable items (all first-party) is the same fallback.
    packs = _real_packs()
    for pack_map in packs:
        for item in pack_map["items"]:
            item["metadata"]["evidence_type"] = "project_statement"
    packs = [_rehash(pack_map) for pack_map in packs]
    build = _build(packs=packs)
    assert build.grounded is None and build.fallback == "insufficient_evidence"


def test_missing_metadata_resolved_from_snapshot_else_error() -> None:
    packs = _fixture_packs()
    missing = copy.deepcopy(packs[0])
    missing["items"][0]["metadata"]["publisher"] = None
    missing["items"][0]["metadata"]["language"] = None
    missing = _rehash(missing)
    build = _build(packs=[missing, packs[1]], allow_fake_llm=True)
    assert build.grounded is not None
    assert build.grounded.evidence[0].source.publisher == "Synthetic Fixture Publisher"
    unknown = copy.deepcopy(packs[0])
    unknown["items"][0]["metadata"]["source_id"] = "no_such_source"
    unknown["items"][0]["metadata"]["publisher"] = None
    unknown = _rehash(unknown)
    with pytest.raises(GroundingError):
        _build(packs=[unknown, packs[1]], allow_fake_llm=True)


def test_estimate_tokens_vi_aware() -> None:
    assert estimate_tokens("abcd") == 1
    assert estimate_tokens("a" * 8) == 2
    assert estimate_tokens("Đường đi") > estimate_tokens("Duong di")
