"""Schema and transcription checks for ``experiments/configs/paper_reference_values.yaml`` (16-09, D-31).

The file holds the paper's public Table 3-5 and per-class AUC/AUPRC values, every one labelled not comparable to
our WSI results. The tests read it with ``yaml.safe_load`` only and pin the labels, the pages and the
transcribed values.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

_PATH = Path(__file__).resolve().parents[1] / "configs" / "paper_reference_values.yaml"

_MODALITY = "2-D CT, 4 classes"
_PROTOCOL_NOTE = "5-fold CV; 'test' and validation conflated (PAPER.md P3)"
_CONFIG_NOTE = (
    "the best Table-3 rows use different optimiser/lr/batch settings, although p. 15 claims one configuration "
    "and Table 4 a unified lr 1e-4 / batch 16"
)
_PAGES = {"table3": 16, "table4": 17, "table5": 19, "per_class_auc": 17, "per_class_auprc": 18}
_SECTIONS = tuple(_PAGES)
_TABLE3_MODELS = ("AGDPF-Net", "Swin Transformer", "ConvNeXt-Tiny", "ResNet50 + MobileNetV2", "ResNet50")

# Best Table 3 row per model by test accuracy (16-CONTEXT "Reference values"): model, optimiser, lr, batch, train, test.
_BEST_TABLE3 = (
    ("AGDPF-Net", "AdamW", 1e-4, 16, 98.99, 98.67),
    ("Swin Transformer", "AdamW", 1e-4, 16, 98.57, 98.38),
    ("ConvNeXt-Tiny", "AdamW", 1e-4, 32, 98.17, 97.82),
    ("ResNet50 + MobileNetV2", "AdamW", 1e-4, 32, 95.80, 95.43),
    ("ResNet50", "AdamW", 1e-5, 16, 95.38, 95.02),
)


@pytest.fixture(scope="module")
def reference() -> dict:
    with _PATH.open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def test_paper_reference_values_schema_pages_and_row_count(reference: dict) -> None:
    assert reference["schema"] == "paper-reference-values/1.0"
    assert reference["source"] == "docs/s44163-026-01492-w.pdf"
    assert "pdftotext" in reference["verified_with"]
    assert reference["verified_at"]

    table3 = reference["table3"]
    assert len(table3) == 45
    for model in _TABLE3_MODELS:
        assert sum(1 for row in table3 if row["model"] == model) == 9, model
    for row in table3:
        for key in ("optimizer", "learning_rate", "batch_size", "train_accuracy", "test_accuracy"):
            assert key in row, (row["model"], key)

    assert len(reference["table4"]) == 4
    assert len(reference["table5"]) == 4
    assert len(reference["per_class_auc"]) == 4
    assert len(reference["per_class_auprc"]) == 4

    for section in _SECTIONS:
        for entry in reference.get(section, []):
            where = f"{section}: {entry.get('model')}"
            assert entry["page"] == _PAGES[section], where
            assert entry["modality"] == _MODALITY, where
            assert entry["protocol_note"] == _PROTOCOL_NOTE, where
            assert entry["comparable"] is False, where
            if section in ("table3", "table4"):
                assert entry["config_note"] == _CONFIG_NOTE, where

    for entry in reference["table4"]:
        for key in ("model", "cv_accuracy_mean", "cv_accuracy_sd", "delta", "ci95", "welch_p", "holm_p", "cohens_d"):
            assert key in entry, key
        assert len(entry["ci95"]) == 2
    for entry in reference["table5"]:
        assert {"model", "accuracy", "f1"} <= set(entry)

    text = _PATH.read_text(encoding="utf-8")
    assert "comparable: true" not in text


@pytest.mark.parametrize(("model", "optimizer", "lr", "batch", "train", "test"), _BEST_TABLE3)
def test_paper_reference_best_table3_row_per_model(
    reference: dict, model: str, optimizer: str, lr: float, batch: int, train: float, test: float
) -> None:
    rows = [row for row in reference["table3"] if row["model"] == model]
    best = max(rows, key=lambda row: row["test_accuracy"])
    assert (best["optimizer"], best["learning_rate"], best["batch_size"]) == (optimizer, lr, batch)
    assert (best["train_accuracy"], best["test_accuracy"]) == (train, test)
    assert sum(1 for row in rows if row["test_accuracy"] == test) == 1


def test_paper_reference_best_rows_match_context(reference: dict) -> None:
    swin = next(row for row in reference["table4"] if row["model"] == "Swin Transformer")
    assert (swin["proposed_cv_accuracy_mean"], swin["proposed_cv_accuracy_sd"]) == (98.74, 0.19)
    assert (swin["cv_accuracy_mean"], swin["cv_accuracy_sd"], swin["delta"]) == (98.32, 0.24, 0.42)
    assert (swin["welch_p"], swin["holm_p"], swin["cohens_d"]) == (0.01638, 0.01638, 1.94)
    others = {row["model"]: (row["cv_accuracy_mean"], row["cv_accuracy_sd"]) for row in reference["table4"]}
    assert others["ConvNeXt-Tiny"] == (97.36, 0.27)
    assert others["ResNet50 + MobileNetV2"] == (94.20, 0.32)
    assert others["ResNet50"] == (94.01, 0.34)

    table5 = [(row["accuracy"], row["f1"]) for row in reference["table5"]]
    assert table5 == [(96.85, 96.40), (97.42, 96.98), (97.88, 97.45), (98.67, 98.21)]
    assert [row["auc"] for row in reference["per_class_auc"]] == [1.0000, 0.9999, 0.9993, 0.9989]
    assert [row["auprc"] for row in reference["per_class_auprc"]] == [1.0000, 0.9959, 0.9993, 0.9953]
