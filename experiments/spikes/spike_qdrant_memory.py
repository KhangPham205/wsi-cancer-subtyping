"""SPK-02 (part 2): qdrant-client ``:memory:`` hydration and query cost (ADR-30 draft).

Operator-run measurement script (not pytest, not product code). It builds random
unit vectors with synthetic payloads, writes them to ``vectors.npy`` and
``chunks.jsonl`` under ``data/spikes/qdrant/`` (git-ignored), then times how long
a ``QdrantClient(location=":memory:")`` needs to import, hydrate from those
files and answer ``query_points`` with and without ``MatchAny`` filters. The
results carry counts and timings only: no point ids and no payload values.

    src/backend/.venv/bin/python experiments/spikes/spike_qdrant_memory.py \\
        --points 2000 --dim 1024 --queries 200 --seed 0 \\
        --out experiments/benchmarks/qdrant_memory.json

It is CPU-only. Run it with nothing else executing so the timings are clean.
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, Sequence

import numpy as np

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import spikelib  # noqa: E402

SPIKE_ID = "SPK-02"
ADR = "ADR-30"
RESULT_NAME = "qdrant_memory"
COLLECTION = "spike"
CONTENT_NOTE = "synthetic fixture; runtime measurement only"
UPLOAD_BATCH_SIZE = 256
QUERY_LIMIT = 20
N_SOURCES = 20
TOPICS = (
    "registration",
    "labelling",
    "transport",
    "reception",
    "scanning",
    "reporting",
    "data_entry",
    "maintenance",
)
LABEL_SETS = (["LUAD"], ["LUSC"], ["LUAD", "LUSC"])
SECTIONS = ("overview", "procedure", "exceptions", "records")
LANGUAGES = ("en", "vi")
FILTER_KEYS = ("source_id", "applicable_labels", "topic")


# --------------------------------------------------------------------------- pure helpers
def point_id(chunk_id: str) -> str:
    """Deterministic point id: ``uuid5(NAMESPACE_OID, chunk_id)``."""
    return str(uuid.uuid5(uuid.NAMESPACE_OID, chunk_id))


def make_points(n: int, dim: int, seed: int) -> tuple[np.ndarray, list[dict[str, Any]]]:
    """Random unit float32 vectors and synthetic payloads (20 sources, 8 topics)."""
    rng = np.random.default_rng(seed)
    vectors = rng.standard_normal((n, dim)).astype(np.float32)
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    payloads: list[dict[str, Any]] = []
    for index in range(n):
        payloads.append(
            {
                "chunk_id": f"chunk-{index:06d}",
                "source_id": f"S{index % N_SOURCES:02d}",
                "applicable_labels": list(LABEL_SETS[index % len(LABEL_SETS)]),
                "topic": TOPICS[index % len(TOPICS)],
                "section": SECTIONS[index % len(SECTIONS)],
                "language": LANGUAGES[index % len(LANGUAGES)],
            }
        )
    return vectors, payloads


def brute_force_top1(vectors: np.ndarray, queries: np.ndarray) -> np.ndarray:
    """Index of the highest dot product for each query (unit vectors, so the cosine ranking)."""
    scores = queries.astype(np.float64) @ vectors.astype(np.float64).T
    return np.argmax(scores, axis=1)


def top1_agreement(expected_indices: Sequence[int], got_point_ids: Sequence[str], point_ids: Sequence[str]) -> float:
    """Fraction of queries whose qdrant top-1 id equals the brute-force top-1 id."""
    if len(expected_indices) == 0:
        return 0.0
    hits = sum(1 for idx, got in zip(expected_indices, got_point_ids) if point_ids[int(idx)] == got)
    return hits / len(expected_indices)


def _vm_rss_mb() -> float | None:
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) / 1024.0
    except (OSError, ValueError, IndexError):
        return None
    return None


def _latency(timings_ms: Sequence[float]) -> dict[str, Any]:
    pct = spikelib.percentiles(timings_ms, (50, 95))
    return {"n": len(timings_ms), "p50_ms": pct["p50"], "p95_ms": pct["p95"]}


def _import_qdrant() -> tuple[Any, Any]:
    """Import ``qdrant_client`` and its models; raises ``ModuleNotFoundError`` when not installed."""
    client_module = importlib.import_module("qdrant_client")
    models = importlib.import_module("qdrant_client.models")
    return client_module, models


# --------------------------------------------------------------------------- measurement
def _write_files(workdir: Path, vectors: np.ndarray, payloads: list[dict[str, Any]]) -> tuple[Path, Path]:
    vectors_path = workdir / "vectors.npy"
    chunks_path = workdir / "chunks.jsonl"
    np.save(vectors_path, vectors, allow_pickle=False)
    with open(chunks_path, "w", encoding="utf-8") as handle:
        for payload in payloads:
            handle.write(json.dumps(payload, sort_keys=True) + "\n")
    return vectors_path, chunks_path


def _filters(models: Any) -> dict[str, Any]:
    def match(key: str, values: list[str]) -> Any:
        return models.Filter(must=[models.FieldCondition(key=key, match=models.MatchAny(any=values))])

    return {
        "source_id": match("source_id", ["S03", "S07", "S11"]),
        "applicable_labels": match("applicable_labels", ["LUAD"]),
        "topic": match("topic", ["scanning", "reporting"]),
    }


def measure_store(
    models: Any,
    client_module: Any,
    *,
    n_points: int,
    dim: int,
    queries: int,
    seed: int,
    workdir: Path,
) -> dict[str, Any]:
    """Hydrate a ``:memory:`` collection from files and time the queries."""
    vectors, payloads = make_points(n_points, dim, seed)
    vectors_path, chunks_path = _write_files(workdir, vectors, payloads)
    del vectors, payloads  # hydrate only from the files, as the product would

    rss_before = _vm_rss_mb()
    total_started = time.perf_counter()

    started = time.perf_counter()
    loaded = np.load(vectors_path, allow_pickle=False)
    chunks = [json.loads(line) for line in chunks_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    t_load = time.perf_counter() - started

    started = time.perf_counter()
    client = client_module.QdrantClient(location=":memory:")
    t_client = time.perf_counter() - started

    started = time.perf_counter()
    VectorParams, Distance = models.VectorParams, models.Distance
    client.create_collection(
        collection_name=COLLECTION,
        vectors_config=VectorParams(size=dim, distance=Distance.COSINE),
    )
    t_create = time.perf_counter() - started

    started = time.perf_counter()
    point_ids = [point_id(chunk["chunk_id"]) for chunk in chunks]
    points = [
        models.PointStruct(id=pid, vector=loaded[index].tolist(), payload=chunk)
        for index, (pid, chunk) in enumerate(zip(point_ids, chunks))
    ]
    t_structs = time.perf_counter() - started

    started = time.perf_counter()
    client.upload_points(collection_name=COLLECTION, points=points, batch_size=UPLOAD_BATCH_SIZE)
    t_upload = time.perf_counter() - started
    t_total = time.perf_counter() - total_started
    rss_after = _vm_rss_mb()

    query_rng = np.random.default_rng(seed + 1)
    query_vectors = query_rng.standard_normal((queries, dim)).astype(np.float32)
    query_vectors /= np.linalg.norm(query_vectors, axis=1, keepdims=True)

    timings: list[float] = []
    top_ids: list[str] = []
    for vec in query_vectors:
        started = time.perf_counter()
        response = client.query_points(
            collection_name=COLLECTION, query=vec.tolist(), limit=QUERY_LIMIT, with_payload=True
        )
        timings.append((time.perf_counter() - started) * 1000.0)
        top_ids.append(str(response.points[0].id) if response.points else "")
    agreement = top1_agreement(brute_force_top1(loaded, query_vectors), top_ids, point_ids)

    filtered: dict[str, Any] = {}
    for key, condition in _filters(models).items():
        filter_timings: list[float] = []
        for vec in query_vectors:
            started = time.perf_counter()
            client.query_points(
                collection_name=COLLECTION,
                query=vec.tolist(),
                query_filter=condition,
                limit=QUERY_LIMIT,
                with_payload=True,
            )
            filter_timings.append((time.perf_counter() - started) * 1000.0)
        filtered[key] = _latency(filter_timings)

    return {
        "n_points": n_points,
        "dim": dim,
        "hydrate_from_files_s": {
            "load": t_load,
            "client": t_client,
            "create_collection": t_create,
            "point_structs": t_structs,
            "upload_points": t_upload,
            "total": t_total,
        },
        "unfiltered": _latency(timings),
        "filtered": filtered,
        "exact_top1_agreement": agreement,
        "rss_before_mb": rss_before,
        "rss_after_mb": rss_after,
        "rss_delta_mb": (rss_after - rss_before) if rss_before is not None and rss_after is not None else None,
    }


def decide_qdrant(*, agreement: float | None, torch_imported: bool | None) -> dict[str, Any]:
    """ADR-30 verdict for the vector store: exact search and no torch import (Phase 12 constraint)."""
    reasons: list[str] = []
    if agreement is None or agreement < 1.0:
        reasons.append("exact_top1_agreement_below_1")
    if torch_imported:
        reasons.append("qdrant_client_imports_torch")
    if reasons:
        return {"verdict": "blocked", "reasons": reasons, "recommended": {}, "adr": ADR}
    return {
        "verdict": "go",
        "reasons": ["hydration_and_query_measured"],
        "recommended": {"location": ":memory:", "distance": "cosine", "upload_batch_size": UPLOAD_BATCH_SIZE},
        "adr": ADR,
    }


def _blocked(
    args: argparse.Namespace,
    reason: str,
    notes: list[str],
    allowed_root: Path | None,
    start_snapshot: dict[str, Any] | None = None,
) -> Path:
    env = spikelib.make_envelope(
        spike_id=SPIKE_ID,
        name=RESULT_NAME,
        results={"requested": {"points": args.points, "dim": args.dim, "queries": args.queries}},
        decision={"verdict": "blocked", "reasons": [reason], "recommended": {}, "adr": ADR},
        honesty_level="BLOCKED",
        blocked_reason=reason,
        conditions={"notes": [CONTENT_NOTE, *notes]},
        start_snapshot=start_snapshot,
        packages=("qdrant-client", "numpy"),
        notes=notes,
    )
    return spikelib.write_result(args.out, env, allowed_root=allowed_root)


def run(args: argparse.Namespace, *, allowed_root: Path | None = None, workdir: Path | None = None) -> Path:
    """Measure the store; ``workdir`` (a directory) replaces ``data/spikes/qdrant`` in tests."""
    start = spikelib.conditions_snapshot()  # before the import and the measurement, not at write time
    notes = ["upload_points time excludes PointStruct construction, which is reported as point_structs"]
    torch_before = "torch" in sys.modules
    started = time.perf_counter()
    rss_start = _vm_rss_mb()
    try:
        client_module, models = _import_qdrant()
    except ModuleNotFoundError:
        return _blocked(args, "qdrant_client_not_installed", notes, allowed_root, start)
    import_s = time.perf_counter() - started
    torch_after = "torch" in sys.modules
    rss_after_import = _vm_rss_mb()

    if workdir is None:
        workdir = spikelib.spike_local_dir("qdrant")
    workdir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=workdir) as temp:
        results = measure_store(
            models,
            client_module,
            n_points=args.points,
            dim=args.dim,
            queries=args.queries,
            seed=args.seed,
            workdir=Path(temp),
        )
        extra = None
        if args.points_extra:
            extra = measure_store(
                models,
                client_module,
                n_points=args.points_extra,
                dim=args.dim,
                queries=args.queries,
                seed=args.seed,
                workdir=Path(temp),
            )
    results["import_s"] = import_s
    results["import_rss_delta_mb"] = (
        rss_after_import - rss_start if rss_start is not None and rss_after_import is not None else None
    )
    results["torch_in_sys_modules_before_import"] = torch_before
    results["torch_in_sys_modules_after_import"] = torch_after
    results["library_version"] = spikelib.package_versions(["qdrant-client"]).get("qdrant-client")
    results["fixture"] = {"synthetic": True, "content": CONTENT_NOTE, "n_sources": N_SOURCES, "n_topics": len(TOPICS)}
    if extra is not None:
        results["extra"] = extra
    # torch can only be blamed on qdrant_client when it was not already imported by this process
    decision = decide_qdrant(
        agreement=results["exact_top1_agreement"], torch_imported=torch_after and not torch_before
    )
    blocked = decision["verdict"] == "blocked"
    env = spikelib.make_envelope(
        spike_id=SPIKE_ID,
        name=RESULT_NAME,
        results=results,
        decision=decision,
        start_snapshot=start,
        honesty_level="BLOCKED" if blocked else "REAL-VERIFIED",
        blocked_reason=decision["reasons"][0] if blocked else None,
        conditions={
            "notes": [CONTENT_NOTE, "CPU only; random unit vectors, so timings say nothing about retrieval quality"],
            "percentile_method": "spikelib.percentiles: linear interpolation (numpy percentile)",
        },
        packages=("qdrant-client", "numpy"),
        notes=notes,
    )
    return spikelib.write_result(args.out, env, allowed_root=allowed_root)


# --------------------------------------------------------------------------- CLI
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--points", type=int, default=2000)
    parser.add_argument("--points-extra", type=int, default=None, help="optional second, larger run (e.g. 5000)")
    parser.add_argument("--dim", type=int, default=1024)
    parser.add_argument("--queries", type=int, default=200)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", required=True, help="result JSON inside experiments/benchmarks/")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        args.out = spikelib.resolve_cli_path(args.out, kind="benchmark_out")
    except spikelib.SpikePathError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.points < 1 or args.dim < 1 or args.queries < 1:
        print("error: --points, --dim and --queries must be positive", file=sys.stderr)
        return 2
    print(run(args))
    return 0


if __name__ == "__main__":
    sys.exit(main())
