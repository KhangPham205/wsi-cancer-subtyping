"""Screening service: model-card projection and About data (Phase 10, D-10, D-20, D-57; the screening payload follows in 10-23).

The service shares the startup ``app.state.safety_texts`` object with the safety-texts route (D-10, D-23), so one
reload of the packaged texts moves both. It is torch-free: it reads ``model_card.json`` itself (the shared card loader
returns ``None`` for a missing, an invalid and a stale-weights card alike, so it cannot answer D-20) and builds the
``model-card-view/1`` body by explicit ``.get()`` reads only; the raw card is never served.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from app.core.config import Settings
from app.errors import InvalidModelCardError, ModelCardNotFoundError, ModelUnavailableError
from app.schemas.explainability import (
    ABOUT_DATA_SCHEMA_VERSION,
    MODEL_CARD_VIEW_SCHEMA_VERSION,
    AboutDataResponse,
    ModelCardView,
)
from app.services.analysis_service import AnalysisService
from wsi_ai.datasets.tcga_nsclc import GDC_CITATION, TCGA_ACKNOWLEDGEMENT
from wsi_ai.generation.safety_texts import SafetyTexts
from wsi_ai.models.checkpoint import CheckpointContract, CheckpointError
from wsi_ai.models.model_card import (
    HELD_OUT_NOT_EVALUATED,
    HELD_OUT_NOT_EVALUATED_STATUS,
    MODEL_CARD_FILE,
    validate_model_card,
)
from wsi_ai.models.model_registry import MODEL_UNAVAILABLE_MESSAGE, ModelNotFoundError
from wsi_ai.privacy import scan_public_payload

#: At most this many ``validate_model_card`` messages are returned in a 409 detail (D-20).
MAX_CARD_ERRORS = 3

#: Replaces a validation message whose text the privacy scan flags (R-28).
INVALID_CARD_MESSAGE = "invalid model card"

#: Longest single validation message served (a defensive cap; the validator's own messages are short).
_MAX_MESSAGE_CHARS = 300

CARD_NOT_FOUND_MESSAGE = "No model card is available for this model."
_CARD_NOT_JSON_MESSAGE = "model_card.json is not valid JSON."
_CARD_UNREADABLE_MESSAGE = "model_card.json could not be read."

_DIGEST = re.compile(r"(?<![0-9A-Fa-f])[0-9A-Fa-f]{64}(?![0-9A-Fa-f])")
_DIGEST_PREFIX_CHARS = 12


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _count(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _optional_mapping(value: Any) -> dict[str, Any] | None:
    return value if isinstance(value, dict) else None


def _shorten_digests(node: Any) -> Any:
    """``node`` with every full 64-hex digest cut to its 12-character prefix (D-20, D-38: weights and hashes are
    shown as prefixes only, so the body holds no full digest, including in the pass-through blocks)."""
    if isinstance(node, str):
        return _DIGEST.sub(lambda match: match.group(0)[:_DIGEST_PREFIX_CHARS], node)
    if isinstance(node, dict):
        return {key: _shorten_digests(value) for key, value in node.items()}
    if isinstance(node, list):
        return [_shorten_digests(value) for value in node]
    return node


def _class_display_names(task: dict[str, Any], class_names: list[str]) -> dict[str, dict[str, str]]:
    """One ``{lang: text}`` entry per class name. Iterating ``class_names`` (never the dict) keeps the string-valued
    ``vi_review`` sibling key out of the class list (research F3.1)."""
    raw = _mapping(task.get("class_display_names"))
    out: dict[str, dict[str, str]] = {}
    for name in class_names:
        entry = raw.get(name)
        if isinstance(entry, dict):
            out[name] = {lang: text for lang, text in entry.items() if isinstance(lang, str) and isinstance(text, str)}
    return out


def _scope_statement(value: Any) -> dict[str, str | None] | None:
    if not isinstance(value, dict):
        return None
    return {lang: text if isinstance(text, str) else None for lang, text in value.items() if isinstance(lang, str)}


def _n_patients(value: Any) -> dict[str, int] | int | None:
    if isinstance(value, dict):
        return {key: count for key, count in value.items() if isinstance(key, str) and _count(count) is not None}
    return _count(value)


def _held_out(card: dict[str, Any]) -> dict[str, Any]:
    """The top-level ``held_out_test`` block with defaults (research F3.2); unknown keys are dropped."""
    block = _mapping(card.get("held_out_test"))
    status = _text(block.get("status")) or HELD_OUT_NOT_EVALUATED_STATUS
    text = _text(block.get("text"))
    if text is None and status == HELD_OUT_NOT_EVALUATED_STATUS:
        text = HELD_OUT_NOT_EVALUATED
    count = _count(block.get("test_access_count"))
    return {"status": status, "text": text, "test_access_count": count if count is not None else 0}


def _cv_estimate(card: dict[str, Any]) -> dict[str, Any] | None:
    block = card.get("cv_estimate")
    if not isinstance(block, dict) or not block:
        return None
    ci95 = block.get("ci95")
    interval = [float(v) for v in ci95 if _number(v) is not None] if isinstance(ci95, list) else None
    return {
        "metric": _text(block.get("metric")),
        "mean": _number(block.get("mean")),
        "ci95": interval if interval is not None and len(interval) == 2 else None,
        "label": _text(block.get("label")),
    }


def _bounded_message(message: str) -> str:
    """A validation message safe to serve: capped, and replaced when the privacy scan flags it (R-28)."""
    text = message[:_MAX_MESSAGE_CHARS]
    return INVALID_CARD_MESSAGE if scan_public_payload(text) else text


class ScreeningService:
    """Model card and About data of the screening tab (D-20, D-57)."""

    def __init__(self, settings: Settings, analysis_service: AnalysisService, safety_texts: SafetyTexts) -> None:
        self.settings = settings
        self.analysis = analysis_service
        # The same startup object the safety-texts route serves (D-10, D-23); 10-23 reads it for the screening body.
        self.safety_texts = safety_texts

    # ------------------------------------------------------------------ lookup and read
    def _lookup_model(self, model_id: str) -> tuple[Path, CheckpointContract]:
        """The registry directory and contract of ``model_id``; every failure is a bare 404 ``model_unavailable``.

        ``ModelNotFoundError`` (unknown id, hidden synthetic model) and ``CheckpointError`` (invalid contract) are
        mapped to ``MODEL_UNAVAILABLE_MESSAGE``; the exception text is never returned (D-20).
        """
        registry = self.analysis.model_registry
        try:
            contract = registry.load_contract(model_id)
            directory = registry.resolve_dir(model_id)
        except (ModelNotFoundError, CheckpointError) as exc:
            raise ModelUnavailableError(MODEL_UNAVAILABLE_MESSAGE) from exc
        return directory, contract

    def _read_card(self, model_dir: Path, contract: CheckpointContract | None = None) -> tuple[dict[str, Any], str]:
        """``(card, sha256 of the bytes read)`` of the card in ``model_dir`` (D-20).

        An absent file is 404 ``model_card_not_found``; an unreadable or malformed file, or any
        ``validate_model_card`` error, is 409 ``model_card_invalid`` with at most three messages, each replaced by
        "invalid model card" when the privacy scan reports a finding. With ``contract`` the card must also match the
        checkpoint (weights hash, model id, architecture), so a stale card is invalid rather than silently served.
        """
        path = Path(model_dir) / MODEL_CARD_FILE
        if not path.is_file():
            raise ModelCardNotFoundError(CARD_NOT_FOUND_MESSAGE)
        try:
            raw = path.read_bytes()
        except OSError as exc:
            raise InvalidModelCardError(_CARD_UNREADABLE_MESSAGE) from exc
        try:
            card = json.loads(raw.decode("utf-8"))
        except ValueError as exc:  # UnicodeDecodeError and JSONDecodeError are both ValueErrors
            raise InvalidModelCardError(_CARD_NOT_JSON_MESSAGE) from exc
        errors = validate_model_card(card, contract=contract)
        if errors:
            raise InvalidModelCardError(" | ".join(_bounded_message(e) for e in errors[:MAX_CARD_ERRORS]))
        return card, hashlib.sha256(raw).hexdigest()

    def load_card(self, model_id: str) -> tuple[dict[str, Any], str]:
        """Lookup, read and validate the card of ``model_id``; ``(card, card_sha256)``."""
        directory, contract = self._lookup_model(model_id)
        return self._read_card(directory, contract)

    # ------------------------------------------------------------------ projection
    @staticmethod
    def card_etag(model_id: str, card_sha256: str) -> str:
        """``"mc1-<16 hex>"``: a pure function of the model id and the bytes read, so an atomic replacement of
        ``model_card.json`` changes it (D-12, T-10-21-03)."""
        digest = hashlib.sha256(f"{model_id}|{card_sha256}".encode()).hexdigest()[:16]
        return f'"mc1-{digest}"'

    def _view(self, model_id: str, card: dict[str, Any]) -> ModelCardView:
        """The ``model-card-view/1`` model of a validated card, by explicit reads of the D-20 fields only."""
        model = _mapping(card.get("model"))
        task = _mapping(card.get("task"))
        class_names = [name for name in task.get("class_names") or [] if isinstance(name, str)]
        display = _mapping(task.get("class_display_names"))
        training = card.get("training_data")
        metrics = _mapping(card.get("metrics"))
        provenance = card.get("provenance")
        weights = _text(model.get("weights_sha256"))
        prefix = _text(model.get("weights_sha256_prefix"))
        limitations = card.get("limitations")
        projected: dict[str, Any] = {
            "schema_version": MODEL_CARD_VIEW_SCHEMA_VERSION,
            "model_id": model_id,
            "model_version": _text(model.get("model_version")),
            "created_at": _text(model.get("created_at")),
            "weights_sha256_prefix": weights[:_DIGEST_PREFIX_CHARS] if weights else prefix,
            "variant": _text(model.get("variant")),
            "architecture": {
                "name": _text(model.get("architecture")),
                "description": _text(model.get("architecture_description")),
            },
            "encoders": [
                {key: _text(entry.get(key)) for key in ("encoder_id", "encoder_version", "license", "category", "note")}
                for entry in card.get("encoders") or []
                if isinstance(entry, dict)
            ],
            "task": {
                "task_id": _text(task.get("task_id")),
                "task_name": _text(task.get("task_name")),
                "class_names": class_names,
                "class_display_names": _class_display_names(task, class_names),
                # the card has both ``vi_status`` and the inner ``vi_review`` (research F3.1)
                "vi_status": _text(task.get("vi_status")) or _text(display.get("vi_review")),
                "scope_statement": _scope_statement(task.get("scope_statement")),
            },
            "training_data": (
                {
                    "dataset": _text(training.get("dataset")),
                    "source": _text(training.get("source")),
                    "gdc_data_release": _text(training.get("gdc_data_release")),
                    "label_source": _text(training.get("label_source")),
                    "n_patients": _n_patients(training.get("n_patients")),
                    "n_slides": _count(training.get("n_slides")),
                    "n_institutions": _count(training.get("n_institutions")),
                }
                if isinstance(training, dict)
                else None
            ),
            "protocol": _optional_mapping(card.get("protocol")),
            "metrics": {"cv": _optional_mapping(metrics.get("cv")), "held_out_test": _held_out(card)},
            "cv_estimate": _cv_estimate(card),
            "calibration": _optional_mapping(card.get("calibration")),
            "bias_checks": _optional_mapping(card.get("bias_checks")),
            "honesty_level": _text(card.get("honesty_level")),
            "honesty_note": _text(card.get("honesty_note")),
            "limitations": [item for item in limitations if isinstance(item, str)] if isinstance(limitations, list) else [],
            "provenance": (
                {
                    "git_commit": _text(provenance.get("git_commit")),
                    "git_dirty": provenance.get("git_dirty") if isinstance(provenance.get("git_dirty"), bool) else None,
                    "cv_run_id": _text(provenance.get("cv_run_id")),
                    "refit_run_id": _text(provenance.get("refit_run_id")),
                    "task_config_sha256": _text(provenance.get("task_config_sha256")),
                }
                if isinstance(provenance, dict)
                else None
            ),
        }
        return ModelCardView.model_validate(_shorten_digests(projected))

    def project_card(self, model_id: str, card: dict[str, Any]) -> dict[str, Any]:
        """The ``model-card-view/1`` dict of a validated card."""
        return self._view(model_id, card).model_dump(mode="json")

    def card_body(self, model_id: str, card: dict[str, Any]) -> bytes:
        """The JSON bytes of the projection of ``card``."""
        return self._view(model_id, card).model_dump_json().encode("utf-8")

    # ------------------------------------------------------------------ About data
    def about_data(self) -> AboutDataResponse:
        """The acknowledgement and citation, imported (never copied) from the Phase 6 constants (D-57, R-39)."""
        return AboutDataResponse(
            schema_version=ABOUT_DATA_SCHEMA_VERSION,
            acknowledgement=TCGA_ACKNOWLEDGEMENT,
            gdc_citation=GDC_CITATION,
        )
