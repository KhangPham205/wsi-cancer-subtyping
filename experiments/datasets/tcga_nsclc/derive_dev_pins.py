#!/usr/bin/env python3
"""Dev-subset proof CLI for the TV2 development-only handoff (Phases 19-20; ``wsi_ai.datasets.dev_subset``).

``derive``           run the proof P1-P4 and write the dev-pinned task config, extraction registry (+ sidecar) and
                     ``dev_subset_proof.json`` into ``--out-dir``. Exit 0 on success, 3 on a failed check.
``map-extractions``  prove each grid recomputed on another host equals its pinned Phase 7 grid (R1) and write the
                     old -> new extraction-id map plus the re-hosted registry (the pinned ids hash the slide file's
                     mtime and inode, so a re-downloaded slide can never reproduce them). Exit 3 on any difference.
``verify-features``  the N/N coverage check of feature caches against the dev-pinned registry (torch-free; the
                     ``prepare_features.py --verify-only`` path needs the frozen split, which the dev-only handoff
                     cannot satisfy). Writes ``--features-out`` (the ``cohort-features`` registry, privacy-scanned) and
                     exits 0 only when every slide is ``ok``, else 6.

Output is JSON on stdout: counts, statuses and sha256 values only, never an identifier.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from wsi_ai import privacy
from wsi_ai.datasets import cohort_batch
from wsi_ai.datasets.dev_subset import (
    DEV_REGISTRY_NAME,
    EXTRACTION_MAP_NAME,
    KAGGLE_REGISTRY_NAME,
    PROOF_NAME,
    DevSubsetError,
    build_extraction_map,
    derive_dev_pins,
    sha256_file,
)
from wsi_ai.features.encoder_specs import encoder_availability, get_encoder_spec

EXIT_OK, EXIT_CONFIG, EXIT_INTEGRITY, EXIT_COVERAGE = 0, 2, 3, 6


def _emit(payload: dict) -> None:
    print(json.dumps(payload, indent=1, sort_keys=True))


def _derive(args: argparse.Namespace) -> int:
    try:
        proof = derive_dev_pins(task_config=args.task_config, label_csv=args.label_csv, selection_csv=args.selection_csv,
                                split=args.split, registry=args.registry, handoff_sums=args.handoff_sums,
                                out_dir=args.out_dir)
    except DevSubsetError as exc:
        _emit({"ok": False, "error": "dev_subset_proof_failed", "message": str(exc)})
        return EXIT_INTEGRITY
    _emit({"ok": True, "counts": proof["counts"], "checks": proof["checks"], "derived": proof["derived"]})
    return EXIT_OK


def _map(args: argparse.Namespace) -> int:
    slide_ids = None
    if args.slide_ids is not None:
        slide_ids = [ln.strip() for ln in args.slide_ids.read_text(encoding="utf-8").splitlines() if ln.strip()]
    try:
        record = build_extraction_map(pins_dir=args.pins_dir, pinned_processed=args.pinned_processed_dir,
                                      new_processed=args.processed_dir, slide_ids=slide_ids,
                                      grid_deviations=args.grid_deviations)
    except DevSubsetError as exc:
        _emit({"ok": False, "error": "grid_not_equivalent", "message": str(exc)})
        return EXIT_INTEGRITY
    _emit({"ok": True, "n_slides": record["n_slides"], "complete": record["complete"],
           "rehosted_registry_sha256": record["rehosted_registry_sha256"],
           "grid_deviations": [d["slide_id"] for d in record["grid_deviations"]]})
    return EXIT_OK


def _verify(args: argparse.Namespace) -> int:
    proof = json.loads((args.pins_dir / PROOF_NAME).read_text(encoding="utf-8"))
    reg_path = args.pins_dir / (KAGGLE_REGISTRY_NAME if args.rehosted else DEV_REGISTRY_NAME)
    reg_sha = sha256_file(reg_path)
    side = (reg_path.with_name(reg_path.name + ".sha256")).read_text(encoding="utf-8").split()[0]
    expected = (json.loads((args.pins_dir / EXTRACTION_MAP_NAME).read_text(encoding="utf-8"))["rehosted_registry_sha256"]
                if args.rehosted else proof["derived"]["cohort_extractions_sha256"])
    if reg_sha != side or reg_sha != expected:
        _emit({"ok": False, "error": "registry_sha_mismatch"})
        return EXIT_INTEGRITY
    registry = json.loads(reg_path.read_text(encoding="utf-8"))
    identities = []
    for encoder_id in args.encoder_ids:
        spec = get_encoder_spec(encoder_id)
        info = encoder_availability(spec, args.weights_dir)
        if not info["available"]:
            _emit({"ok": False, "error": "encoder_unavailable", "encoder_id": encoder_id})
            return EXIT_CONFIG
        identities.append({"encoder_id": encoder_id, "encoder_version": spec.encoder_version,
                           "weights_sha256": info["weights_sha256"],
                           "preprocessing_fingerprint": spec.preprocessing.fingerprint(),
                           "embedding_dim": spec.embedding_dim, "license_id": spec.license_id})
    result = cohort_batch.verify_cohort_features(
        args.processed_dir, registry["slides"], identities, task_id=registry["task_id"],
        dataset_sha256=registry["dataset_sha256"], cohort_extractions_sha256=reg_sha,
        cv_split_sha256=proof["handoff"]["split"],
    )
    result["dev_subset_proof_sha256"] = sha256_file(args.pins_dir / PROOF_NAME)
    privacy.assert_public_payload_clean(json.loads(json.dumps(result)))
    if args.features_out is not None:
        args.features_out.parent.mkdir(parents=True, exist_ok=True)
        data = (json.dumps(result, indent=1, sort_keys=True) + "\n").encode("utf-8")
        args.features_out.write_bytes(data)
        import hashlib
        args.features_out.with_name(args.features_out.name + ".sha256").write_text(
            f"{hashlib.sha256(data).hexdigest()}  {args.features_out.name}\n", encoding="utf-8")
    summary = result["summary"]
    statuses: dict[str, int] = {}
    for row in result["slides"]:
        statuses[row["status"]] = statuses.get(row["status"], 0) + 1
    ok = summary["n_ok"] == summary["n_slides"]
    _emit({"ok": ok, "n_slides": summary["n_slides"], "n_ok": summary["n_ok"], "statuses": statuses,
           "encoder_ids": list(args.encoder_ids)})
    return EXIT_OK if ok else EXIT_COVERAGE


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("derive", help="run the dev-subset proof and write the dev-pinned inputs")
    d.add_argument("--task-config", type=Path, required=True, help="the frozen task config (experiments/configs/...)")
    d.add_argument("--label-csv", type=Path, required=True)
    d.add_argument("--selection-csv", type=Path, required=True)
    d.add_argument("--split", type=Path, required=True, help="the handoff cv_split_v1.json (no test block)")
    d.add_argument("--registry", type=Path, required=True, help="the handoff cohort_extractions_v1.json")
    d.add_argument("--handoff-sums", type=Path, required=True, help="the handoff SHA256SUMS.txt")
    d.add_argument("--out-dir", type=Path, required=True)
    m = sub.add_parser("map-extractions", help="prove recomputed grids equal the pinned ones; write the id map")
    m.add_argument("--pins-dir", type=Path, required=True, help="the --out-dir of derive")
    m.add_argument("--pinned-processed-dir", type=Path, required=True, help="the handoff <slide>/<ext>/patch_manifest.json tree")
    m.add_argument("--processed-dir", type=Path, required=True, help="the recomputed tree (one ext_* per slide)")
    m.add_argument("--slide-ids", type=Path, default=None, help="optional file of slide ids (smoke runs)")
    m.add_argument("--grid-deviations", type=Path, default=None,
                   help="the recorded per-slide count deviations (k04_grid_deviations_v1.json); none accepted without it")
    v = sub.add_parser("verify-features", help="N/N coverage of the feature caches against the dev-pinned registry")
    v.add_argument("--pins-dir", type=Path, required=True, help="the --out-dir of derive")
    v.add_argument("--processed-dir", type=Path, required=True)
    v.add_argument("--weights-dir", type=Path, required=True)
    v.add_argument("--encoder-id", dest="encoder_ids", action="append", required=True)
    v.add_argument("--features-out", type=Path, default=None)
    v.add_argument("--rehosted", action="store_true", help="check against the re-hosted registry of map-extractions")
    args = ap.parse_args(argv)
    for name in ("task_config", "label_csv", "selection_csv", "split", "registry", "handoff_sums", "out_dir",
                 "pins_dir", "processed_dir", "weights_dir", "features_out", "pinned_processed_dir", "slide_ids"):
        value = getattr(args, name, None)
        if value is not None and not value.is_absolute():
            ap.error(f"--{name.replace('_', '-')} must be an absolute path")
    return {"derive": _derive, "map-extractions": _map, "verify-features": _verify}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
