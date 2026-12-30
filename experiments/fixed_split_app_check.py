"""Does the fixed-split ABMIL checkpoint keep working on patches cut by this application?

The checkpoint was trained on TRIDENT/GrandQC patches; the application finds tissue and cuts patches itself. This
script scores the checkpoint on the Phikon-v2 features that ``wsi_ai`` extracted for the 120 development slides and
writes logits, labels and an overlap flag (no slide ids) to one JSON (read by ``register_fixed_split.py``). It never reads the test
part of the fixed split: neither features nor labels.

The fixed-split dataset is anonymised, so shared slides cannot be found by name. They are found by content: the
per-slide mean and standard deviation of the 1024 features, standardised, compared by cosine similarity. A development
slide whose best match in the training/validation part exceeds ``--max-similarity`` counts as possibly seen.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import h5py
import numpy as np
import torch

from register_fixed_split import CLASSES, load_fixed_split_model
from wsi_ai.committed_json import write_committed_json


def _features(path: Path) -> np.ndarray:
    with h5py.File(path, "r") as handle:
        name = next(k for k in handle if handle[k].ndim == 2 and handle[k].shape[1] == 1024)
        return handle[name][()].astype(np.float32)


def _signature(x: np.ndarray) -> np.ndarray:
    return np.concatenate([x.mean(0), x.std(0)])


def _logits(model: torch.nn.Module, x: np.ndarray) -> list[float]:
    with torch.no_grad():
        return [float(v) for v in model(torch.from_numpy(x), 4096).logits]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--train-run", type=Path, required=True, help="<train output>/se374_fixed")
    parser.add_argument("--fixed-features", type=Path, required=True, help="<extraction output>/se374_run (slides.csv, features/)")
    parser.add_argument("--app-features", type=Path, required=True, help="directory of slide_*/features/feat_*/features.h5")
    parser.add_argument("--labels", type=Path, required=True, help="tcga_nsclc_luad_lusc_v1.csv")
    parser.add_argument("--max-similarity", type=float, default=0.7)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)

    model = load_fixed_split_model(args.train_run / "abmil" / "model" / "best.pt")

    # 1. The rebuilt model reproduces the probabilities recorded on Kaggle for the validation slides.
    with open(args.train_run / "abmil" / "validation_predictions.csv", newline="", encoding="utf-8") as handle:
        recorded = {row["key"]: float(row["p_LUSC"]) for row in csv.DictReader(handle)}
    gap = 0.0
    for key, p in recorded.items():
        logits = torch.tensor(_logits(model, _features(args.fixed_features / "features" / f"{key}.h5")))
        gap = max(gap, abs(float(logits.softmax(0)[1]) - p))
    if gap > 1e-4:
        print(f"The checkpoint does not reproduce its recorded validation predictions (max gap {gap:.2e}).", file=sys.stderr)
        return 1

    # 2. Signatures of the slides this checkpoint was trained or selected on (test rows are skipped).
    with open(args.fixed_features / "slides.csv", newline="", encoding="utf-8") as handle:
        keys = [row["key"] for row in csv.DictReader(handle) if row["split"] in ("train", "validation")]
    paths = [p for key in keys if (p := args.fixed_features / "features" / f"{key}.h5").is_file()]
    seen = np.stack([_signature(_features(p)) for p in paths])
    mean, std = seen.mean(0), seen.std(0) + 1e-6

    def unit(v: np.ndarray) -> np.ndarray:
        z = (v - mean) / std
        return z / np.linalg.norm(z, axis=-1, keepdims=True)

    seen_unit = unit(seen)

    # 3. The development slides, on features extracted by this application.
    with open(args.labels, newline="", encoding="utf-8") as handle:
        labels = {row["slide_id"]: row["class_label"] for row in csv.DictReader(handle)}
    rows, same_slide = [], []
    for path in sorted(args.app_features.glob("slide_*/features/feat_*/features.h5")):
        slide_id = path.parents[2].name
        x = _features(path)
        similarity = seen_unit @ unit(_signature(x))
        best = int(similarity.argmax())
        logits = _logits(model, x)
        rows.append({
            "y": CLASSES.index(labels[slide_id]), "logits": logits, "patches": len(x),
            "similarity": round(float(similarity[best]), 4), "possibly_seen": bool(similarity[best] > args.max_similarity),
        })
        if similarity[best] > 0.8:  # clear matches: the same slide through both pipelines
            pair = [float(torch.tensor(v).softmax(0)[1]) for v in (logits, _logits(model, _features(paths[best])))]
            same_slide.append(abs(pair[0] - pair[1]))
    payload = {
        "schema": "fixed-split-app-check/1",
        "max_similarity": args.max_similarity,
        "validation_reproduced_max_gap": gap,
        "same_slide_both_pipelines": {
            "n": len(same_slide),
            "median_abs_probability_gap": float(np.median(same_slide)) if same_slide else None,
            "max_abs_probability_gap": max(same_slide, default=None),
        },
        "slides": rows,
    }
    write_committed_json(args.out, payload)
    print(json.dumps({k: v for k, v in payload.items() if k != "slides"}, indent=2))
    print(f"{len(rows)} development slides, {sum(not r['possibly_seen'] for r in rows)} not seen in training or validation")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
