"""Pre-registration template and protocol validator (EVL-03; D-36, D-37)."""

from __future__ import annotations

import hashlib

import pytest
import yaml
from wsi_ai.evaluation.protocol import (
    PROTOCOL_SCHEMA,
    REQUIRED_KEYS,
    ProtocolError,
    load_protocol,
    protocol_file_sha256,
    validate_protocol,
)
from wsi_ai.runtime.paths import eval_protocol_path


def _template() -> dict:
    return yaml.safe_load(eval_protocol_path().read_text(encoding="utf-8"))


def _frozen() -> dict:
    data = _template()
    data["status"] = "frozen"
    data["task_id"] = "task_x"
    data["cohort_id"] = "cohort_x"
    data["label_csv_sha256"] = "ab" * 32
    return data


def test_template_validates_as_template() -> None:
    data = _template()
    assert validate_protocol(data, require_frozen=False) == []
    assert data["schema"] == PROTOCOL_SCHEMA == "eval-protocol/1.0"
    assert data["status"] == "template"


def test_protocol_sha_is_file_bytes(tmp_path) -> None:
    path = eval_protocol_path()
    assert protocol_file_sha256() == hashlib.sha256(path.read_bytes()).hexdigest()
    copy = tmp_path / "eval_protocol.yaml"
    copy.write_bytes(path.read_bytes() + b"# one extra comment line\n")
    assert yaml.safe_load(copy.read_text()) == _template()
    assert protocol_file_sha256(copy) != protocol_file_sha256()
    same = tmp_path / "same.yaml"
    same.write_bytes(path.read_bytes())
    assert protocol_file_sha256(same) == protocol_file_sha256()


def test_default_load_refuses_template_and_reports_missing_keys() -> None:
    with pytest.raises(ProtocolError) as info:
        load_protocol()
    text = " ".join(info.value.problems)
    for name in ("status", "task_id", "cohort_id", "label_csv_sha256"):
        assert name in text
    problems = validate_protocol({}, require_frozen=False)
    for key in REQUIRED_KEYS:
        assert any(p.startswith(f"{key}:") for p in problems), key
    ok = _template()
    assert ok["amendments"] == []
    assert validate_protocol(ok, require_frozen=False) == []
    assert validate_protocol(ok, require_frozen=True) != []
    assert load_protocol(require_frozen=False)["status"] == "template"


def test_template_values_match_R10_R11_evaluation() -> None:
    d = _template()
    assert d["primary_metric"] == "cv_roc_auc"
    cv = d["cv"]
    assert (cv["grouping"], cv["n_folds"], cv["n_repeats"], cv["seed"]) == ("site", 5, 3, 1337)
    assert cv["fold_columns"] == ["fold", None, None]
    assert d["alpha"] == 0.05
    assert d["multiplicity"] == {"method": "holm", "family": ["H1", "H2", "H3"]}
    assert d["bootstrap"] == {"B": 10000, "seed": 1337, "method": "percentile"}
    assert d["ece_bins"] == {"equal_mass": 5, "equal_width": 10}
    cal = d["calibration"]
    assert cal["method"] == "temperature" and cal["fitted_on"] == "pooled_oof_logits"
    assert cal["never_fit_on_test"] is True
    assert d["lr_selection"]["grid"] == [1e-4, 5e-4]
    assert d["test"]["policy"] == "locked_until_phase16"
    assert d["deployed_variant"] == "V4"
    assert d["training_defaults"] == "train_paper_defaults.yaml"


def test_validate_protocol_problem_order_stable() -> None:
    bad = _template()
    bad["alpha"] = 2
    bad["primary_metric"] = "acc"
    bad["bootstrap"]["B"] = 10
    bad["multiplicity"]["family"] = ["H4"]
    first = validate_protocol(bad, require_frozen=True)
    reordered = dict(reversed(list(bad.items())))
    assert validate_protocol(reordered, require_frozen=True) == first
    assert first == sorted(first)
    assert any("family" in p for p in first)
    ok = _template()
    ok["multiplicity"]["family"] = ["H3", "H1"]
    assert validate_protocol(ok, require_frozen=False) == []


def test_frozen_protocol_accepted(tmp_path) -> None:
    path = tmp_path / "frozen.yaml"
    path.write_text(yaml.safe_dump(_frozen()), encoding="utf-8")
    assert load_protocol(path)["status"] == "frozen"
    bad = _frozen()
    bad["label_csv_sha256"] = "xyz"
    assert any("label_csv_sha256" in p for p in validate_protocol(bad, require_frozen=True))


def test_unhashable_family_entry_reported_not_raised() -> None:
    data = _template()
    data["multiplicity"]["family"] = [["H1"], "H2"]
    problems = validate_protocol(data, require_frozen=False)
    assert any("multiplicity.family" in p for p in problems)
