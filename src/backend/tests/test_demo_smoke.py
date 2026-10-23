"""The demo script ``scripts/demo_smoke.py`` (Phase 18, D-44, D-45; DOC-03; user decision 6).

Selection tests read ``tests/fixtures/demo_predictions.jsonl``: synthetic ``heldout-prediction/1.0`` rows with slide ids
that look like neither a TCGA barcode nor a GDC UUID, an equal-distance median tie, a calibrated-probabilities row, a
misprediction and rows of another model.  API tests use ``httpx.MockTransport`` (no network, no server, no port).  Every
release copy and every output goes to ``tmp_path``; the committed release and benchmark files are never touched.
"""

from __future__ import annotations

import importlib.util
import json
import random
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest
import yaml
from wsi_ai import release as rel
from wsi_ai.privacy import scan_committed_json, scan_public_payload

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "demo_smoke.py"
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "demo_predictions.jsonl"

DEPLOYED = "fx-model-deployed"
BASELINE = "fx-model-baseline"
HEX_A, HEX_B, HEX_C = "a" * 64, "b" * 64, "c" * 64

#: What the fixture's D-44 selection must be (see the comments in the tests for why each slide wins).
EXPECTED_ROLES = {
    "demo_luad": "fx-slide-002",
    "demo_lusc": "fx-slide-012",
    "demo_mispredicted": "fx-slide-022",
}


def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("demo_smoke", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["demo_smoke"] = module
    spec.loader.exec_module(module)
    return module


demo = _load_script()


def fixture_rows() -> list[dict]:
    return demo.load_prediction_rows(FIXTURE)


def write_release(path: Path, deployed: str = DEPLOYED) -> Path:
    """A valid ``release/1`` file whose deployed model is *deployed* and whose demo block is empty."""
    release = rel.Release(
        schema_version=rel.RELEASE_SCHEMA,
        release="1.0.0",
        deployed_model_id=deployed,
        baseline_model_id=BASELINE,
        model_weights_sha256={deployed: HEX_A, BASELINE: HEX_B},
        inference_pipeline_version="1.1.0",
        llm={"tag": "qwen2.5:7b-instruct-q4_K_M", "digest": f"sha256:{HEX_C}"},
        embedder={"tag": "bge-m3:567m", "digest": f"sha256:{HEX_A}"},
        index_id="idx_0123456789abcdef",
        kg_version="kg-1",
        rcfg_id="rcfg_0123456789abcdef",
        gcfg_id="gcfg_0123456789abcdef",
        cohort={"gdc_release": "46.0", "label_csv_sha256": HEX_A, "selection_sha256": HEX_B},
        test_access_count=1,
        frozen_tree=rel.FrozenTreeRecord(
            algorithm=rel.FROZEN_TREE_ALGORITHM,
            sha256=HEX_A,
            patterns=("README.md",),
            files=(("README.md", HEX_B),),
        ),
        demo={},
    )
    return rel.dump_release(path, release)


def run_select(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, dict]:
    code = demo.main(["select", *argv])
    out = capsys.readouterr().out
    return code, json.loads(out) if out.strip() else {}


# ----------------------------------------------------------------------------- tracer: D-44 selection
def test_select_rule_is_deterministic_and_prefers_median_confidence() -> None:
    rows = fixture_rows()
    selection = demo.select_demo_slides(rows, DEPLOYED)
    # LUAD: correct slides 001 (0.9375), 002 (calibrated 0.875), 003 (0.5625), 004 (0.625); median 0.75.  002 and 004 are
    # both 0.125 away (binary-exact), so the tie goes to the lowest slide id, 002, although 004 comes later in the file.
    # LUSC: correct 011, 012, 013 with median 0.8125 -> 012.  The misprediction with the highest confidence is 022; the
    # row of the other model (confidence 0.984375) must not win, nor the other model's exact-median LUAD row.
    assert selection.roles == EXPECTED_ROLES
    assert selection.role_labels() == ["demo_luad", "demo_lusc", "demo_mispredicted"]

    for seed in range(25):
        shuffled = list(rows)
        random.Random(seed).shuffle(shuffled)
        again = demo.select_demo_slides(shuffled, DEPLOYED)
        assert again.roles == selection.roles
        assert again.slide_ids_sha256() == selection.slide_ids_sha256()

    only_deployed = [row for row in rows if row["model_id"] == DEPLOYED]
    assert demo.select_demo_slides(only_deployed, DEPLOYED).roles == EXPECTED_ROLES
    assert demo.select_demo_slides(rows, BASELINE).roles != EXPECTED_ROLES  # the other model really would change it


def test_select_uses_calibrated_probabilities_when_present() -> None:
    rows = fixture_rows()
    raw_only = [dict(row, calibrated_probabilities=None) for row in rows]
    # Raw confidence of 002 is 0.96875 (median 0.78125, 001 and 004 tie at 0.15625 -> 001): the pick must change.
    assert demo.select_demo_slides(raw_only, DEPLOYED).roles["demo_luad"] == "fx-slide-001"
    assert demo.select_demo_slides(rows, DEPLOYED).roles["demo_luad"] == "fx-slide-002"


def _row(slide: str, true: str, top: float, predicted: str | None = None, model: str = DEPLOYED) -> dict:
    predicted = predicted or true
    other = "LUSC" if predicted == "LUAD" else "LUAD"
    probabilities = {predicted: top, other: 1.0 - top}
    return {
        "model_id": model,
        "slide_id": slide,
        "true_label": true,
        "predicted_label": predicted,
        "probabilities": {"LUAD": probabilities["LUAD"], "LUSC": probabilities["LUSC"]},
        "calibrated_probabilities": None,
    }


def test_select_ignores_float_noise_between_equal_distances() -> None:
    # 0.7 and 0.9 are equally far from the median 0.8, but in floating point 0.9 - 0.8 != 0.8 - 0.7.
    rows = [
        _row("fx-b", "LUAD", 0.9),
        _row("fx-a", "LUAD", 0.7),
        _row("fx-c", "LUAD", 0.6),
        _row("fx-d", "LUAD", 1.0),
        _row("fx-e", "LUSC", 0.8),
    ]
    selection = demo.select_demo_slides(rows, DEPLOYED)
    assert selection.roles["demo_luad"] == "fx-a"
    assert "demo_mispredicted" not in selection.roles  # no misprediction: the role is absent, not an error


@pytest.mark.parametrize(
    ("rows", "code"),
    [
        ([], "no_rows_for_deployed_model"),
        ([_row("fx-a", "LUAD", 0.9, model=BASELINE)], "no_rows_for_deployed_model"),
        ([_row("fx-a", "LUAD", 0.9), _row("fx-b", "LUSC", 0.9, predicted="LUAD")], "no_correct_prediction"),
        ([_row("fx-a", "LUAD", 0.9), _row("fx-a", "LUAD", 0.8), _row("fx-s", "LUSC", 0.9)], "duplicate_slide"),
        ([dict(_row("fx-a", "LUAD", 0.9), true_label="OTHER"), _row("fx-s", "LUSC", 0.9)], "row_malformed"),
        ([dict(_row("fx-a", "LUAD", 0.9), probabilities={"LUAD": 1.5, "LUSC": -0.5}), _row("fx-s", "LUSC", 0.9)], "row_malformed"),
    ],
)
def test_select_refuses_what_it_cannot_pick(rows: list[dict], code: str) -> None:
    with pytest.raises(demo.SelectionError) as raised:
        demo.select_demo_slides(rows, DEPLOYED)
    assert raised.value.code == code


def test_fixture_matches_the_heldout_row_contract() -> None:
    """The fixture rows carry every key of ``heldout-prediction/1.0`` and nothing in them is a real identifier."""
    from wsi_ai.evaluation import heldout

    rows = heldout.load_predictions(FIXTURE)
    assert len(rows) == 13
    assert {row["model_id"] for row in rows} == {DEPLOYED, BASELINE}
    assert scan_committed_json(rows) == []
    text = FIXTURE.read_text(encoding="utf-8")
    assert "/" not in text and "TCGA" not in text.upper()


def test_select_output_has_no_barcodes_or_paths(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    release = write_release(tmp_path / "release_copy.yaml")
    code, payload = run_select(
        capsys, "--predictions", str(FIXTURE), "--release", str(release), "--write-release", str(release)
    )
    assert code == 0
    assert payload["ok"] is True and payload["written"] is True
    assert {role: item["slide_id"] for role, item in payload["roles"].items()} == EXPECTED_ROLES
    assert payload["roles"]["demo_mispredicted"]["correct"] is False

    # the terminal JSON may name slide ids (U-3), but never a barcode, a UUID or a path
    assert scan_public_payload(payload) == []
    assert str(tmp_path) not in json.dumps(payload) and str(FIXTURE) not in json.dumps(payload)
    # the written release copy is clean for a committed file and holds no slide id at all
    written = release.read_text(encoding="utf-8")
    assert scan_committed_json(yaml.safe_load(written)) == []
    assert "fx-slide" not in written and str(tmp_path) not in written


def test_release_demo_block_holds_roles_and_sha_only(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    release = write_release(tmp_path / "r.yaml")
    code, payload = run_select(
        capsys, "--predictions", str(FIXTURE), "--release", str(release), "--write-release", str(release)
    )
    assert code == 0
    block = yaml.safe_load(release.read_text(encoding="utf-8"))["demo"]
    assert set(block) == {"roles", "slide_ids_sha256", "languages"}
    assert block["roles"] == ["demo_luad", "demo_lusc", "demo_mispredicted"]
    assert block["slide_ids_sha256"] == rel.slide_ids_sha256(EXPECTED_ROLES.values()) == payload["slide_ids_sha256"]
    assert block["languages"] == ["en", "vi"]
    assert rel.load_release(release).demo == block

    # round trip: re-deriving at runtime reproduces the digest
    code, verified = run_select(
        capsys, "--predictions", str(FIXTURE), "--release", str(release), "--verify-release", str(release)
    )
    assert code == 0 and verified["verified"] is True and verified["mismatch"] == []

    # a digest that no longer matches is exit 1 and says which part drifted
    rel.write_demo_block(release, ["demo_luad", "demo_lusc", "demo_mispredicted"], HEX_C)
    code, drifted = run_select(
        capsys, "--predictions", str(FIXTURE), "--release", str(release), "--verify-release", str(release)
    )
    assert code == 1 and drifted["verified"] is False and drifted["mismatch"] == ["slide_ids_sha256"]


def test_select_override_is_pinned_by_the_digest_and_needs_the_same_list_to_verify(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    release = write_release(tmp_path / "r.yaml")
    common = ("--predictions", str(FIXTURE), "--release", str(release))
    code, payload = run_select(capsys, *common, "--override", "demo_luad=fx-slide-001", "--write-release", str(release))
    assert code == 0 and payload["roles"]["demo_luad"]["slide_id"] == "fx-slide-001"
    assert payload["roles"]["demo_luad"]["overridden"] is True
    code, _ = run_select(capsys, *common, "--verify-release", str(release))
    assert code == 1
    code, ok = run_select(capsys, *common, "--override", "demo_luad=fx-slide-001", "--verify-release", str(release))
    assert code == 0 and ok["verified"] is True


@pytest.mark.parametrize(
    "extra",
    [
        ["--override", "demo_luad=fx-slide-999"],  # not a row of the deployed model
        ["--override", "demo_other=fx-slide-001"],  # unknown role
        ["--override", "demo_luad=fx-slide-001", "--override", "demo_luad=fx-slide-003"],  # twice
        ["--override", "demo_luad=fx-slide-005"],  # only the other model has this slide
    ],
)
def test_select_refuses_bad_overrides(tmp_path: Path, capsys: pytest.CaptureFixture[str], extra: list[str]) -> None:
    release = write_release(tmp_path / "r.yaml")
    code = demo.main(["select", "--predictions", str(FIXTURE), "--release", str(release), *extra])
    assert code in (1, 2)
    assert "demo_luad=" not in capsys.readouterr().err  # the error names no slide


def test_select_cli_forms_and_inputs(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    release = write_release(tmp_path / "r.yaml")
    base = ["select", "--predictions", str(FIXTURE), "--release", str(release)]
    # write and verify are exclusive; the predictions and the release are required
    assert demo.main([*base, "--write-release", str(release), "--verify-release", str(release)]) == 2
    assert demo.main(["select", "--release", str(release)]) == 2
    assert demo.main(["select", "--predictions", str(FIXTURE)]) == 2
    lines = capsys.readouterr().err.strip().splitlines()
    assert len(lines) == 3 and all(json.loads(line)["error"]["code"] == "usage" for line in lines)
    # a missing demo block cannot verify; an unreadable predictions file or release is a usage-class error
    capsys.readouterr()
    assert demo.main([*base, "--verify-release", str(release)]) == 1
    assert json.loads(capsys.readouterr().out)["mismatch"] == ["demo_block_missing"]
    assert demo.main(["select", "--predictions", str(tmp_path / "none.jsonl"), "--release", str(release)]) == 2
    assert demo.main(["select", "--predictions", str(FIXTURE), "--release", str(tmp_path / "none.yaml")]) == 2
    bad = tmp_path / "bad.jsonl"
    bad.write_text('{"model_id": NaN}\n', encoding="utf-8")
    assert demo.main(["select", "--predictions", str(bad), "--release", str(release)]) == 2
    error = json.loads(capsys.readouterr().err.strip().splitlines()[-1])
    assert error["error"]["code"] == "predictions_malformed" and str(tmp_path) not in json.dumps(error)


def test_select_never_touches_the_test_lock_or_torch(tmp_path: Path) -> None:
    """Reading stored predictions is display: the lock module is never imported (T-18-13-01)."""
    release = write_release(tmp_path / "r.yaml")
    code = (
        "import importlib.util, sys\n"
        "spec = importlib.util.spec_from_file_location('demo_smoke', sys.argv[1])\n"
        "module = importlib.util.module_from_spec(spec); sys.modules['demo_smoke'] = module; spec.loader.exec_module(module)\n"
        "status = module.main(['select', '--predictions', sys.argv[2], '--release', sys.argv[3]])\n"
        "bad = sorted(name for name in sys.modules if 'test_lock' in name or name.split('.')[0] == 'torch')\n"
        "sys.stderr.write(repr((status, bad)))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code, str(SCRIPT), str(FIXTURE), str(release)],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        timeout=120,
        check=False,
    )
    assert result.stderr.strip().endswith("(0, [])"), result.stderr


def test_default_predictions_resolves_the_single_heldout_run(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    with pytest.raises(demo.PredictionsError) as missing:
        demo.find_default_predictions(runs)
    assert missing.value.code == "predictions_not_found"
    first = runs / "20261020-1200_heldout_0123abcd" / "test"
    first.mkdir(parents=True)
    (first / "predictions.jsonl").write_text("{}\n", encoding="utf-8")
    (runs / "20261018-0900_cv_v0_1d848a6d").mkdir()  # not a held-out run
    assert demo.find_default_predictions(runs) == first / "predictions.jsonl"
    second = runs / "20261021-1300_heldout_89abcdef" / "test"
    second.mkdir(parents=True)
    (second / "predictions.jsonl").write_text("{}\n", encoding="utf-8")
    with pytest.raises(demo.PredictionsError) as many:
        demo.find_default_predictions(runs)
    assert many.value.code == "predictions_ambiguous"
