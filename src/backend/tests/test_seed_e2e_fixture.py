"""The shared E2E seeder ``scripts/seed_e2e_fixture.py`` and the API behaviour of what it seeds (Phase 10, D-51).

Every test seeds into ``tmp_path`` and serves the result through an app built on isolated ``Settings`` (every data
directory, including the encoder weights, lives in tmp: D-58, R-40). The seeded data is synthetic: the numbers are
plumbing checks, never performance.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "seed_e2e_fixture.py"


def _load_seeder() -> ModuleType:
    spec = importlib.util.spec_from_file_location("seed_e2e_fixture", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["seed_e2e_fixture"] = module
    spec.loader.exec_module(module)
    return module


seeder = _load_seeder()


def seeded_settings(root: Path, scratch: Path) -> Settings:
    """Settings over a seeded root; encoders and jobs in ``scratch`` (never the real weights)."""
    from tests.settings_factory import assistant_tmp_kwargs

    return Settings(
        data_dir=root / "raw",
        processed_dir=root / "processed",
        models_dir=root / "models",
        encoder_weights_dir=scratch / "encoders",
        jobs_dir=scratch / "jobs",
        allow_synthetic_models=True,
        ai_worker_enabled=False,
        max_open_slides=2,
        openslide_cache_bytes=0,
        cors_origins="*",
        **assistant_tmp_kwargs(scratch),
    )


# --------------------------------------------------------------------------- tracer
def test_seed_root_creates_sample(tmp_path: Path) -> None:
    root = tmp_path / "seed"
    assert seeder.main(["--root", str(root)]) == 0

    document = json.loads((root / "fixture.json").read_text(encoding="utf-8"))
    sample = document["slides"]["sample"]
    assert sample["patch_count"] == 256
    assert {"slide_id", "extraction_id", "inference_id", "model_id", "peak_patch_index", "low_patch_index"} <= set(sample)
    assert sample["peak_patch_index"] != sample["low_patch_index"]

    with TestClient(create_app(seeded_settings(root, tmp_path / "scratch"))) as client:
        response = client.get(f"/api/inference/{sample['inference_id']}/screening?lang=en")
    assert response.status_code == 200, response.text
    assert response.json()["inference_id"] == sample["inference_id"]


def test_seed_cli_forms_are_exclusive(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as combined:
        seeder.main(["--root", str(tmp_path), "--data-dir", str(tmp_path / "d")])
    assert combined.value.code == 2
    with pytest.raises(SystemExit) as partial:
        seeder.main(["--data-dir", str(tmp_path / "d")])
    assert partial.value.code == 2
    assert "--out" in capsys.readouterr().err


# --------------------------------------------------------------------------- the eight seeded slides
EXPECTED_SLIDES = ("sample", "dense", "stale", "noinfer", "noattn", "nocard", "badcard", "m1ctx")
FIXTURE_KEYS = {
    "slide_id",
    "extraction_id",
    "inference_id",
    "model_id",
    "peak_patch_index",
    "low_patch_index",
    "patch_count",
}


@pytest.fixture(scope="module")
def seeded_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One seeded root shared by the read-only behaviour tests (the dense slide makes seeding the slow part)."""
    root = tmp_path_factory.mktemp("seed_all") / "seed"
    assert seeder.main(["--root", str(root)]) == 0
    return root


@pytest.fixture(scope="module")
def seeded_fixture(seeded_root: Path) -> dict:
    return json.loads((seeded_root / "fixture.json").read_text(encoding="utf-8"))["slides"]


def test_seed_root_creates_all_slides(seeded_root: Path, seeded_fixture: dict) -> None:
    assert tuple(seeder.SEEDED_SLIDES) == EXPECTED_SLIDES
    assert set(seeded_fixture) == set(EXPECTED_SLIDES)
    for name, entry in seeded_fixture.items():
        assert set(entry) == FIXTURE_KEYS, name
        assert (seeded_root / "raw" / f"{name}.tif").is_file(), name

    assert seeded_fixture["noinfer"]["inference_id"] is None
    assert seeded_fixture["noinfer"]["model_id"] is None
    assert seeded_fixture["noinfer"]["extraction_id"].startswith("ext_")
    assert seeded_fixture["dense"]["patch_count"] >= 30000
    for name in ("sample", "stale", "noattn", "nocard", "badcard", "m1ctx"):
        assert seeded_fixture[name]["patch_count"] == 256, name
    assert seeded_fixture["nocard"]["model_id"] == "synthetic_fixture_nocard"
    assert seeded_fixture["badcard"]["model_id"] == "synthetic_fixture_badcard"
    assert seeded_fixture["m1ctx"]["model_id"] == "synthetic_fixture_context_mil"
    ids = [entry["slide_id"] for entry in seeded_fixture.values()]
    assert len(set(ids)) == len(ids)

    document = json.loads((seeded_root / "fixture.json").read_text(encoding="utf-8"))
    assert document["notes"]["dense"] == {"output_size": 32, "stride": 23, "grid": "177x177"}
    # Phase 15 D-05h: the one documented path field is `processed_dir` (the E2E pdf
    # helper locates a download's report.json through it); everything else stays ids-only.
    assert document["processed_dir"] == str(seeded_root / "processed")
    redacted = json.dumps({key: value for key, value in document.items() if key != "processed_dir"})
    assert str(seeded_root) not in redacted and ".tif" not in redacted  # ids only, never paths or file names


def test_seeded_rows_match_d36(seeded_root: Path, seeded_fixture: dict, tmp_path: Path) -> None:
    sample, stale = seeded_fixture["sample"], seeded_fixture["stale"]
    noattn, nocard = seeded_fixture["noattn"], seeded_fixture["nocard"]
    badcard, dense = seeded_fixture["badcard"], seeded_fixture["dense"]
    with TestClient(create_app(seeded_settings(seeded_root, tmp_path))) as client:
        assert client.get(f"/api/inference/{sample['inference_id']}/screening?lang=en").status_code == 200

        response = client.get(f"/api/inference/{stale['inference_id']}/screening?lang=en")
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "stale_inference"

        response = client.get(f"/api/inference/{noattn['inference_id']}/attention/summary")
        assert response.status_code == 409
        assert response.json()["error"] == {"code": "heatmap_unavailable", "detail": "attention_missing"}

        response = client.get(f"/api/models/{nocard['model_id']}/card")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "model_card_not_found"

        response = client.get(f"/api/models/{badcard['model_id']}/card")
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "model_card_invalid"

        response = client.get(f"/api/inference/{dense['inference_id']}/attention/summary")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["grid"]["overlap"] is True
        assert body["patch_count"] >= 30000

        # noinfer: a manifest and no result, so the slide is listed with its extraction and nothing else.
        extractions = client.get(f"/api/slides/{seeded_fixture['noinfer']['slide_id']}/patch-extractions").json()
        assert [e["extraction_id"] for e in extractions] == [seeded_fixture["noinfer"]["extraction_id"]]


def test_seeded_m1ctx_model_flows_select_predict_verify(
    seeded_root: Path, seeded_fixture: dict, tmp_path: Path
) -> None:
    """20D-D5: the seeded M1-shaped synthetic model flows select → predict → verified artifacts."""
    entry = seeded_fixture["m1ctx"]
    assert entry["model_id"] == "synthetic_fixture_context_mil"
    with TestClient(create_app(seeded_settings(seeded_root, tmp_path))) as client:
        # select: the model is listed with its single phikon_v2 encoder requirement.
        status = client.get(f"/api/slides/{entry['slide_id']}/analysis-status")
        assert status.status_code == 200, status.text
        models = {m["model_id"]: m for m in status.json()["models"]}
        assert models[entry["model_id"]]["encoder_ids"] == ["phikon_v2"]

        # predict: the seeded completed inference is served with the context_mil shape.
        response = client.get(f"/api/inference/{entry['inference_id']}")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["status"] == "completed"
        assert body["result"]["model_architecture"] == "context_mil"
        assert body["result"]["model_id"] == entry["model_id"]
        assert body["result"]["encoder_ids"] == ["phikon_v2"]
        assert body["result"]["has_class_contribution"] is True
        assert body["result"]["attention_schema_version"] == "1.1"

        # verify: heatmap and Screening read the written 1.1 artifacts.
        response = client.get(f"/api/inference/{entry['inference_id']}/attention/summary")
        assert response.status_code == 200, response.text
        assert response.json()["patch_count"] == entry["patch_count"] == 256
        response = client.get(f"/api/inference/{entry['inference_id']}/screening?lang=en")
        assert response.status_code == 200, response.text
        assert response.json()["inference_id"] == entry["inference_id"]


def test_seed_is_deterministic_and_idempotent(tmp_path: Path) -> None:
    first, second = tmp_path / "a", tmp_path / "b"
    assert seeder.main(["--root", str(first)]) == 0
    assert seeder.main(["--root", str(second)]) == 0
    assert seeder.main(["--root", str(second)]) == 0  # re-seeding an existing root works
    one = json.loads((first / "fixture.json").read_text(encoding="utf-8"))
    two = json.loads((second / "fixture.json").read_text(encoding="utf-8"))
    for name in ("sample", "nocard", "badcard", "noattn", "m1ctx"):
        assert one["slides"][name]["inference_id"] == two["slides"][name]["inference_id"], name
        assert one["slides"][name]["peak_patch_index"] == two["slides"][name]["peak_patch_index"], name


def test_seed_paths_resolve_from_repo_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_repo = tmp_path / "repo"
    (fake_repo / "src" / "ai" / "wsi_ai").mkdir(parents=True)
    (fake_repo / "experiments").mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.setenv("WSI_REPO_ROOT", str(fake_repo))
    monkeypatch.chdir(elsewhere)

    assert seeder.main(["--root", "rel_seed"]) == 0

    assert (fake_repo / "rel_seed" / "fixture.json").is_file()
    assert (fake_repo / "rel_seed" / "raw" / "sample.tif").is_file()
    assert not (elsewhere / "rel_seed").exists()
    assert list(elsewhere.iterdir()) == []


def test_seed_explicit_dirs_form(tmp_path: Path) -> None:
    out = tmp_path / "meta" / "fx.json"
    code = seeder.main(
        [
            "--data-dir", str(tmp_path / "d"),
            "--processed-dir", str(tmp_path / "p"),
            "--models-dir", str(tmp_path / "m"),
            "--out", str(out),
        ]
    )
    assert code == 0
    assert set(json.loads(out.read_text(encoding="utf-8"))["slides"]) == set(EXPECTED_SLIDES)
    assert (tmp_path / "d" / "dense.tif").is_file()


def test_seed_only_samples_one_slide(tmp_path: Path) -> None:
    """Phase 15 D-05h: --only seeds a single slide through the one implementation."""
    root = tmp_path / "seed"
    assert seeder.main(["--root", str(root), "--only", "sample"]) == 0
    document = json.loads((root / "fixture.json").read_text(encoding="utf-8"))
    assert list(document["slides"]) == ["sample"]
    assert document["processed_dir"] == str(root / "processed")
    with pytest.raises(SystemExit):
        seeder.main(["--root", str(root), "--only", "no_such_slide"])
