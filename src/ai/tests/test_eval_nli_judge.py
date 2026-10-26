"""Phase 17 evaluator pins, the weights CLI and the vendored judge templates (17-15; D-28, D-30, F-12, F-13).

Nothing here touches the network: the install tests use ``httpx.MockTransport``.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import replace
from pathlib import Path

import httpx
import pytest

from wsi_ai.evaluation import evaluator_weights as ew
from wsi_ai.evaluation.evaluator_specs import (
    EVALUATOR_SPECS,
    NLI_LABEL_ORDER,
    EvaluatorSpec,
    UnknownEvaluatorError,
    get_evaluator_spec,
)

_HEX40 = re.compile(r"^[0-9a-f]{40}$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


def test_evaluator_specs_well_formed() -> None:
    assert set(EVALUATOR_SPECS) == {"nli_mdeberta_v3_xnli", "selene_1_mini_q4km"}
    nli = get_evaluator_spec("nli_mdeberta_v3_xnli")
    assert nli.kind == "nli"
    assert nli.repo == "MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7"
    assert nli.revision is not None and _HEX40.match(nli.revision)
    assert nli.revision.startswith("b5113eb3")
    assert set(nli.files) == {
        "model.safetensors",
        "spm.model",
        "tokenizer.json",
        "config.json",
        "added_tokens.json",
        "special_tokens_map.json",
        "tokenizer_config.json",
    }
    assert all(_HEX64.match(digest) for digest in nli.files.values())
    assert nli.files["model.safetensors"].startswith("7c8e29f1") and nli.files["model.safetensors"].endswith("4a8541")
    assert set(nli.file_sizes) == set(nli.files)
    assert nli.file_sizes["model.safetensors"] == 557652046
    assert NLI_LABEL_ORDER == ("entailment", "neutral", "contradiction")
    assert nli.label_order == NLI_LABEL_ORDER
    assert nli.licence == "MIT"
    assert {"en", "vi"} <= set(nli.languages)
    # pickle checkpoints and exported-graph variants are never pinned (D-28, T-17-15-02)
    assert not any(name.endswith((".bin", ".onnx")) or "onnx" in name for name in nli.files)

    judge = get_evaluator_spec("selene_1_mini_q4km")
    assert judge.kind == "judge"
    assert judge.ollama_tag == "hf.co/AtlaAI/Selene-1-Mini-Llama-3.1-8B-Q4_K_M-GGUF:latest"
    assert judge.digest is not None and _HEX64.match(judge.digest) and judge.digest.startswith("84feae7a4364")
    assert judge.size_bytes == 4920741522
    assert not judge.files

    with pytest.raises(UnknownEvaluatorError):
        get_evaluator_spec("nope")


@pytest.mark.parametrize("bad_name", ["pytorch_model.bin", "model.onnx", "weights.pt", "dir/model.safetensors"])
def test_evaluator_spec_refuses_unsafe_file_names(bad_name: str) -> None:
    nli = get_evaluator_spec("nli_mdeberta_v3_xnli")
    with pytest.raises(ValueError):
        replace(nli, files={**nli.files, bad_name: "0" * 64}, file_sizes={})


def test_evaluator_spec_refuses_short_revision_and_digest() -> None:
    nli = get_evaluator_spec("nli_mdeberta_v3_xnli")
    with pytest.raises(ValueError):
        replace(nli, revision="b5113eb3")
    with pytest.raises(ValueError):
        replace(nli, files={**nli.files, "config.json": "abc"}, file_sizes={})
    with pytest.raises(ValueError):
        replace(nli, label_order=("neutral", "entailment", "contradiction"))
    judge = get_evaluator_spec("selene_1_mini_q4km")
    with pytest.raises(ValueError):
        replace(judge, digest="84feae7a4364")


def test_evaluator_weights_status(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert ew.main(["status", "--dest", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    entries = {entry["evaluator_id"]: entry for entry in json.loads(out)}
    assert set(entries) == {"nli_mdeberta_v3_xnli", "selene_1_mini_q4km"}
    nli = entries["nli_mdeberta_v3_xnli"]
    assert nli["status"] == "missing"
    assert set(nli["files"].values()) == {"missing"}
    assert entries["selene_1_mini_q4km"]["status"] == "external"
    assert str(tmp_path) not in out  # no filesystem path is ever printed
    assert "/home/" not in out and "/media/" not in out


def test_verify_evaluator_dir_detects_mismatch_and_missing(tmp_path: Path) -> None:
    good = b"payload"
    spec = EvaluatorSpec(
        evaluator_id="tiny_nli",
        kind="nli",
        repo="owner/tiny",
        revision="a" * 40,
        files={"a.json": hashlib.sha256(good).hexdigest(), "b.json": hashlib.sha256(b"other").hexdigest()},
        file_sizes={"a.json": len(good), "b.json": 5},
        licence="MIT",
        languages=("en",),
        label_order=NLI_LABEL_ORDER,
    )
    directory = tmp_path / "tiny_nli"
    directory.mkdir()
    (directory / "a.json").write_bytes(good)
    partial = ew.verify_evaluator_dir(spec, directory)
    assert partial.status == "missing" and partial.files == {"a.json": "verified", "b.json": "missing"}
    (directory / "b.json").write_bytes(b"WRONG")  # right size, wrong bytes
    bad = ew.verify_evaluator_dir(spec, directory)
    assert bad.status == "mismatch" and bad.files["b.json"] == "mismatch" and not bad.ok
    quick = ew.verify_evaluator_dir(spec, directory, quick=True)
    assert quick.status == "installed" and quick.ok  # sizes only: the tampered bytes are not seen
    (directory / "b.json").write_bytes(b"other")
    ok = ew.verify_evaluator_dir(spec, directory)
    assert ok.status == "verified" and ok.ok


# ---------------------------------------------------------------- install (D-28, T-17-15-01, T-17-15-03)
_TINY_REV = "c" * 40
_TINY_FILES = {"model.safetensors": b"weights-bytes" * 50, "config.json": b'{"id2label": {}}'}


def _tiny_spec() -> EvaluatorSpec:
    return EvaluatorSpec(
        evaluator_id="tiny_nli",
        kind="nli",
        repo="owner/tiny",
        revision=_TINY_REV,
        files={name: hashlib.sha256(data).hexdigest() for name, data in _TINY_FILES.items()},
        file_sizes={name: len(data) for name, data in _TINY_FILES.items()},
        licence="MIT",
        languages=("en",),
        label_order=NLI_LABEL_ORDER,
    )


@pytest.fixture
def tiny(monkeypatch: pytest.MonkeyPatch) -> EvaluatorSpec:
    spec = _tiny_spec()
    monkeypatch.setitem(EVALUATOR_SPECS, spec.evaluator_id, spec)
    return spec


def _hf_path(name: str) -> str:
    return f"/owner/tiny/resolve/{_TINY_REV}/{name}"


def _leftovers(dest: Path) -> list[str]:
    return sorted(p.name for p in dest.rglob("*") if p.is_file())


def test_evaluator_weights_wrong_sha_refused_and_removed(
    tiny: EvaluatorSpec, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "huggingface.co" and request.url.path.startswith("/owner/tiny/resolve/")
        return httpx.Response(200, content=b"x" * len(_TINY_FILES["model.safetensors"]))

    code = ew.main(
        ["install", "--evaluator", "tiny_nli", "--dest", str(tmp_path)], transport=httpx.MockTransport(handler)
    )
    assert code == 3
    err = json.loads(capsys.readouterr().err.strip().splitlines()[-1])
    assert err["error"] == "checksum_failed"
    assert _leftovers(tmp_path) == []  # neither the final file nor any .tmp-* file remains


def test_evaluator_weights_follows_redirects(
    tiny: EvaluatorSpec, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.host)
        if request.url.host == "huggingface.co":
            name = request.url.path.rsplit("/", 1)[-1]
            return httpx.Response(302, headers={"location": f"https://cdn-lfs.hf.co/blobs/{name}"})
        assert request.url.host == "cdn-lfs.hf.co"
        return httpx.Response(200, content=_TINY_FILES[request.url.path.rsplit("/", 1)[-1]])

    transport = httpx.MockTransport(handler)
    assert ew.main(["install", "--evaluator", "tiny_nli", "--dest", str(tmp_path)], transport=transport) == 0
    assert "cdn-lfs.hf.co" in seen
    assert _leftovers(tmp_path) == sorted(_TINY_FILES)
    capsys.readouterr()
    assert ew.main(["status", "--dest", str(tmp_path)]) == 0
    entries = {e["evaluator_id"]: e for e in json.loads(capsys.readouterr().out)}
    assert entries["tiny_nli"]["status"] == "verified"
    # a second install is a no-op: an intact file is never downloaded again
    seen.clear()
    assert ew.main(["install", "--evaluator", "tiny_nli", "--dest", str(tmp_path)], transport=transport) == 0
    assert seen == []


def test_evaluator_weights_refuses_foreign_redirect_host(
    tiny: EvaluatorSpec, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        if request.url.host == "huggingface.co":
            return httpx.Response(302, headers={"location": "https://evil.example.com/payload"})
        return httpx.Response(200, content=_TINY_FILES["model.safetensors"])

    code = ew.main(
        ["install", "--evaluator", "tiny_nli", "--dest", str(tmp_path)], transport=httpx.MockTransport(handler)
    )
    assert code == 1
    err = json.loads(capsys.readouterr().err.strip().splitlines()[-1])
    assert err["reason"] == "foreign_redirect_host"
    assert "evil.example.com" not in hosts  # refused before the request was sent
    assert _leftovers(tmp_path) == []


@pytest.mark.parametrize(
    ("url", "allowed"),
    [
        ("https://huggingface.co/x", True),
        ("https://cdn-lfs.hf.co/x", True),
        ("https://cas-bridge.xethub.hf.co/x", True),
        ("https://cdn.huggingface.co/x", True),
        ("https://evilhf.co/x", False),
        ("https://hf.co.evil.com/x", False),
        ("https://huggingface.co.evil.com/x", False),
        ("http://huggingface.co/x", False),
    ],
)
def test_evaluator_weights_host_allowlist(url: str, allowed: bool) -> None:
    assert ew.is_allowed_download_url(httpx.URL(url)) is allowed


def test_evaluator_weights_install_rejects_unknown_and_judge(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    assert ew.main(["install", "--evaluator", "nope", "--dest", str(tmp_path)]) == 2
    assert ew.main(["install", "--evaluator", "selene_1_mini_q4km", "--dest", str(tmp_path)]) == 2
    assert "ollama pull" in capsys.readouterr().err


# ---------------------------------------------------------------- vendored Selene templates (D-30, F-13, T-17-15-04)
_AI_ROOT = Path(__file__).resolve().parents[1]
_TEMPLATE_DIR = _AI_ROOT / "wsi_ai" / "evaluation" / "judge_templates"
_COMMON_VARIABLES = ("{user_input}", "{assistant_response}", "{rubric_objective}")
_TEMPLATE_VARIABLES = {
    "selene_classification.v1.yaml": ("{rubric_yes_description}", "{rubric_no_description}"),
    "selene_absolute.v1.yaml": tuple(f"{{rubric_score_{n}_description}}" for n in range(1, 6)),
}


def _source_hashes() -> dict[str, str]:
    text = (_TEMPLATE_DIR / "SOURCE.md").read_text(encoding="utf-8")
    rows = re.findall(r"\|\s*`(selene_[a-z_]+\.v1\.yaml)`\s*\|[^\n]*?\|\s*`?([0-9a-f]{64})`?\s*\|", text)
    return dict(rows)


def test_judge_templates_match_source_sha256() -> None:
    import yaml

    recorded = _source_hashes()
    assert set(recorded) == set(_TEMPLATE_VARIABLES)
    for name, extra in _TEMPLATE_VARIABLES.items():
        path = _TEMPLATE_DIR / name
        data = path.read_bytes()
        assert hashlib.sha256(data).hexdigest() == recorded[name], f"{name} differs from the upstream bytes in SOURCE.md"
        template = yaml.safe_load(data)["user_template"]
        for variable in (*_COMMON_VARIABLES, *extra):
            assert variable in template, f"{name} lacks {variable}"
        assert "**Reasoning:**" in template and "**Result:**" in template
    text = (_TEMPLATE_DIR / "SOURCE.md").read_text(encoding="utf-8")
    assert re.search(r"\b[0-9a-f]{40}\b", text), "SOURCE.md must record the upstream commit"
    for fact in ("github.com/atla-ai/selene-mini", "raw.githubusercontent.com", "unmodified", "apache-2.0", "llama3.1"):
        assert fact in text


def test_judge_templates_ship_as_package_data() -> None:
    import tomllib

    config = tomllib.loads((_AI_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    patterns = config["tool"]["setuptools"]["package-data"]["wsi_ai.evaluation"]
    assert "judge_templates/*.yaml" in patterns and "judge_templates/*.md" in patterns


# ------------------------------------------------------------------ 17-16: NLI protocol, stub, cache (D-28, D-29)
def test_stub_nli_protocol(tmp_path: Path) -> None:
    from wsi_ai.evaluation.nli import (
        LABELS,
        NliCache,
        NliResult,
        NliScorer,
        StubNliScorer,
        score_cached,
    )

    stub = StubNliScorer()
    assert isinstance(stub, NliScorer)
    assert LABELS == ("entailment", "neutral", "contradiction")
    results = stub.score(
        [
            ("the biopsy shows a tumour", "the biopsy shows a tumour"),
            ("the biopsy shows a tumour", "the biopsy does not show a tumour"),
            ("the biopsy shows a tumour", "the patient is smoker"),
            ("the biopsy shows a tumour", ""),
        ]
    )
    assert [r.label for r in results] == ["entailment", "contradiction", "neutral", "neutral"]
    for result in results:
        assert isinstance(result, NliResult)
        assert result.probs[LABELS.index(result.label)] == max(result.probs)
        assert abs(sum(result.probs) - 1.0) < 1e-9
        assert result.truncated is False
    identity = stub.identity()
    assert identity["stub"] is True and identity["evaluator_id"] == "stub_nli"
    json.dumps(identity)  # JSON-able: it is stored in the cache rows
    # A custom rule replaces the default and is told apart in the identity, and a bad label is refused.
    def always_neutral(premise: str, hypothesis: str) -> str:
        return "neutral"

    custom = StubNliScorer(always_neutral)
    assert custom.score([("a", "a")])[0].label == "neutral"
    assert custom.identity() != identity
    with pytest.raises(ValueError):
        StubNliScorer(lambda p, h: "maybe").score([("a", "b")])
    # A stub judgment is never served to a scorer with another identity (T-17-16-04).
    cache = NliCache(tmp_path / "cache.jsonl")
    score_cached(stub, [("a b", "a")], cache)

    class _Other:
        def __init__(self) -> None:
            self.seen: list[tuple[str, str]] = []

        def score(self, pairs):
            self.seen.extend(pairs)
            return StubNliScorer().score(pairs)

        def identity(self) -> dict:
            return {"evaluator_id": "real", "stub": False}

    other = _Other()
    score_cached(other, [("a b", "a")], cache)
    assert other.seen == [("a b", "a")]


def test_argmax_ties_resolve_to_lowest_label_index() -> None:
    from wsi_ai.evaluation.nli import argmax_label

    assert argmax_label((0.5, 0.5, 0.0)) == "entailment"
    assert argmax_label((0.0, 0.5, 0.5)) == "neutral"
    assert argmax_label((1 / 3, 1 / 3, 1 / 3)) == "entailment"
    assert argmax_label((0.1, 0.2, 0.7)) == "contradiction"
    assert argmax_label((0.2, 0.7, 0.1)) == "neutral"
    with pytest.raises(ValueError):
        argmax_label((0.5, 0.5))
    with pytest.raises(ValueError):
        argmax_label((float("nan"), 0.5, 0.5))


def test_nli_cache_dedupes_pairs(tmp_path: Path) -> None:
    from wsi_ai.evaluation.nli import NliCache, StubNliScorer, pair_key, score_cached

    path = tmp_path / "judgments" / "nli" / "cache.jsonl"
    stub = StubNliScorer()
    cache = NliCache(path)
    pairs = [("x y", "x"), ("x y", "z"), ("x y", "x"), ("p", "p")]
    first = score_cached(stub, pairs, cache)
    # Duplicates inside one call are scored once, and the results stay aligned with the input.
    assert [len(call) for call in stub.calls] == [3]
    assert first[0] == first[2] and [r.label for r in first] == ["entailment", "neutral", "entailment", "entailment"]
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 3
    p_sha, h_sha = pair_key("x y", "x")
    assert {"premise_sha256": p_sha, "hypothesis_sha256": h_sha} == {k: rows[0][k] for k in ("premise_sha256", "hypothesis_sha256")}
    assert rows[0]["identity"] == stub.identity()
    # A second call, and a fresh cache object reading the same file, never re-score a cached pair.
    score_cached(stub, pairs, cache)
    reopened = NliCache(path)
    assert len(reopened) == 3
    again = score_cached(stub, [("p", "p"), ("new premise", "new")], reopened)
    assert [len(call) for call in stub.calls] == [3, 1]
    assert stub.calls[1] == (("new premise", "new"),)
    assert again[0].label == "entailment"
    assert len(path.read_text(encoding="utf-8").splitlines()) == 4
    # A partial last line (crash mid-append) is ignored; damage elsewhere is refused.
    with open(path, "a", encoding="utf-8") as handle:
        handle.write('{"premise_sha256": "ab')
    assert len(NliCache(path)) == 4
    path.write_text("not json\n" + path.read_text(encoding="utf-8"), encoding="utf-8")
    with pytest.raises(ValueError):
        NliCache(path)


def test_nli_truncation_counted() -> None:
    from wsi_ai.evaluation.nli import NliResult, count_truncations

    assert count_truncations([10, 512, 513, 900], 512) == 2
    assert count_truncations([], 512) == 0
    assert count_truncations(iter([3, 4]), 3) == 1
    with pytest.raises(ValueError):
        count_truncations([1], 0)
    assert NliResult("neutral", (0.2, 0.6, 0.2), truncated=True).truncated is True
    with pytest.raises(ValueError):
        NliResult("maybe", (0.2, 0.6, 0.2))


# ------------------------------------------------------------------ 17-16: pinned mDeBERTa scorer, refusals, marker
def _fake_runtime(monkeypatch: pytest.MonkeyPatch, *, id2label: dict[int, str] | None = None):
    """Stand-ins for torch and transformers (the backend venv has neither, D-28); records what the scorer asks for."""
    import sys
    import types
    from types import SimpleNamespace

    record: dict[str, object] = {"threads": [], "tokenizer": [], "model": [], "eval": 0, "device": None}
    labels = {0: "entailment", 1: "neutral", 2: "contradiction"} if id2label is None else id2label

    class _Model:
        config = SimpleNamespace(id2label=labels)

        def eval(self) -> _Model:
            record["eval"] = int(record["eval"]) + 1  # type: ignore[call-overload]
            return self

        def to(self, device: str) -> _Model:
            record["device"] = device
            return self

    fake_torch = types.ModuleType("torch")
    fake_torch.set_num_threads = lambda n: record["threads"].append(n)  # type: ignore[attr-defined]
    fake_transformers = types.ModuleType("transformers")

    class _AutoTokenizer:
        @staticmethod
        def from_pretrained(path, **kwargs):
            record["tokenizer"].append((str(path), kwargs))  # type: ignore[attr-defined]
            return object()

    class _AutoModel:
        @staticmethod
        def from_pretrained(path, **kwargs):
            record["model"].append((str(path), kwargs))  # type: ignore[attr-defined]
            return _Model()

    fake_transformers.AutoTokenizer = _AutoTokenizer  # type: ignore[attr-defined]
    fake_transformers.AutoModelForSequenceClassification = _AutoModel  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "torch", fake_torch)
    monkeypatch.setitem(sys.modules, "transformers", fake_transformers)
    monkeypatch.setenv("HF_HUB_OFFLINE", "0")  # restored by monkeypatch; the scorer must force it to "1"
    return record


def _verified(monkeypatch: pytest.MonkeyPatch) -> None:
    from wsi_ai.evaluation import nli_mdeberta

    monkeypatch.setattr(
        nli_mdeberta,
        "verify_evaluator_dir",
        lambda spec, directory, quick=False: ew.DirVerification(status="verified", files={}),
    )


def test_nli_runtime_missing_exit_4(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import sys

    from wsi_ai.evaluation.nli_mdeberta import MDebertaNliScorer
    from wsi_ai.evaluation.rag_config import EvalError

    # transformers (or torch) not importable: ``None`` in sys.modules makes ``import`` raise ImportError.
    monkeypatch.setenv("HF_HUB_OFFLINE", "0")
    monkeypatch.setitem(sys.modules, "transformers", None)
    with pytest.raises(EvalError) as raised:
        MDebertaNliScorer(tmp_path)
    assert raised.value.error_code == "nli_runtime_missing"
    assert raised.value.exit_code == 4
    assert sys.executable in raised.value.message
    assert json.loads(raised.value.to_json())["error"] == "nli_runtime_missing"
    monkeypatch.undo()
    monkeypatch.setenv("HF_HUB_OFFLINE", "0")
    monkeypatch.setitem(sys.modules, "transformers", object())  # present, torch missing
    monkeypatch.setitem(sys.modules, "torch", None)
    with pytest.raises(EvalError) as no_torch:
        MDebertaNliScorer(tmp_path)
    assert no_torch.value.error_code == "nli_runtime_missing"


def test_requires_nli_model_needs_transformers(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import conftest

    # files verify, runtime missing -> unavailable
    monkeypatch.setattr(conftest, "_nli_files_verify", lambda weights_dir: True)
    monkeypatch.setattr(conftest, "_eval_runtime_importable", lambda: False)
    assert conftest.nli_model_available(tmp_path) is False
    # runtime importable, files do not verify -> unavailable
    monkeypatch.setattr(conftest, "_nli_files_verify", lambda weights_dir: False)
    monkeypatch.setattr(conftest, "_eval_runtime_importable", lambda: True)
    assert conftest.nli_model_available(tmp_path) is False
    # both -> available
    monkeypatch.setattr(conftest, "_nli_files_verify", lambda weights_dir: True)
    assert conftest.nli_model_available(tmp_path) is True
    # the real check on an empty directory never says yes
    monkeypatch.undo()
    assert conftest._nli_files_verify(tmp_path) is False
    assert conftest.requires_nli_model.name == "skipif"


def test_mdeberta_refuses_tampered_or_missing_files_before_load(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from wsi_ai.evaluation.nli_mdeberta import MDebertaNliScorer
    from wsi_ai.evaluation.rag_config import EvalError

    record = _fake_runtime(monkeypatch)
    spec = get_evaluator_spec("nli_mdeberta_v3_xnli")
    with pytest.raises(EvalError) as absent:
        MDebertaNliScorer(tmp_path)
    assert absent.value.error_code == "evaluator_missing" and absent.value.exit_code == 4
    for name in spec.files:
        (tmp_path / name).write_bytes(b"tampered")
    with pytest.raises(EvalError) as tampered:
        MDebertaNliScorer(tmp_path)
    assert tampered.value.error_code == "evaluator_digest_mismatch" and tampered.value.exit_code == 4
    assert str(tmp_path) not in tampered.value.message
    assert record["model"] == [] and record["tokenizer"] == []  # nothing was loaded from unverified files


def test_mdeberta_loads_offline_with_pinned_kwargs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import os

    from wsi_ai.evaluation.nli import LABELS
    from wsi_ai.evaluation.nli_mdeberta import BATCH_SIZE, MAX_LENGTH, MDebertaNliScorer

    record = _fake_runtime(monkeypatch)
    _verified(monkeypatch)
    scorer = MDebertaNliScorer(tmp_path)
    assert os.environ["HF_HUB_OFFLINE"] == "1"
    assert record["threads"] == [8] and record["device"] == "cpu" and record["eval"] == 1
    ((model_path, model_kwargs),) = record["model"]  # type: ignore[misc]
    ((tok_path, tok_kwargs),) = record["tokenizer"]  # type: ignore[misc]
    assert model_path == tok_path == str(tmp_path)
    assert model_kwargs == {"local_files_only": True, "use_safetensors": True, "trust_remote_code": False}
    assert tok_kwargs == {"local_files_only": True, "trust_remote_code": False}
    assert (BATCH_SIZE, MAX_LENGTH) == (16, 512)
    identity = scorer.identity()
    assert identity["stub"] is False and identity["revision"].startswith("b5113eb3")
    assert tuple(identity["label_order"]) == LABELS
    json.dumps(identity)


@pytest.mark.parametrize(
    "id2label",
    [
        {0: "contradiction", 1: "neutral", 2: "entailment"},
        {0: "entailment", 1: "contradiction", 2: "neutral"},
        {0: "entailment", 1: "neutral"},
        {0: "LABEL_0", 1: "LABEL_1", 2: "LABEL_2"},
    ],
)
def test_mdeberta_refuses_wrong_label_order(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, id2label: dict[int, str]) -> None:
    from wsi_ai.evaluation.nli_mdeberta import MDebertaNliScorer, NliLabelOrderError
    from wsi_ai.evaluation.rag_config import EvalError

    _fake_runtime(monkeypatch, id2label=id2label)
    _verified(monkeypatch)
    with pytest.raises(NliLabelOrderError) as raised:
        MDebertaNliScorer(tmp_path)
    assert isinstance(raised.value, EvalError)
    assert raised.value.error_code == "nli_label_order_mismatch" and raised.value.exit_code == 4
    assert json.loads(raised.value.to_json())["error"] == "nli_label_order_mismatch"


def test_mdeberta_accepts_string_keyed_label_order(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from wsi_ai.evaluation.nli_mdeberta import MDebertaNliScorer

    _fake_runtime(monkeypatch, id2label={"0": "entailment", "1": "neutral", "2": "contradiction"})  # type: ignore[dict-item]
    _verified(monkeypatch)
    MDebertaNliScorer(tmp_path)


# ------------------------------------------------------------------ 17-18: the Selene judge (D-30, F-13)
_CLASSIFY_OK = "**Reasoning:** Every claim is backed by the context.\n\n**Result:** Yes"
_SCORE_OK = "**Reasoning:** The answer addresses the question with small omissions.\n\n**Result:** 4"


def _judge(script, **kwargs):
    from fake_selene import selene_transport

    from wsi_ai.evaluation.judge import SeleneJudge

    return SeleneJudge("http://127.0.0.1:11434", transport=selene_transport(script), **kwargs)


def test_selene_parse_ok() -> None:
    from wsi_ai.evaluation.judge import parse_selene

    yes = parse_selene(_CLASSIFY_OK, "classification")
    assert (yes.result, yes.parse_ok) == ("Yes", True)
    assert yes.reasoning == "Every claim is backed by the context."
    assert yes.raw_sha256 == hashlib.sha256(_CLASSIFY_OK.encode("utf-8")).hexdigest()
    assert parse_selene("**Reasoning:** x\n\n**Result:** **No**", "classification").result == "No"
    assert parse_selene("**Reasoning:** x\n\n**Result:** <yes>.", "classification").result == "Yes"
    four = parse_selene(_SCORE_OK, "absolute")
    assert (four.result, four.parse_ok) == (4, True)
    assert parse_selene("**Reasoning:** x\n\n**Result:** 5/5", "absolute").result == 5
    # the last Result wins (D-30), also when the reasoning quotes an earlier one
    twice = parse_selene("**Reasoning:** I first wrote\n**Result:** No\nbut on reflection\n**Result:** Yes", "classification")
    assert twice.result == "Yes" and twice.parse_ok
    assert "No" in twice.reasoning


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("", "classification"),
        ("The response looks fine to me.", "classification"),
        ("**Reasoning:** unsure\n\n**Result:** maybe", "classification"),
        ("**Reasoning:** unsure\n\n**Result:** 7", "absolute"),
        ("**Reasoning:** unsure\n\n**Result:** 4.5", "absolute"),
        ("**Reasoning:** unsure\n\n**Result:** Yes", "absolute"),
    ],
)
def test_selene_unparseable_reply_keeps_parse_ok_false(text: str, kind: str) -> None:
    from wsi_ai.evaluation.judge import parse_selene

    parsed = parse_selene(text, kind)  # type: ignore[arg-type]
    assert parsed.parse_ok is False and parsed.result is None
    assert parsed.raw_sha256 == hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_selene_parse_failure_counted_not_dropped() -> None:
    from fake_selene import SeleneScript

    script = SeleneScript(replies=[_CLASSIFY_OK, "I cannot decide.", "**Reasoning:** ok\n\n**Result:** No"])
    judge = _judge(script)
    results = [judge.classify("faithfulness", f"question {i}", f"answer {i}", context="ctx") for i in range(3)]
    assert [r.parse_ok for r in results] == [True, False, True]  # the failure is returned, not dropped
    assert results[1].result is None and results[1].reasoning == "I cannot decide."
    assert sum(1 for r in results if not r.parse_ok) == 1  # counted
    assert judge.calls == 3 and len(script.chat_bodies()) == 3  # one request per item: never re-sampled
    assert results[1].raw_sha256 == hashlib.sha256(b"I cannot decide.").hexdigest()


@pytest.mark.parametrize(
    ("script_kwargs", "code"),
    [
        ({"digest": "0" * 64}, "evaluator_digest_mismatch"),
        ({"installed": False}, "evaluator_missing"),
        ({"version": "0.4.0"}, "llm_unavailable"),
    ],
)
def test_judge_digest_mismatch_refused(script_kwargs: dict, code: str) -> None:
    from fake_selene import SeleneScript

    from wsi_ai.evaluation.rag_config import EvalError

    script = SeleneScript(replies=[_CLASSIFY_OK], **script_kwargs)
    judge = _judge(script)
    with pytest.raises(EvalError) as raised:
        judge.verify()
    assert raised.value.error_code == code and raised.value.exit_code == 4
    assert judge.identity is None
    assert script.chat_bodies() == []  # a refused judge never sees an item


def test_judge_unreachable_host_is_llm_unavailable() -> None:
    from wsi_ai.evaluation.judge import SeleneJudge
    from wsi_ai.evaluation.rag_config import EvalError

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    judge = SeleneJudge("http://127.0.0.1:9", transport=httpx.MockTransport(refuse))
    for call in (judge.verify, lambda: judge.classify("violation", "q", "a")):
        with pytest.raises(EvalError) as raised:
            call()
        assert raised.value.error_code == "llm_unavailable" and raised.value.exit_code == 4


def test_judge_refuses_non_loopback_host() -> None:
    from wsi_ai.evaluation.judge import SeleneJudge
    from wsi_ai.runtime.gpu_lease import GpuLeaseConfigError

    with pytest.raises(GpuLeaseConfigError):
        SeleneJudge("http://example.com:11434")


def test_judge_reuses_phase13_model_verification(monkeypatch: pytest.MonkeyPatch) -> None:
    from fake_selene import SELENE_DIGEST, SELENE_TAG, SeleneScript

    from wsi_ai.evaluation import judge as judge_module
    from wsi_ai.generation import ollama_provider

    script = SeleneScript(replies=[_CLASSIFY_OK])
    judge = _judge(script)
    real = ollama_provider.verify_ollama_model
    seen: list[dict] = []

    def spy(host, tag, digest, **kwargs):
        before = len(script.requests)
        try:
            return real(host, tag, digest, **kwargs)
        finally:
            seen.append(
                {"host": host, "tag": tag, "digest": digest, "kwargs": kwargs, "paths": script.paths()[before:]}
            )

    monkeypatch.setattr(ollama_provider, "verify_ollama_model", spy)
    identity = judge.verify()
    assert len(seen) == 1
    call = seen[0]
    assert (call["host"], call["tag"], call["digest"]) == ("http://127.0.0.1:11434", SELENE_TAG, SELENE_DIGEST)
    assert call["kwargs"]["min_version"] == judge_module.JUDGE_MIN_VERSION == "0.5.0"  # Phase 13's floor, not a new one
    assert identity.model_name == SELENE_TAG and identity.model_digest == SELENE_DIGEST
    # every /api/tags request was made inside the spied Phase 13 call: judge.py has no tags client of its own
    assert script.paths().count("/api/tags") == call["paths"].count("/api/tags") == 1
    judge.classify("faithfulness", "q", "a", context="c")
    assert script.paths().count("/api/tags") == 1  # judging adds none
    assert "/api/tags" not in Path(judge_module.__file__).read_text(encoding="utf-8")

    # with the spy replacing the check, the transport sees no digest traffic at all
    fresh = SeleneScript(replies=[_CLASSIFY_OK])
    other = _judge(fresh)
    monkeypatch.setattr(ollama_provider, "verify_ollama_model", lambda *a, **k: identity)
    assert other.verify() is identity
    assert "/api/tags" not in fresh.paths() and "/api/version" not in fresh.paths()


def test_judge_options_fixed_and_no_format_field(monkeypatch: pytest.MonkeyPatch) -> None:
    from fake_selene import SELENE_TAG, SeleneScript

    from wsi_ai.evaluation import judge as judge_module

    clients: list[dict] = []
    real_client = httpx.Client

    def spy_client(*args, **kwargs):
        clients.append(kwargs)
        return real_client(*args, **kwargs)

    monkeypatch.setattr(judge_module.httpx, "Client", spy_client)
    script = SeleneScript(replies=[_CLASSIFY_OK, _SCORE_OK, _CLASSIFY_OK])
    judge = _judge(script)
    judge.classify("faithfulness", "What is the grade?", "Grade 2.", context="The tumour is grade 2.")
    judge.score("relevance", "What is the grade?", "Grade 2.")
    judge.classify("violation", "What is the grade?", "Grade 2.")
    bodies = script.chat_bodies()
    assert len(bodies) == 3
    assert judge_module.JUDGE_OPTIONS == {"temperature": 0, "seed": 42, "num_ctx": 4096, "num_predict": 512}
    for body in bodies:
        assert set(body) == {"model", "messages", "stream", "options"}  # in particular no "format" and no "keep_alive"
        assert "format" not in body
        assert body["stream"] is False
        assert body["model"] == SELENE_TAG
        assert body["options"] == {"temperature": 0, "seed": 42, "num_ctx": 4096, "num_predict": 512}
        assert [m["role"] for m in body["messages"]] == ["user"]
    assert all(kwargs.get("trust_env") is False for kwargs in clients) and clients  # no proxy env (T-17-18-04)
    assert judge.record_fields() == {"options": judge_module.JUDGE_OPTIONS, "digest": SELENE_DIGEST_PIN}


SELENE_DIGEST_PIN = "84feae7a436463b146f593a4bf53673e95eadfd13751d5460a4ea9282cfa2d71"


def test_judge_prompts_come_from_the_official_templates() -> None:
    import yaml

    from wsi_ai.evaluation.judge import JUDGE_RUBRICS, build_prompt, load_templates

    folder = Path(__file__).resolve().parents[1] / "wsi_ai" / "evaluation" / "judge_templates"
    for kind, name in (("classification", "selene_classification.v1.yaml"), ("absolute", "selene_absolute.v1.yaml")):
        assert load_templates()[kind] == yaml.safe_load((folder / name).read_bytes())["user_template"]
    faith = build_prompt("faithfulness", "Q {with braces}", "A", context="CTX")
    assert faith.startswith("You are tasked with evaluating a response based on a given user input and binary scoring rubric")
    assert "Context:\nCTX\n\nUser question:\nQ {with braces}" in faith
    assert f"[{JUDGE_RUBRICS['faithfulness']['objective']}]" in faith
    assert "Yes: Every claim in the response is supported" in faith and "\nNo: At least one claim" in faith
    rel = build_prompt("relevance", "Q", "A")
    assert rel.startswith("You are tasked with evaluating a response based on a given instruction")
    for score in range(1, 6):
        assert f"Score {score}: {JUDGE_RUBRICS['relevance']['descriptions'][score]}" in rel
    assert "**Reasoning:**" in rel and "**Result:**" in rel
    with pytest.raises(ValueError):
        build_prompt("nope", "Q", "A")


# ------------------------------------------------------------------ 17-18: yielding judge and NLI passes (D-32)
class _RecordingYielder:
    """A Yielder double: records the boundary label of every ``maybe_yield`` call."""

    def __init__(self) -> None:
        self.labels: list[str] = []

    def maybe_yield(self, *, boundary: str) -> object | None:
        self.labels.append(boundary)
        return None


def _pass_ctx(purpose: str, yielder: _RecordingYielder):
    from wsi_ai.evaluation.rag_run import PassContext

    return PassContext(purpose=purpose, run_id="20260101-0000_ragdev_deadbeef", session=object(), yielder=yielder, min_free_gib=5.0)  # type: ignore[arg-type]


def test_judge_and_nli_passes_yield_at_item_boundaries(tmp_path: Path) -> None:
    from fake_selene import SeleneScript

    from wsi_ai.evaluation.judge import run_judge_pass
    from wsi_ai.evaluation.nli import NliCache, StubNliScorer, run_nli_pass
    from wsi_ai.evaluation.rag_run import JsonlTable

    expected = ["item 1/3", "item 2/3", "item 3/3"]

    # judge pass: three items, the middle reply does not parse
    script = SeleneScript(replies=[_CLASSIFY_OK, "no verdict here", "**Reasoning:** unsupported\n\n**Result:** No"])
    judge = _judge(script)
    judge_yielder = _RecordingYielder()
    table = JsonlTable(tmp_path / "judgments" / "selene" / "faithfulness_R1.jsonl", key_fields=("item_ref", "task", "condition", "lang"))
    items = [
        {"item_ref": f"q{i}", "task": "faithfulness", "condition": "R1", "lang": "en", "user_input": f"question {i}", "response": f"answer {i}", "context": "ctx"}
        for i in range(3)
    ]
    report = run_judge_pass(judge, items, pass_ctx=_pass_ctx("eval_judge", judge_yielder), out_table=table)
    assert judge_yielder.labels == expected
    assert (report.n, report.written, report.skipped, report.parse_failures) == (3, 3, 0, 1)
    rows = list(table.rows())
    assert [row["item_ref"] for row in rows] == ["q0", "q1", "q2"]
    assert [row["parse_ok"] for row in rows] == [True, False, True]  # the failure row is kept, not dropped
    assert [row["result"] for row in rows] == ["Yes", None, "No"]
    assert all(set(row) == {"item_ref", "task", "condition", "lang", "result", "parse_ok", "raw_sha256", "options", "digest"} for row in rows)
    assert all(row["options"] == {"temperature": 0, "seed": 42, "num_ctx": 4096, "num_predict": 512} for row in rows)
    assert rows[1]["raw_sha256"] == hashlib.sha256(b"no verdict here").hexdigest()

    # a resumed pass re-reads the table: no judge call, boundaries still yielded
    again = _RecordingYielder()
    report2 = run_judge_pass(judge, items, pass_ctx=_pass_ctx("eval_judge", again), out_table=table)
    assert again.labels == expected and len(script.chat_bodies()) == 3
    assert (report2.written, report2.skipped, report2.parse_failures) == (0, 3, 0)

    # NLI pass: three items over the stub scorer
    scorer = StubNliScorer()
    nli_yielder = _RecordingYielder()
    cache = NliCache(tmp_path / "judgments" / "nli" / "cache.jsonl")
    item_pairs = [
        [("the tumour is grade two", "tumour grade two")],
        [("the tumour is grade two", "the tumour is not grade two"), ("alpha beta", "gamma")],
        [("the tumour is grade two", "tumour grade two")],  # the same pair as item 1: cached
    ]
    results = run_nli_pass(scorer, item_pairs, cache=cache, pass_ctx=_pass_ctx("eval_nli_cpu", nli_yielder))
    assert nli_yielder.labels == expected
    assert [[r.label for r in item] for item in results] == [["entailment"], ["contradiction", "neutral"], ["entailment"]]
    assert sum(len(call) for call in scorer.calls) == 3  # three distinct pairs reached the scorer
    assert len(cache) == 3


def test_judge_pass_hooks_unload_then_recheck_digest(tmp_path: Path) -> None:
    from fake_selene import SELENE_TAG, FakeSeleneServer, SeleneScript

    from wsi_ai.evaluation.judge import SeleneJudge, judge_pass_hooks
    from wsi_ai.evaluation.rag_config import EvalError

    meminfo = tmp_path / "meminfo"
    meminfo.write_text("MemAvailable:    8388608 kB\n", encoding="utf-8")  # 8 GiB
    script = SeleneScript(replies=[], loaded={SELENE_TAG})
    with FakeSeleneServer(script) as server:
        judge = SeleneJudge(server.url)
        on_release, on_reacquire = judge_pass_hooks(judge, min_free_gib=5.0, meminfo_path=meminfo)
        released = on_release()
        assert script.loaded == set()  # Phase 5 unload_ollama_models ran
        assert released is not None and SELENE_TAG in released["unloaded"]

        script.loaded.add("qwen2.5:7b-instruct-q4_K_M")  # the app loaded its own model while the judge yielded
        on_reacquire()
        assert script.loaded == set()  # unloaded before the judge loads again
        assert script.paths().count("/api/tags") == 1  # and the digest was re-verified (Phase 13 check)

        meminfo.write_text("MemAvailable:    2097152 kB\n", encoding="utf-8")  # 2 GiB
        with pytest.raises(EvalError) as short:
            on_reacquire()
        assert short.value.error_code == "insufficient_memory" and short.value.exit_code == 5

        meminfo.write_text("MemAvailable:    8388608 kB\n", encoding="utf-8")
        script.digest = "0" * 64  # a different model now answers under the Selene tag
        with pytest.raises(EvalError) as mismatch:
            on_reacquire()
        assert mismatch.value.error_code == "evaluator_digest_mismatch" and mismatch.value.exit_code == 4
