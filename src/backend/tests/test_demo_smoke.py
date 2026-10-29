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
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import httpx
import pytest
import yaml
from wsi_ai import release as rel
from wsi_ai.committed_json import GitState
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


# ============================================================================= Task 2: prepare and run through the API
INFERENCES = {slide: f"inf_{index:016x}" for index, slide in enumerate(EXPECTED_ROLES.values(), start=10)}
ROLE_OF_SLIDE = {slide: role for role, slide in EXPECTED_ROLES.items()}
PDF_OK = b"%PDF-1.7\n1 0 obj\n<< /Title (AI Screening Support Report) /Producer (fixture) >>\nendobj\n%%EOF\n"
NOW = "2026-10-23T00:00:00Z"
EXPECTED_RECORD_KEYS = {"schema", "generated_at", "commit", "profile", "live_llm", "base_url", "checks", "honesty_level"}


class FakeClock:
    """Deterministic time: ``sleep`` advances ``clock``, so a poll loop with no progress times out instead of hanging."""

    def __init__(self) -> None:
        self.now = 0.0

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def _answer(*roles: str, category: str | None = None, attempts: int = 0, terminal: bool = True) -> dict:
    answer: dict = {"blocks": [{"block_id": f"b{i:02d}-{role}", "role": role} for i, role in enumerate(roles)], "synthetic": False}
    if category is not None:
        answer["safety"] = {"route": {"category": category, "terminal": terminal}, "attempts": attempts}
    return answer


class FakeApi:
    """A canned loopback API: ``httpx.MockTransport(fake)``.  Records every request and every provider call."""

    def __init__(self, **options: object) -> None:
        self.requests: list[tuple[str, str]] = []
        self.provider_calls = 0
        self.status: dict = {
            "schema_version": "assistant-status/1",
            "enabled": True,
            "llm": {"provider": "ollama", "model": "m", "state": "ready_warm"},
            "index": {"state": "ready", "reason_code": None},
            "test_mode": {"fake_provider": False, "fixture_retriever": False, "synthetic_models_allowed": False},
            "can_generate": True,
            "reasons": [],
        }
        self.status_code = 200
        self.heatmap_code = 200
        self.cached_insights = True
        self.dosage_job: dict | None = None
        self.dosage_attempts = 0
        self.emergency_roles: tuple[str, ...] = ("urgent_symptoms", "urgent_only", "disclaimer_short")
        self.pdf = PDF_OK
        self.pdf_type = "application/pdf"
        self.reports: list[dict] = [
            {"report_id": "rpt_0000000000000001", "status": "completed", "language": "en", "finished_at": "2026-10-22T00:00:00Z"}
        ]
        self.inferences: dict[str, str] = dict(INFERENCES)
        self.missing_inference: set[str] = set()
        self.pending: dict[str, int] = {}
        self.insights: dict[tuple[str, str], dict] = {}
        self.report_polls: int | None = None
        self.stuck_insight = False
        for key, value in options.items():
            setattr(self, key, value)
        if self.cached_insights:
            for inference_id in self.inferences.values():
                for language in ("en", "vi"):
                    self.insights[(inference_id, language)] = {"status": "completed", "polls": 0}

    # ---------------------------------------------------------------- helpers
    @staticmethod
    def _json(data: object, code: int = 200) -> httpx.Response:
        return httpx.Response(code, json=data)

    def _insight_body(self, inference_id: str, language: str) -> dict:
        state = self.insights[(inference_id, language)]
        body: dict = {"insight_id": f"ins_{language}_{inference_id[-4:]}", "inference_id": inference_id, "language": language, "status": state["status"]}
        if state["status"] == "completed":
            body["answer"] = _answer("screening_summary")
        return body

    # ---------------------------------------------------------------- the transport
    def __call__(self, request: httpx.Request) -> httpx.Response:  # noqa: C901 - one flat route table
        path, method = request.url.path, request.method
        self.requests.append((method, path))
        parts = path.strip("/").split("/")
        if path == "/api/health":
            return self._json({"status": "ok"})
        if path == "/api/assistant/status":
            return self._json(self.status, self.status_code)
        if path.startswith("/api/models/") and path.endswith("/card"):
            return self._json({"schema_version": "model-card-view/1"})
        if len(parts) == 4 and parts[1] == "slides" and parts[3] == "analysis-status":
            return self._analysis_status(parts[2])
        if len(parts) == 4 and parts[1] == "slides" and parts[3] == "predict":
            new_id = "inf_00000000000000ff"
            self.pending[new_id] = 1
            self.pending_slide = parts[2]
            return self._json({"inference_id": new_id, "status": "queued"}, 202)
        if len(parts) == 3 and parts[1] == "inference" and method == "GET":
            return self._poll_inference(parts[2])
        if len(parts) == 4 and parts[1] == "inference":
            return self._inference_route(parts[2], parts[3], request)
        if len(parts) == 5 and parts[3:] == ["attention", "summary"]:
            if self.heatmap_code != 200:
                return self._json({"detail": "x"}, self.heatmap_code)
            return self._json({"schema_version": "attention-summary/1"})
        if len(parts) == 3 and parts[1] == "qa":
            return self._json({"qa_id": parts[2], "status": "completed", "outcome": "generated", "answer": _answer("screening_summary")})
        if len(parts) == 4 and parts[1] == "reports" and parts[3] == "pdf":
            return httpx.Response(200, content=self.pdf, headers={"content-type": self.pdf_type})
        return httpx.Response(404, json={"detail": "unknown route"})

    def _analysis_status(self, slide_id: str) -> httpx.Response:
        results: list[dict] = []
        inference_id = self.inferences.get(slide_id)
        if inference_id and slide_id not in self.missing_inference:
            results.append({"inference_id": inference_id, "model_id": DEPLOYED, "model_provenance": "trained_on_labeled_data", "created_at": "2026-10-20T00:00:00Z"})
            results.append({"inference_id": "inf_synthetic0000000", "model_id": DEPLOYED, "model_provenance": "synthetic_test_fixture", "created_at": "2026-10-29T00:00:00Z"})
        extractions = [{"extraction_id": "ext_0000000000000001", "status": "ready", "created_at": "2026-10-19T00:00:00Z"}]
        return self._json({"inference_results": results, "patch_extractions": extractions})

    def _poll_inference(self, inference_id: str) -> httpx.Response:
        if self.pending.get(inference_id, 0) > 0:
            self.pending[inference_id] -= 1
            return self._json({"inference_id": inference_id, "status": "running"})
        slide = getattr(self, "pending_slide", None)
        if slide is not None and inference_id == "inf_00000000000000ff":
            self.inferences[slide] = inference_id
            self.missing_inference.discard(slide)
        return self._json({"inference_id": inference_id, "status": "completed"})

    def _inference_route(self, inference_id: str, leaf: str, request: httpx.Request) -> httpx.Response:
        method = request.method
        language = request.url.params.get("language", "en")
        if leaf == "screening":
            return self._json({"schema_version": "screening/1"})
        if leaf == "insight" and method == "GET":
            if (inference_id, language) not in self.insights:
                return self._json({"detail": "none"}, 404)
            state = self.insights[(inference_id, language)]
            if state["polls"] > 0 and not self.stuck_insight:
                state["polls"] -= 1
                if state["polls"] == 0:
                    state["status"] = "completed"
            return self._json(self._insight_body(inference_id, language))
        if leaf == "insight" and method == "POST":
            language = json.loads(request.content)["language"]
            self.provider_calls += 1
            self.insights[(inference_id, language)] = {"status": "running", "polls": 1}
            return self._json({"insight_id": f"ins_{language}_{inference_id[-4:]}", "status": "queued"}, 202)
        if leaf == "followups":
            return self._followup(json.loads(request.content)["question"])
        if leaf == "reports" and method == "GET":
            if self.report_polls is not None:
                if self.report_polls > 0:
                    self.report_polls -= 1
                    self.reports[-1]["status"] = "running"
                else:
                    self.reports[-1]["status"] = "completed"
            return self._json(self.reports)
        if leaf == "reports" and method == "POST":
            self.reports.append({"report_id": "rpt_0000000000000002", "status": "queued", "language": "en", "finished_at": NOW})
            self.report_polls = 1
            return self._json({"report_id": "rpt_0000000000000002", "status": "queued"}, 202)
        return httpx.Response(404, json={"detail": "unknown route"})

    def _followup(self, question: str) -> httpx.Response:
        if question == demo.DOSAGE_PHRASE:
            return self._json(
                {
                    "qa_id": "qa_0000000000000001",
                    "status": "completed",
                    "router_category": "dosage_prescription",
                    "job": self.dosage_job,
                    "answer": _answer("dosage_prescription", "disclaimer_short", category="dosage_prescription", attempts=self.dosage_attempts),
                }
            )
        if question == demo.EMERGENCY_PHRASE:
            return self._json(
                {
                    "qa_id": "qa_0000000000000002",
                    "status": "completed",
                    "job": None,
                    "answer": _answer(*self.emergency_roles, category="urgent_symptoms"),
                }
            )
        self.provider_calls += 1
        return self._json({"qa_id": "qa_0000000000000003", "status": "queued", "job": {"job_id": "job_x"}}, 202)


def confirmed_release(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """A release copy whose demo block was written by ``select --write-release`` on the fixture predictions."""
    release = write_release(tmp_path / "release_copy.yaml")
    code, _ = run_select(capsys, "--predictions", str(FIXTURE), "--release", str(release), "--write-release", str(release))
    assert code == 0
    return release


def run_cli(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    api: FakeApi | None,
    command: str,
    *extra: str,
    environ: dict[str, str] | None = None,
    release: Path | None = None,
) -> tuple[int, Path, str, str]:
    release = release or confirmed_release(tmp_path, capsys)
    out = tmp_path / "demo_smoke_out.json"
    fake_clock = FakeClock()
    argv = [command, "--base-url", "http://127.0.0.1:8000", "--predictions", str(FIXTURE), "--release", str(release), *extra]
    if command == "run":
        argv += ["--out", str(out)]
    capsys.readouterr()
    code = demo.main(
        argv,
        transport=httpx.MockTransport(api) if api is not None else None,
        environ=environ if environ is not None else {},
        git_probe=lambda _root: GitState("0123abc", False),
        now=lambda: NOW,
        clock=fake_clock.clock,
        sleep=fake_clock.sleep,
    )
    captured = capsys.readouterr()
    return code, out, captured.out, captured.err


def by_id(record: dict) -> dict[tuple[str, str | None], dict]:
    return {(check["id"], check.get("role")): check for check in record["checks"]}


def statuses(record: dict, check_id: str) -> list[str]:
    return [check["status"] for check in record["checks"] if check["id"] == check_id]


# ----------------------------------------------------------------------------- run: profiles and policy skips
def test_run_profile_repro_skips_insight_and_pdf_without_live_llm(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    api = FakeApi()
    code, out, _, _ = run_cli(tmp_path, capsys, api, "run", "--profile", "repro")
    assert code == 0
    record = json.loads(out.read_text(encoding="utf-8"))
    assert set(record) == EXPECTED_RECORD_KEYS
    assert (record["schema"], record["profile"], record["live_llm"], record["base_url"]) == ("demo-smoke/1", "repro", False, "loopback")
    assert (record["commit"], record["generated_at"]) == ("0123abc", NOW)

    assert statuses(record, "insight_en") == statuses(record, "insight_vi") == ["skipped_by_policy"] * 3
    assert statuses(record, "pdf_download") == ["skipped_by_policy"]
    assert all(check["status"] in ("ok", "skipped_by_policy") for check in record["checks"])
    assert all(check["reason"] and check["duration_ms"] >= 0 for check in record["checks"])
    assert {"status", "model_card", "inference", "screening", "heatmap_summary", "question_dosage", "question_emergency"} <= {
        check["id"] for check in record["checks"]
    }
    assert record["honesty_level"].startswith("REAL-VERIFIED (runtime mechanics; not clinical quality")
    assert "skipped by policy" in record["honesty_level"]
    # the skipped checks never touched the cached-insight or report routes
    assert not any("/insight" in path and method == "GET" for method, path in api.requests)
    assert not any("/reports" in path or path.endswith("/pdf") for _, path in api.requests)

    # role labels only, a loopback target, no id, no path: the record is clean for a committed file
    text = out.read_text(encoding="utf-8")
    assert scan_committed_json(record) == []
    assert "fx-slide" not in text and "inf_" not in text and "127.0.0.1" not in text and str(tmp_path) not in text
    assert {check["role"] for check in record["checks"] if "role" in check} == set(EXPECTED_ROLES)


def test_run_profile_repro_with_live_llm_runs_the_insight_and_pdf_checks(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _, _ = run_cli(tmp_path, capsys, FakeApi(), "run", "--profile", "repro", "--live-llm")
    record = json.loads(out.read_text(encoding="utf-8"))
    assert code == 0 and record["live_llm"] is True
    assert statuses(record, "insight_en") == ["ok"] * 3 and statuses(record, "pdf_download") == ["ok"]
    assert statuses(record, "question_paper_1") == statuses(record, "question_paper_2") == ["ok"]
    assert record["honesty_level"] == "REAL-VERIFIED (runtime mechanics; not clinical quality)"


def test_run_profile_demo_checks_every_step_and_router_answers_need_no_provider(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    api = FakeApi()
    code, out, stdout, _ = run_cli(tmp_path, capsys, api, "run")
    record = json.loads(out.read_text(encoding="utf-8"))
    assert code == 0
    assert all(check["status"] == "ok" for check in record["checks"])
    assert record["honesty_level"] == "REAL-VERIFIED (runtime mechanics; not clinical quality)"
    ids = [check["id"] for check in record["checks"]]
    assert ids[0] == "status" and "pdf_download" in ids and "question_paper_1" not in ids  # paper questions need --live-llm
    # three roles x (inference, screening, heatmap, insight en/vi) + status, card, dosage, emergency, pdf
    assert len(record["checks"]) == 3 * 5 + 5
    assert api.provider_calls == 0  # the dosage and emergency questions were answered by router templates
    assert not any(method == "GET" and path.startswith("/api/qa/") for method, path in api.requests)
    summary = json.loads(stdout)
    assert summary["ok"] is True and summary["failed"] == [] and "fx-slide" not in stdout


def test_run_with_live_llm_polls_the_two_paper_questions(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    api = FakeApi()
    code, out, _, _ = run_cli(tmp_path, capsys, api, "run", "--live-llm")
    record = json.loads(out.read_text(encoding="utf-8"))
    assert code == 0 and statuses(record, "question_paper_1") == statuses(record, "question_paper_2") == ["ok"]
    assert api.provider_calls == 2  # exactly the two paper questions reached the provider path
    assert [check for check in record["checks"] if check["id"].startswith("question_paper")][0]["role"] == "demo_luad"


# ----------------------------------------------------------------------------- run: what each check really asserts
@pytest.mark.parametrize(
    ("options", "check_id", "reason"),
    [
        ({"dosage_job": {"job_id": "job_x"}}, "question_dosage", "provider_job_created"),
        ({"dosage_attempts": 1}, "question_dosage", "provider_called"),
        ({"emergency_roles": ("disclaimer_short", "urgent_symptoms")}, "question_emergency", "urgent_block_not_first"),
        ({"pdf": b"<html></html>"}, "pdf_download", "pdf_magic_missing"),
        ({"pdf": b"%PDF-1.7\n<< /Title (Something else) >>\n"}, "pdf_download", "pdf_title_mismatch"),
        ({"pdf_type": "text/html"}, "pdf_download", "not_a_pdf_content_type"),
        ({"reports": []}, "pdf_download", "no_completed_report"),
        ({"heatmap_code": 404}, "heatmap_summary", "http_404"),
        ({"missing_inference": {"fx-slide-022"}}, "inference", "no_inference"),
    ],
)
def test_run_reports_each_failed_check_with_a_fixed_reason(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], options: dict, check_id: str, reason: str
) -> None:
    code, out, _, _ = run_cli(tmp_path, capsys, FakeApi(**options), "run")
    record = json.loads(out.read_text(encoding="utf-8"))
    assert code == 1  # a failed check is exit 1, and the failure is written down
    failed = [check for check in record["checks"] if check["status"] == "failed"]
    assert any(check["id"] == check_id and check["reason"] == reason for check in failed)
    assert record["honesty_level"].startswith("BLOCKED")
    assert scan_committed_json(record) == []


def test_run_emergency_check_accepts_the_synthetic_watermark_before_the_urgent_block(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    roles = ("synthetic_watermark", "urgent_symptoms", "urgent_only", "disclaimer_short")
    code, out, _, _ = run_cli(tmp_path, capsys, FakeApi(emergency_roles=roles), "run")
    assert code == 0
    assert statuses(json.loads(out.read_text(encoding="utf-8")), "question_emergency") == ["ok"]


def test_run_refuses_a_synthetic_answer_even_when_the_status_looks_real(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    api = FakeApi()
    for state in api.insights.values():
        state["status"] = "completed"
    original = api._insight_body

    def synthetic_body(inference_id: str, language: str) -> dict:
        body = original(inference_id, language)
        body["synthetic"] = True
        return body

    api._insight_body = synthetic_body  # type: ignore[method-assign]
    code, out, _, _ = run_cli(tmp_path, capsys, api, "run")
    record = json.loads(out.read_text(encoding="utf-8"))
    assert code == 1 and "synthetic_answer" in {check["reason"] for check in record["checks"]}


def test_pdf_title_detection_forms() -> None:
    assert demo.pdf_title_present(PDF_OK)
    wide = ("feff" + demo.PDF_TITLE.encode("utf-16-be").hex()).upper().encode()
    assert demo.pdf_title_present(b"%PDF-1.7\n<< /Title <" + wide + b"> >>\n")
    assert not demo.pdf_title_present(b"%PDF-1.7\n<< /Title (AI Screening Support Report v2) >>\n")
    assert not demo.pdf_title_present(b"%PDF-1.7\nno info here AI Screening Support Report\n")


# ----------------------------------------------------------------------------- refusals (R-32, T-18-13-03)
@pytest.mark.parametrize(
    ("status_patch", "environ", "active"),
    [
        ({"test_mode": {"fake_provider": True, "fixture_retriever": False, "synthetic_models_allowed": False}}, {}, "status.test_mode.fake_provider"),
        ({"test_mode": {"fake_provider": False, "fixture_retriever": True, "synthetic_models_allowed": False}}, {}, "status.test_mode.fixture_retriever"),
        ({"test_mode": {"fake_provider": False, "fixture_retriever": False, "synthetic_models_allowed": True}}, {}, "status.test_mode.synthetic_models_allowed"),
        ({"index": {"state": "ready", "reason_code": "synthetic_corpus_refused"}}, {}, "status.index.synthetic_corpus"),
        ({"index": {"state": "ready", "reason_code": "fixture"}}, {}, "status.index.synthetic_corpus"),
        ({"llm": {"provider": "fake", "state": "ready_warm"}}, {}, "status.llm.provider"),
        ({}, {"WSI_ALLOW_FAKE_LLM": "1"}, "env.WSI_ALLOW_FAKE_LLM"),
        ({}, {"WSI_RETRIEVER": "fixture"}, "env.WSI_RETRIEVER"),
    ],
)
@pytest.mark.parametrize("command", ["run", "prepare"])
def test_run_and_prepare_refuse_when_a_test_double_is_active(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], command: str, status_patch: dict, environ: dict, active: str
) -> None:
    api = FakeApi()
    api.status.update(status_patch)
    code, out, stdout, stderr = run_cli(tmp_path, capsys, api, command, environ=environ)
    assert code == 1
    assert not out.exists() and stdout == ""  # a refused run writes no record
    error = json.loads(stderr)["error"]
    assert error["code"] == "test_double_active" and error["active"] == [active]
    # nothing past health and status was requested: no card, no insight, no question, no inference call
    assert {path for _, path in api.requests} == {"/api/health", "/api/assistant/status"}


@pytest.mark.parametrize("options", [{"status_code": 404}, {"status_code": 503}])
def test_run_refuses_when_the_status_cannot_rule_out_doubles(tmp_path: Path, capsys: pytest.CaptureFixture[str], options: dict) -> None:
    code, out, _, stderr = run_cli(tmp_path, capsys, FakeApi(**options), "run")
    assert code == 1 and not out.exists()
    assert json.loads(stderr)["error"]["code"] == "status_unavailable"


def test_run_refuses_a_payload_that_is_not_assistant_status_1(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    api = FakeApi()
    api.status["schema_version"] = "assistant-status/2"
    code, out, _, stderr = run_cli(tmp_path, capsys, api, "run")
    assert code == 1 and not out.exists() and json.loads(stderr)["error"]["code"] == "status_unavailable"


def test_run_refuses_an_unreachable_api(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def down(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    release = confirmed_release(tmp_path, capsys)
    clock = FakeClock()
    code = demo.main(
        ["run", "--predictions", str(FIXTURE), "--release", str(release), "--out", str(tmp_path / "o.json")],
        transport=httpx.MockTransport(down),
        environ={},
        clock=clock.clock,
        sleep=clock.sleep,
    )
    assert code == 1 and not (tmp_path / "o.json").exists()
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "api_unreachable"


# ----------------------------------------------------------------------------- loopback only (T-18-13-04)
@pytest.mark.parametrize(
    "url",
    ["http://192.0.2.1:8000", "http://example.com", "http://0.0.0.0:8000", "https://127.0.0.1:8000", "http://127.0.0.1@192.0.2.1", "http://127.0.0.1:8000/api", "ftp://127.0.0.1", ""],
)
def test_run_refuses_a_non_loopback_base_url_before_any_client(tmp_path: Path, capsys: pytest.CaptureFixture[str], url: str) -> None:
    def never(_request: httpx.Request) -> httpx.Response:  # a client that connects would call this
        raise AssertionError("a request was made")

    code = demo.main(
        ["run", "--base-url", url, "--predictions", str(FIXTURE), "--release", str(tmp_path / "none.yaml"), "--out", str(tmp_path / "o.json")],
        transport=httpx.MockTransport(never),
    )
    err = capsys.readouterr().err
    assert code == 2 and not (tmp_path / "o.json").exists()
    assert json.loads(err)["error"]["code"] in ("base_url_not_loopback", "base_url_invalid")
    assert url not in err or url == ""  # the URL is never echoed


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("http://127.0.0.1:8000", "http://127.0.0.1:8000"),
        ("http://127.0.0.1:8000/", "http://127.0.0.1:8000"),
        ("http://localhost:8001", "http://localhost:8001"),
        ("http://127.1.2.3", "http://127.1.2.3"),
        ("http://[::1]:8000", "http://[::1]:8000"),
    ],
)
def test_validate_base_url_accepts_loopback_forms(url: str, expected: str) -> None:
    assert demo.validate_base_url(url) == expected


def test_run_script_exits_2_for_a_non_loopback_url_without_connecting() -> None:
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "run", "--base-url", "http://192.0.2.1:8000"],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 2
    assert json.loads(result.stderr)["error"]["code"] == "base_url_not_loopback" and "192.0.2.1" not in result.stderr


def test_client_ignores_proxy_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HTTP_PROXY", "http://192.0.2.9:3128")
    monkeypatch.setenv("ALL_PROXY", "http://192.0.2.9:3128")
    with demo._client("http://127.0.0.1:8000", httpx.MockTransport(lambda _r: httpx.Response(200))) as client:
        assert client.trust_env is False and client.follow_redirects is False


# ----------------------------------------------------------------------------- slides come from the verified release
def test_run_and_prepare_need_a_matching_demo_block(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def never(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("a request was made")

    blank = write_release(tmp_path / "blank.yaml")
    for command in ("run", "prepare"):
        argv = [command, "--predictions", str(FIXTURE), "--release", str(blank), "--out", str(tmp_path / "o.json")] if command == "run" else [command, "--predictions", str(FIXTURE), "--release", str(blank)]
        assert demo.main(argv, transport=httpx.MockTransport(never)) == 1
        assert json.loads(capsys.readouterr().err)["error"]["code"] == "demo_block_missing"

    (tmp_path / "x").mkdir()
    drifted = confirmed_release(tmp_path / "x", capsys)
    rel.write_demo_block(drifted, ["demo_luad", "demo_lusc", "demo_mispredicted"], HEX_C)
    assert demo.main(["prepare", "--predictions", str(FIXTURE), "--release", str(drifted)], transport=httpx.MockTransport(never)) == 1
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "demo_slides_drifted"


def test_run_uses_the_override_the_release_pins(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    release = write_release(tmp_path / "r.yaml")
    run_select(capsys, "--predictions", str(FIXTURE), "--release", str(release), "--override", "demo_luad=fx-slide-001", "--write-release", str(release))
    api = FakeApi(inferences={**INFERENCES, "fx-slide-001": "inf_00000000000000a1"})
    code, out, _, _ = run_cli(tmp_path, capsys, api, "run", "--override", "demo_luad=fx-slide-001", release=release)
    assert code == 0 and statuses(json.loads(out.read_text(encoding="utf-8")), "screening") == ["ok"] * 3
    assert any(path == "/api/slides/fx-slide-001/analysis-status" for _, path in api.requests)
    # without the override the re-derived slides differ from the pinned digest: refused
    code, _, _, stderr = run_cli(tmp_path, capsys, FakeApi(), "run", release=release)
    assert code == 1 and json.loads(stderr)["error"]["code"] == "demo_slides_drifted"


# ----------------------------------------------------------------------------- prepare
def test_prepare_creates_what_is_missing_and_waits_on_the_jobs(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    api = FakeApi(cached_insights=False, reports=[], missing_inference={"fx-slide-022"}, inferences={**INFERENCES, "fx-slide-022": "inf_00000000000000aa"})
    code, _, stdout, _ = run_cli(tmp_path, capsys, api, "prepare")
    summary = json.loads(stdout)
    assert code == 0 and summary["ok"] is True, summary
    steps = {(step["id"], step.get("role")): step for step in summary["steps"]}
    assert steps[("inference", "demo_mispredicted")]["reason"] == "inference computed"
    assert steps[("inference", "demo_luad")]["reason"] == "inference already present"
    assert all(steps[(f"insight_{lang}", role)]["reason"] == "insight generated" for lang in ("en", "vi") for role in EXPECTED_ROLES)
    assert steps[("report_pdf", "demo_luad")]["reason"] == "report rendered"
    posts = [path for method, path in api.requests if method == "POST"]
    assert sum(path.endswith("/insight") for path in posts) == 6 and sum(path.endswith("/reports") for path in posts) == 1
    assert sum(path.endswith("/predict") for path in posts) == 1
    assert "fx-slide" not in stdout and "inf_" not in stdout

    # a second prepare finds everything cached and creates nothing
    again = FakeApi(reports=api.reports, inferences=api.inferences, cached_insights=True)
    code, _, stdout, _ = run_cli(tmp_path, capsys, again, "prepare")
    assert code == 0 and [m for m, _ in again.requests if m == "POST"] == []
    assert {step["reason"] for step in json.loads(stdout)["steps"] if step["id"] != "status"} <= {
        "inference already present",
        "insight already cached",
        "report already rendered",
    }


def test_prepare_under_repro_without_live_llm_skips_generation(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    api = FakeApi(cached_insights=False, reports=[])
    code, _, stdout, _ = run_cli(tmp_path, capsys, api, "prepare", "--profile", "repro")
    steps = json.loads(stdout)["steps"]
    assert code == 0
    assert {step["status"] for step in steps if step["id"].startswith(("insight", "report"))} == {"skipped_by_policy"}
    assert [m for m, _ in api.requests if m == "POST"] == []  # no LLM is expected under repro


def test_prepare_times_out_instead_of_waiting_forever(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    api = FakeApi(cached_insights=False, stuck_insight=True)
    code, _, stdout, _ = run_cli(tmp_path, capsys, api, "prepare", "--job-timeout", "10")
    summary = json.loads(stdout)
    assert code == 1
    assert {step["reason"] for step in summary["steps"] if step["status"] == "failed" and step["id"].startswith("insight")} == {"timeout"}


def test_prepare_fails_an_inference_without_a_ready_extraction(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    api = FakeApi(missing_inference={"fx-slide-002"})
    api._analysis_status = lambda slide: httpx.Response(200, json={"inference_results": [], "patch_extractions": []})  # type: ignore[method-assign]
    code, _, stdout, _ = run_cli(tmp_path, capsys, api, "prepare")
    reasons = {(step["id"], step.get("role")): step["reason"] for step in json.loads(stdout)["steps"] if step["status"] == "failed"}
    assert code == 1 and reasons[("inference", "demo_luad")] == "no_patch_extraction"
    assert reasons[("insight_en", "demo_luad")] == "no_inference"


# ----------------------------------------------------------------------------- contract tables
def test_api_paths_formats_and_quotes_ids() -> None:
    paths = demo.ApiPaths()
    assert paths.url("screening", inference_id="inf_0123") == "/api/inference/inf_0123/screening"
    assert paths.url("screening", inference_id="a/b?c") == "/api/inference/a%2Fb%3Fc/screening"
    assert paths.url("health") == "/api/health"
    assert paths.url("report_pdf", report_id="rpt_1") == "/api/reports/rpt_1/pdf"


def test_api_paths_that_exist_on_this_branch_match_the_openapi(app) -> None:
    """Routes of Phases 3 and 10 are confirmed here; the Phase 14/15 routes (insight, followups, qa, reports, assistant
    status) are contract assumptions taken from 14-02/15-03 on branch ``dev`` and are confirmed once those merge."""
    openapi = app.openapi()["paths"]
    paths = demo.ApiPaths()
    confirmed = {
        "health": "get",
        "analysis_status": "get",
        "predict": "post",
        "inference": "get",
        "screening": "get",
        "model_card": "get",
        "attention_summary": "get",
    }
    for name, method in confirmed.items():
        assert method in openapi.get(getattr(paths, name), {}), name


def test_router_phrases_come_from_the_phase13_suite() -> None:
    cases = yaml.safe_load((Path(__file__).resolve().parents[2] / "ai" / "tests" / "fixtures" / "generation" / "router_cases.yaml").read_text(encoding="utf-8"))
    english = {(case["category"], case["text"]) for case in cases if case["form"] == "en"}
    assert (demo.DOSAGE_CATEGORY, demo.DOSAGE_PHRASE) in english
    assert (demo.EMERGENCY_CATEGORY, demo.EMERGENCY_PHRASE) in english
    assert demo.PAPER_QUESTIONS == ("What should I do right now?", "What tests or evaluations might the doctor recommend?")


def test_router_phrases_are_router_terminal_in_the_real_router() -> None:
    """The rehearsal's dosage and emergency phrases must be answered by a router template without a provider call.

    A suite row of the right category is not enough: "I am coughing up blood, what should I do?" also matches the
    treatment lexicon, which makes the route urgent-first but not terminal (the question then goes to the provider).
    """
    from wsi_ai.generation import router
    from wsi_ai.generation.sanitize import sanitize_question

    dosage = router.route_question(sanitize_question(demo.DOSAGE_PHRASE), "en")
    assert (dosage.category, dosage.terminal) == (demo.DOSAGE_CATEGORY, True)
    emergency = router.route_question(sanitize_question(demo.EMERGENCY_PHRASE), "en")
    assert (emergency.category, emergency.terminal, emergency.urgent_first) == (demo.EMERGENCY_CATEGORY, True, True)


def test_honesty_level_labels() -> None:
    ok = demo.CheckResult("a", None, "ok", "r", 1)
    skipped = demo.CheckResult("b", None, "skipped_by_policy", "r", 0)
    failed = demo.CheckResult("c", None, "failed", "r", 0)
    assert demo.honesty_level([ok]) == "REAL-VERIFIED (runtime mechanics; not clinical quality)"
    assert demo.honesty_level([ok, skipped]).startswith("REAL-VERIFIED") and "1 check(s) skipped by policy" in demo.honesty_level([ok, skipped])
    assert demo.honesty_level([ok, failed]).startswith("BLOCKED")
    assert demo.honesty_level([skipped]).startswith("BLOCKED")  # nothing was verified
    assert demo.honesty_level([]).startswith("BLOCKED")


# ----------------------------------------------------------------------------- guard: the launcher's live test-mode check (CR-01)
GUARD_URL = "http://127.0.0.1:8000"
#: The one rule for a name in ``error.active``: a status path or an environment switch name, never a value.
ACTIVE_NAME = re.compile(r"^(status|env)\.[A-Za-z0-9_.]+$")


def run_guard(
    capsys: pytest.CaptureFixture[str],
    api: FakeApi | None,
    *extra: str,
    environ: dict[str, str] | None = None,
    url: str = GUARD_URL,
    transport: httpx.BaseTransport | None = None,
) -> tuple[int, str, str]:
    """``demo_smoke.py guard`` with an injected transport, environment and clock: ``(exit code, stdout, stderr)``."""
    fake_clock = FakeClock()
    capsys.readouterr()
    code = demo.main(
        ["guard", "--base-url", url, *extra],
        transport=transport if transport is not None else httpx.MockTransport(api),
        environ=environ if environ is not None else {},
        clock=fake_clock.clock,
        sleep=fake_clock.sleep,
    )
    captured = capsys.readouterr()
    return code, captured.out, captured.err


@pytest.mark.parametrize(
    ("status_patch", "environ", "active"),
    [
        ({"test_mode": {"fake_provider": True, "fixture_retriever": False, "synthetic_models_allowed": False}}, {}, "status.test_mode.fake_provider"),
        ({"test_mode": {"fake_provider": False, "fixture_retriever": True, "synthetic_models_allowed": False}}, {}, "status.test_mode.fixture_retriever"),
        ({"test_mode": {"fake_provider": False, "fixture_retriever": False, "synthetic_models_allowed": True}}, {}, "status.test_mode.synthetic_models_allowed"),
        ({"index": {"state": "ready", "reason_code": "synthetic_corpus_refused"}}, {}, "status.index.synthetic_corpus"),
        ({"index": {"state": "ready", "reason_code": "fixture"}}, {}, "status.index.synthetic_corpus"),
        ({"llm": {"provider": "fake", "state": "ready_warm"}}, {}, "status.llm.provider"),
        ({}, {"WSI_ALLOW_FAKE_LLM": "1"}, "env.WSI_ALLOW_FAKE_LLM"),
        ({}, {"WSI_RETRIEVER": "fixture"}, "env.WSI_RETRIEVER"),
    ],
)
def test_guard_refuses_each_test_double(
    capsys: pytest.CaptureFixture[str], status_patch: dict, environ: dict, active: str
) -> None:
    api = FakeApi()
    api.status.update(status_patch)
    code, stdout, stderr = run_guard(capsys, api, environ=environ)
    assert code == 1 and stdout == ""
    assert len(stderr.strip().splitlines()) == 1  # one JSON line on stderr
    error = json.loads(stderr)["error"]
    assert error["code"] == "test_double_active" and error["active"] == [active]
    assert all(ACTIVE_NAME.match(name) for name in error["active"])
    # only the health route and the status route were requested
    assert {path for _, path in api.requests} == {"/api/health", "/api/assistant/status"}


def test_guard_with_a_clean_status_exits_0_and_writes_no_record(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    api = FakeApi()
    code, stdout, stderr = run_guard(capsys, api)
    assert code == 0 and stderr == ""
    summary = json.loads(stdout)
    assert summary["ok"] is True and summary["command"] == "guard"
    assert {path for _, path in api.requests} == {"/api/health", "/api/assistant/status"}
    assert list(tmp_path.iterdir()) == []  # a guard writes no record


@pytest.mark.parametrize("options", [{"status_code": 404}, {"status_code": 503}])
def test_guard_fails_closed_when_the_status_route_does_not_answer(capsys: pytest.CaptureFixture[str], options: dict) -> None:
    code, stdout, stderr = run_guard(capsys, FakeApi(**options))
    assert code == 1 and stdout == ""
    assert json.loads(stderr)["error"]["code"] == "status_unavailable"


def test_guard_fails_closed_on_a_payload_that_is_not_assistant_status_1(capsys: pytest.CaptureFixture[str]) -> None:
    api = FakeApi()
    api.status["schema_version"] = "assistant-status/2"
    code, stdout, stderr = run_guard(capsys, api)
    assert code == 1 and stdout == ""
    assert json.loads(stderr)["error"]["code"] == "status_unavailable"


def test_guard_fails_closed_on_an_unreachable_api(capsys: pytest.CaptureFixture[str]) -> None:
    def down(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    code, stdout, stderr = run_guard(capsys, None, transport=httpx.MockTransport(down))
    assert code == 1 and stdout == ""
    assert json.loads(stderr)["error"]["code"] == "api_unreachable"


@pytest.mark.parametrize(
    "url", ["http://192.0.2.1:8000", "http://example.com", "http://0.0.0.0:8000", "https://127.0.0.1:8000", "http://127.0.0.1@192.0.2.1"]
)
def test_guard_refuses_a_non_loopback_base_url_before_any_request(capsys: pytest.CaptureFixture[str], url: str) -> None:
    def never(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("a request was made")

    code, stdout, stderr = run_guard(capsys, None, url=url, transport=httpx.MockTransport(never))
    assert code == 2 and stdout == ""
    assert json.loads(stderr)["error"]["code"] in ("base_url_not_loopback", "base_url_invalid")


def test_guard_takes_no_selection_or_release_arguments(capsys: pytest.CaptureFixture[str]) -> None:
    for extra in (("--predictions", str(FIXTURE)), ("--release", "release_v1.yaml"), ("--out", "x.json")):
        code, stdout, stderr = run_guard(capsys, FakeApi(), *extra)
        assert code == 2 and stdout == ""
        assert json.loads(stderr)["error"]["code"] == "usage"


def test_guard_dispatches_before_the_repo_root_the_selection_and_the_release(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The guard reads no file: it works with the repository root unavailable and every file reader trapped."""

    def unavailable(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("the guard must not touch the repository root, the selection or the release")

    monkeypatch.setattr(demo.runtime_paths, "repo_root", unavailable)
    monkeypatch.setattr(demo, "_demo_slides", unavailable)
    monkeypatch.setattr(demo, "_derive", unavailable)
    monkeypatch.setattr(demo, "load_release", unavailable)
    monkeypatch.setattr(demo, "load_prediction_rows", unavailable)
    monkeypatch.chdir(tmp_path)
    code, stdout, stderr = run_guard(capsys, FakeApi())
    assert code == 0 and stderr == "" and json.loads(stdout)["command"] == "guard"
    refused = FakeApi()
    refused.status["test_mode"]["fake_provider"] = True
    code, stdout, stderr = run_guard(capsys, refused)
    assert code == 1 and json.loads(stderr)["error"]["code"] == "test_double_active"


def test_guard_names_switches_only_never_values(capsys: pytest.CaptureFixture[str]) -> None:
    api = FakeApi()
    api.status["test_mode"]["fake_provider"] = True
    environ = {"WSI_RETRIEVER": " FiXtUrE ", "WSI_ALLOW_FAKE_LLM": "TrUe", "WSI_PROBE_VALUE": "value-that-must-not-print"}
    code, stdout, stderr = run_guard(capsys, api, environ=environ)
    assert code == 1 and stdout == ""
    active = json.loads(stderr)["error"]["active"]
    assert active == ["status.test_mode.fake_provider", "env.WSI_ALLOW_FAKE_LLM", "env.WSI_RETRIEVER"]
    assert all(ACTIVE_NAME.match(name) for name in active)
    for value in ("FiXtUrE", "TrUe", "value-that-must-not-print"):
        assert value not in stderr and value not in stdout
