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
