"""Classification metrics and device policy."""

from __future__ import annotations

import numpy as np
import pytest
import torch
from wsi_ai.evaluation.metrics import binary_auroc, classification_metrics
from wsi_ai.runtime.device import (
    DeviceUnavailableError,
    PrecisionError,
    is_cuda_oom,
    resolve_device,
    resolve_precision,
)

NAMES = ["a", "b", "c"]


class TestMetrics:
    def test_perfect(self):
        y = np.array([0, 1, 2, 1])
        prob = np.eye(3)[y] * 0.9 + 0.1 / 3
        m = classification_metrics(y, prob, NAMES)
        assert m["accuracy"] == 1.0
        assert m["macro_f1"] == 1.0
        assert m["macro_auroc"] == 1.0
        assert m["confusion_matrix"] == [[1, 0, 0], [0, 2, 0], [0, 0, 1]]

    def test_known_confusion_and_f1(self):
        y = np.array([0, 0, 1, 1, 2, 2])
        pred = np.array([0, 1, 1, 1, 0, 2])
        prob = np.eye(3)[pred]
        m = classification_metrics(y, prob, NAMES)
        assert m["confusion_matrix"] == [[1, 1, 0], [0, 2, 0], [1, 0, 1]]
        per = {c["class_name"]: c for c in m["per_class"]}
        assert per["a"]["precision"] == pytest.approx(0.5)
        assert per["b"]["recall"] == pytest.approx(1.0)
        assert per["b"]["precision"] == pytest.approx(2 / 3)
        f1 = [0.5, 0.8, 2 / 3]
        assert m["macro_f1"] == pytest.approx(np.mean(f1))
        assert m["accuracy"] == pytest.approx(4 / 6)

    def test_auroc_with_ties(self):
        auc, reason = binary_auroc(np.array([0, 0, 1, 1]), np.array([0.1, 0.4, 0.35, 0.8]))
        assert reason is None and auc == pytest.approx(0.75)
        auc_tie, _ = binary_auroc(np.array([0, 1]), np.array([0.5, 0.5]))
        assert auc_tie == pytest.approx(0.5)

    def test_auroc_undefined_is_not_fabricated(self):
        y = np.array([0, 0, 1, 1])  # class "c" absent
        prob = np.array([[0.8, 0.1, 0.1], [0.6, 0.3, 0.1], [0.2, 0.7, 0.1], [0.3, 0.6, 0.1]])
        m = classification_metrics(y, prob, NAMES)
        c = m["per_class"][2]
        assert c["auroc"] is None and c["auroc_undefined_reason"] == "no positive samples"
        assert c["recall"] is None and c["f1"] is None
        assert m["macro_f1_classes"] == ["a", "b"]
        assert m["macro_auroc_classes"] == ["a", "b"]

    def test_shape_validation(self):
        with pytest.raises(ValueError):
            classification_metrics([0, 1], np.zeros((2, 2)), NAMES)

    def test_empty(self):
        assert classification_metrics([], np.zeros((0, 3)), NAMES)["accuracy"] is None


class TestDevice:
    def test_cpu(self):
        d = resolve_device("cpu")
        assert d.device == "cpu" and not d.is_cuda

    def test_explicit_cuda_never_silently_falls_back(self, monkeypatch):
        monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
        with pytest.raises(DeviceUnavailableError, match="explicitly requested"):
            resolve_device("cuda")

    def test_auto_fallback_is_reported(self, monkeypatch):
        monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
        d = resolve_device("auto")
        assert d.device == "cpu" and d.fallback_reason

    def test_unknown_device(self):
        with pytest.raises(DeviceUnavailableError):
            resolve_device("tpu")

    def test_precision_policy_on_cpu(self):
        cpu = resolve_device("cpu")
        assert resolve_precision("auto", cpu) == (None, "fp32")
        with pytest.raises(PrecisionError):
            resolve_precision("fp16", cpu)

    def test_oom_detection(self):
        assert is_cuda_oom(torch.cuda.OutOfMemoryError("CUDA out of memory. Tried to allocate"))
        assert is_cuda_oom(RuntimeError("CUDA error: out of memory"))
        assert not is_cuda_oom(ValueError("bad"))

    @pytest.mark.skipif(not torch.cuda.is_available(), reason="CUDA not available")
    def test_cuda_resolution(self):
        d = resolve_device("auto")
        assert d.is_cuda and d.total_memory_bytes and d.fallback_reason is None
        assert resolve_precision("auto", d)[1] == "fp16-autocast"

