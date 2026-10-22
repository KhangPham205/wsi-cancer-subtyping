"""Phase 17 evaluator pins, the weights CLI and the vendored judge templates (17-15; D-28, D-30, F-12, F-13).

Nothing here touches the network: the install tests use ``httpx.MockTransport``.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path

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
    import hashlib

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
