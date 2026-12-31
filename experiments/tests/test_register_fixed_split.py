"""The fixed-split ABMIL registration on a small synthetic world (random weights; nothing here is performance)."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

import numpy as np
import pytest
import register_fixed_split as reg
import torch
from wsi_ai.models import model_card as mc
from wsi_ai.models.checkpoint import load_checkpoint


class KaggleHead(torch.nn.Module):
    """The head of the comparison notebook: per-class attention (one map here) times per-patch class scores."""

    def __init__(self) -> None:
        super().__init__()
        self.v, self.u = torch.nn.Linear(256, 128), torch.nn.Linear(256, 128)
        self.att, self.classifier = torch.nn.Linear(128, 1), torch.nn.Linear(256, 2)

    def forward(self, h: torch.Tensor) -> torch.Tensor:
        a = self.att(torch.tanh(self.v(h)) * torch.sigmoid(self.u(h))).softmax(dim=0)
        return (a * self.classifier(h)).sum(0)


class KaggleABMIL(torch.nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.instance_encoder = torch.nn.Sequential(torch.nn.Linear(1024, 256), torch.nn.ReLU(), torch.nn.Dropout(0.25))
        self.head = KaggleHead()

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.head(self.instance_encoder(x))


def _dump(path: Path, payload: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload))
    return path


def _csv(path: Path, rows: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as handle:
        writer = csv.DictWriter(handle, list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return path


@pytest.fixture
def world(tmp_path: Path) -> dict:
    torch.manual_seed(0)
    net = KaggleABMIL().eval()
    best = tmp_path / "train" / "abmil" / "model" / "best.pt"
    best.parent.mkdir(parents=True)
    torch.save({"model": net.state_dict(), "classes": ["LUAD", "LUSC"], "epoch": 3, "extraction_id": "x",
                "config": {"input_dim": 1024, "num_classes": 2, "d_model": 256, "attention_dim": 128, "dropout": 0.25}}, best)
    _dump(tmp_path / "train" / "locked_models.json", {
        "protocol_sha256": "a" * 64, "torch": "2.11.0",
        "models": {"abmil": {"best_epoch": 3, "checkpoint_sha256": hashlib.sha256(best.read_bytes()).hexdigest()}}})
    test_rows = [{"key": f"t{i}", "y": i % 2, "p_abmil": 0.9 if i % 2 else 0.1} for i in range(12)]
    test_rows[0]["p_abmil"] = 0.95  # one wrong call
    _csv(tmp_path / "test" / "test_predictions.csv", test_rows)
    auc = reg.binary_auroc(np.array([r["y"] for r in test_rows]), np.array([r["p_abmil"] for r in test_rows]))[0]
    _dump(tmp_path / "test" / "comparison.json", {"protocol_sha256": "a" * 64, "models": {"abmil": {
        "roc_auc": auc, "roc_auc_ci95": [0.5, 1.0], "by_hospital": {"h8": {"n": 6, "roc_auc": 0.9}, "h9": {"n": 6, "roc_auc": 0.8}}}}})
    _csv(tmp_path / "slides.csv", [
        {"key": f"{s}{i}", "hospital": h, "split": s, "label": ("LUAD", "LUSC")[i % 2], "usable": "True"}
        for s, hs, n in (("train", ("h1", "h2"), 8), ("validation", ("h3",), 4), ("test", ("h8", "h9"), 12))
        for i in range(n) for h in (hs[i % len(hs)],)])
    metric = {"mean": 0.9, "sd": 0.05, "ci95": [0.8, 0.95], "ci_method": "corrected_repeated_cv_t"}
    _dump(tmp_path / "cv.json", {"variant": "P1", "n_units_completed": 15, "test_access_count": 0, "metrics": {"roc_auc": metric}})
    rng = np.random.default_rng(0)
    slides = [{"y": i % 2, "logits": [0.0, float((i % 2 * 2 - 1) * 1.5 + rng.normal(0, 2))], "patches": 5,
               "similarity": 0.1, "possibly_seen": i >= 40} for i in range(44)]
    _dump(tmp_path / "check.json", {"schema": "fixed-split-app-check/1", "slides": slides})
    argv = ["--train-run", tmp_path / "train", "--test-run", tmp_path / "test", "--slides", tmp_path / "slides.csv",
            "--cv-summary", tmp_path / "cv.json", "--app-check", tmp_path / "check.json", "--models-dir", tmp_path / "models"]
    return {"root": tmp_path, "net": net, "best": best, "argv": [str(a) for a in argv]}


def test_renamed_weights_are_the_same_function(world: dict) -> None:
    x = torch.randn(50, 1024)
    with torch.no_grad():
        ours = reg.load_fixed_split_model(world["best"])(x, 16).logits
        assert torch.allclose(ours, world["net"](x), atol=1e-5)


def test_registers_a_valid_default_model_once(world: dict, capsys) -> None:
    assert reg.main(world["argv"]) == 0
    directory = world["root"] / "models" / reg.MODEL_ID
    contract, _ = load_checkpoint(directory)
    card = mc.load_model_card(directory)
    assert card is not None and card["deployment"]["status"] == "deployed"
    assert contract.calibration["n_predictions"] == 40  # the four possibly seen slides are left out
    assert card["held_out_test"]["test_access_count"] == 2
    assert card["license_notice"] == mc.LICENSE_NOTICE_OWKIN_NC
    assert reg.main(world["argv"]) == 3


def test_dry_run_writes_nothing(world: dict, capsys) -> None:
    assert reg.main([*world["argv"], "--dry-run"]) == 0
    assert not (world["root"] / "models").exists()


def test_refuses_weights_that_are_not_the_locked_ones(world: dict, capsys) -> None:
    locked = world["root"] / "train" / "locked_models.json"
    locked.write_text(locked.read_text().replace(hashlib.sha256(world["best"].read_bytes()).hexdigest(), "0" * 64))
    assert reg.main(world["argv"]) == 7
    assert "not the locked ABMIL checkpoint" in capsys.readouterr().err


@pytest.mark.parametrize("change, message", [
    (lambda c: c["protocol"].pop("fixed_split"), "protocol.fixed_split"),
    (lambda c: c["deployment"].update(variant_id="V4"), "variant_id must be 'P1'"),
    (lambda c: c["deployment"].update(selected_by="best_score"), "protocol.refit is required"),
    (lambda c: c["held_out_test"].update(member_weights_sha256_prefix="0" * 12), "member_weights_sha256_prefix"),
])
def test_card_rules_refuse(world: dict, capsys, change, message: str) -> None:
    assert reg.main(world["argv"]) == 0
    directory = world["root"] / "models" / reg.MODEL_ID
    contract, _ = load_checkpoint(directory)
    card = json.loads((directory / mc.MODEL_CARD_FILE).read_text())
    change(card)
    assert any(message in e for e in mc.validate_model_card(card, contract=contract))
