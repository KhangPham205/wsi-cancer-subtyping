"""Pinned evaluators for the Phase 17 generation evaluation (D-28, D-30; metadata only, no torch).

Two evaluators are registered:

``nli_mdeberta_v3_xnli``
    ``MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7`` (MIT) at a full 40-hex Hugging Face commit.
    Every file the scorer loads is pinned by its sha256. ``model.safetensors``, ``spm.model`` and ``tokenizer.json`` are
    LFS files, so their sha256 are the LFS oids of the HF tree API; the four small non-LFS files only have git blob ids
    in that API (F-12), so their sha256 were computed once from a download at pin time (the git blob ids were
    recomputed from the same bytes and matched the API). Only safetensors and tokenizer/config files are pinned: pickle
    checkpoints and exported-graph variants are never listed and never downloaded (an allow-list of suffixes).

``selene_1_mini_q4km``
    The Selene-1-Mini judge served by the local Ollama (D-30), pinned by its full image digest and byte size as
    reported by ``GET /api/tags``. Its weights are installed with ``ollama pull``, not by ``evaluator_weights``.

The module is imported by the weights CLI and by the scorer/judge, so it stays free of torch, transformers and httpx.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Final

__all__ = [
    "EVALUATOR_SPECS",
    "ALLOWED_FILE_SUFFIXES",
    "NLI_LABEL_ORDER",
    "EvaluatorSpec",
    "UnknownEvaluatorError",
    "get_evaluator_spec",
]

NLI_LABEL_ORDER: Final[tuple[str, str, str]] = ("entailment", "neutral", "contradiction")
"""``id2label`` of the pinned config.json: 0 entailment, 1 neutral, 2 contradiction (D-28)."""

ALLOWED_FILE_SUFFIXES: Final[tuple[str, ...]] = (".safetensors", ".json", ".model")
"""Only these file kinds can be pinned: weights as safetensors, tokenizer and config text (T-17-15-02: no pickle)."""

_HEX40 = re.compile(r"^[0-9a-f]{40}$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_KINDS = ("nli", "judge")


class UnknownEvaluatorError(KeyError):
    """The requested evaluator_id is not registered."""


@dataclass(frozen=True)
class EvaluatorSpec:
    """One pinned evaluator (D-28 fields)."""

    evaluator_id: str
    kind: str
    licence: str
    languages: tuple[str, ...]
    # kind == "nli": a Hugging Face model repo at one commit
    repo: str | None = None
    revision: str | None = None
    files: dict[str, str] = field(default_factory=dict)
    """File name -> sha256 (64 lowercase hex)."""
    file_sizes: dict[str, int] = field(default_factory=dict)
    """File name -> byte size (quick status check; the sha256 is the pin)."""
    label_order: tuple[str, ...] | None = None
    # kind == "judge": an Ollama model
    ollama_tag: str | None = None
    digest: str | None = None
    """Full sha256 image digest from ``/api/tags`` (64 hex, without the ``sha256:`` prefix)."""
    size_bytes: int | None = None

    def __post_init__(self) -> None:
        if self.kind not in _KINDS:
            raise ValueError(f"kind must be one of {_KINDS}, got {self.kind!r}")
        if self.kind == "nli":
            if not self.repo or "/" not in self.repo:
                raise ValueError("an nli evaluator needs a Hugging Face repo 'owner/name'")
            if not self.revision or not _HEX40.match(self.revision):
                raise ValueError("an nli evaluator needs a full 40-hex revision")
            if not self.files:
                raise ValueError("an nli evaluator needs at least one pinned file")
            for name, digest in self.files.items():
                if "/" in name or name.startswith(".") or not name:
                    raise ValueError(f"pinned file name must be a plain file name, got {name!r}")
                if not name.endswith(ALLOWED_FILE_SUFFIXES):
                    raise ValueError(f"{name!r} must never be pinned (allowed suffixes: {ALLOWED_FILE_SUFFIXES})")
                if not _HEX64.match(digest):
                    raise ValueError(f"sha256 of {name!r} must be 64 lowercase hex characters")
            if set(self.file_sizes) - set(self.files):
                raise ValueError("file_sizes names a file that is not pinned")
            if self.label_order is None or tuple(self.label_order) != NLI_LABEL_ORDER:
                raise ValueError(f"label_order must be {NLI_LABEL_ORDER}")
        else:
            if not self.ollama_tag:
                raise ValueError("a judge evaluator needs an ollama_tag")
            if not self.digest or not _HEX64.match(self.digest):
                raise ValueError("a judge evaluator needs a full 64-hex digest")
            if not isinstance(self.size_bytes, int) or self.size_bytes <= 0:
                raise ValueError("a judge evaluator needs a positive size_bytes")
            if self.files or self.repo or self.revision:
                raise ValueError("a judge evaluator is an Ollama model, not a file set")


# Resolved read-only on 2026-10-22 (17-15): model API https://huggingface.co/api/models/<repo> (sha), tree API
# https://huggingface.co/api/models/<repo>/tree/<sha> (lfs.oid for LFS files), one-time download of the four small files
# from https://huggingface.co/<repo>/resolve/<sha>/<file>, and the local Ollama GET /api/tags for the judge digest.
_NLI = EvaluatorSpec(
    evaluator_id="nli_mdeberta_v3_xnli",
    kind="nli",
    repo="MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7",
    revision="b5113eb38ab63efdd7f280f8c144ea8b13f978ce",
    files={
        "model.safetensors": "7c8e29f1115986d032e92b0fbaa0bdef1062a46f658b08705f237c05014a8541",
        "spm.model": "13c8d666d62a7bc4ac8f040aab68e942c861f93303156cc28f5c7e885d86d6e3",
        "tokenizer.json": "e23095eb61ba944c7be3a5d3e8ec19e37ce7ced0daa03550bde03e83c21b3f8a",
        "config.json": "bc7b85f164a17c1b007d87fb99d3676f4a4d2e6511d2288dd3f5334dc0f34e6b",
        "added_tokens.json": "fb697283833d25e2c711f1bc37730ecd8b20f4bd5f015db1d84aefe0adc9155a",
        "special_tokens_map.json": "311de3f4eed9d76a43bf0d71f10e62e086ca65ccce9f15d5da0d2098bf519ecc",
        "tokenizer_config.json": "25e9f84c6b43da7bff43a0aee8eeee2c8a39d246823d8464b9275ef704eab42f",
    },
    file_sizes={
        "model.safetensors": 557652046,
        "spm.model": 4305025,
        "tokenizer.json": 16316151,
        "config.json": 1093,
        "added_tokens.json": 23,
        "special_tokens_map.json": 173,
        "tokenizer_config.json": 467,
    },
    licence="MIT",
    # NLI fine-tuning languages named by the model card (27 languages: English plus the 26 of the 26lang-2mil7 set);
    # Vietnamese is among them (XNLI vi accuracy 0.793, en 0.871 per the card's table).
    languages=(
        "en", "ar", "bn", "de", "es", "fa", "fr", "he", "hi", "id", "it", "ja", "ko", "mr", "nl", "pl", "ps", "pt",
        "ru", "sv", "sw", "ta", "tr", "uk", "ur", "vi", "zh",
    ),
    label_order=NLI_LABEL_ORDER,
)

# The model installed in the local Ollama (D-30). The GGUF repo card says licence "llama3.1"; the original
# Selene-1-Mini-Llama-3.1-8B card says apache-2.0 with base model meta-llama/Llama-3.1-8B-Instruct. Reported as
# evaluation-only use; the card languages do not include Vietnamese.
_JUDGE = EvaluatorSpec(
    evaluator_id="selene_1_mini_q4km",
    kind="judge",
    ollama_tag="hf.co/AtlaAI/Selene-1-Mini-Llama-3.1-8B-Q4_K_M-GGUF:latest",
    digest="84feae7a436463b146f593a4bf53673e95eadfd13751d5460a4ea9282cfa2d71",
    size_bytes=4920741522,
    licence="llama3.1 (GGUF card); apache-2.0 (original card, base model meta-llama/Llama-3.1-8B-Instruct)",
    languages=("en", "de", "fr", "it", "pt", "es"),
)

EVALUATOR_SPECS: dict[str, EvaluatorSpec] = {_NLI.evaluator_id: _NLI, _JUDGE.evaluator_id: _JUDGE}


def get_evaluator_spec(evaluator_id: str) -> EvaluatorSpec:
    """The registered spec for ``evaluator_id``; raises ``UnknownEvaluatorError`` otherwise."""
    try:
        return EVALUATOR_SPECS[evaluator_id]
    except KeyError:
        raise UnknownEvaluatorError(
            f"Unknown evaluator {evaluator_id!r}. Registered: {sorted(EVALUATOR_SPECS)}."
        ) from None
