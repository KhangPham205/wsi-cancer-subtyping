"""Phase 8 multi-encoder benchmark artifacts (08 D-41, D-43, D-49; R-43, XR-09).  Torch-free.

Two artifacts per benchmarked slide role, written by :func:`write_benchmark_artifacts`:

* the **committed** JSON (``experiments/benchmarks/phase8_multi_encoder_*.json``): role labels and
  measurements only, schema ``phase8_multi_encoder_benchmark/1.0``; it refers to the id sidecar
  through ``privacy.artifact_ref`` entries in ``inputs[]``, never by path;
* the **id sidecar(s)** (git-ignored, ``<experiments runs dir>/phase8_benchmarks/``): the internal
  ``slide_``/``ext_``/``feat_`` ids, schema ``phase8-benchmark-ids/1.0``, checked with the R-43
  registry profile (internal ids allowed; barcodes, GDC UUIDs, file names and paths refused).

Nothing is written until every check passed: sidecar bytes and digests first, then the ``inputs[]``
refs, then both privacy profiles and the honesty/location rule, and only then the atomic writes
(sidecars first, committed file last).  Nothing returned or raised contains a path or matched text.

Imports are stdlib plus ``wsi_ai.privacy`` and ``wsi_ai.runtime.paths`` only, so the FastAPI
process and the experiments CLIs can import it without PyTorch.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from wsi_ai.privacy import (
    PrivacyLeakError,
    artifact_ref,
    assert_committed_json_clean,
    assert_public_payload_clean,
)
from wsi_ai.runtime.paths import assert_run_dir_allowed, experiments_runs_dir, repo_root

BENCHMARK_SCHEMA = "phase8_multi_encoder_benchmark/1.0"
IDS_SIDECAR_SCHEMA = "phase8-benchmark-ids/1.0"
SLIDE_ROLES = ("cmu1", "tcga_40x_bench_a")
J2K_ROLE = "tcga_j2k_bench_b"
SIDECAR_DIRNAME = "phase8_benchmarks"

#: Same tuple as ``wsi_ai.datasets.cohort_batch.HONESTY_LEVELS`` (copied to keep this import light;
#: a test asserts equality).
HONESTY_LEVELS = ("REAL-VERIFIED", "SYNTHETIC-TESTED")

BENCHMARK_TOP_KEYS = (
    "schema",
    "honesty_level",
    "measured_at",
    "slide_role",
    "patch_count",
    "slide",
    "host",
    "software",
    "gpu_idle_snapshot",
    "lease",
    "read_throughput",
    "configs",
    "full_extraction",
    "resnet_parity",
    "precision_parity",
    "thermal",
    "cohort_projection",
    "selection",
    "j2k",
    "comparison_to_research",
    "inputs",
)

IDS_SIDECAR_KEYS = (
    "schema",
    "slide_role",
    "slide_id",
    "extraction_id",
    "patch_count",
    "feature_ids",
    "resnet_parity",
    "partition",
    "cv_split_sha256",
    "cohort_extractions_sha256",
)


class BenchmarkArtifactError(Exception):
    """A benchmark artifact was refused before anything was written.

    ``code`` is one of ``privacy_leak``, ``synthetic_in_committed_dir``, ``invalid_payload``.  The
    message never contains a path or the text of a matched identifier.
    """

    CODES = ("privacy_leak", "synthetic_in_committed_dir", "invalid_payload")

    def __init__(self, code: str, message: str) -> None:
        if code not in self.CODES:  # pragma: no cover - programming error
            raise ValueError("unknown BenchmarkArtifactError code")
        self.code = code
        super().__init__(f"{code}: {message}")


# --------------------------------------------------------------------------- sidecar
def build_ids_sidecar(
    *,
    slide_role: str,
    slide_id: str,
    extraction_id: str,
    patch_count: int,
    feature_ids: Mapping[str, str],
    resnet_parity: Mapping[str, Any] | None,
    partition: str | None,
    cv_split_sha256: str | None,
    cohort_extractions_sha256: str | None,
) -> dict:
    """The id sidecar of one benchmark role (08 D-41): exactly :data:`IDS_SIDECAR_KEYS`, schema first."""
    return {
        "schema": IDS_SIDECAR_SCHEMA,
        "slide_role": slide_role,
        "slide_id": slide_id,
        "extraction_id": extraction_id,
        "patch_count": patch_count,
        "feature_ids": dict(feature_ids),
        "resnet_parity": None if resnet_parity is None else dict(resnet_parity),
        "partition": partition,
        "cv_split_sha256": cv_split_sha256,
        "cohort_extractions_sha256": cohort_extractions_sha256,
    }


def canonical_bytes(obj: object) -> bytes:
    """Canonical JSON bytes: sorted keys, 2-space indent, ASCII, trailing newline, no timestamps added."""
    return (json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=True, allow_nan=False) + "\n").encode("ascii")


def sidecar_dir() -> Path:
    """``<experiments runs dir>/phase8_benchmarks`` (R-25: checked with ``assert_run_dir_allowed``)."""
    return assert_run_dir_allowed(experiments_runs_dir() / SIDECAR_DIRNAME)


# --------------------------------------------------------------------------- writer
def _fail_privacy(what: str, err: PrivacyLeakError) -> BenchmarkArtifactError:
    # PrivacyLeakError renders pointer:kind pairs only (never the matched text).
    return BenchmarkArtifactError("privacy_leak", f"{what}: {err}")


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _sidecar_roles(slide_role: str, sidecars: Mapping[str, Mapping]) -> list[str]:
    roles = list(sidecars)
    allowed = [slide_role] if slide_role == "cmu1" else [slide_role, J2K_ROLE]
    if roles != allowed[: len(roles)] or not roles or roles[0] != slide_role:
        raise BenchmarkArtifactError(
            "invalid_payload",
            "sidecars must be keyed by the payload's slide_role first, then the J2K role (TCGA file only)",
        )
    for role in roles:
        sidecar = sidecars[role]
        if sidecar.get("schema") != IDS_SIDECAR_SCHEMA or sidecar.get("slide_role") != role:
            raise BenchmarkArtifactError("invalid_payload", "a sidecar's schema or slide_role does not match its key")
    return roles


def write_benchmark_artifacts(
    payload: Mapping[str, Any],
    sidecars: Mapping[str, Mapping[str, Any]],
    *,
    committed_path: Path | str,
    extra_inputs: Iterable[Mapping[str, str]] = (),
) -> dict[str, str]:
    """Write the id sidecar(s) and the committed benchmark JSON; refuse before writing anything.

    ``sidecars`` maps role -> sidecar dict, the payload's own role first, then ``J2K_ROLE`` when
    present.  ``payload`` holds every :data:`BENCHMARK_TOP_KEYS` entry except ``inputs``, which is
    set here from the exact sidecar bytes (``phase8_bench_ids_<role>`` refs) followed by
    ``extra_inputs``.  Returns ``{role: sidecar sha256, "committed": committed sha256}``.
    """
    expected_keys = set(BENCHMARK_TOP_KEYS) - {"inputs"}
    if not isinstance(payload, Mapping) or set(payload) != expected_keys:
        raise BenchmarkArtifactError("invalid_payload", "the payload must hold every top-level key except inputs")
    if payload["schema"] != BENCHMARK_SCHEMA:
        raise BenchmarkArtifactError("invalid_payload", "the payload schema is not the Phase 8 benchmark schema")
    if payload["honesty_level"] not in HONESTY_LEVELS:
        raise BenchmarkArtifactError("invalid_payload", f"honesty_level must be one of {HONESTY_LEVELS}")
    slide_role = payload["slide_role"]
    if slide_role not in SLIDE_ROLES:
        raise BenchmarkArtifactError("invalid_payload", "unknown slide_role")
    roles = _sidecar_roles(slide_role, sidecars)

    # 1. canonical bytes and digest of every sidecar, and the refs derived from the exact bytes
    try:
        sidecar_bytes = {role: canonical_bytes(sidecars[role]) for role in roles}
    except (TypeError, ValueError):
        raise BenchmarkArtifactError("invalid_payload", "a sidecar is not JSON-serialisable") from None
    sidecar_sha = {role: hashlib.sha256(data).hexdigest() for role, data in sidecar_bytes.items()}
    try:
        inputs = [artifact_ref(f"phase8_bench_ids_{role}", sidecar_sha[role]) for role in roles]
        inputs.extend(dict(ref) for ref in extra_inputs)
    except (TypeError, ValueError):
        raise BenchmarkArtifactError("invalid_payload", "extra_inputs must be {artifact, sha256} refs") from None

    ordered = {key: payload[key] for key in BENCHMARK_TOP_KEYS if key != "inputs"}
    ordered["inputs"] = inputs
    try:
        committed_bytes = (
            json.dumps(ordered, indent=2, sort_keys=False, ensure_ascii=True, allow_nan=False) + "\n"
        ).encode("ascii")
    except (TypeError, ValueError):
        raise BenchmarkArtifactError("invalid_payload", "the payload is not JSON-serialisable") from None

    # 2. both privacy profiles, on exactly what would be written
    for role in roles:
        try:
            assert_public_payload_clean(json.loads(sidecar_bytes[role]))
        except PrivacyLeakError as err:
            raise _fail_privacy(f"sidecar {role}", err) from None
    try:
        assert_committed_json_clean(json.loads(committed_bytes))
    except PrivacyLeakError as err:
        raise _fail_privacy("committed payload", err) from None

    # 3. synthetic measurements never land in the committed benchmarks directory (T-08-15)
    target = Path(committed_path).resolve()
    if payload["honesty_level"] != "REAL-VERIFIED":
        committed_dir = (repo_root() / "experiments" / "benchmarks").resolve()
        if target == committed_dir or target.is_relative_to(committed_dir):
            raise BenchmarkArtifactError(
                "synthetic_in_committed_dir",
                "a synthetic-tested measurement may not be written to experiments/benchmarks",
            )

    # 4. writes: sidecars first (their digests are already in the committed refs), committed file last
    directory = sidecar_dir()
    for role in roles:
        _atomic_write_bytes(directory / f"phase8_bench_ids_{role}.json", sidecar_bytes[role])
    _atomic_write_bytes(target, committed_bytes)

    result = dict(sidecar_sha)
    result["committed"] = hashlib.sha256(committed_bytes).hexdigest()
    return result
