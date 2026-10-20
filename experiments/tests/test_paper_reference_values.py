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


@pytest.fixture(scope="module")
def reference() -> dict:
    with _PATH.open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def test_paper_reference_values_schema_pages_and_row_count(reference: dict) -> None:
    assert reference["schema"] == "paper-reference-values/1.0"
    assert reference["source"] == "docs/s44163-026-01492-w.pdf"
    assert "pdftotext" in reference["verified_with"]
    assert reference["verified_at"]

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
