"""The pinned mDeBERTa NLI scorer (D-28, D-29; the only evaluation module that may import transformers or torch, D-06).

``MDebertaNliScorer(model_dir)`` loads ``MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7`` from verified local
files only:

1. the runtime is checked first (transformers and torch must import, else ``nli_runtime_missing``, exit 4, naming the
   interpreter), with ``HF_HUB_OFFLINE=1`` set before either is imported;
2. every pinned file is re-hashed through :func:`wsi_ai.evaluation.evaluator_weights.verify_evaluator_dir`
   (``evaluator_digest_mismatch`` or ``evaluator_missing``, exit 4) before anything is read by the loader;
3. the tokenizer and the model load with ``local_files_only=True``, ``trust_remote_code=False`` (the model also with
   ``use_safetensors=True``), on CPU with ``torch.set_num_threads(8)``;
4. ``config.id2label`` must be ``{0: entailment, 1: neutral, 2: contradiction}`` (``nli_label_order_mismatch``).

Scoring runs in batches of 16 with padding and the attention mask (RESEARCH Pitfall 7), ``truncation='only_first'`` and
``max_length=512``; truncated pairs are counted. The decision rule is argmax with the lowest-index tie rule.

All heavy imports are function-local, so importing this module stays cheap and torch-free.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from wsi_ai.evaluation.evaluator_specs import EvaluatorSpec, get_evaluator_spec
from wsi_ai.evaluation.evaluator_weights import verify_evaluator_dir
from wsi_ai.evaluation.nli import LABELS, NliResult, argmax_label
from wsi_ai.evaluation.rag_config import EXIT_BY_CODE, EvalError

__all__ = [
    "BATCH_SIZE",
    "CPU_THREADS",
    "DEFAULT_EVALUATOR_ID",
    "MAX_LENGTH",
    "MDebertaNliScorer",
    "NliLabelOrderError",
    "check_label_order",
]

DEFAULT_EVALUATOR_ID = "nli_mdeberta_v3_xnli"
BATCH_SIZE = 16
MAX_LENGTH = 512
CPU_THREADS = 8
EXPECTED_ID2LABEL: dict[int, str] = dict(enumerate(LABELS))

_MODEL_KWARGS: dict[str, Any] = {"local_files_only": True, "use_safetensors": True, "trust_remote_code": False}
_TOKENIZER_KWARGS: dict[str, Any] = {"local_files_only": True, "trust_remote_code": False}


class NliLabelOrderError(EvalError):
    """The loaded model's ``id2label`` is not entailment, neutral, contradiction (D-28; exit 4, like a wrong evaluator)."""

    def __init__(self, message: str) -> None:
        super().__init__("internal", message)  # the shared table has no dedicated code for this refusal
        self.error_code = "nli_label_order_mismatch"
        self.exit_code = EXIT_BY_CODE["evaluator_digest_mismatch"]


def check_label_order(id2label: dict[Any, Any]) -> None:
    """Refuse unless ``id2label`` is exactly ``{0: entailment, 1: neutral, 2: contradiction}`` (keys may be strings)."""
    try:
        normalised = {int(index): str(label) for index, label in id2label.items()}
    except (TypeError, ValueError, AttributeError):
        normalised = {}
    if normalised != EXPECTED_ID2LABEL:
        raise NliLabelOrderError(
            f"the model's id2label is {dict(sorted(normalised.items())) or id2label!r}, expected {EXPECTED_ID2LABEL}; "
            "refusing to score because entailment and contradiction could be swapped"
        )


def _import_runtime() -> tuple[Any, Any]:
    """Import torch and transformers (offline), or raise ``nli_runtime_missing`` naming the interpreter."""
    os.environ["HF_HUB_OFFLINE"] = "1"
    try:
        import torch
        import transformers
    except ImportError as exc:
        raise EvalError(
            "nli_runtime_missing",
            f"transformers and torch are not importable in this interpreter ({sys.executable}); run the NLI pass with "
            "the isolated evaluation environment (experiments/.venv-eval, see experiments/requirements-eval.lock). "
            f"Import error: {exc}",
        ) from exc
    return torch, transformers


class MDebertaNliScorer:
    """Pinned multilingual NLI scorer on CPU; implements :class:`wsi_ai.evaluation.nli.NliScorer`."""

    def __init__(self, model_dir: str | Path, *, spec: EvaluatorSpec | None = None) -> None:
        self.spec = spec or get_evaluator_spec(DEFAULT_EVALUATOR_ID)
        if self.spec.kind != "nli":
            raise ValueError(f"{self.spec.evaluator_id!r} is not an NLI evaluator")
        self.model_dir = Path(model_dir)
        self.truncated_count = 0
        """Pairs whose premise was cut to ``MAX_LENGTH`` tokens, accumulated over every ``score`` call."""
        torch, transformers = _import_runtime()
        verification = verify_evaluator_dir(self.spec, self.model_dir)
        if verification.status == "mismatch":
            bad = sorted(name for name, state in verification.files.items() if state == "mismatch")
            raise EvalError(
                "evaluator_digest_mismatch",
                f"{self.spec.evaluator_id}: files differ from the pinned sha256 ({', '.join(bad) or 'see status'}); "
                "reinstall with python -m wsi_ai.evaluation.evaluator_weights install",
            )
        if not verification.ok:
            missing = sorted(name for name, state in verification.files.items() if state == "missing")
            raise EvalError(
                "evaluator_missing",
                f"{self.spec.evaluator_id}: pinned files are not installed ({', '.join(missing) or 'see status'}); run "
                "python -m wsi_ai.evaluation.evaluator_weights install",
            )
        torch.set_num_threads(CPU_THREADS)
        self._torch = torch
        self._tokenizer = transformers.AutoTokenizer.from_pretrained(str(self.model_dir), **_TOKENIZER_KWARGS)
        self._model = transformers.AutoModelForSequenceClassification.from_pretrained(
            str(self.model_dir), **_MODEL_KWARGS
        )
        check_label_order(self._model.config.id2label)
        self._model.eval()
        self._model.to("cpu")

    def identity(self) -> dict[str, Any]:
        return {
            "evaluator_id": self.spec.evaluator_id,
            "repo": self.spec.repo,
            "revision": self.spec.revision,
            "model_sha256": self.spec.files.get("model.safetensors"),
            "label_order": list(LABELS),
            "max_length": MAX_LENGTH,
            "stub": False,
        }

    def score(self, pairs: Sequence[tuple[str, str]]) -> list[NliResult]:
        """Argmax NLI judgments for ``(premise, hypothesis)`` pairs, in input order, batches of ``BATCH_SIZE``."""
        torch = self._torch
        results: list[NliResult] = []
        for start in range(0, len(pairs), BATCH_SIZE):
            chunk = pairs[start : start + BATCH_SIZE]
            premises = [premise for premise, _ in chunk]
            hypotheses = [hypothesis for _, hypothesis in chunk]
            untruncated = self._tokenizer(premises, hypotheses, truncation=False, padding=False)["input_ids"]
            cut = [len(ids) > MAX_LENGTH for ids in untruncated]
            encoded = self._tokenizer(
                premises,
                hypotheses,
                truncation="only_first",
                max_length=MAX_LENGTH,
                padding=True,
                return_tensors="pt",
            )
            with torch.no_grad():
                logits = self._model(input_ids=encoded["input_ids"], attention_mask=encoded["attention_mask"]).logits
            batch_probs = torch.softmax(logits.float(), dim=-1).tolist()
            for probs, truncated in zip(batch_probs, cut):
                values = tuple(float(p) for p in probs)
                self.truncated_count += int(truncated)
                results.append(NliResult(label=argmax_label(values), probs=values, truncated=truncated))  # type: ignore[arg-type]
        return results
