"""Screening-tab routes: the model card (10-21, D-20) and the screening payload (10-23, D-21..D-23).

Every model directory lives in an isolated ``tmp_path`` (the shared ``settings`` fixture), seeded by
``write_synthetic_inference`` or by the trained-provenance helper below. The card bodies are plumbing checks on
synthetic fixtures and a V0-shaped card whose hashes, ids and numbers are placeholders; nothing here measures a model.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from wsi_ai.inference.synthetic_fixture import SyntheticInferenceFixture, write_synthetic_inference
from wsi_ai.privacy import scan_public_payload

from app.core.config import Settings
from app.main import create_app

HEX64 = re.compile(r"[0-9a-fA-F]{64}")


@contextmanager
def seeded_client(
    settings: Settings,
    wsi_path: Path,
    *,
    allow_synthetic: bool = True,
    **fixture_kwargs: Any,
) -> Iterator[tuple[TestClient, SyntheticInferenceFixture, Settings]]:
    """Seed one synthetic model for ``wsi_path`` and serve it from an app built on isolated settings."""
    effective = settings.model_copy(update={"allow_synthetic_models": allow_synthetic})
    fixture = write_synthetic_inference(
        slide_path=wsi_path,
        data_dir=effective.resolved_data_dir,
        processed_dir=effective.resolved_processed_dir,
        models_dir=effective.resolved_models_dir,
        **fixture_kwargs,
    )
    with TestClient(create_app(effective)) as client:
        yield client, fixture, effective


def _card_url(model_id: str) -> str:
    return f"/api/models/{model_id}/card"


# --------------------------------------------------------------------------- tracer
def test_card_projection_prefix_only_no_paths(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path) as (client, fixture, _effective):
        response = client.get(_card_url(fixture.model_id))
        assert response.status_code == 200, response.text
        body = response.json()

        assert body["schema_version"] == "model-card-view/1"
        assert body["model_id"] == fixture.model_id
        assert body["honesty_level"] == "SYNTHETIC-TESTED"
        assert re.fullmatch(r"[0-9a-f]{12}", body["weights_sha256_prefix"])
        assert HEX64.search(response.text) is None
        assert scan_public_payload(body, url_fields=()) == []
        assert response.headers["Cache-Control"] == "private, no-cache"
        assert re.fullmatch(r'"mc1-[0-9a-f]{16}"', response.headers["ETag"])


# --------------------------------------------------------------------------- helpers for the real-shape and error tests
V0_SHAPE_CARD = Path(__file__).resolve().parents[2] / "ai" / "tests" / "fixtures" / "model_card_v0_shape.json"
V0_MODEL_ID = "tcga_nsclc_v0_abmil_resnet50trunc_v1"


def _v0_contract() -> Any:
    """A trained-provenance contract the V0-shaped fixture card is bound to (same ids, hash and head shape)."""
    from wsi_ai.models.checkpoint import PROVENANCE_TRAINED, CheckpointContract

    contract = CheckpointContract(
        model_id=V0_MODEL_ID,
        model_version="1.0.0",
        architecture="abmil",
        model_config={
            "in_dim": 1024, "num_classes": 2, "hidden_dim": 256, "attention_dim": 128, "dropout": 0.35, "gated": True
        },
        task={
            "task_id": "tcga_nsclc_luad_lusc",
            "task_name": "NSCLC histological subtype: LUAD vs LUSC (TCGA diagnostic FFPE H&E WSIs)",
            "label_mapping": {"LUAD": 0, "LUSC": 1},
            "num_classes": 2,
            "prediction_unit": "slide",
        },
        embedding_dim=1024,
        encoder={
            "encoder_id": "resnet50_trunc_imagenet",
            "encoder_version": "1.0.0",
            "encoder_weights_sha256": "c" * 64,
            "preprocessing_fingerprint": "527fffca099d25b1",
        },
        patch_extraction={
            "resolution_mode": "native_level", "output_width": 256, "output_height": 256,
            "target_mpp_x": None, "target_mpp_y": None, "native_level": 0,
        },
        feature_algorithm={"name": "frozen_encoder_patch_features", "version": "1.0.0"},
        training={
            "cv": {
                "cv_run_id": "20260101-0000_synthetic_00000000", "cv_split_sha256": "d" * 64,
                "test_set_sha256": "e" * 64, "eval_protocol_sha256": "f" * 64, "grouping": "site",
                "n_folds": 5, "n_repeats": 3, "label": "model-selection estimate",
                "summary": {"roc_auc": {"mean": 0.74, "sd": 0.09, "ci95": [0.62, 0.86], "ci_method": "t"}},
                "lr_selection": {"pilot_run_id": "20260101-0000_synthetic_00000000", "learning_rate": 0.0003},
            },
            "refit": {"train_n": 102, "inner_val_n": 18, "best_epoch": 39, "stopped_early": False, "seed": 1337},
        },
        software={"python": "3.12.0"},
        provenance=PROVENANCE_TRAINED,
        weights_sha256="a" * 64,
        calibration={
            "method": "temperature", "temperature": 1.2, "fitted_on": "pooled_oof_logits", "n_predictions": 360,
            "repeats": 3, "log_t_bounds": [-3.0, 3.0], "at_bound": False,
            "source_run_id": "20260101-0000_synthetic_00000000",
            "after_crossfit": {"brier": 0.2, "ece_em5": 0.04, "nll": 0.6}, "note": "T from CV applied to the refit model.",
        },
    )
    assert contract.validate() == []
    return contract


def write_v0_shape_model_dir(models_dir: Path, *, card_text: str | None = None) -> Path:
    """A trained-provenance registry entry (checkpoint.json, a dummy weights file and the V0-shaped fixture card)."""
    import json

    directory = models_dir / V0_MODEL_ID
    directory.mkdir(parents=True)
    (directory / "checkpoint.json").write_text(json.dumps(_v0_contract().to_dict()), encoding="utf-8")
    (directory / "weights.pt").write_bytes(b"dummy weights, not a model")
    (directory / "model_card.json").write_text(
        card_text if card_text is not None else V0_SHAPE_CARD.read_text(encoding="utf-8"), encoding="utf-8"
    )
    return directory


def _model_dir(effective: Settings, model_id: str) -> Path:
    return effective.resolved_models_dir / model_id


def _rewrite_card(directory: Path, edit: Any) -> None:
    """Atomically replace ``model_card.json`` with ``edit(card)`` (write a sibling, then rename over the card)."""
    import json

    path = directory / "model_card.json"
    card = json.loads(path.read_text(encoding="utf-8"))
    edit(card)
    temporary = directory / ".model_card.json.tmp"
    temporary.write_text(json.dumps(card), encoding="utf-8")
    temporary.replace(path)


def _error(response: Any) -> dict[str, str]:
    return response.json()["error"]


# --------------------------------------------------------------------------- projection tolerance (research F3)
def test_card_projection_v0_shape(settings: Settings) -> None:
    from wsi_ai.models.model_card import HELD_OUT_NOT_EVALUATED

    effective = settings.model_copy(update={"allow_synthetic_models": False})
    write_v0_shape_model_dir(effective.resolved_models_dir)
    with TestClient(create_app(effective)) as client:
        response = client.get(_card_url(V0_MODEL_ID))
        assert response.status_code == 200, response.text
        body = response.json()

        task = body["task"]
        assert list(task["class_display_names"]) == ["LUAD", "LUSC"]
        assert task["class_names"] == ["LUAD", "LUSC"]
        assert task["vi_status"] == "UNVERIFIED"
        assert task["class_display_names"]["LUAD"]["en"] == "Lung adenocarcinoma (LUAD)"
        assert task["scope_statement"]["vi"] is None

        training = body["training_data"]
        assert training["n_patients"] == {"LUAD": 75, "LUSC": 75}
        assert training["n_slides"] is None
        assert training["n_institutions"] == 28

        held_out = body["metrics"]["held_out_test"]
        assert held_out == {
            "status": "not_yet_evaluated", "text": HELD_OUT_NOT_EVALUATED, "test_access_count": 0
        }
        assert body["metrics"]["cv"]["roc_auc"]["mean"] is not None
        assert body["cv_estimate"]["label"] == "model-selection estimate"
        assert body["cv_estimate"]["mean"] == pytest.approx(0.7393518518518517)
        assert body["cv_estimate"]["ci95"] == pytest.approx([0.6236093907542966, 0.8550943129494069])
        assert body["calibration"]["qualification"]
        assert body["calibration"]["transfer_note"]
        assert body["protocol"]["refit"]["weights"] == "final_epoch"
        assert body["provenance"]["git_commit"] == "0000000"
        assert body["weights_sha256_prefix"] == "a" * 12

        # acknowledgement and attribution are About data's single rendering (R-39), never part of the card view
        assert "acknowledgement" not in response.text and "attribution" not in response.text
        assert "gdc_citation" not in response.text
        assert HEX64.search(response.text) is None
        assert scan_public_payload(body, url_fields=()) == []


def test_card_projection_evaluated_generic(settings: Settings, wsi_path: Path) -> None:
    def edit(card: dict[str, Any]) -> None:
        card["held_out_test"] = {
            "status": "evaluated",
            "text": "Held-out test: evaluated once",
            "test_access_count": 1,
            "roc_auc": 0.5,  # an unknown (Phase 16) key: dropped by the Phase 10 projection
        }

    with seeded_client(settings, wsi_path) as (client, fixture, effective):
        _rewrite_card(_model_dir(effective, fixture.model_id), edit)
        response = client.get(_card_url(fixture.model_id))
        assert response.status_code == 200, response.text
        held_out = response.json()["metrics"]["held_out_test"]
        assert held_out == {"status": "evaluated", "text": "Held-out test: evaluated once", "test_access_count": 1}
        assert "roc_auc" not in response.text


# --------------------------------------------------------------------------- every card error path (D-20)
def test_card_missing_404(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path, card="missing") as (client, fixture, _effective):
        response = client.get(_card_url(fixture.model_id))
        assert response.status_code == 404
        assert _error(response)["code"] == "model_card_not_found"


def test_card_invalid_409(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path, card="invalid") as (client, fixture, effective):
        response = client.get(_card_url(fixture.model_id))
        assert response.status_code == 409
        error = _error(response)
        assert error["code"] == "model_card_invalid"
        assert "honesty_level" in error["detail"]

        directory = _model_dir(effective, fixture.model_id)

        # several errors at once: at most three messages are joined
        def break_many(card: dict[str, Any]) -> None:
            for key in ("honesty_level", "limitations", "held_out_test", "model"):
                card.pop(key, None)

        _rewrite_card(directory, break_many)
        many = client.get(_card_url(fixture.model_id))
        assert many.status_code == 409
        assert 1 <= len(_error(many)["detail"].split(" | ")) <= 3

        # malformed JSON (and bytes that are not UTF-8) answer 409 with a fixed message
        (directory / "model_card.json").write_text("{not json", encoding="utf-8")
        malformed = client.get(_card_url(fixture.model_id))
        assert malformed.status_code == 409 and _error(malformed)["code"] == "model_card_invalid"
        assert "Expecting" not in malformed.text and "line 1" not in malformed.text
        (directory / "model_card.json").write_bytes(b"\xff\xfe\x00 not utf-8")
        assert client.get(_card_url(fixture.model_id)).status_code == 409


def test_card_invalid_message_with_path_like_text_is_replaced(settings: Settings, wsi_path: Path) -> None:
    def leak(card: dict[str, Any]) -> None:
        # the finding's JSON pointer "/task/internal_note" is itself path-like, so the validator message is flagged
        card["task"]["internal_note"] = "/home/someone/private/model_card.json"

    with seeded_client(settings, wsi_path) as (client, fixture, effective):
        _rewrite_card(_model_dir(effective, fixture.model_id), leak)
        response = client.get(_card_url(fixture.model_id))
        assert response.status_code == 409
        detail = _error(response)["detail"]
        assert detail == "invalid model card"
        assert "/home" not in response.text and "internal_note" not in response.text


def test_card_stale_weights_is_invalid_not_missing(settings: Settings, wsi_path: Path) -> None:
    def stale(card: dict[str, Any]) -> None:
        card["model"]["weights_sha256"] = "b" * 64
        card["model"]["weights_sha256_prefix"] = "b" * 12

    with seeded_client(settings, wsi_path) as (client, fixture, effective):
        _rewrite_card(_model_dir(effective, fixture.model_id), stale)
        response = client.get(_card_url(fixture.model_id))
        assert response.status_code == 409 and _error(response)["code"] == "model_card_invalid"


def test_card_checkpoint_error_404_model_unavailable(settings: Settings, wsi_path: Path) -> None:
    from wsi_ai.models.model_registry import MODEL_UNAVAILABLE_MESSAGE

    with seeded_client(settings, wsi_path) as (client, fixture, effective):
        (_model_dir(effective, fixture.model_id) / "checkpoint.json").write_text("{corrupt", encoding="utf-8")
        response = client.get(_card_url(fixture.model_id))
        assert response.status_code == 404
        error = _error(response)
        assert error["code"] == "model_unavailable"
        assert error["detail"] == MODEL_UNAVAILABLE_MESSAGE
        assert "Expecting" not in response.text and "checkpoint.json" not in response.text


def test_card_unknown_model_404_model_unavailable(settings: Settings, wsi_path: Path) -> None:
    from wsi_ai.models.model_registry import MODEL_UNAVAILABLE_MESSAGE

    with seeded_client(settings, wsi_path) as (client, _fixture, _effective):
        for model_id in ("no_such_model", "..", "a b"):
            response = client.get(_card_url(model_id))
            assert response.status_code == 404, model_id
        unknown = client.get(_card_url("no_such_model"))
        assert _error(unknown) == {"code": "model_unavailable", "detail": MODEL_UNAVAILABLE_MESSAGE}


def test_card_synthetic_hidden_without_flag(settings: Settings, wsi_path: Path) -> None:
    from wsi_ai.models.model_registry import MODEL_UNAVAILABLE_MESSAGE

    with seeded_client(settings, wsi_path, allow_synthetic=False) as (client, fixture, _effective):
        response = client.get(_card_url(fixture.model_id))
        assert response.status_code == 404
        assert _error(response) == {"code": "model_unavailable", "detail": MODEL_UNAVAILABLE_MESSAGE}


# --------------------------------------------------------------------------- ETag (D-12)
def test_card_etag_changes_when_card_replaced(settings: Settings, wsi_path: Path) -> None:
    def edit(card: dict[str, Any]) -> None:
        card["honesty_note"] = "Synthetic test fixture with random weights; edited."

    with seeded_client(settings, wsi_path) as (client, fixture, effective):
        first = client.get(_card_url(fixture.model_id))
        assert first.status_code == 200
        etag_a = first.headers["ETag"]

        again = client.get(_card_url(fixture.model_id), headers={"If-None-Match": etag_a})
        assert again.status_code == 304
        assert again.headers["ETag"] == etag_a and again.headers["Cache-Control"] == "private, no-cache"
        assert again.content == b""

        _rewrite_card(_model_dir(effective, fixture.model_id), edit)
        replaced = client.get(_card_url(fixture.model_id), headers={"If-None-Match": etag_a})
        assert replaced.status_code == 200
        assert replaced.headers["ETag"] != etag_a
        assert replaced.json()["honesty_note"].endswith("edited.")


def test_card_304_is_answered_only_after_lookup_and_read(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path) as (client, fixture, effective):
        etag = client.get(_card_url(fixture.model_id)).headers["ETag"]
        (_model_dir(effective, fixture.model_id) / "model_card.json").write_text("{not json", encoding="utf-8")
        assert client.get(_card_url(fixture.model_id), headers={"If-None-Match": etag}).status_code == 409
        (_model_dir(effective, fixture.model_id) / "model_card.json").unlink()
        assert client.get(_card_url(fixture.model_id), headers={"If-None-Match": etag}).status_code == 404


# --------------------------------------------------------------------------- screening/1 (10-23, D-21..D-23)
def _screening_url(inference_id: str, lang: str | None = None) -> str:
    return f"/api/inference/{inference_id}/screening" + (f"?lang={lang}" if lang else "")


def _expected_scope(class_list: str, lang: str = "en") -> str:
    from wsi_ai.generation.safety_texts import load_safety_texts

    return load_safety_texts().get("scope_note", lang, class_list=class_list)


# tracer: an uncalibrated synthetic inference
def test_screening_uncalibrated(settings: Settings, wsi_path: Path) -> None:
    from wsi_ai.generation.safety_texts import load_safety_texts

    with seeded_client(settings, wsi_path) as (client, fixture, _effective):
        response = client.get(_screening_url(fixture.inference_id))
        assert response.status_code == 200, response.text
        body = response.json()
        assert response.headers["Cache-Control"] == "private, no-cache"
        assert re.fullmatch(r'"sc1-[0-9a-f]{16}"', response.headers["ETag"])

        assert body["schema_version"] == "screening/1"
        assert body["inference_id"] == fixture.inference_id
        assert body["model_id"] == fixture.model_id
        assert body["language"] == "en"
        assert body["synthetic"] is True
        assert body["honesty_level"] == "SYNTHETIC-TESTED"

        prediction = body["prediction"]
        result_probabilities = prediction["confidence"]
        assert prediction["confidence_kind"] == "uncalibrated"
        assert prediction["raw_probabilities"] is None
        assert prediction["calibration"] is None
        assert prediction["band"] is None
        assert prediction["predicted_confidence"] == result_probabilities[prediction["predicted_class"]]
        assert prediction["class_names"] == ["LUAD", "LUSC"]
        assert prediction["class_display_names"] == {"LUAD": "LUAD", "LUSC": "LUSC"}
        assert prediction["class_display_unverified"] is False

        texts = load_safety_texts()
        assert body["scope_source"] == "safety_texts:scope_note"
        assert body["scope_text"] == texts.get("scope_note", "en", class_list="LUAD and LUSC")
        assert body["texts_version"] == texts.version and body["texts_sha256"] == texts.sha256

        assert body["heatmap"]["available"] is True and body["heatmap"]["reason"] is None
        assert body["heatmap"]["patch_count"] == fixture.patch_count
        assert body["heatmap"]["layers"][0] == "attention"
        assert body["pipeline_version"] and body["disclaimer"]
        assert scan_public_payload(body, url_fields=()) == []


# --------------------------------------------------------------------------- Task 2: sources, degradation, bands, ETag
def _result_path(effective: Settings, fixture: SyntheticInferenceFixture) -> Path:
    from wsi_ai.inference.results import INFERENCE_RESULT, inference_dir

    return inference_dir(effective.resolved_processed_dir, fixture.slide_id, fixture.inference_id) / INFERENCE_RESULT


def _read_result(effective: Settings, fixture: SyntheticInferenceFixture) -> dict[str, Any]:
    return json.loads(_result_path(effective, fixture).read_text(encoding="utf-8"))


def _graft_v0_task_block(card: dict[str, Any]) -> None:
    """Give the synthetic card the V0-shaped display names, VI review status and scope statement (research F3.1)."""
    v0_task = json.loads(V0_SHAPE_CARD.read_text(encoding="utf-8"))["task"]
    for key in ("class_display_names", "vi_status", "scope_statement"):
        card["task"][key] = v0_task[key]


class _TextsWithTaskKeys:
    """The served texts plus Phase 13 style ``tasks.<task_id>.*`` keys; everything else is delegated."""

    def __init__(self, task_id: str, *, vi_status: str = "UNVERIFIED", sha256: str | None = None) -> None:
        from wsi_ai.generation.safety_texts import load_safety_texts

        self._real = load_safety_texts()
        self._vi_status = vi_status
        self.sha256 = sha256 or self._real.sha256
        self.scope_key = f"tasks.{task_id}.scope"
        self._extra = {
            self.scope_key: {"en": "Task scope, English.", "vi": "Pham vi nhiem vu, tieng Viet."},
            f"tasks.{task_id}.class_display.LUAD": {"en": "Task LUAD name", "vi": "Ten LUAD theo nhiem vu"},
            f"tasks.{task_id}.class_display.LUSC": {"en": "Task LUSC name", "vi": "Ten LUSC theo nhiem vu"},
        }

    @property
    def version(self) -> str:
        return self._real.version

    def keys(self) -> tuple[str, ...]:
        return tuple(sorted({*self._real.keys(), *self._extra}))

    def get(self, key: str, lang: str, **variables: Any) -> str:
        if key in self._extra:
            return self._extra[key][lang]
        return self._real.get(key, lang, **variables)

    def review_status(self, lang: str) -> str:
        return "SOURCE" if lang == "en" else self._vi_status


def test_screening_calibrated_uses_model_confidence(settings: Settings, wsi_path: Path) -> None:
    from wsi_ai.inference.results import model_confidence

    with seeded_client(settings, wsi_path, calibrated=True) as (client, fixture, effective):
        response = client.get(_screening_url(fixture.inference_id))
        assert response.status_code == 200, response.text
        prediction = response.json()["prediction"]
        result = _read_result(effective, fixture)

        value, calibrated = model_confidence(result)
        assert calibrated is True
        assert prediction["confidence_kind"] == "calibrated"
        assert prediction["confidence"] == pytest.approx(result["calibrated_class_probabilities"])
        assert prediction["raw_probabilities"] == pytest.approx(result["class_probabilities"])
        assert prediction["predicted_confidence"] == pytest.approx(value)
        assert prediction["confidence"] != prediction["raw_probabilities"]
        assert prediction["calibration"] == {
            "method": "temperature",
            "temperature": pytest.approx(result["calibration"]["temperature"]),
            "source": "checkpoint",
        }


def test_screening_calibration_block_ignored_without_calibrated_probabilities(settings: Settings, wsi_path: Path) -> None:
    """model_confidence is the only test: a calibration echo without calibrated probabilities stays uncalibrated."""
    with seeded_client(settings, wsi_path, calibrated=True) as (client, fixture, effective):
        path = _result_path(effective, fixture)
        result = json.loads(path.read_text(encoding="utf-8"))
        result["calibrated_class_probabilities"] = None
        path.write_text(json.dumps(result), encoding="utf-8")

        prediction = client.get(_screening_url(fixture.inference_id)).json()["prediction"]
        assert prediction["confidence_kind"] == "uncalibrated"
        assert prediction["raw_probabilities"] is None and prediction["calibration"] is None
        assert prediction["confidence"] == pytest.approx(result["class_probabilities"])


def test_screening_scope_text_from_safety_texts(settings: Settings, wsi_path: Path) -> None:
    card_statement = {"en": "CARD STATEMENT must never be the scope", "vi": "CARD STATEMENT VI"}

    def edit(card: dict[str, Any]) -> None:
        card["task"]["scope_statement"] = card_statement

    with seeded_client(settings, wsi_path) as (client, fixture, effective):
        _rewrite_card(_model_dir(effective, fixture.model_id), edit)
        for lang, conjunction in (("en", " and "), ("vi", " và ")):
            response = client.get(_screening_url(fixture.inference_id, lang))
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["scope_text"] == _expected_scope(f"LUAD{conjunction}LUSC", lang)
            assert body["scope_source"] == "safety_texts:scope_note"
            assert "CARD STATEMENT" not in response.text
            assert body["model_card"]["available"] is True


def test_screening_scope_uses_v1_task_key_when_present(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path) as (client, fixture, effective):
        stub = _TextsWithTaskKeys("synthetic_fixture_task")
        client.app.state.screening_service.safety_texts = stub  # the object the route serves (D-10, D-23)
        for lang, scope, luad in (
            ("en", "Task scope, English.", "Task LUAD name"),
            ("vi", "Pham vi nhiem vu, tieng Viet.", "Ten LUAD theo nhiem vu"),
        ):
            body = client.get(_screening_url(fixture.inference_id, lang)).json()
            assert body["scope_source"] == "safety_texts:tasks.synthetic_fixture_task.scope"
            assert body["scope_text"] == scope
            assert body["prediction"]["class_display_names"]["LUAD"] == luad
            # the texts' VI review decides the unverified flag for names that come from the texts
            assert body["prediction"]["class_display_unverified"] is (lang == "vi")

        reviewed = _TextsWithTaskKeys("synthetic_fixture_task", vi_status="REVIEWED")
        client.app.state.screening_service.safety_texts = reviewed
        vi = client.get(_screening_url(fixture.inference_id, "vi")).json()
        assert vi["prediction"]["class_display_unverified"] is False

        # a task key for another task is not used
        other = _TextsWithTaskKeys("some_other_task")
        client.app.state.screening_service.safety_texts = other
        fallback = client.get(_screening_url(fixture.inference_id)).json()
        assert fallback["scope_source"] == "safety_texts:scope_note"
        assert fallback["prediction"]["class_display_names"] == {"LUAD": "LUAD", "LUSC": "LUSC"}


def test_screening_vi_class_names_unverified(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path) as (client, fixture, effective):
        _rewrite_card(_model_dir(effective, fixture.model_id), _graft_v0_task_block)

        vi = client.get(_screening_url(fixture.inference_id, "vi"))
        assert vi.status_code == 200, vi.text
        vi_prediction = vi.json()["prediction"]
        assert vi_prediction["class_display_unverified"] is True
        assert vi_prediction["class_display_names"] == {
            "LUAD": "Ung thư biểu mô tuyến phổi (LUAD)",
            "LUSC": "Ung thư biểu mô tế bào vảy phổi (LUSC)",
        }
        assert vi.json()["prediction"]["class_names"] == ["LUAD", "LUSC"]  # vi_review is never a class

        en = client.get(_screening_url(fixture.inference_id, "en")).json()["prediction"]
        assert en["class_display_unverified"] is False
        assert en["class_display_names"]["LUAD"] == "Lung adenocarcinoma (LUAD)"
        assert "Lung adenocarcinoma (LUAD) and Lung squamous cell carcinoma (LUSC)" in client.get(
            _screening_url(fixture.inference_id, "en")
        ).json()["scope_text"]

        def mark_reviewed(card: dict[str, Any]) -> None:
            card["task"]["vi_status"] = "REVIEWED"
            card["task"]["class_display_names"]["vi_review"] = "REVIEWED"

        _rewrite_card(_model_dir(effective, fixture.model_id), mark_reviewed)
        reviewed = client.get(_screening_url(fixture.inference_id, "vi")).json()["prediction"]
        assert reviewed["class_display_unverified"] is False


def test_screening_without_card(settings: Settings, wsi_path: Path) -> None:
    from wsi_ai.models.checkpoint import PROVENANCE_TRAINED

    with seeded_client(settings, wsi_path, card="missing") as (client, fixture, effective):
        response = client.get(_screening_url(fixture.inference_id))
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["model_card"] == {"available": False, "reason": "model_card_not_found", "summary": None}
        assert body["honesty_level"] == "SYNTHETIC-TESTED" and body["synthetic"] is True
        assert body["prediction"]["band"] is None

        # a non-synthetic model without a card has no honesty level (the UI shows UNKNOWN), never TRAINED-ON-REAL
        path = _result_path(effective, fixture)
        result = json.loads(path.read_text(encoding="utf-8"))
        result["model_provenance"] = PROVENANCE_TRAINED
        path.write_text(json.dumps(result), encoding="utf-8")
        unknown = client.get(_screening_url(fixture.inference_id)).json()
        assert unknown["synthetic"] is False
        assert unknown["honesty_level"] is None
        assert unknown["model_card"]["reason"] == "model_card_not_found"


def test_screening_invalid_card_degrades_not_fails(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path, card="invalid") as (client, fixture, _effective):
        response = client.get(_screening_url(fixture.inference_id))
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["model_card"] == {"available": False, "reason": "model_card_invalid", "summary": None}
        assert body["honesty_level"] == "SYNTHETIC-TESTED"


def test_screening_card_summary_is_projected(settings: Settings, wsi_path: Path) -> None:
    from wsi_ai.models.model_card import HELD_OUT_NOT_EVALUATED

    def edit(card: dict[str, Any]) -> None:
        card["cv_estimate"] = json.loads(V0_SHAPE_CARD.read_text(encoding="utf-8"))["cv_estimate"]

    with seeded_client(settings, wsi_path) as (client, fixture, effective):
        plain = client.get(_screening_url(fixture.inference_id)).json()["model_card"]
        assert plain["available"] is True and plain["reason"] is None
        assert plain["summary"]["held_out_test_text"] == HELD_OUT_NOT_EVALUATED
        assert plain["summary"]["cv_roc_auc"] is None
        assert plain["summary"]["calibration_method"] is None
        assert plain["summary"]["encoders"] and set(plain["summary"]["encoders"][0]) == {"encoder_id", "license", "note"}

        _rewrite_card(_model_dir(effective, fixture.model_id), edit)
        summary = client.get(_screening_url(fixture.inference_id)).json()["model_card"]["summary"]
        assert summary["cv_roc_auc"]["label"] == "model-selection estimate"
        assert summary["cv_roc_auc"]["mean"] == pytest.approx(0.7393518518518517)
        assert summary["cv_roc_auc"]["ci95"] == pytest.approx([0.6236093907542966, 0.8550943129494069])


def test_screening_heatmap_unavailable_reason(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path, write_attention=False) as (client, fixture, _effective):
        response = client.get(_screening_url(fixture.inference_id))
        assert response.status_code == 200, response.text
        heatmap = response.json()["heatmap"]
        assert heatmap == {
            "available": False,
            "reason": "attention_missing",
            "has_class_contribution": False,
            "layers": [],
            "patch_count": fixture.patch_count,
        }


def test_screening_etag_changes_when_card_replaced(settings: Settings, wsi_path: Path) -> None:
    def edit(card: dict[str, Any]) -> None:
        card["honesty_note"] = "Synthetic test fixture with random weights; edited."

    with seeded_client(settings, wsi_path) as (client, fixture, effective):
        url = _screening_url(fixture.inference_id, "en")
        first = client.get(url)
        assert first.status_code == 200
        etag_a = first.headers["ETag"]

        again = client.get(url, headers={"If-None-Match": etag_a})
        assert again.status_code == 304
        assert again.headers["ETag"] == etag_a and again.headers["Cache-Control"] == "private, no-cache"
        assert again.content == b""

        vi = client.get(_screening_url(fixture.inference_id, "vi"))
        assert vi.headers["ETag"] != etag_a

        _rewrite_card(_model_dir(effective, fixture.model_id), edit)
        replaced = client.get(url, headers={"If-None-Match": etag_a})
        assert replaced.status_code == 200
        etag_b = replaced.headers["ETag"]
        assert etag_b != etag_a
        assert client.get(url, headers={"If-None-Match": etag_b}).status_code == 304

        # swapping the served texts changes it too
        client.app.state.screening_service.safety_texts = _TextsWithTaskKeys("t", sha256="0" * 16)
        swapped = client.get(url, headers={"If-None-Match": etag_b})
        assert swapped.status_code == 200 and swapped.headers["ETag"] not in (etag_a, etag_b)

        # no card at all: the etag hashes "none", and stays stable
        (_model_dir(effective, fixture.model_id) / "model_card.json").unlink()
        none_a = client.get(url)
        assert none_a.status_code == 200 and none_a.headers["ETag"] != swapped.headers["ETag"]
        assert client.get(url).headers["ETag"] == none_a.headers["ETag"]


def test_screening_band_only_with_card_thresholds(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path) as (client, fixture, effective):
        url = _screening_url(fixture.inference_id)
        baseline = client.get(url).json()["prediction"]
        assert baseline["band"] is None
        value = baseline["predicted_confidence"]

        def top_level(bands: Any) -> Any:
            def edit(card: dict[str, Any]) -> None:
                card["confidence_bands"] = bands

            return edit

        directory = _model_dir(effective, fixture.model_id)
        _rewrite_card(directory, top_level([{"label": "low", "min": 0}, {"label": "high", "min": value - 0.01}]))
        assert client.get(url).json()["prediction"]["band"] == "high"

        _rewrite_card(directory, top_level([{"label": "low", "min": 0}, {"label": "high", "min": value + 0.01}]))
        assert client.get(url).json()["prediction"]["band"] == "low"

        # thresholds above the confidence leave the band unset rather than inventing one
        _rewrite_card(directory, top_level([{"label": "high", "min": value + 0.01}]))
        assert client.get(url).json()["prediction"]["band"] is None

        # entries that are not {label: low|moderate|high, min: number} are ignored
        _rewrite_card(directory, top_level([{"label": "severe", "min": 0}, {"label": "low"}, "high", {"min": 0}]))
        assert client.get(url).json()["prediction"]["band"] is None

        # calibration.confidence_bands is the second location; the top level wins when both are present
        def nested(card: dict[str, Any]) -> None:
            card["confidence_bands"] = None
            card["calibration"] = {"confidence_bands": [{"label": "moderate", "min": 0.0}]}

        _rewrite_card(directory, nested)
        assert client.get(url).json()["prediction"]["band"] == "moderate"


def test_screening_stale_and_hidden(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path) as (client, fixture, _effective):
        url = _screening_url(fixture.inference_id)
        fresh = client.get(url)
        assert fresh.status_code == 200
        os.utime(wsi_path, ns=(1, 1))
        stale = client.get(url, headers={"If-None-Match": fresh.headers["ETag"]})
        assert stale.status_code == 409
        assert _error(stale)["code"] == "stale_inference"
        assert str(wsi_path) not in stale.text

    with seeded_client(settings, wsi_path, allow_synthetic=False) as (client, fixture, _effective):
        os.utime(wsi_path, ns=(1, 1))  # also stale: a 409 would reveal that the hidden result exists
        hidden = client.get(_screening_url(fixture.inference_id), headers={"If-None-Match": '"sc1-0"'})
        assert hidden.status_code == 404
        assert _error(hidden)["code"] == "model_unavailable"


def test_screening_rejects_bad_ids_and_languages(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path) as (client, fixture, _effective):
        for bad in ("inf_" + "0" * 16, "not-an-id", "inf_../../x"):
            response = client.get(_screening_url(bad))
            assert response.status_code == 404, bad
            assert _error(response)["code"] == "inference_not_found"
        assert client.get(_screening_url(fixture.inference_id, "fr")).status_code == 422
