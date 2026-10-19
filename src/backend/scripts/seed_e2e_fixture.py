"""Seed synthetic slides and inferences for the Phase 10 backend tests and the browser (E2E) harness (D-51).

Usage::

    python scripts/seed_e2e_fixture.py --root DIR
    python scripts/seed_e2e_fixture.py --data-dir D --processed-dir P --models-dir M --out FIXTURE_JSON

``--root DIR`` is the shorthand for ``--data-dir DIR/raw --processed-dir DIR/processed --models-dir DIR/models
--out DIR/fixture.json``. A relative path is resolved against ``wsi_ai.runtime.paths.repo_root()``, never the
current directory (R-25).

Every slide is a synthetic pyramidal TIFF written with ``make_synthetic_wsi.make_pyramidal_tiff`` and every model
is a ``synthetic_test_fixture`` checkpoint, so the results are only visible to an API started with
``allow_synthetic_models`` and must never be reported as performance. The fixture JSON lists ids only, never
paths: ``{slides: {name: {slide_id, extraction_id, inference_id, model_id, peak_patch_index, low_patch_index,
patch_count}}}``. This is the one seeder (Phase 15 extends it, it does not fork it).
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from make_synthetic_wsi import make_pyramidal_tiff  # noqa: E402
from wsi_ai.inference.synthetic_fixture import (  # noqa: E402
    SyntheticInferenceFixture,
    write_synthetic_inference,
)
from wsi_ai.runtime.paths import repo_root  # noqa: E402
from wsi_ai.slide_identity import compute_slide_id  # noqa: E402

SAMPLE = "sample"

#: Slide names in seeding order; the fixture JSON key of a slide is its name, its file is ``<name>.tif``.
SEEDED_SLIDES: tuple[str, ...] = (SAMPLE,)

#: Pyramid depth of every seeded slide (the viewer needs more than one level).
PYRAMID_LEVELS = 4
#: Base edge (pixels) and patch footprint of the ordinary slides: 2048 / 128 = 16 x 16 = 256 patches.
BASE_SIZE = 2048
FOOTPRINT = 128


# --------------------------------------------------------------------------------------
# Paths
# --------------------------------------------------------------------------------------


def resolve_path(value: str | Path) -> Path:
    """An absolute path as given; a relative one joined to ``repo_root()`` (R-25), never the CWD."""
    path = Path(value).expanduser()
    return path if path.is_absolute() else repo_root() / path


# --------------------------------------------------------------------------------------
# Seeding
# --------------------------------------------------------------------------------------


def _write_slide(data_dir: Path, name: str, base: int) -> Path:
    """Write ``<data_dir>/<name>.tif``, replacing an earlier copy and the artifacts derived from it."""
    path = data_dir / f"{name}.tif"
    path.unlink(missing_ok=True)
    make_pyramidal_tiff(path, base=base, num_levels=PYRAMID_LEVELS)
    return path


def _reset_processed(processed_dir: Path, slide_path: Path, data_dir: Path) -> None:
    """Remove this slide's earlier artifacts (only ``processed/<slide_id>``), so a re-run is idempotent."""
    slide_id = compute_slide_id(slide_path.relative_to(data_dir))
    shutil.rmtree(processed_dir / slide_id, ignore_errors=True)


def _entry(fixture: SyntheticInferenceFixture) -> dict[str, Any]:
    return {
        "slide_id": fixture.slide_id,
        "extraction_id": fixture.extraction_id,
        "inference_id": fixture.inference_id,
        "model_id": fixture.model_id,
        "peak_patch_index": fixture.peak_patch_index,
        "low_patch_index": fixture.low_patch_index,
        "patch_count": fixture.patch_count,
    }


def _seed_sample(data_dir: Path, processed_dir: Path, models_dir: Path) -> dict[str, Any]:
    """sample.tif: 2048 px, footprint 128, 16 x 16 = 256 patches with a peak and a low patch."""
    path = _write_slide(data_dir, SAMPLE, BASE_SIZE)
    _reset_processed(processed_dir, path, data_dir)
    fixture = write_synthetic_inference(
        slide_path=path,
        data_dir=data_dir,
        processed_dir=processed_dir,
        models_dir=models_dir,
        output_size=FOOTPRINT,
    )
    return _entry(fixture)


_SEEDERS: dict[str, Callable[[Path, Path, Path], dict[str, Any]]] = {
    SAMPLE: _seed_sample,
}


def seed(data_dir: Path, processed_dir: Path, models_dir: Path) -> dict[str, Any]:
    """Seed every slide of :data:`SEEDED_SLIDES` and return the fixture document (ids only)."""
    data_dir, processed_dir, models_dir = Path(data_dir), Path(processed_dir), Path(models_dir)
    for directory in (data_dir, processed_dir, models_dir):
        directory.mkdir(parents=True, exist_ok=True)
    slides = {name: _SEEDERS[name](data_dir, processed_dir, models_dir) for name in SEEDED_SLIDES}
    return {"slides": slides}


# --------------------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Seed synthetic slides, patch manifests and inferences (D-51). Relative paths resolve "
        "against the repository root."
    )
    parser.add_argument("--root", help="shorthand for DIR/raw, DIR/processed, DIR/models and DIR/fixture.json")
    parser.add_argument("--data-dir", help="directory that receives the slide files")
    parser.add_argument("--processed-dir", help="directory that receives manifests and inference results")
    parser.add_argument("--models-dir", help="directory that receives the synthetic model checkpoints")
    parser.add_argument("--out", help="path of the fixture JSON")
    return parser


def resolve_targets(args: argparse.Namespace, parser: argparse.ArgumentParser) -> tuple[Path, Path, Path, Path]:
    """The four target paths from either invocation form; errors exit through ``parser.error``."""
    individual = {
        "--data-dir": args.data_dir,
        "--processed-dir": args.processed_dir,
        "--models-dir": args.models_dir,
        "--out": args.out,
    }
    if args.root is not None:
        used = [flag for flag, value in individual.items() if value is not None]
        if used:
            parser.error(f"--root cannot be combined with {', '.join(used)}")
        root = resolve_path(args.root)
        return root / "raw", root / "processed", root / "models", root / "fixture.json"
    missing = [flag for flag, value in individual.items() if value is None]
    if missing:
        parser.error(f"give --root DIR, or all of --data-dir, --processed-dir, --models-dir and --out (missing {', '.join(missing)})")
    return (
        resolve_path(args.data_dir),
        resolve_path(args.processed_dir),
        resolve_path(args.models_dir),
        resolve_path(args.out),
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    data_dir, processed_dir, models_dir, out = resolve_targets(args, parser)
    document = seed(data_dir, processed_dir, models_dir)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(
        f"seeded {len(document['slides'])} synthetic slide(s): data={data_dir} processed={processed_dir} "
        f"models={models_dir} fixture={out}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
