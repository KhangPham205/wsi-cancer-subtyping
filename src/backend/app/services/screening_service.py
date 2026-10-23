"""Screening service: model-card projection, About data and the ``screening/1`` payload (Phase 10, D-10, D-20..D-23, D-57).

The service shares the startup ``app.state.safety_texts`` object with the safety-texts route (D-10, D-23), so one
reload of the packaged texts moves both. It is torch-free: it reads ``model_card.json`` itself (the shared card loader
returns ``None`` for a missing, an invalid and a stale-weights card alike, so it cannot answer D-20) and builds the
``model-card-view/1`` body by explicit ``.get()`` reads only; the raw card is never served.

``screening`` (D-21..D-23) projects one fresh stored inference: the confidence is decided by
``wsi_ai.inference.results.model_confidence`` alone (R-30), the scope text and class display names come from the served
safety texts first (R-21: one backend source, so the Screening tab, the Insight and the PDF cannot drift) and the card
second, and a missing, invalid or unavailable card or heatmap degrades to an ``available: false`` block, never a failure.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any

from app.core.config import Settings
from app.errors import InvalidModelCardError, ModelCardNotFoundError, ModelUnavailableError
from app.schemas.explainability import (
    ABOUT_DATA_SCHEMA_VERSION,
    MODEL_CARD_VIEW_SCHEMA_VERSION,
    SCREENING_SCHEMA_VERSION,
    AboutDataResponse,
    ModelCardView,
    ScreeningResponse,
)
from app.services.analysis_service import AnalysisService, FreshInference
from wsi_ai.datasets.tcga_nsclc import GDC_CITATION, TCGA_ACKNOWLEDGEMENT
from wsi_ai.generation.safety_texts import SafetyTexts
from wsi_ai.imaging.patch_manifest import PatchManifestError, load_patch_manifest
from wsi_ai.inference.results import model_confidence
from wsi_ai.models.checkpoint import PROVENANCE_SYNTHETIC, CheckpointContract, CheckpointError
from wsi_ai.models.model_card import (
    HELD_OUT_NOT_EVALUATED,
    HELD_OUT_NOT_EVALUATED_STATUS,
    HELD_OUT_RANDOMISATION_LEVELS,
    HONESTY_SYNTHETIC,
    MODEL_CARD_FILE,
    validate_model_card,
)
from wsi_ai.models.model_registry import MODEL_UNAVAILABLE_MESSAGE, ModelNotFoundError
from wsi_ai.privacy import scan_public_payload
from wsi_ai.visualization.heatmap import (
    HeatmapError,
    check_alignment,
    grid_from_manifest,
    load_inference_attention,
)

#: At most this many ``validate_model_card`` messages are returned in a 409 detail (D-20).
MAX_CARD_ERRORS = 3

#: Replaces a validation message whose text the privacy scan flags (R-28).
INVALID_CARD_MESSAGE = "invalid model card"

#: Longest single validation message served (a defensive cap; the validator's own messages are short).
_MAX_MESSAGE_CHARS = 300

CARD_NOT_FOUND_MESSAGE = "No model card is available for this model."
_CARD_NOT_JSON_MESSAGE = "model_card.json is not valid JSON."
_CARD_UNREADABLE_MESSAGE = "model_card.json could not be read."

#: ``scope_source`` of the v0 fallback; a v1 task key is reported as ``safety_texts:tasks.<task_id>.scope`` (D-23).
_SCOPE_NOTE_KEY = "scope_note"

#: The language's conjunction in ``{class_list}`` ("A and B" / "A và B"; the VI conjunction is UNVERIFIED, D-23).
_CLASS_LIST_CONJUNCTION = {"en": " and ", "vi": " và "}

#: ``band`` labels a card may define (D-22).
_BAND_LABELS = ("low", "moderate", "high")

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


#: Text fields of the evaluated ``held_out_test`` block copied by name (16 D-35); every other key is dropped.
_HELD_OUT_TEXT_FIELDS = (
    "label", "evaluated_at", "test_run_id", "subject_sha256_prefix", "lock_file_sha256_after_prefix",
    "member_weights_sha256_prefix", "calibration_note", "comparison_note", "small_n_note", "attention_checks_reason",
)
_HELD_OUT_COUNT_FIELDS = ("rerun_count", "n_patients", "n_slides", "n_institutions")
_HELD_OUT_ATTENTION_KEYS = ("randomisation_median_rho", "deletion_d_q10", "fold_stability_median_rho")
#: The additive leaf of the 16-30 card shape; projected only when the card carries it, so an older card is unchanged.
_HELD_OUT_ATTENTION_UV_KEY = "attention_uv_median_rho"
#: The additive level and stage tokens of the 16-30 card shape; a value outside the pre-registered tokens becomes null.
_HELD_OUT_ATTENTION_TOKEN_KEYS = ("randomisation_stage", "randomisation_level", "attention_uv_level")
_HELD_OUT_LEVEL_TOKENS = frozenset(HELD_OUT_RANDOMISATION_LEVELS) | frozenset(HELD_OUT_RANDOMISATION_LEVELS.values())

#: ``metrics.<name>`` leaves that become one flat entry each, in the UI-SPEC order.
_HELD_OUT_SCALAR_METRICS = ("roc_auc", "balanced_accuracy", "accuracy", "macro_f1")
#: ``metrics.<name>`` blocks holding ``before_t`` and ``after_t`` leaves, with the flat key each leaf becomes.
_HELD_OUT_CALIBRATION_KEYS = {
    "brier": ("brier_before_t", "brier_after_t"),
    "nll": ("nll_before_t", "nll_after_t"),
    "ece_em5": ("ece_em5_before_t", "ece_em5_after_t"),
    "ece_ew10": ("ece_ew10_before_t", "ece_ew10_after_t"),
}
_WILSON_METHOD = "Wilson score interval"
_CLASS_KEY = re.compile(r"^[A-Za-z0-9_.\-]{1,64}$")


def _finite(value: Any) -> float | None:
    number = _number(value)
    return number if number is not None and math.isfinite(number) else None


def _interval(value: Any) -> list[float] | None:
    """``[lo, hi]`` when ``value`` is a list of two finite numbers, else null (never a guess)."""
    if isinstance(value, list) and len(value) == 2:
        bounds = [_finite(v) for v in value]
        if None not in bounds:
            return [float(v) for v in bounds if v is not None]
    return None


def _metric_entry(leaf: Any, *, ci95: Any = None, ci_method: Any = None, force_method: str | None = None) -> dict[str, Any] | None:
    """A ``HeldOutMetricEntry`` dict of one card leaf ``{value, ci95, ci_method, reason, n_patients}``, or ``None`` when
    the leaf is not a mapping (the key is then left out). ``value`` and ``ci95`` are always present, null when they are
    not finite numbers; ``ci_method``, ``reason`` and ``n_patients`` are carried only when the leaf has them."""
    if not isinstance(leaf, dict):
        return None
    entry: dict[str, Any] = {
        "value": _finite(leaf.get("value")),
        "ci95": _interval(leaf.get("ci95") if ci95 is None else ci95),
    }
    method = force_method if force_method is not None else _text(leaf.get("ci_method") if ci_method is None else ci_method)
    if force_method is not None or "ci_method" in leaf:
        entry["ci_method"] = method
    if "reason" in leaf:
        entry["reason"] = _text(leaf.get("reason"))
    patients = _count(leaf.get("n_patients"))
    if patients is not None:
        entry["n_patients"] = patients
    return entry


def _held_out_metric_entries(block: dict[str, Any], class_order: list[str] | None = None) -> dict[str, dict[str, Any]]:
    """The flat metric entries of an evaluated block's ``metrics`` (16 D-35, RESEARCH C1 option (a), UI-SPEC keys):
    ``roc_auc``, ``balanced_accuracy``, ``accuracy``, ``accuracy_wilson`` (the accuracy value with ``wilson95`` as its
    interval), ``macro_f1``, ``pr_auc_<CLASS>`` in ``class_order`` (else the block's own order), then
    ``<metric>_before_t`` and ``<metric>_after_t`` for Brier, NLL and both ECEs. Only these keys are read, so an unknown
    metric key stays dropped; a leaf that is not a mapping is omitted."""
    metrics = _mapping(block.get("metrics"))
    entries: dict[str, dict[str, Any]] = {}

    def add(key: str, entry: dict[str, Any] | None) -> None:
        if entry is not None:
            entries[key] = entry

    for name in _HELD_OUT_SCALAR_METRICS:
        add(name, _metric_entry(metrics.get(name)))
        if name == "accuracy" and isinstance(metrics.get("accuracy"), dict):
            accuracy = metrics["accuracy"]
            add("accuracy_wilson", _metric_entry(accuracy, ci95=accuracy.get("wilson95"), force_method=_WILSON_METHOD))
    pr_auc = _mapping(metrics.get("pr_auc"))
    classes = [name for name in class_order or [] if name in pr_auc] + [
        name for name in pr_auc if name not in (class_order or [])
    ]
    for name in classes:
        if isinstance(name, str) and _CLASS_KEY.fullmatch(name):
            add(f"pr_auc_{name}", _metric_entry(pr_auc[name]))
    for name, (before_key, after_key) in _HELD_OUT_CALIBRATION_KEYS.items():
        pair = _mapping(metrics.get(name))
        add(before_key, _metric_entry(pair.get("before_t")))
        add(after_key, _metric_entry(pair.get("after_t")))
    return entries


def _held_out_attention_checks(value: Any) -> dict[str, Any] | None:
    """The attention-check summary by named keys: each rho is a finite number or ``{value, ci95}``; ``caveat`` is text.

    The three 16-02 leaves are always emitted (null when absent). ``attention_uv_median_rho`` and the level and stage
    tokens (16-30, D-35) are emitted only when the card carries them; a token outside
    :data:`HELD_OUT_RANDOMISATION_LEVELS` projects as null, so no raw card string reaches the body through them."""
    if not isinstance(value, dict):
        return None
    out: dict[str, Any] = {}
    for key in _HELD_OUT_ATTENTION_KEYS:
        out[key] = _attention_leaf(value.get(key))
    if _HELD_OUT_ATTENTION_UV_KEY in value:
        out[_HELD_OUT_ATTENTION_UV_KEY] = _attention_leaf(value[_HELD_OUT_ATTENTION_UV_KEY])
    for key in _HELD_OUT_ATTENTION_TOKEN_KEYS:
        if key in value:
            token = value[key]
            out[key] = token if isinstance(token, str) and token in _HELD_OUT_LEVEL_TOKENS else None
    out["caveat"] = _text(value.get("caveat"))
    return out


def _attention_leaf(item: Any) -> dict[str, Any] | float | None:
    """One attention rho: ``{value, ci95}`` for a mapping, else a finite number or null."""
    if isinstance(item, dict):
        return {"value": _finite(item.get("value")), "ci95": _interval(item.get("ci95"))}
    return _finite(item)


def _held_out(card: dict[str, Any]) -> dict[str, Any]:
    """The top-level ``held_out_test`` block with defaults (research F3.2); unknown keys are dropped.

    ``status``, ``text`` and ``test_access_count`` are always present. The Phase 16 named fields and the flattened metric
    entries (16 D-35) are added only for the keys the block carries, by explicit reads, so a not-yet-evaluated card
    projects exactly as in Phase 10.
    """
    block = _mapping(card.get("held_out_test"))
    status = _text(block.get("status")) or HELD_OUT_NOT_EVALUATED_STATUS
    text = _text(block.get("text"))
    if text is None and status == HELD_OUT_NOT_EVALUATED_STATUS:
        text = HELD_OUT_NOT_EVALUATED
    count = _count(block.get("test_access_count"))
    view: dict[str, Any] = {"status": status, "text": text, "test_access_count": count if count is not None else 0}
    for key in _HELD_OUT_TEXT_FIELDS:
        if _text(block.get(key)) is not None:
            view[key] = block[key]
    for key in _HELD_OUT_COUNT_FIELDS:
        if _count(block.get(key)) is not None:
            view[key] = block[key]
    counts = block.get("class_counts")
    if isinstance(counts, dict):
        view["class_counts"] = {k: v for k, v in counts.items() if isinstance(k, str) and _count(v) is not None}
    if "shortcut_review" in block:
        review = block["shortcut_review"]
        view["shortcut_review"] = {"note": _text(review.get("note"))} if isinstance(review, dict) else None
    if "attention_checks" in block:
        view["attention_checks"] = _held_out_attention_checks(block["attention_checks"])
    task = _mapping(card.get("task"))
    class_order = [name for name in task.get("class_names") or [] if isinstance(name, str)]
    view.update(_held_out_metric_entries(block, class_order))
    return view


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


def _probabilities(value: Any) -> dict[str, float]:
    """``{class: probability}`` of a stored map, keeping numeric entries only."""
    if not isinstance(value, dict):
        return {}
    return {str(name): float(p) for name, p in value.items() if _number(p) is not None}


def _confidence_bands(card: dict[str, Any]) -> list[tuple[float, str]]:
    """``(min, label)`` of the card's confidence bands, ascending by ``min``; empty when it defines none (D-22).

    The top-level ``confidence_bands`` key is read first (``build_model_card`` writes it, ``None`` on Phase 7 cards) and
    ``calibration.confidence_bands`` second (research F3.3). Entries that are not ``{label: low|moderate|high, min}``
    are ignored; thresholds are never invented.
    """
    raw = card.get("confidence_bands")
    if not isinstance(raw, list):
        raw = _mapping(card.get("calibration")).get("confidence_bands")
    if not isinstance(raw, list):
        return []
    bands = [
        (float(entry["min"]), entry["label"])
        for entry in raw
        if isinstance(entry, dict) and entry.get("label") in _BAND_LABELS and _number(entry.get("min")) is not None
    ]
    return sorted(bands)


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

    # ------------------------------------------------------------------ screening (D-21..D-23)
    @staticmethod
    def screening_etag(inference_id: str, lang: str, card_sha256: str | None, texts_sha256: str) -> str:
        """``"sc1-<16 hex>"`` over the inference id, language, card bytes read (or ``none``), texts sha256 and schema
        version, so replacing the card or the texts changes it (D-12, T-10-23-01)."""
        parts = (inference_id, lang, card_sha256 or "none", texts_sha256, SCREENING_SCHEMA_VERSION)
        return f'"sc1-{hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]}"'

    def _screening_card(self, model_id: Any) -> tuple[dict[str, Any] | None, str | None, str | None]:
        """``(card, card_sha256, reason)``: the validated card, or ``(None, None, error code)`` for a model that is
        unknown, hidden, without a card or with an invalid one (never an exception, D-21)."""
        try:
            if not isinstance(model_id, str):
                raise ModelUnavailableError(MODEL_UNAVAILABLE_MESSAGE)
            card, card_sha256 = self.load_card(model_id)
        except (ModelUnavailableError, ModelCardNotFoundError, InvalidModelCardError) as exc:
            return None, None, exc.code
        return card, card_sha256, None

    def _texts_key(self, key: str) -> bool:
        return key in self.safety_texts.keys()

    def _class_display(
        self, class_names: list[str], task_id: str | None, card: dict[str, Any] | None, lang: str
    ) -> tuple[dict[str, str], bool]:
        """``({class: display name}, class_display_unverified)`` by the D-23 precedence, per class: (1) the served
        texts' ``tasks.<task_id>.class_display.<label>``, (2) the card's ``class_display_names[cls][lang]`` (iterating
        ``class_names``, so the string-valued ``vi_review`` sibling is never a class, research F3.1), (3) the raw
        name. ``unverified`` is true for ``vi`` when a name's source is unreviewed: the texts' VI review is not
        ``REVIEWED``, or the card's ``vi_status``/``vi_review`` is not ``REVIEWED``."""
        task = _mapping(_mapping(card).get("task"))
        card_names = _mapping(task.get("class_display_names"))
        card_status = _text(task.get("vi_status")) or _text(card_names.get("vi_review"))
        texts_unreviewed = self.safety_texts.review_status("vi") != "REVIEWED"
        names: dict[str, str] = {}
        unverified = False
        for name in class_names:
            key = f"tasks.{task_id}.class_display.{name}" if task_id else None
            if key is not None and self._texts_key(key):
                names[name] = self.safety_texts.get(key, lang)
                unverified = unverified or (lang == "vi" and texts_unreviewed)
                continue
            from_card = _mapping(card_names.get(name)).get(lang)
            if isinstance(from_card, str) and from_card:
                names[name] = from_card
                unverified = unverified or (lang == "vi" and card_status != "REVIEWED")
                continue
            names[name] = name
        return names, unverified

    def _scope_text(
        self, task_id: str | None, class_names: list[str], display: dict[str, str], lang: str
    ) -> tuple[str, str]:
        """``(scope_text, scope_source)`` from the served texts only (D-23, R-21): ``tasks.<task_id>.scope`` when that
        key exists, else ``scope_note`` with ``{class_list}``. The card's ``task.scope_statement`` is never read."""
        class_list = _CLASS_LIST_CONJUNCTION[lang].join(display[name] for name in class_names)
        key = f"tasks.{task_id}.scope" if task_id else None
        if key is not None and self._texts_key(key):
            return self.safety_texts.get(key, lang, class_list=class_list), f"safety_texts:{key}"
        return self.safety_texts.get(_SCOPE_NOTE_KEY, lang, class_list=class_list), "safety_texts:scope_note"

    @staticmethod
    def _band(card: dict[str, Any] | None, value: float) -> str | None:
        """The card-defined band of ``value`` (the highest ``min`` not above it), else null (D-22, R-30)."""
        if card is None:
            return None
        label: str | None = None
        for minimum, band in _confidence_bands(card):
            if value >= minimum:
                label = band
        return label

    def _card_summary(self, card: dict[str, Any]) -> dict[str, Any]:
        model = _mapping(card.get("model"))
        estimate = _cv_estimate(card)
        calibration = _mapping(card.get("calibration"))
        held_out = _held_out(card)
        return {
            "model_version": _text(model.get("model_version")),
            "architecture_description": _text(model.get("architecture_description")),
            "encoders": [
                {key: _text(entry.get(key)) for key in ("encoder_id", "license", "note")}
                for entry in card.get("encoders") or []
                if isinstance(entry, dict)
            ],
            "held_out_test_text": held_out["text"],
            # only a card-stated ROC-AUC is labelled as one (a different metric is never relabelled)
            "cv_roc_auc": (
                {"mean": estimate["mean"], "ci95": estimate["ci95"], "label": estimate["label"]}
                if estimate is not None and estimate["metric"] in (None, "roc_auc")
                else None
            ),
            "calibration_method": _text(calibration.get("method")),
        }

    def _heatmap_block(self, fresh: FreshInference) -> dict[str, Any]:
        """Heatmap availability of ``fresh``: ``available`` only when the attention, the manifest and the grid agree,
        so a screening ``available: true`` means the heatmap routes will answer. Any ``HeatmapError`` is a reason, not
        a failure (D-21)."""
        unavailable = {"available": False, "has_class_contribution": False, "layers": [], "patch_count": None}
        try:
            try:
                manifest = load_patch_manifest(fresh.manifest_dir)
            except PatchManifestError as exc:
                raise HeatmapError("manifest_missing") from exc
            att = load_inference_attention(self.analysis.processed_dir, fresh.slide_id, fresh.inference_dir.name)
            check_alignment(att, manifest)
            grid_from_manifest(manifest)
        except HeatmapError as exc:
            patch_count = _count(fresh.result.get("patch_count"))
            return {**unavailable, "reason": exc.reason, "patch_count": patch_count}
        has_contribution = att.class_contribution is not None
        layers = ["attention"] + ([f"contribution:{name}" for name in att.class_names or []] if has_contribution else [])
        return {
            "available": True,
            "reason": None,
            "has_class_contribution": has_contribution,
            "layers": layers,
            "patch_count": int(att.attention.shape[0]),
        }

    def screening(self, inference_id: str, lang: str) -> tuple[dict[str, Any], str]:
        """``(screening/1 body, sc1 ETag)`` of one inference (D-21..D-23).

        ``require_fresh_inference`` runs first, so an unknown (404), hidden synthetic (404) or stale (409) inference is
        answered before anything else. The result is read with ``.get()`` defaults (pipeline 1.0 and 1.1 both work).
        """
        fresh = self.analysis.require_fresh_inference(inference_id)
        result = fresh.result
        # D-22 / R-30: the only calibration test; nothing below branches on a calibration key or its method value.
        value, calibrated = model_confidence(result)
        raw_probabilities = _probabilities(result.get("class_probabilities"))
        class_names = [name for name in result.get("class_names") or list(raw_probabilities) if isinstance(name, str)]
        task_id = _text(result.get("task_id"))
        model_id = _text(result.get("model_id"))
        synthetic = result.get("model_provenance") == PROVENANCE_SYNTHETIC

        card, card_sha256, card_reason = self._screening_card(model_id)
        if card is not None:
            honesty_level = _text(card.get("honesty_level"))
        else:
            honesty_level = HONESTY_SYNTHETIC if synthetic else None

        display, unverified = self._class_display(class_names, task_id, card, lang)
        scope_text, scope_source = self._scope_text(task_id, class_names, display, lang)
        calibration = _mapping(result.get("calibration"))
        body = {
            "schema_version": SCREENING_SCHEMA_VERSION,
            "inference_id": fresh.inference_dir.name,
            "slide_id": fresh.slide_id,
            "model_id": model_id,
            "language": lang,
            "synthetic": synthetic,
            "honesty_level": honesty_level,
            "prediction": {
                "predicted_class": result["predicted_class"],
                "class_names": class_names,
                "class_display_names": display,
                "class_display_unverified": unverified,
                "confidence": _probabilities(result.get("calibrated_class_probabilities")) if calibrated else raw_probabilities,
                "predicted_confidence": value,
                "confidence_kind": "calibrated" if calibrated else "uncalibrated",
                "raw_probabilities": raw_probabilities if calibrated else None,
                "calibration": (
                    {
                        "method": _text(calibration.get("method")),
                        "temperature": _number(calibration.get("temperature")),
                        "source": _text(calibration.get("source")),
                    }
                    if calibrated and calibration
                    else None
                ),
                "band": self._band(card, value),
            },
            "scope_text": scope_text,
            "scope_source": scope_source,
            "texts_version": self.safety_texts.version,
            "texts_sha256": self.safety_texts.sha256,
            "model_card": {
                "available": card is not None,
                "reason": card_reason,
                "summary": self._card_summary(card) if card is not None else None,
            },
            "heatmap": self._heatmap_block(fresh),
            "pipeline_version": _text(result.get("pipeline_version")),
            "disclaimer": _text(result.get("disclaimer")),
        }
        validated = ScreeningResponse.model_validate(body).model_dump(mode="json")
        etag = self.screening_etag(fresh.inference_dir.name, lang, card_sha256, self.safety_texts.sha256)
        return validated, etag

    # ------------------------------------------------------------------ About data
    def about_data(self) -> AboutDataResponse:
        """The acknowledgement and citation, imported (never copied) from the Phase 6 constants (D-57, R-39)."""
        return AboutDataResponse(
            schema_version=ABOUT_DATA_SCHEMA_VERSION,
            acknowledgement=TCGA_ACKNOWLEDGEMENT,
            gdc_citation=GDC_CITATION,
        )
