"""Protocol freeze, pilot-G lr rule and amendment v2 (07-10; D-11, D-12, D-18).

Every file lives under ``tmp_path``; the repository's own ``eval_protocol.yaml`` is never touched. The
task and cohort values are SYNTHETIC and shaped like the real ones; nothing here is evidence of performance.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest
import yaml
from wsi_ai.evaluation.protocol import (
    FROZEN_HEADER,
    FROZEN_HEADER_V3,
    PILOT_G_SCHEMA,
    REFIT_AMENDMENT_REASON,
    SHARED_HPARAMS_SCHEMA,
    ProtocolError,
    check_amendment,
    check_protocol_chain,
    check_refit_amendment,
    check_shared_hparams,
    check_training_defaults,
    load_protocol,
    protocol_file_sha256,
    protocol_refit_block,
    record_pilot_g,
    record_refit_rule,
    select_learning_rate,
    validate_protocol,
    write_frozen_v1,
)
from wsi_ai.evaluation.refit_rule import canonical_refit_block
from wsi_ai.runtime.paths import experiments_configs_dir
from wsi_ai.tasks.splits import PATIENT_SENSITIVITY_CV_5X3, SITE_CV_5X3, CVConfig
from wsi_ai.tasks.task_config import TaskConfig

TEMPLATE = Path(__file__).parent / "fixtures" / "eval_protocol_template.yaml"
COHORT_ID = "coh_" + "0123456789abcdef"
LABEL_SHA = "ab" * 32
SPLIT_SHA = "c1" * 32
TEST_SHA = "d2" * 32
RUN_ID = "20261016-0900_pilot_g_v0_abcd1234"
CV_RUN_ID = "20261017-1000_cv_v0_5x3_beef5678"
LR_SELECTION = {
    "grid": [1.0e-4, 5.0e-4], "variant": "V0", "repeat": 0, "metric": "mean_fold_roc_auc",
    "tie_tolerance_auc": 0.005, "tie_break": "lower_lr",
}


def _task(*, synthetic: bool = False) -> TaskConfig:
    return TaskConfig(
        task_id="tcga_nsclc_luad_lusc", task_name="Synthetic LUAD vs LUSC",
        label_mapping={"LUAD": 0, "LUSC": 1},
        extra={"dataset": {"cohort_id": COHORT_ID, "label_csv_sha256": LABEL_SHA, "synthetic": synthetic}},
    )


def _world(tmp_path: Path) -> tuple[Path, Path]:
    protocol = tmp_path / "eval_protocol.yaml"
    protocol.write_bytes(TEMPLATE.read_bytes())
    defaults = tmp_path / "train_paper_defaults.yaml"
    defaults.write_bytes((experiments_configs_dir() / "train_paper_defaults.yaml").read_bytes())
    return protocol, defaults


def _frozen_v1(tmp_path: Path) -> tuple[Path, Path]:
    protocol, defaults = _world(tmp_path)
    write_frozen_v1(protocol, task=_task(), training_defaults_path=defaults)
    return protocol, defaults


def _pilot_dir(tmp_path: Path, protocol: Path, *, chosen_lr: float = 1.0e-4, protocol_bytes: bytes | None = None,
               extra: dict | None = None) -> Path:
    run = tmp_path / "runs" / RUN_ID
    run.mkdir(parents=True)
    (run / "eval_protocol.yaml").write_bytes(protocol.read_bytes() if protocol_bytes is None else protocol_bytes)
    summary = {
        "schema": PILOT_G_SCHEMA, "run_id": RUN_ID, "chosen_lr": chosen_lr, "tie": True,
        "cv_split_sha256": SPLIT_SHA, "test_set_sha256": TEST_SHA,
    }
    summary.update(extra or {})
    (run / "pilot_g.json").write_text(json.dumps(summary, indent=2) + "\n")
    return run


def _load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# write_frozen_v1 (D-11, C-01)
# --------------------------------------------------------------------------- #
def test_frozen_v1_required_keys(tmp_path):
    protocol, defaults = _world(tmp_path)
    template = _load(protocol)
    sha = write_frozen_v1(protocol, task=_task(), training_defaults_path=defaults)
    assert sha == protocol_file_sha256(protocol) == hashlib.sha256(protocol.read_bytes()).hexdigest()
    assert protocol.read_text().startswith(FROZEN_HEADER)

    v1 = load_protocol(protocol, require_frozen=True)  # passes the fail-closed loader
    assert v1["schema"] == "eval-protocol/1.0" and v1["status"] == "frozen" and v1["protocol_version"] == 1
    assert (v1["task_id"], v1["cohort_id"], v1["label_csv_sha256"]) == ("tcga_nsclc_luad_lusc", COHORT_ID, LABEL_SHA)
    assert v1["test"]["lock_key"] == "test_set_sha256"
    assert v1["training_defaults_sha256"] == hashlib.sha256(defaults.read_bytes()).hexdigest()
    assert v1["repeat_index_base"] == 0 and "repeat_index_base" not in v1["cv"]
    assert "sensitivity" in v1["cv"]
    assert v1["amendments"] == [] and v1["shared_hparams"]["learning_rate"] is None
    # nothing but the documented keys changed relative to the template; cv is untouched
    assert v1["cv"] == template["cv"]
    changed = {k for k in set(v1) | set(template) if v1.get(k) != template.get(k)}
    assert changed == {"status", "task_id", "cohort_id", "label_csv_sha256", "training_defaults_sha256",
                       "repeat_index_base"}
    assert CVConfig.from_protocol_cv(v1["cv"]) == SITE_CV_5X3
    assert CVConfig.from_protocol_cv(v1["cv"], sensitivity=True) == PATIENT_SENSITIVITY_CV_5X3

    with pytest.raises(ProtocolError):  # re-freezing a frozen file is refused
        write_frozen_v1(protocol, task=_task(), training_defaults_path=defaults)
    assert protocol_file_sha256(protocol) == sha  # and the file is untouched


def test_write_frozen_v1_refuses_bad_inputs(tmp_path):
    protocol, defaults = _world(tmp_path)
    before = protocol.read_bytes()
    no_dataset = TaskConfig(task_id="t_x", task_name="x", label_mapping={"a": 0, "b": 1})
    bad_sha = TaskConfig(task_id="t_x", task_name="x", label_mapping={"a": 0, "b": 1},
                         extra={"dataset": {"cohort_id": COHORT_ID, "label_csv_sha256": "nothex"}})
    for task in (no_dataset, bad_sha):
        with pytest.raises(ProtocolError):
            write_frozen_v1(protocol, task=task, training_defaults_path=defaults)
    with pytest.raises(ProtocolError):  # defaults file must be the one the protocol names
        write_frozen_v1(protocol, task=_task(), training_defaults_path=tmp_path / "other.yaml")
    drifted = _load(protocol)
    drifted["cv"]["n_folds"] = 4  # a real cohort must keep SITE_CV_5X3 field for field
    protocol.write_text(yaml.safe_dump(drifted, sort_keys=False))
    with pytest.raises(ProtocolError):
        write_frozen_v1(protocol, task=_task(), training_defaults_path=defaults)
    assert before != protocol.read_bytes()  # only our own drift edit, nothing written by write_frozen_v1
    assert _load(protocol)["status"] == "template"
    assert not list(tmp_path.glob("*.tmp*"))


# --------------------------------------------------------------------------- #
# select_learning_rate (D-18)
# --------------------------------------------------------------------------- #
def _aucs(mean: float, n: int = 5) -> list[float]:
    return [mean] * n


def test_select_learning_rate_rule_and_tie_boundary():
    out = select_learning_rate(LR_SELECTION, {1.0e-4: _aucs(0.900), 5.0e-4: _aucs(0.905)})
    assert out["chosen_lr"] == 1.0e-4 and out["tie"] is True and out["delta"] == pytest.approx(0.005)
    assert set(out["per_lr"]) == {"0.0001", "0.0005"} and out["rule"]
    assert out["per_lr"]["0.0005"] == {
        "fold_auc": _aucs(0.905), "mean": pytest.approx(0.905), "n_defined": 5, "n_undefined": 0,
    }

    out = select_learning_rate(LR_SELECTION, {1.0e-4: _aucs(0.900), 5.0e-4: _aucs(0.9051)})
    assert out["chosen_lr"] == 5.0e-4 and out["tie"] is False
    out = select_learning_rate(LR_SELECTION, {1.0e-4: _aucs(0.93), 5.0e-4: _aucs(0.90)})
    assert out["chosen_lr"] == 1.0e-4 and out["tie"] is False  # higher mean wins when it is the lower lr


def test_select_learning_rate_undefined_folds_excluded_and_counted():
    folds = {1.0e-4: [0.9, None, 0.9, float("nan"), 0.9], 5.0e-4: _aucs(0.95)}
    out = select_learning_rate(LR_SELECTION, folds)
    assert out["per_lr"]["0.0001"]["n_defined"] == 3 and out["per_lr"]["0.0001"]["n_undefined"] == 2
    assert out["per_lr"]["0.0001"]["mean"] == pytest.approx(0.9)
    assert out["chosen_lr"] == 5.0e-4
    with pytest.raises(ProtocolError):
        select_learning_rate(LR_SELECTION, {1.0e-4: [None] * 5, 5.0e-4: _aucs(0.9)})
    with pytest.raises(ProtocolError):  # a grid value without results is not silently skipped
        select_learning_rate(LR_SELECTION, {1.0e-4: _aucs(0.9)})


# --------------------------------------------------------------------------- #
# check_amendment (D-12)
# --------------------------------------------------------------------------- #
def _v2_from(v1: dict, *, lr: float = 1.0e-4) -> dict:
    v2 = copy.deepcopy(v1)
    v2["protocol_version"] = 2
    v2["shared_hparams"] = {**v1["shared_hparams"], "learning_rate": lr, "pilot_run_id": RUN_ID,
                            "pilot_summary_sha256": "e3" * 32}
    v2["amendments"] = [{
        "from_version": 1, "from_sha256": "f4" * 32, "changed_keys": ["shared_hparams"],
        "reason": "record pilot-G outcome under the pre-registered lr_selection rule",
        "pilot_run_id": RUN_ID, "cv_split_sha256": SPLIT_SHA, "test_set_sha256": TEST_SHA,
        "recorded_at": "2026-10-16T09:00:00Z",
    }]
    return v2


def test_check_amendment_allows_only_shared_hparams(tmp_path):
    protocol, _ = _frozen_v1(tmp_path)
    v1 = _load(protocol)
    assert check_amendment(v1, _v2_from(v1)) == []

    for key, value in (("alpha", 0.01), ("primary_metric", "cv_accuracy"), ("cv", {**v1["cv"], "seed": 7})):
        changed = {**_v2_from(v1), key: value}
        assert f"{key}: changed" in check_amendment(v1, changed)
    renamed = _v2_from(v1)
    del renamed["ece_bins"]
    assert "ece_bins: changed" in check_amendment(v1, renamed)

    no_record = {**_v2_from(v1), "amendments": []}
    assert check_amendment(v1, no_record)
    two = _v2_from(v1)
    two["amendments"] = two["amendments"] * 2
    assert check_amendment(v1, two)
    wrong_keys = _v2_from(v1)
    wrong_keys["amendments"][0]["changed_keys"] = ["shared_hparams", "alpha"]
    assert check_amendment(v1, wrong_keys)
    wrong_from = _v2_from(v1)
    wrong_from["amendments"][0]["from_version"] = 2
    assert check_amendment(v1, wrong_from)
    sneaky = _v2_from(v1)
    sneaky["shared_hparams"]["selected_by"] = "manual"
    assert "shared_hparams.selected_by: changed" in check_amendment(v1, sneaky)
    unset = _v2_from(v1)
    unset["shared_hparams"]["learning_rate"] = None
    assert check_amendment(v1, unset)


# --------------------------------------------------------------------------- #
# record_pilot_g (D-12)
# --------------------------------------------------------------------------- #
def test_record_pilot_g_writes_v2_with_from_sha_and_split_sha(tmp_path):
    protocol, _ = _frozen_v1(tmp_path)
    v1_bytes, v1_sha = protocol.read_bytes(), protocol_file_sha256(protocol)
    run = _pilot_dir(tmp_path, protocol)
    out_yaml = tmp_path / "tcga_nsclc_shared_hparams.yaml"

    result = record_pilot_g(protocol, run, shared_hparams_out=out_yaml, recorded_at="2026-10-16T09:00:00Z")

    v2 = load_protocol(protocol, require_frozen=True)
    assert validate_protocol(v2, require_frozen=True) == []
    assert v2["protocol_version"] == 2
    assert v2["shared_hparams"] == {
        "learning_rate": 1.0e-4, "selected_by": "pilot_g", "pilot_run_id": RUN_ID,
        "pilot_summary_sha256": hashlib.sha256((run / "pilot_g.json").read_bytes()).hexdigest(),
    }
    assert v2["amendments"] == [{
        "from_version": 1, "from_sha256": v1_sha, "changed_keys": ["shared_hparams"],
        "reason": "record pilot-G outcome under the pre-registered lr_selection rule",
        "pilot_run_id": RUN_ID, "cv_split_sha256": SPLIT_SHA, "test_set_sha256": TEST_SHA,
        "recorded_at": "2026-10-16T09:00:00Z",
    }]
    assert protocol.read_text().startswith(FROZEN_HEADER)
    assert check_amendment(yaml.safe_load(v1_bytes), v2) == []  # the pilot run's byte copy of v1
    assert check_amendment(_load(run / "eval_protocol.yaml"), v2) == []
    assert result["eval_protocol_sha256"] == protocol_file_sha256(protocol) != v1_sha
    assert result["learning_rate"] == 1.0e-4 and result["from_sha256"] == v1_sha

    with pytest.raises(ProtocolError):  # a second record is refused (v3 needs a DECISIONS entry)
        record_pilot_g(protocol, run, shared_hparams_out=out_yaml)
    assert protocol_file_sha256(protocol) == result["eval_protocol_sha256"]


def test_record_pilot_g_refuses_foreign_pilot_copy_and_bad_summaries(tmp_path):
    protocol, _ = _frozen_v1(tmp_path)
    before = protocol.read_bytes()
    out_yaml = tmp_path / "shared.yaml"
    foreign = _pilot_dir(tmp_path, protocol, protocol_bytes=before + b"# edited after the pilot ran\n")
    with pytest.raises(ProtocolError):
        record_pilot_g(protocol, foreign, shared_hparams_out=out_yaml)
    assert protocol.read_bytes() == before and not out_yaml.exists()

    for sub, kwargs in (
        ("off_grid", {"chosen_lr": 2.0e-4}),
        ("wrong_schema", {"extra": {"schema": "pilot-g/0.1"}}),
        ("bad_split_sha", {"extra": {"cv_split_sha256": "nope"}}),
        ("bad_test_sha", {"extra": {"test_set_sha256": None}}),
        ("rule_mismatch", {"extra": {"per_lr": {
            "0.0001": {"fold_auc": _aucs(0.80)}, "0.0005": {"fold_auc": _aucs(0.95)}}}}),
    ):
        base = tmp_path / sub
        base.mkdir()
        run = _pilot_dir(base, protocol, **kwargs)
        with pytest.raises(ProtocolError):
            record_pilot_g(protocol, run, shared_hparams_out=out_yaml)
    assert protocol.read_bytes() == before and not out_yaml.exists()


def test_record_pilot_g_accepts_the_rule_it_can_recompute(tmp_path):
    protocol, _ = _frozen_v1(tmp_path)
    per_lr = {"0.0001": {"fold_auc": _aucs(0.9)}, "0.0005": {"fold_auc": _aucs(0.9051)}}
    run = _pilot_dir(tmp_path, protocol, chosen_lr=5.0e-4, extra={"per_lr": per_lr})
    result = record_pilot_g(protocol, run, shared_hparams_out=tmp_path / "shared.yaml")
    assert result["learning_rate"] == 5.0e-4
    assert _load(protocol)["shared_hparams"]["learning_rate"] == 5.0e-4


def test_record_pilot_g_writes_matching_shared_hparams_yaml(tmp_path):
    protocol, _ = _frozen_v1(tmp_path)
    run = _pilot_dir(tmp_path, protocol)
    out_yaml = tmp_path / "tcga_nsclc_shared_hparams.yaml"
    record_pilot_g(protocol, run, shared_hparams_out=out_yaml)

    v2 = _load(protocol)
    shared = _load(out_yaml)
    assert SHARED_HPARAMS_SCHEMA == "shared-hparams/1.0"
    assert shared == {
        "schema": "shared-hparams/1.0",
        "learning_rate": v2["shared_hparams"]["learning_rate"],
        "selected_by": "pilot_g",
        "pilot_run_id": RUN_ID,
        "pilot_summary_sha256": v2["shared_hparams"]["pilot_summary_sha256"],
        "eval_protocol_sha256": hashlib.sha256(protocol.read_bytes()).hexdigest(),
    }
    sha = protocol_file_sha256(protocol)
    assert check_shared_hparams(v2, out_yaml, protocol_sha256=sha) == []

    mismatch = dict(shared, learning_rate=5.0e-4)
    out_yaml.write_text(yaml.safe_dump(mismatch, sort_keys=False))
    problems = check_shared_hparams(v2, out_yaml, protocol_sha256=sha)
    assert any(p.startswith("learning_rate") for p in problems)
    out_yaml.write_text(yaml.safe_dump(dict(shared, eval_protocol_sha256="0" * 64), sort_keys=False))
    assert any(p.startswith("eval_protocol_sha256") for p in check_shared_hparams(v2, out_yaml, protocol_sha256=sha))
    assert check_shared_hparams(v2, tmp_path / "missing.yaml", protocol_sha256=sha)


# --------------------------------------------------------------------------- #
# training defaults pin (D-11)
# --------------------------------------------------------------------------- #
def test_training_defaults_sha_mismatch_detected(tmp_path):
    protocol, defaults = _frozen_v1(tmp_path)
    v1 = _load(protocol)
    assert check_training_defaults(v1, defaults) == []
    data = bytearray(defaults.read_bytes())
    data[-2] ^= 0x01  # one byte
    defaults.write_bytes(bytes(data))
    problems = check_training_defaults(v1, defaults)
    assert problems and all("training_defaults" in p for p in problems)
    assert check_training_defaults({k: v for k, v in v1.items() if k != "training_defaults_sha256"}, defaults)
    assert check_training_defaults(v1, tmp_path / "gone.yaml")


# --------------------------------------------------------------------------- #
# protocol v3: refit rule recorded as an amendment of v2 (07-25; GAP-1, D-12)
# --------------------------------------------------------------------------- #
def _frozen_v2(tmp_path: Path) -> tuple[Path, Path, bytes, dict]:
    """A v2 written by the production ``record_pilot_g`` plus its derived shared-hparams file."""
    protocol, _ = _frozen_v1(tmp_path)
    v1_bytes = protocol.read_bytes()
    shared = tmp_path / "tcga_nsclc_shared_hparams.yaml"
    record_pilot_g(protocol, _pilot_dir(tmp_path, protocol), shared_hparams_out=shared,
                   recorded_at="2026-10-16T09:00:00Z")
    return protocol, shared, v1_bytes, yaml.safe_load(v1_bytes)


def _cv_dir(tmp_path: Path, protocol: Path, *, name: str = CV_RUN_ID, protocol_bytes: bytes | None = None) -> Path:
    run = tmp_path / "cv_runs" / name
    run.mkdir(parents=True)
    (run / "eval_protocol.yaml").write_bytes(protocol.read_bytes() if protocol_bytes is None else protocol_bytes)
    return run


def _v3_world(tmp_path: Path) -> dict:
    protocol, shared, _, v1 = _frozen_v2(tmp_path)
    v2_bytes = protocol.read_bytes()
    v2 = yaml.safe_load(v2_bytes)
    run = _cv_dir(tmp_path, protocol)
    result = record_refit_rule(protocol, run, recorded_at="2026-10-17T10:00:00Z")
    return {"protocol": protocol, "shared": shared, "v1": v1, "v2": v2, "v2_bytes": v2_bytes,
            "v3": _load(protocol), "run": run, "result": result}


def test_record_refit_rule_writes_v3(tmp_path):
    w = _v3_world(tmp_path)
    v2, v3, protocol = w["v2"], w["v3"], w["protocol"]

    loaded = load_protocol(protocol, require_frozen=True)  # passes the fail-closed loader
    assert loaded == v3 and validate_protocol(v3, require_frozen=True) == []
    assert v3["protocol_version"] == 3
    assert v3["cv"]["refit"] == canonical_refit_block()
    assert protocol.read_text().startswith(FROZEN_HEADER_V3)
    assert "ADR-38" in FROZEN_HEADER_V3 and REFIT_AMENDMENT_REASON

    assert len(v3["amendments"]) == 2 and v3["amendments"][0] == v2["amendments"][0]
    assert v3["amendments"][1] == {
        "from_version": 2, "from_sha256": hashlib.sha256(w["v2_bytes"]).hexdigest(),
        "changed_keys": ["cv.refit"], "reason": REFIT_AMENDMENT_REASON, "cv_run_id": CV_RUN_ID,
        "decision": "ADR-38", "recorded_at": "2026-10-17T10:00:00Z",
    }
    # nothing but cv.refit, protocol_version and one appended record changed
    changed = {k for k in set(v2) | set(v3) if v2.get(k) != v3.get(k)}
    assert changed == {"protocol_version", "cv", "amendments"}
    assert {k for k in v2["cv"] if v2["cv"][k] != v3["cv"].get(k)} == {"refit"}
    assert v3["cv"]["refit"]["seed"] == v2["cv"]["refit"]["seed"] == 1337
    assert check_refit_amendment(v2, v3) == []

    assert w["result"]["protocol_version"] == 3 and w["result"]["cv_run_id"] == CV_RUN_ID
    assert w["result"]["from_sha256"] == hashlib.sha256(w["v2_bytes"]).hexdigest()
    assert w["result"]["eval_protocol_sha256"] == protocol_file_sha256(protocol) != w["result"]["from_sha256"]
    assert w["result"]["refit"] == canonical_refit_block() and w["result"]["amendment"] == v3["amendments"][1]
    # the CV run's own byte copy is the v2 the amendment names
    assert check_refit_amendment(_load(w["run"] / "eval_protocol.yaml"), v3) == []
    assert not list(tmp_path.glob("*.tmp*"))


def test_record_refit_rule_does_not_touch_shared_hparams(tmp_path):
    protocol, shared, _, _ = _frozen_v2(tmp_path)
    shared_before = shared.read_bytes()
    record_refit_rule(protocol, _cv_dir(tmp_path, protocol))
    assert shared.read_bytes() == shared_before


def test_record_refit_rule_refusals(tmp_path):
    # v1 (unamended) is refused: the lr amendment comes first
    (tmp_path / "a").mkdir()
    protocol, _ = _frozen_v1(tmp_path / "a")
    before = protocol.read_bytes()
    with pytest.raises(ProtocolError) as exc:
        record_refit_rule(protocol, _cv_dir(tmp_path / "a", protocol))
    assert exc.value.kind == "state" and protocol.read_bytes() == before

    # a second call on an existing v3 is refused
    (tmp_path / "b").mkdir()
    w = _v3_world(tmp_path / "b")
    v3_bytes = w["protocol"].read_bytes()
    other = _cv_dir(tmp_path / "b", w["protocol"], name="20261017-1100_cv_v0_5x3_cafe0000")
    with pytest.raises(ProtocolError) as exc:
        record_refit_rule(w["protocol"], other)
    assert exc.value.kind == "state" and w["protocol"].read_bytes() == v3_bytes

    # a CV copy whose bytes differ is an integrity problem
    (tmp_path / "c").mkdir()
    protocol, _, _, _ = _frozen_v2(tmp_path / "c")
    before = protocol.read_bytes()
    foreign = _cv_dir(tmp_path / "c", protocol, protocol_bytes=before + b"# edited after the CV ran\n")
    with pytest.raises(ProtocolError) as exc:
        record_refit_rule(protocol, foreign)
    assert exc.value.kind == "integrity" and protocol.read_bytes() == before
    missing_copy = tmp_path / "c" / "cv_runs" / "20261017-1200_cv_v0_5x3_dead0000"
    missing_copy.mkdir()
    with pytest.raises(ProtocolError) as exc:
        record_refit_rule(protocol, missing_copy)
    assert exc.value.kind == "integrity" and protocol.read_bytes() == before

    # a CV dir name that is not a run id
    bad_name = _cv_dir(tmp_path / "c", protocol, name="not a run id!")
    with pytest.raises(ProtocolError):
        record_refit_rule(protocol, bad_name)
    # a structurally invalid refit block is refused (seed changed), nothing written
    good = _cv_dir(tmp_path / "c", protocol, name="20261017-1300_cv_v0_5x3_f00d0000")
    broken = canonical_refit_block()
    broken["seed"] = 7
    with pytest.raises(ProtocolError):
        record_refit_rule(protocol, good, refit_block=broken)
    assert protocol.read_bytes() == before and not list((tmp_path / "c").glob("*.tmp*"))


def test_record_refit_rule_accepts_a_synthetic_variant_block(tmp_path):
    protocol, _, _, _ = _frozen_v2(tmp_path)
    block = canonical_refit_block()
    block["guard"]["inner_val_chance_nll_tolerance"] = None  # structurally valid, synthetic only
    record_refit_rule(protocol, _cv_dir(tmp_path, protocol), refit_block=block)
    assert _load(protocol)["cv"]["refit"] == block


def test_check_refit_amendment_flags_other_changes(tmp_path):
    w = _v3_world(tmp_path)
    v2, v3 = w["v2"], w["v3"]
    assert check_refit_amendment(v2, v3) == []

    def variant(mutate):
        out = copy.deepcopy(v3)
        mutate(out)
        return check_refit_amendment(v2, out)

    assert variant(lambda p: p.update(alpha=0.01))
    assert variant(lambda p: p["cv"].update(n_folds=4))
    assert variant(lambda p: p["cv"]["refit"].update(seed=7))
    assert variant(lambda p: p["cv"]["refit"].update(inner_val_fraction=0.2))
    assert variant(lambda p: p["shared_hparams"].update(learning_rate=5.0e-4))
    assert variant(lambda p: p.update(primary_metric="cv_accuracy"))
    assert variant(lambda p: p["amendments"].append(copy.deepcopy(p["amendments"][-1])))  # a second record
    assert variant(lambda p: p["amendments"][-1].update(from_version=1))
    assert variant(lambda p: p["amendments"][-1].update(changed_keys=["cv.refit", "alpha"]))
    assert variant(lambda p: p["amendments"][-1].update(from_sha256="nope"))
    assert variant(lambda p: p["amendments"][-1].update(cv_run_id="not a run id!"))
    assert variant(lambda p: p["amendments"][-1].update(decision="ADR-37"))
    assert variant(lambda p: p["amendments"].__setitem__(0, {"tampered": True}))  # earlier record rewritten
    assert variant(lambda p: p.update(amendments=p["amendments"][:1]))  # record missing
    assert variant(lambda p: p.update(protocol_version=4))
    assert variant(lambda p: p["cv"]["refit"].update(rule="early_stopping"))
    prefixed = variant(lambda p: p["cv"]["refit"].update(rule="early_stopping"))
    assert any(problem.startswith("cv.refit: ") for problem in prefixed)
    assert variant(lambda p: p["cv"].pop("refit"))


def test_check_protocol_chain_v2_and_v3(tmp_path):
    w = _v3_world(tmp_path)
    v1, v2, v3 = w["v1"], w["v2"], w["v3"]
    assert check_protocol_chain(v2, v1=v1) == []
    assert check_protocol_chain(v3, v1=v1, v2=v2) == []
    assert check_protocol_chain(v3, v1=v1)  # v3 needs the v2 copy
    bad_v2 = copy.deepcopy(v2)
    bad_v2["alpha"] = 0.01  # a v2 that does not follow from v1
    assert check_protocol_chain(v3, v1=v1, v2=bad_v2)
    assert check_protocol_chain(v3, v1=v1, v2=v1)  # v1 passed as v2
    swapped = copy.deepcopy(v3)
    swapped["amendments"][0]["pilot_run_id"] = "someone-elses-pilot"
    assert check_protocol_chain(swapped, v1=v1, v2=v2)  # the first record must be the v2 one
    assert check_protocol_chain(v2, v1=v2)  # v1 that is not v1 does not make a valid v2
    assert check_protocol_chain({**v3, "protocol_version": 4}, v1=v1, v2=v2) == ["protocol_version: unsupported"]
    assert check_protocol_chain(v1, v1=v1) == ["protocol_version: unsupported"]


def test_check_shared_hparams_v3_names_the_v2_sha(tmp_path):
    w = _v3_world(tmp_path)
    v2, v3, shared = w["v2"], w["v3"], w["shared"]
    v2_sha = hashlib.sha256(w["v2_bytes"]).hexdigest()
    v3_sha = protocol_file_sha256(w["protocol"])
    assert v2_sha != v3_sha and _load(shared)["eval_protocol_sha256"] == v2_sha

    assert check_shared_hparams(v2, shared, protocol_sha256=v2_sha) == []  # as before
    assert check_shared_hparams(v3, shared, protocol_sha256=v3_sha) == []  # v3 names the v2 sha it amends

    named_v3 = _load(shared)
    named_v3["eval_protocol_sha256"] = v3_sha
    shared.write_text(yaml.safe_dump(named_v3, sort_keys=False))
    assert any(p.startswith("eval_protocol_sha256") for p in check_shared_hparams(v3, shared, protocol_sha256=v3_sha))
    named_other = dict(named_v3, eval_protocol_sha256="0" * 64)
    shared.write_text(yaml.safe_dump(named_other, sort_keys=False))
    assert check_shared_hparams(v3, shared, protocol_sha256=v3_sha)
    # a v3 whose record from version 2 is gone cannot be matched to any shared-hparams file
    no_record = copy.deepcopy(v3)
    no_record["amendments"] = [a for a in no_record["amendments"] if a.get("from_version") != 2]
    shared.write_text(yaml.safe_dump(dict(named_v3, eval_protocol_sha256=v2_sha), sort_keys=False))
    assert check_shared_hparams(no_record, shared, protocol_sha256=v3_sha)
    # the learning rate is still compared
    drift = dict(_load(shared), learning_rate=5.0e-4)
    shared.write_text(yaml.safe_dump(drift, sort_keys=False))
    assert any(p.startswith("learning_rate") for p in check_shared_hparams(v3, shared, protocol_sha256=v3_sha))


def test_protocol_refit_block(tmp_path):
    w = _v3_world(tmp_path)
    assert protocol_refit_block(w["v3"]) == canonical_refit_block()
    assert protocol_refit_block(w["v2"]) is None and protocol_refit_block(w["v1"]) is None
    assert protocol_refit_block({}) is None
    block = protocol_refit_block(w["v3"])
    block["seed"] = 0  # a copy: the protocol mapping is not mutated through it
    assert w["v3"]["cv"]["refit"]["seed"] == 1337


def test_protocol_module_stays_torch_free_with_v3():
    import subprocess
    import sys

    code = "import sys, wsi_ai.evaluation.protocol; assert 'torch' not in sys.modules"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
