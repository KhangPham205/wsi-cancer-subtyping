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

:func:`cohort_parameters` encodes the D-43 overnight worker rule and the multi-night split as a
tested function (08-15 fills the committed ``cohort_projection`` with it; 08-03 reads it back).

Imports are stdlib plus ``wsi_ai.privacy`` and ``wsi_ai.runtime.paths`` only, so the FastAPI
process and the experiments CLIs can import it without PyTorch.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
from collections.abc import Iterable, Mapping, Sequence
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
#: ``adhoc_slide``: a ``--multi`` run of any slide other than the pinned CMU-1 reference (never REAL-VERIFIED).
ADHOC_ROLE = "adhoc_slide"
SLIDE_ROLES = ("cmu1", ADHOC_ROLE, "tcga_40x_bench_a")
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

#: The two new encoders of the dual path (D-02); the dual configs of D-43 hold exactly these.
DUAL_ENCODERS = frozenset({"convnextv2_tiny_in22k_imagenet", "swin_tiny_in22k_imagenet"})
COMPRESSIONS = ("JPEG", "J2K")

# D-43 / D-49 thresholds (08-CONTEXT).
READ_WAIT_SHARE_THRESHOLD = 0.10
MIN_SYSTEM_MEM_AVAILABLE_MIB = 1024.0
MAX_PROCESS_TREE_PSS_MIB = 3584.0  # 3.5 GiB
MAX_SWAP_USED_DELTA_MIB = 0.0
SPLIT_ACROSS_NIGHTS_HOURS = 8.0
COHORT_RULE_LABEL = "D-43 (swap_used_delta_mib <= 0, F-05)"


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
    allowed = [slide_role, J2K_ROLE] if slide_role == "tcga_40x_bench_a" else [slide_role]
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


# --------------------------------------------------------------------------- D-43 cohort parameters
def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _dual_config(configs: object, num_workers: int, where: str) -> Mapping:
    """The one dual-encoder config at *num_workers*; zero or several (e.g. two batch sizes) raise ``ValueError``."""
    matches: list[Mapping] = []
    if isinstance(configs, Sequence) and not isinstance(configs, (str, bytes)):
        matches = [
            config
            for config in configs
            if isinstance(config, Mapping)
            and config.get("num_workers") == num_workers
            and isinstance(config.get("encoders"), Sequence)
            and frozenset(config["encoders"]) == DUAL_ENCODERS
            and len(config["encoders"]) == len(DUAL_ENCODERS)
        ]
    if not matches:
        raise ValueError(f"no dual-encoder config at {num_workers} workers in {where}")
    if len(matches) > 1:
        raise ValueError(
            f"{len(matches)} dual-encoder configs at {num_workers} workers in {where}: "
            "the D-43 rule needs exactly one (measure a single batch size)"
        )
    return matches[0]


def _memory_ok_w4(config: Mapping) -> bool:
    """The three D-49 limits at 4 workers; a missing or non-numeric value fails closed."""
    memory = config.get("memory")
    if not isinstance(memory, Mapping):
        return False
    available = _number(memory.get("system_mem_available_min_mib"))
    pss = _number(memory.get("process_tree_peak_pss_mib"))
    swap = _number(memory.get("swap_used_delta_mib"))
    if available is None or pss is None or swap is None:
        return False
    return (
        available >= MIN_SYSTEM_MEM_AVAILABLE_MIB
        and pss <= MAX_PROCESS_TREE_PSS_MIB
        and swap <= MAX_SWAP_USED_DELTA_MIB
    )


def cohort_parameters(tcga_payload: Mapping[str, Any]) -> dict:
    """The D-43 overnight worker rule and multi-night split for a committed TCGA benchmark payload.

    ``--num-workers 4`` only if the dual config at 2 workers has ``read_wait_share`` > 0.10 (exactly
    0.10 does not count; the JPEG slide and the J2K block each hold exactly one dual config per worker
    count, a second batch size is refused) AND the dual config at 4 workers (the JPEG slide and the J2K block) keeps
    ``system_mem_available_min_mib >= 1024``, ``process_tree_peak_pss_mib <= 3584`` and
    ``swap_used_delta_mib <= 0`` (F-05 reading); a missing value fails closed to 2 workers.
    ``projected_hours_dual`` sums ``patches / dual rate / 3600`` over the compressions (dual rate at
    the chosen worker count), rounded with ``round(x, 2)``; ``split_across_nights`` is
    ``projected_hours_dual > 8.0``.  Raises :class:`ValueError` naming a missing dual config or input.
    """
    j2k = tcga_payload.get("j2k")
    if not isinstance(j2k, Mapping):
        raise ValueError("the payload has no j2k block (a TCGA benchmark carries the J2K slide too)")  # noqa: TRY004 - ValueError is the contract
    configs_by_compression = {"JPEG": tcga_payload.get("configs"), "J2K": j2k.get("configs")}
    where = {"JPEG": "configs", "J2K": "j2k.configs"}
    w2 = {c: _dual_config(configs_by_compression[c], 2, where[c]) for c in COMPRESSIONS}
    w4 = {c: _dual_config(configs_by_compression[c], 4, where[c]) for c in COMPRESSIONS}

    read_wait_w2: dict[str, float | None] = {c: _number(w2[c].get("read_wait_share")) for c in COMPRESSIONS}
    wait_condition = any(share is not None and share > READ_WAIT_SHARE_THRESHOLD for share in read_wait_w2.values())
    memory_ok_w4 = {c: _memory_ok_w4(w4[c]) for c in COMPRESSIONS}
    num_workers = 4 if wait_condition and all(memory_ok_w4.values()) else 2

    projection = tcga_payload.get("cohort_projection")
    by_compression = projection.get("by_compression") if isinstance(projection, Mapping) else None
    if not isinstance(by_compression, Mapping):
        raise ValueError("the payload has no cohort_projection.by_compression")  # noqa: TRY004
    chosen = w4 if num_workers == 4 else w2
    rates: dict[str, float] = {}
    hours = 0.0
    for compression in COMPRESSIONS:
        entry = by_compression.get(compression)
        patches = _number(entry.get("patches")) if isinstance(entry, Mapping) else None
        rate = _number(chosen[compression].get("patches_per_second"))
        if patches is None or patches < 0:
            raise ValueError(f"cohort_projection.by_compression.{compression}.patches is missing")
        if rate is None or not math.isfinite(rate) or rate <= 0:
            raise ValueError(f"the dual config for {compression} has no positive patches_per_second")
        rates[compression] = rate
        hours += patches / rate / 3600.0
    projected_hours = round(hours, 2)
    return {
        "num_workers": num_workers,
        "read_wait_share_w2": read_wait_w2,
        "memory_ok_w4": memory_ok_w4,
        "rule": COHORT_RULE_LABEL,
        "projected_hours_dual": projected_hours,
        "split_across_nights": projected_hours > SPLIT_ACROSS_NIGHTS_HOURS,
        "dual_patches_per_second": rates,
    }
