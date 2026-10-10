"""Per-run provenance manifest ``run_manifest.json`` (EVL-02 manifest part; D-38).

Torch-free. Every run records the protocol hash (EVL-03), honesty level and
test-access count; no absolute path ever lands in the file (D-02).
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path

from wsi_ai.evaluation.protocol import load_protocol, protocol_file_sha256
from wsi_ai.runtime.paths import (
    assert_no_absolute_paths,
    assert_run_dir_allowed,
    eval_protocol_path,
    relative_to_repo,
)

RUN_MANIFEST_SCHEMA = "run-manifest/1.0"
HONESTY_LEVELS = ("IMPLEMENTED", "SYNTHETIC-TESTED", "REAL-VERIFIED", "TRAINED-ON-REAL", "BLOCKED")
MANIFEST_FILENAME = "run_manifest.json"


class RunManifestError(ValueError):
    """The run manifest cannot be written or read."""


def make_run_id(*args, **kwargs):  # RED stub
    raise NotImplementedError


def honesty_level_for(*args, **kwargs):  # RED stub
    raise NotImplementedError


def git_state(*args, **kwargs):  # RED stub
    raise NotImplementedError


def hardware_snapshot(*args, **kwargs):  # RED stub
    raise NotImplementedError


def software_snapshot(*args, **kwargs):  # RED stub
    raise NotImplementedError


def update_run_manifest(*args, **kwargs):  # RED stub
    raise NotImplementedError


def load_run_manifest(*args, **kwargs):  # RED stub
    raise NotImplementedError


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_run_manifest(
    run_dir: Path,
    *,
    run_id: str,
    kind: str,
    honesty_level: str,
    config_path: Path | None = None,
    config_sha256: str | None = None,
    data: Mapping,
    split: Mapping | None = None,
    models: Sequence = (),
    encoders: Sequence = (),
    seeds: object = None,
    gpu_lease: object = None,
    test_access: Mapping | None = None,
    deviations: Sequence = (),
    extra: Mapping | None = None,
    status: str = "completed",
) -> Path:
    """Write ``<run_dir>/run_manifest.json`` atomically and return its path."""
    run_path = assert_run_dir_allowed(Path(run_dir))
    proto_path = eval_protocol_path()
    try:
        proto = load_protocol(proto_path, require_frozen=False)
        proto_sha = protocol_file_sha256(proto_path)
    except (OSError, ValueError) as exc:
        raise RunManifestError("the evaluation protocol file is missing or invalid") from exc
    now = _now_iso()
    payload = {
        "schema": RUN_MANIFEST_SCHEMA,
        "run_id": run_id,
        "kind": kind,
        "status": status,
        "created_at": now,
        "finished_at": now,
        "honesty_level": honesty_level,
        "eval_protocol": {
            "path": relative_to_repo(proto_path),
            "sha256": proto_sha,
            "status": proto["status"],
            "protocol_version": proto["protocol_version"],
        },
        "config": {
            "path": relative_to_repo(config_path) if config_path is not None else None,
            "sha256": config_sha256,
        },
        "data": dict(data),
        "split": dict(split) if split is not None else None,
        "models": list(models),
        "encoders": list(encoders),
        "seeds": seeds,
        "gpu_lease": gpu_lease,
        "test_access": dict(test_access) if test_access is not None else None,
        "test_access_count": 0,
        "deviations": list(deviations),
    }
    if extra:
        payload.update(extra)
    assert_no_absolute_paths(payload, where="run_manifest")
    run_path.mkdir(parents=True, exist_ok=True)
    target = run_path / MANIFEST_FILENAME
    blob = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    fd, tmp = tempfile.mkstemp(dir=run_path, prefix=".run_manifest.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(blob)
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return target
