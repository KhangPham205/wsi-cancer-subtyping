"""run_manifest.json writer (EVL-02 manifest part; D-38)."""

from __future__ import annotations

import json

from wsi_ai.evaluation.protocol import protocol_file_sha256
from wsi_ai.evaluation.run_manifest import RUN_MANIFEST_SCHEMA, write_run_manifest
from wsi_ai.runtime.paths import experiments_runs_dir

CORE_KEYS = {
    "schema", "run_id", "kind", "status", "created_at", "finished_at", "honesty_level",
    "eval_protocol", "config", "data", "split", "models", "encoders", "seeds",
    "test_access", "test_access_count", "deviations", "gpu_lease",
}


def test_required_fields_and_protocol_sha() -> None:
    run_dir = experiments_runs_dir() / "r1"
    path = write_run_manifest(
        run_dir,
        run_id="r1",
        kind="train",
        honesty_level="SYNTHETIC-TESTED",
        data={"task_id": "t", "dataset_sha256": None, "source": "synthetic"},
    )
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert CORE_KEYS <= set(payload)
    assert payload["schema"] == RUN_MANIFEST_SCHEMA
    assert payload["eval_protocol"]["sha256"] == protocol_file_sha256()
    assert payload["eval_protocol"]["path"] == "experiments/configs/eval_protocol.yaml"
    assert payload["models"] == [] and payload["encoders"] == [] and payload["deviations"] == []
    assert payload["seeds"] is None
